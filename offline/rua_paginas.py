"""Prepara os templates HABITUAIS com a fotografia da carga, sem executar views.

Nenhum GET operacional é chamado: alguns checklists criam registros ao abrir.
O render final é protegido contra qualquer consulta SQL implícita.
"""
import base64
import gzip
import hashlib
import re
import json
from copy import deepcopy
from collections import defaultdict,Counter
from decimal import Decimal
from types import SimpleNamespace
from time import perf_counter

from django.contrib.auth.context_processors import PermWrapper
from django import forms
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Q
from django.template.loader import get_template
from django.test.client import RequestFactory
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.core.serializers.json import DjangoJSONEncoder

from estoque import models as m
from estoque.services.resumo_dividas_cliente import resumir_dividas_cliente
from .rua_compartilhados import BlocosCompartilhados

ZERO=Decimal('0.00')


def referencias(qs, key):
    result=defaultdict(list)
    for obj in qs:result[getattr(obj,key)].append(obj)
    return result


def preparar_paginas(data,user,produtos,comum,environment):
    """Leituras comuns adicionais; nunca uma consulta por cliente ou template."""
    from estoque.forms import ProdutoForm,ClienteForm
    from estoque.views import _tipo_pagamento_a_prazo_texto
    from locacoes.models import (Locacao,ItemLocacao,TarefaOperacionalLocacao,
        ConferenciaEntregaLocacao,ConferenciaRecolhimentoLocacao,PagamentoLocacao,EventoLocacao)
    hoje=timezone.localdate()
    clientes={c.pk:c for c in m.Cliente.objects.filter(pk__in=[c['id'] for c in data['clientes']])}
    operadores=list(m.Funcionario.objects.filter(ativo=True,pode_operar_sistema=True).order_by('nome'))
    vendas={v.pk:v for v in m.Venda.objects.filter(pk__in={i['venda_id'] for i in data['itens_notas']})}
    extra={v.cliente_id for v in vendas.values() if v.cliente_id}-set(clientes)
    clientes.update({c.pk:c for c in m.Cliente.objects.filter(pk__in=extra)})
    itens_venda=list(m.ItemVenda.objects.filter(venda_id__in=vendas).select_related('produto'))
    itens_por_venda=referencias(itens_venda,'venda_id')
    contas=list(m.ContaReceber.objects.filter(pk__in=[c['id'] for c in data['contas']]))
    contas_por_cliente=referencias(contas,'cliente_id')
    pedidos=list(m.Pedido.objects.filter(pk__in=[p['id'] for p in data['pedidos']]))
    itens_pedido=list(m.ItemPedido.objects.filter(pedido_id__in=[p.pk for p in pedidos]).select_related('produto'))
    itens_por_pedido=referencias(itens_pedido,'pedido_id')
    locacoes=list(Locacao.objects.filter(Q(saldo_devedor__gt=0)|Q(pk__in={t['locacao_id'] for t in data['tarefas']})).exclude(status='cancelada'))
    locacoes_por_cliente=referencias([l for l in locacoes if l.saldo_devedor>0],'cliente_id')
    itens_locacao=referencias(ItemLocacao.objects.filter(locacao_id__in=[l.pk for l in locacoes]),'locacao_id')
    tarefas=referencias(TarefaOperacionalLocacao.objects.filter(locacao_id__in=[l.pk for l in locacoes]),'locacao_id')
    conf_entrega=referencias(ConferenciaEntregaLocacao.objects.filter(locacao_id__in=[l.pk for l in locacoes]),'locacao_id')
    conf_recolhimento=referencias(ConferenciaRecolhimentoLocacao.objects.filter(locacao_id__in=[l.pk for l in locacoes]),'locacao_id')
    pagamentos=referencias(PagamentoLocacao.objects.filter(locacao_id__in=[l.pk for l in locacoes]),'locacao_id')
    eventos=referencias(EventoLocacao.objects.filter(locacao_id__in=[l.pk for l in locacoes]),'locacao_id')
    extra={l.cliente_id for l in locacoes if l.cliente_id}-set(clientes)
    clientes.update({c.pk:c for c in m.Cliente.objects.filter(pk__in=extra)})
    creditos=referencias(m.CreditoCliente.objects.filter(cliente_id__in=clientes),'cliente_id')
    from estoque.services.fornecedores_cards import preparar_fornecedores_cards
    preparar_fornecedores_cards(produtos.values())
    membros=list(m.MembroGrupoProduto.objects.select_related('grupo'))
    membro_por_produto={v.produto_id:v for v in membros};quantidades_grupo=Counter(v.grupo_id for v in membros)
    # Preparação única das escolhas do formulário já existente. Não validar/salvar.
    # A inicialização do ModelForm de edição adquire locks do catálogo.
    # Aqui só exibimos seus mesmos campos desabilitados, sem instanciar o editor.
    def consulta_form(classe):
        form=forms.Form();form.fields=deepcopy(classe.base_fields)
        for field in form.fields.values():
            field.disabled=True
            if hasattr(field,'queryset'):field.choices=[('', '---------')]+[(p.pk,str(p)) for p in field.queryset]
        return form
    form=consulta_form(ProdutoForm)
    cliente_form=consulta_form(ClienteForm)
    permissions=sorted(user.get_all_permissions())
    data['permissions']=permissions
    # Histórico compartilhado, limitado por cliente no PostgreSQL. Preserva o
    # aviso de recebimento repetido sem executar os helpers SQL por cliente.
    from django.db.models import Window,F,Prefetch
    from django.db.models.functions import RowNumber
    from estoque.views import _payload_operacao_recebimento_cliente,_payload_recebimento_legado_cliente,_operacao_recebimento_desfeita
    qs_recebimentos=m.RecebimentoContaReceber.objects.select_related('conta').order_by('criado_em','id')
    recentes=defaultdict(list);pagos_hoje=defaultdict(list)
    ops=list(m.OperacaoRecebimentoCliente.objects.filter(cliente_id__in=clientes)
        .annotate(posicao_rua=Window(RowNumber(),partition_by=[F('cliente_id')],order_by=[F('criado_em').desc(),F('id').desc()]))
        .filter(Q(posicao_rua__lte=50)|Q(criado_em__date=hoje))
        .prefetch_related(Prefetch('recebimentos',queryset=qs_recebimentos)).order_by('-criado_em','-id'))
    for op in ops:
        if _operacao_recebimento_desfeita(op):continue
        payload=_payload_operacao_recebimento_cliente(op);recentes[op.cliente_id].append(payload)
        if payload['criado_em_data']==hoje.isoformat():pagos_hoje[op.cliente_id].append(payload['valor_numero'])
    legados=m.RecebimentoContaReceber.objects.filter(conta__cliente_id__in=clientes,operacao__isnull=True).select_related('conta')
    legados=legados.annotate(posicao_rua=Window(RowNumber(),partition_by=[F('conta__cliente_id')],order_by=[F('criado_em').desc(),F('id').desc()]))
    for r in legados.filter(Q(posicao_rua__lte=50)|Q(criado_em__date=hoje)).order_by('-criado_em','-id'):
        payload=_payload_recebimento_legado_cliente(r);recentes[r.conta.cliente_id].append(payload)
        if payload['criado_em_data']==hoje.isoformat():pagos_hoje[r.conta.cliente_id].append(payload['valor_numero'])
    for cid,rows in recentes.items():rows.sort(key=lambda r:(r['criado_em'],str(r['id'])),reverse=True);recentes[cid]=rows[:10]
    data['operadores']=[dict(id=o.pk,nome=o.nome) for o in operadores]
    data['clientes_interface']=[dict(id=c.pk,nome=c.nome,apelido=c.apelido_nome_conhecido or '',
        documento=c.cpf_cnpj or '',telefone=c.whatsapp or c.telefone_alternativo or '',
        prazo=c.prazo_padrao_dias or 0,limite=str(c.limite_credito or ZERO),status=c.status_credito,
        bairro=c.bairro or '',cidade=c.cidade or '',acerto_mensal=c.acerto_mensal,dia_acerto_mensal=c.dia_acerto_mensal,
        status_label=c.get_status_credito_display(),whatsapp=c.whatsapp or '',
        financeiro=dict(credito_disponivel=str(max(sum((x.valor for x in creditos[c.pk]),ZERO),ZERO)),
            contas_abertas_qtd=len(contas_por_cliente[c.pk])+len(locacoes_por_cliente[c.pk]),
            contas_abertas_total=str(sum((x.valor_em_aberto for x in contas_por_cliente[c.pk]),ZERO)+sum((x.saldo_devedor for x in locacoes_por_cliente[c.pk]),ZERO)),
            contas_vencidas_qtd=sum(bool(x.data_vencimento and x.data_vencimento<hoje) for x in contas_por_cliente[c.pk])+sum(bool(x.data_vencimento_saldo and x.data_vencimento_saldo<hoje) for x in locacoes_por_cliente[c.pk]),
            contas_vencidas_total=str(sum((x.valor_em_aberto for x in contas_por_cliente[c.pk] if x.data_vencimento and x.data_vencimento<hoje),ZERO)+sum((x.saldo_devedor for x in locacoes_por_cliente[c.pk] if x.data_vencimento_saldo and x.data_vencimento_saldo<hoje),ZERO)))) for c in clientes.values() if c.ativo]
    data['notas']=[dict(id=v.pk,cliente_id=v.cliente_id,data=str(v.data_venda),total=str(v.total or ZERO),
        pagamento=v.tipo_pagamento) for v in vendas.values()]
    for c in clientes.values():
        c.segmentos_exibidos=[SimpleNamespace(id=sid,nome=cfg.get('nome','')) for sid,cfg in comum.por_cliente[c.pk].items()]
    for p in produtos.values():
        p._state.fields_cache['vinculo_grupo']=membro_por_produto.get(p.pk)
        p.grupo_quantidade=quantidades_grupo[membro_por_produto[p.pk].grupo_id] if p.pk in membro_por_produto else 0
    for v in vendas.values():
        v.cliente=clientes.get(v.cliente_id)
        v._prefetched_objects_cache={'itens':itens_por_venda[v.pk]}
        v.whatsapp_status_selos=[]
    for c in contas:
        c.cliente=clientes.get(c.cliente_id);c.venda=vendas.get(c.venda_id)
        c.data_compra_venda=c.venda.data_venda if c.venda else c.data_emissao
    for p in pedidos:
        p.cliente=clientes.get(p.cliente_id)
        p._prefetched_objects_cache={'itens':itens_por_pedido[p.pk]}
        for i in itens_por_pedido[p.pk]:i.quantidade_formatada=str(i.quantidade).replace('.',',')
    for l in locacoes:
        l.cliente=clientes.get(l.cliente_id)
        # O cache reverso da locação não preenche a FK de cada conferência.
        # Incluir também tarefas concluídas, ausentes da fila do dia.
        por_tarefa = {t.pk: t for t in tarefas[l.pk]}
        for grupo in (conf_entrega[l.pk], conf_recolhimento[l.pk]):
            for conferencia in grupo:
                conferencia.locacao = l
                if conferencia.tarefa_id is not None:
                    tarefa = por_tarefa.get(conferencia.tarefa_id)
                    if tarefa is None:
                        raise ValueError('Tarefa da conferência ausente na locação.')
                    conferencia.tarefa = tarefa
        l._prefetched_objects_cache={'itens':itens_locacao[l.pk],'conferencias_entrega':conf_entrega[l.pk],
            'conferencias_recolhimento':conf_recolhimento[l.pk],'tarefas_operacionais':tarefas[l.pk],'pagamentos':pagamentos[l.pk],'eventos':eventos[l.pk]}
    # As páginas têm dados privados, ficam só no cache da carga por usuário/dispositivo.
    # Nenhuma credencial ou token CSRF é serializado.
    paginas={};compartilhados=BlocosCompartilhados(agrupar=getattr(comum,'agrupar_paginas',False));templates={}
    tempos_paginas=dict(render_ms=0,adaptacao_ms=0,empacotamento_ms=0)
    common=dict(user=user,perms=PermWrapper(user),offline_suspended=True,rua_shell=True,
        offline_environment_id=environment,ambiente_atual='MODO RUA',clientes=list(clientes.values()),
        produtos=list(produtos.values()),operadores_pedido=operadores,funcionarios_habilitados=operadores,
        categorias_ativas=comum.categorias,segmentos_catalogo=[SimpleNamespace(id=sid,nome=c.get('nome',''),ativo=True) for sid,c in comum.segmentos.items()],classificacao_disponivel=True,
        total_clientes=len(data['clientes']),hoje_iso=hoje.isoformat(),data_entrega=hoje)
    indice=getattr(comum,'indice_rua',None)
    def render(url,template,**context):
        leitura=('locacoes.view_locacao' if template.startswith('locacoes/') else
                 'estoque.view_venda' if '/venda_' in template or template.endswith('vendas_consulta.html') else
                 'estoque.view_pedido' if '/pedido' in template else
                 'estoque.view_cliente' if '/clientes' in template else
                 'estoque.view_contareceber' if '/receber_cliente' in template or '/contas_receber' in template else
                 'estoque.view_entregarota' if '/entrega' in template else 'estoque.view_produto')
        if template=='estoque/recebimentos_recibos_pendentes.html':
            leitura='estoque.view_contareceber' if user.has_perm('estoque.view_contareceber') else 'estoque.view_entregarota'
        if not user.has_perm(leitura):return
        def no_sql(*args,**kwargs):raise RuntimeError('Consulta SQL implícita ao preparar '+template)
        if indice:
            with connection.execute_wrapper(no_sql):
                anterior=indice.lookup(url,template,context,common)
            if anterior:
                paginas[url]=anterior
                return
        request=RequestFactory().get(url);request.user=user;request.session={}
        inicio_render=perf_counter()
        with connection.execute_wrapper(no_sql):
            if template not in templates:templates[template]=get_template(template)
            # RequestFactory cria uma requisição isolada, sem cookies da sessão.
            # Descartar o token sintético inclusive nas interpolações em scripts.
            from django.middleware.csrf import get_token
            efemero=get_token(request)
            contexto_offline=dict(common,request=request,**context)
            contexto_offline['csrf_token']=efemero
            html=templates[template].render(contexto_offline).replace(efemero,'')
        tempos_paginas['render_ms']+=(perf_counter()-inicio_render)*1000
        inicio_adaptacao=perf_counter()
        html=re.sub(r'<input\b[^>]*name=[\"\']csrfmiddlewaretoken[\"\'][^>]*>','',html,flags=re.I)
        html=re.sub(r'<script\b[^>]*src=[\"\']/offline/assets/[^\"\']+[\"\'][^>]*>\s*</script>','',html,flags=re.I)
        # Somente a cópia da carga usa recursos empacotados e o guard de leitura.
        html=html.replace('https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css','/static/vendor/bootstrap-5.3.3.min.css')
        html=html.replace('https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css','/static/vendor/bootstrap-5.3.0.min.css')
        html=html.replace('https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js','/static/vendor/qrcodejs-1.0.0.min.js')
        meta=dict(gerado_em=data['gerado_em'],pagina=url)
        if indice and url in indice.entries:
            meta['gerado_em']=None  # O worker injeta o horário após validar o HTML.
        if template.endswith('vendas_consulta.html'):
            meta['colecao']='notas';meta['linhas']=[dict(id=v.pk,cliente_id=v.cliente_id,nome=v.cliente.nome if v.cliente else '',
                data=v.data_venda,total=v.total,grupo='prazo' if _tipo_pagamento_a_prazo_texto(v.tipo_pagamento) else 'vista') for v in context['vendas']]
            ids=iter(v.pk for v in context['vendas'])
            html=re.sub(r'(<tr class="vendas-consulta-row[^\"]*")',lambda match:match[0]+' data-rua-id="'+str(next(ids))+'"',html)
        elif template.endswith('pedidos_lista.html'):
            meta['colecao']='pedidos';meta['linhas']=[dict(id=p.pk,cliente_id=p.cliente_id,nome=p.cliente.nome if p.cliente else '',
                bairro=p.cliente.bairro if p.cliente else '',cidade=p.cliente.cidade if p.cliente else '',data=p.data_pedido,status=p.status,total=p.total) for p in pedidos]
            ids=iter(p.pk for p in pedidos)
            html=re.sub(r'<tr>(\s*<td class="col-id")',lambda match:'<tr data-rua-id="'+str(next(ids))+'">'+match[1],html)
        elif template.endswith('contas_receber.html'):
            meta['colecao']='contas';meta['linhas']=[dict(id=c.pk,cliente_id=c.cliente_id,nome=c.cliente.nome if c.cliente else '',
                bairro=c.cliente.bairro if c.cliente else '',data=c.data_emissao,vencimento=c.data_vencimento,status=c.status,total=c.valor_em_aberto) for c in contas]
            ids=iter(c.pk for c in contas)
            html=re.sub(r'<tr class="contas-row"',lambda match:match[0]+' data-rua-id="'+str(next(ids))+'"',html)
        meta_json=json.dumps(meta,cls=DjangoJSONEncoder,ensure_ascii=False).replace('<','\\u003c')
        context_script='<script type="application/json" id="rua-context">'+meta_json+'</script>'
        pos=html.lower().rfind('</body>')
        html=html[:pos]+context_script+html[pos:] if pos>=0 else html+context_script
        boot='<link rel="stylesheet" href="/static/offline/rua-operacional.css"><script src="/static/offline/rua-operacional.js"></script><script src="/static/offline/rua-filtros.js"></script><script src="/static/offline/rua-recebimentos-dom.js"></script><script src="/static/offline/rua-checklists-dom.js"></script><script type="module" src="/static/offline/rua-pedidos-ui.js"></script>'
        if template in ('estoque/entrega_checklist.html','estoque/home.html','estoque/receber_cliente.html','estoque/recebimentos_recibos_pendentes.html'):
            boot+='<script type="module" src="/static/offline/rua-comprovantes.js"></script>'
        html=re.sub(r'(<head\b[^>]*>)',r'\1'+boot,html,count=1,flags=re.I) if '<head' in html else boot+html
        raw=html.encode('utf-8')
        tempos_paginas['adaptacao_ms']+=(perf_counter()-inicio_adaptacao)*1000
        inicio_empacotamento=perf_counter()
        paginas[url]=compartilhados.empacotar(raw)
        tempos_paginas['empacotamento_ms']+=(perf_counter()-inicio_empacotamento)*1000
    ativos=[c for c in clientes.values() if c.ativo]
    total_estoque=sum((p.quantidade or ZERO) for p in produtos.values())
    from .rua_compras import preparar_compras
    compras_rua=preparar_compras(user,produtos,render,data,hoje)
    if user.has_perm('estoque.view_contareceber') or user.has_perm('estoque.view_entregarota'):
        render(reverse('estoque:recebimentos_recibos_pendentes'),'estoque/recebimentos_recibos_pendentes.html',
               home_url='/', receber_cliente_url=reverse('estoque:receber_cliente_escolher'),
               limpar_filtros_url=reverse('estoque:recebimentos_recibos_pendentes'),filtros={'periodo':'todos'},
               pendencias=[],pendencias_qtd=0,total_recebido_pendente_centavos=0)
    render('/','estoque/home.html',form=form,mostrar_ativos=True,total_produtos=len(produtos),compras_rua=compras_rua,
        produtos_ativos_count=len(produtos),produtos_inativos_count=0,ativos_param='1',
        zerado_count=sum(not p.quantidade for p in produtos.values()),criticos_count=sum(0<(p.quantidade or 0)<=(p.estoque_minimo or 0) for p in produtos.values()),
        limite_count=sum((p.estoque_minimo or 0)<(p.quantidade or 0)<=(p.estoque_minimo or 0)+5 for p in produtos.values()),
        normal_count=sum((p.quantidade or 0)>(p.estoque_minimo or 0)+5 for p in produtos.values()),
        filtro='todos',produtos_incompletos_home=[],produtos_incompletos_home_qtd=0,
        produtos_vinculados_total=len(membros),grupos_vinculados_total=len(quantidades_grupo),
        total_investido=sum((p.preco_compra or ZERO)*(p.quantidade or ZERO) for p in produtos.values()),
        total_faturamento=sum((p.preco_venda or ZERO)*(p.quantidade or ZERO) for p in produtos.values()))
    render(reverse('estoque:clientes'),'estoque/clientes.html',form=cliente_form)
    render(reverse('estoque:clientes_consulta'),'estoque/clientes_consulta.html',clientes=ativos,termo='',localidade='')
    render(reverse('estoque:pedido_criar'),'estoque/pedido_criar.html')
    render(reverse('estoque:pedidos'),'estoque/pedidos_lista.html',pedidos=pedidos,status_choices=m.Pedido.STATUS_CHOICES,
        localidades=sorted({c.bairro for c in ativos if c.bairro}))
    for p in pedidos:
        ctx=dict(pedido=p,itens_exibidos=itens_por_pedido[p.pk],total_exibido=p.total,
            titulo_itens='Itens do pedido',rotulo_total='Total do pedido',
            editar_pedido_url=reverse('estoque:pedido_editar',args=[p.pk]),vender_pedido_url=reverse('estoque:vendas')+'?pedido_id='+str(p.pk))
        render(reverse('estoque:pedido_detalhe',args=[p.pk]),'estoque/pedido_detalhe.html',**ctx)
        render(reverse('estoque:pedido_editar',args=[p.pk]),'estoque/pedido_criar.html',pedido=p,pedido_modo_edicao=True,
            pedido_url_salvar=reverse('estoque:pedido_editar',args=[p.pk]),pedido_itens_iniciais=[dict(produto_id=i.produto_id,produto_nome=i.produto.nome if i.produto else '',quantidade=str(i.quantidade),unidade=i.unidade,preco_unitario=str(i.preco_unitario),valor_total=str(i.valor_total),id=i.pk) for i in itens_por_pedido[p.pk]])
    render(reverse('estoque:consultar_vendas'),'estoque/vendas_consulta.html',vendas=list(vendas.values()),
        total_vendas=len(vendas),total_vendas_geral=sum((v.total or ZERO) for v in vendas.values()),
        total_vendas_vista=sum((v.total or ZERO) for v in vendas.values() if not _tipo_pagamento_a_prazo_texto(v.tipo_pagamento)),
        total_vendas_prazo=sum((v.total or ZERO) for v in vendas.values() if _tipo_pagamento_a_prazo_texto(v.tipo_pagamento)),data_inicial=hoje.isoformat(),data_final=hoje.isoformat())
    def render_nota(v,itens):
        render(reverse('estoque:venda_detalhe',args=[v.pk]),'estoque/venda_detalhe.html',venda=v,
            itens=itens,itens_nota_principais=itens,total_itens=v.total,
            retorno_url=reverse('estoque:consultar_vendas'),total_nota=v.total)
    for v in vendas.values():render_nota(v,itens_por_venda[v.pk])
    vencidas=[c for c in contas if c.data_vencimento and c.data_vencimento<hoje]
    render(reverse('estoque:contas_receber'),'estoque/contas_receber.html',contas=contas,total_contas=len(contas),
        resumo_clientes_com_contas=len(contas_por_cliente),resumo_total_a_receber=sum((c.valor_em_aberto for c in contas),ZERO),
        resumo_contas_atrasadas=len(vencidas),resumo_total_atrasado=sum((c.valor_em_aberto for c in vencidas),ZERO),
        status_opcoes=[('em_aberto','Em aberto'),('aberta','Aberta'),('parcial','Parcial')],status_filtro='em_aberto')
    resumo_receber=dict(clientes_devendo=len(contas_por_cliente),contas_abertas=len(contas),
        total_a_receber=sum((c.valor_em_aberto for c in contas),ZERO),contas_vencidas=len(vencidas),total_vencido=sum((c.valor_em_aberto for c in vencidas),ZERO))
    data['recebimentos_clientes']={}
    for cliente in [None,*ativos]:
        cc=contas_por_cliente[cliente.pk] if cliente else []
        ll=locacoes_por_cliente[cliente.pk] if cliente else []
        # Mesma prioridade do recebimento online; todas as contas, sem corte de idade.
        from datetime import date
        cc=sorted(cc,key=lambda c:(0 if c.data_vencimento and c.data_vencimento<hoje else 1,
            1 if c.data_vencimento is None else 0,c.data_vencimento or date.max,c.data_emissao,c.pk))
        ll=sorted(ll,key=lambda l:(l.data_vencimento_saldo or date.max,l.pk))
        credito=max(sum((c.valor for c in creditos[cliente.pk]),ZERO),ZERO) if cliente else ZERO
        saldo=sum((c.valor_em_aberto for c in cc),ZERO)+sum((l.saldo_devedor for l in ll),ZERO)
        if cliente:
            data['recebimentos_clientes'][str(cliente.pk)]=dict(cliente_id=cliente.pk,cliente=cliente.nome,whatsapp=cliente.whatsapp_normalizado or cliente.whatsapp or '',
                credito=str(credito),dividas=[dict(tipo='conta',id=c.pk,venda_id=c.venda_id,
                    titulo=f'Venda #{c.venda_id}' if c.venda_id else f'Conta #{c.pk}',
                    saldo=str(c.valor_em_aberto),original=str(c.valor_original),vencimento=str(c.data_vencimento or ''),referencia=str(c.atualizado_em)) for c in cc]+
                [dict(tipo='locacao',id=l.pk,titulo=f'Locação #{l.pk}',saldo=str(l.saldo_devedor),
                    original=str(l.total),vencimento=str(l.data_vencimento_saldo or ''),referencia=str(l.atualizado_em)) for l in ll])
        url=reverse('estoque:receber_cliente',args=[cliente.pk]) if cliente else reverse('estoque:receber_cliente_escolher')
        render(url,'estoque/receber_cliente.html',cliente=cliente,contas=cc,locacoes_abertas=ll,
            resumo_dividas=resumir_dividas_cliente(cc),total_contas=len(cc)+len(ll),total_em_aberto=saldo,
            credito_disponivel=credito,saldo_resultante_credito=max(saldo-credito,ZERO),resumo_receber=resumo_receber,
            formas_pagamento=('Dinheiro','PIX','Cartao de debito','Cartao de credito','Transferencia','Outro'),
            pagamentos_recentes=recentes[cliente.pk] if cliente else [],pagamentos_hoje_preview=pagos_hoje[cliente.pk] if cliente else [],
            valores=dict(valor=str(saldo).replace('.',','),data_recebimento=hoje.isoformat(),forma_pagamento='Dinheiro',destino_diferenca='troco'),
            contas_preview=[dict(tipo='conta',id=c.pk,venda_id=c.venda_id,titulo=f'Venda #{c.venda_id}' if c.venda_id else f'Conta #{c.pk}',valor_em_aberto=float(c.valor_em_aberto)) for c in cc]+
                [dict(tipo='locacao',id=l.pk,titulo=f'Locação #{l.pk}',valor_em_aberto=float(l.saldo_devedor)) for l in ll],
            retorno_url='/',retorno_recebimento_url=reverse('estoque:receber_cliente_escolher'))
    from .rua_entregas import preparar as preparar_entregas_dia
    preparar_entregas_dia(data,render,render_nota=render_nota,notas_preparadas=set(vendas))
    from locacoes.forms import ConferenciaEntregaLocacaoForm,ConferenciaRecolhimentoLocacaoForm
    formularios_tarefas={
        'entrega':consulta_form(ConferenciaEntregaLocacaoForm),
        'recolhimento':consulta_form(ConferenciaRecolhimentoLocacaoForm),
    }
    from locacoes.views import (_dados_contato_locacao,_itens_checklist_entrega,
        _itens_checklist_entrega_formato_rota,_texto_checklist_entrega)
    from locacoes.customer_receipts import receipt_context
    grupos=dict(entregas=[],recolhimentos=[],devolucoes_atrasadas=[])
    pendentes={t['id'] for t in data['tarefas']}
    for l in locacoes:
        previsto=Locacao.necessidades_quantidades_contratadas(l.quantidades_contratadas())
        entregue={u:sum(getattr(c,'entregue_'+u) for c in conf_entrega[l.pk]) for u in ('mesas','cadeiras')}
        if not conf_entrega[l.pk]:entregue=dict(previsto)
        recolhido={u:sum(sum(getattr(c,p+'_'+u) for p in ('boa','quebrada','perdida','descartada')) for c in conf_recolhimento[l.pk]) for u in ('mesas','cadeiras')}
        l.necessidade_pendente_lista={u:max(0,entregue[u]-recolhido[u]) for u in entregue}
        render(reverse('locacoes:detalhe',args=[l.pk]),'locacoes/detalhe.html',locacao=l,
            tarefas_operacionais=tarefas[l.pk],conferencias_entrega=conf_entrega[l.pk],conferencias_recolhimento=conf_recolhimento[l.pk],itens=itens_locacao[l.pk])
        for conferencia in conf_entrega[l.pk]:
            render(reverse('locacoes:checklist_entrega_cliente',args=[conferencia.pk]),'locacoes/checklist_entrega_cliente.html',
                conferencia=conferencia,locacao=l,**_dados_contato_locacao(l),
                itens_checklist=_itens_checklist_entrega(conferencia),itens_checklist_rota=_itens_checklist_entrega_formato_rota(conferencia),
                texto_checklist=_texto_checklist_entrega(conferencia),whatsapp_url='')
        for conferencia in conf_recolhimento[l.pk]:
            contexto=receipt_context(conferencia);contexto.update(_dados_contato_locacao(l))
            render(reverse('locacoes:checklist_recolhimento_cliente',args=[conferencia.pk]),'locacoes/checklist_recolhimento_cliente.html',
                **contexto,pode_compartilhar_cliente=False,tem_whatsapp_cliente=False)
        for t in tarefas[l.pk]:
            t.locacao=l
            if t.pk not in pendentes:continue
            url=reverse('locacoes:conferencia_entrega' if t.tipo=='entrega' else 'locacoes:conferencia_recolhimento',args=[t.pk])
            f=formularios_tarefas['entrega' if t.tipo=='entrega' else 'recolhimento']
            # Mesmos quantitativos armazenados e conversão oficial de materiais;
            # os formulários são apenas de consulta, nunca validados ou gravados.
            base=previsto if t.tipo=='entrega' else entregue
            acumulado={u:sum(getattr(c,'entregue_'+u) for c in conf_entrega[l.pk]) for u in base} if t.tipo=='entrega' else recolhido
            qtd={**{'previsto_'+u:base[u] for u in base},**{'acumulado_'+u:acumulado[u] for u in base},
                 **{'recolhido_'+u:acumulado[u] for u in base},**{'pendente_'+u:max(0,base[u]-acumulado[u]) for u in base}}
            materiais=[dict(nome=nome,quantidade=i.quantidade,pendente=i.quantidade_pendente()) for i in itens_locacao[l.pk] for nome in [i.get_tipo_display()]]
            grupos['entregas' if t.tipo=='entrega' else 'devolucoes_atrasadas' if t.data_agendada<hoje else 'recolhimentos'].append(dict(
                tarefa=t,locacao=l,cliente=l.nome_contratante,endereco=l.endereco_entrega,materiais=materiais,atrasada=t.data_agendada<hoje,
                detalhe_url=reverse('locacoes:detalhe',args=[l.pk]),ordem_operacional=len(grupos['entregas'])+1,envio_operacional=dict(checklist_url=url,funcionarios=[])))
            render(url,'locacoes/conferencia_entrega.html' if t.tipo=='entrega' else 'locacoes/conferencia_recolhimento.html',
                tarefa=t,locacao=l,form=f,checklist_url=url,historico=conf_entrega[l.pk] if t.tipo=='entrega' else conf_recolhimento[l.pk],
                materiais_entrega=[dict(rotulo=f[n].label,field=f[n]) for n in ('entregue_jogos','entregue_mesas_avulsas','entregue_cadeiras_avulsas') if n in f.fields],**qtd)
    render(reverse('locacoes:lista'),'locacoes/lista.html',locacoes=locacoes,pagina=Paginator(locacoes,max(1,len(locacoes))).get_page(1))
    render(reverse('locacoes:checklist_operacional'),'locacoes/checklist_operacional.html',checklist=dict(grupos=grupos,total=len(pendentes)),
        data_referencia=hoje,resumo_dia=dict(pendencias=len(pendentes)),historico_dia={})
    inicio_finalizacao=perf_counter();compartilhados.finalizar()
    tempos_paginas['empacotamento_ms']+=(perf_counter()-inicio_finalizacao)*1000
    if compartilhados.agrupar:data['blocos_paginas']=compartilhados.blocos
    data['fragmentos_paginas']=compartilhados.fragmentos
    data['compartilhamento']=compartilhados.estatisticas()
    data['preparacao_paginas']={k:round(v,2) for k,v in tempos_paginas.items()}
    return paginas

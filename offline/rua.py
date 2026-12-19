"""Modo Rua, etapa 1: preparação somente leitura; nenhuma operação comercial."""
import hashlib
import json
import logging
from threading import Lock
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.http import HttpResponse, JsonResponse
from django.template.loader import get_template
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from estoque import models as m
from estoque.services import recomendacoes_clientes as motor
from .rua_comercial import PreparacaoComercial

REQUIRED = ('offline.registrar_observacao','estoque.view_cliente','estoque.view_produto',
            'estoque.view_contareceber','estoque.view_pedido','estoque.view_entregarota',
            'locacoes.view_locacao','locacoes.view_tarefaoperacionallocacao')
ASSETS = ('/modo-rua/shell/', '/static/offline/core.js', '/static/offline/rua-store.js',
          '/static/offline/rua.js', '/static/offline/rua.css')
VERSION = 1
_carga_em_preparacao = Lock()
logger=logging.getLogger('offline.rua')


def autorizado(user):
    return user.is_authenticated and user.is_active and user.has_perms(REQUIRED)


def preparar(user, environment, device_id, *,agrupar=False, indice=None):
    """A chamada inteira usa uma fotografia consistente, sem gravações no Neon."""
    inicio=perf_counter(); estatisticas={'consultas':0,'sql_ms':0}
    def medir(execute,sql,params,many,context):
        t=perf_counter()
        try:return execute(sql,params,many,context)
        finally:
            estatisticas['consultas']+=1
            estatisticas['sql_ms']+=(perf_counter()-t)*1000
    propria_transacao=not connection.in_atomic_block
    with connection.execute_wrapper(medir), transaction.atomic(savepoint=propria_transacao):
        if propria_transacao and connection.vendor=='postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        clientes=list(m.Cliente.objects.filter(ativo=True).order_by('nome','pk').values(
            'id','nome','apelido_nome_conhecido','whatsapp','telefone_alternativo','prazo_padrao_dias',
            'logradouro','numero','complemento','bairro','cidade','uf','referencia','vende_a_prazo'))
        ids=[c['id'] for c in clientes]
        produtos={p.pk:p for p in m.Produto.objects.filter(ativo=True,excluido=False).order_by('nome','pk')}
        comum=PreparacaoComercial(ids,produtos,timezone.localdate())
        comum.indice_rua=indice
        comum.agrupar_paginas=agrupar
        catalogo=[]
        from estoque.views import _estoque_disponivel_na_unidade
        for p in produtos.values():
            a=motor.apresentacoes_produto(p)
            catalogo.append(dict(id=p.pk,nome=p.nome,codigo=p.codigo,categoria=p.categoria,
                estoque=p.quantidade,apresentacoes=a,
                saldos={u:_estoque_disponivel_na_unidade(p,u,controle_fisico=comum.perfis.get(p.pk))
                        for u in a['precos']} if a else {},
                conversao_pendente=a is None))
        comerciais={}
        comercial_itens=[]; indice_comercial={}
        def referencias(linhas):
            ids=[]
            for linha in linhas:
                chave=json.dumps(linha,cls=DjangoJSONEncoder,sort_keys=True,separators=(',',':'))
                if chave not in indice_comercial:
                    indice_comercial[chave]=len(comercial_itens);comercial_itens.append(linha)
                ids.append(indice_comercial[chave])
            return ids
        for cid in ids:
            comerciais[str(cid)]={cond:dict(
                sugestoes=motor.recomendar_produtos_cliente(cid,condicao=cond,contexto='pedido',preparacao=comum),
                oportunidades=motor.oportunidades_produtos_cliente(cid,condicao=cond,contexto='pedido',completo=True,preparacao=comum))
                for cond in ('vista','prazo')}
            for valores in comerciais[str(cid)].values():
                valores['sugestoes']=referencias(valores['sugestoes'])
                valores['oportunidades']['sugestoes']=referencias(valores['oportunidades']['sugestoes'])
        contas=list(m.ContaReceber.objects.filter(status__in=('aberta','parcial')).order_by('pk').values(
            'id','cliente_id','cliente__nome','venda_id','numero_legado','data_emissao','data_vencimento',
            'valor_original','valor_em_aberto','status','atualizado_em'))
        pedidos=list(m.Pedido.objects.filter(status__in=('aberto','parcial')).order_by('pk').values(
            'id','cliente_id','cliente__nome','data_pedido','data_prevista_entrega','status','total','observacao','atualizado_em'))
        itens_pedido=list(m.ItemPedido.objects.filter(pedido_id__in=[p['id'] for p in pedidos]).values(
            'id','pedido_id','produto_id','produto__nome','quantidade','unidade','preco_unitario','valor_total','observacao'))
        entregas=list(m.EntregaRotaItem.objects.exclude(rota__status=m.EntregaRota.STATUS_SUBSTITUIDA).filter(entrega_concluida=False,
            status__in=('pendente','carregada','parcial'),venda__cancelada=False).order_by('rota_id','ordem_entrega','pk').values(
            'id','rota_id','rota__data','rota__status','venda_id','venda__cliente_id','venda__cliente__nome',
            'status','ordem_entrega','observacao','conferido_cliente'))
        notas={c['venda_id'] for c in contas if c['venda_id']}|{e['venda_id'] for e in entregas}
        itens_notas=list(m.ItemVenda.objects.filter(venda_id__in=notas).values(
            'id','venda_id','produto_id','produto__nome','quantidade','unidade','preco_unitario','valor_total'))
        checklist=list(m.EntregaChecklistItem.objects.filter(rota_item_id__in=[e['id'] for e in entregas]).values(
            'id','rota_item_id','item_venda_id','carregado','entregue'))
        from locacoes.models import TarefaOperacionalLocacao, ItemLocacao, ConferenciaEntregaLocacao, ConferenciaRecolhimentoLocacao
        tarefas=list(TarefaOperacionalLocacao.objects.filter(status__in=('pendente','parcial','nao_possivel'))
            .exclude(locacao__status__in=('cancelada','devolvida','devolvida_com_avaria')).values(
                'id','locacao_id','tipo','status','data_agendada','horario_agendado','locacao__cliente_id',
                'locacao__cliente__nome','locacao__pessoa_avulsa_nome','locacao__endereco_entrega','atualizado_em'))
        locacoes={t['locacao_id'] for t in tarefas}
        itens_locacao=list(ItemLocacao.objects.filter(locacao_id__in=locacoes).values(
            'id','locacao_id','tipo','quantidade','devolvida_boa','quebrada','perdida','descartada'))
        conferencias={}
        for model in (ConferenciaEntregaLocacao,ConferenciaRecolhimentoLocacao):
            # Campos quantitativos e situação existentes, sem documentos/fotos/credenciais.
            campos=['id','locacao_id','tarefa_id']+[f.name for f in model._meta.fields
                if f.name.startswith(('previsto_','entregue_','pendente_','recolhido_','acumulado_')) or f.name=='situacao']
            conferencias[model._meta.model_name]=list(model.objects.filter(locacao_id__in=locacoes).values(*campos))
        data=dict(schema_version=VERSION,carga_id=str(uuid4()),gerado_em=timezone.now(),
            environment_id=environment,device_id=str(device_id),actor=dict(id=str(user.pk),name=user.get_username()),
            somente_consulta=True,clientes=clientes,produtos=catalogo,comerciais=comerciais,comercial_itens=comercial_itens,contas=contas,
            pedidos=pedidos,itens_pedido=itens_pedido,entregas=entregas,itens_notas=itens_notas,
            checklists=checklist,tarefas=tarefas,itens_locacao=itens_locacao,conferencias=conferencias,
            preferencias=comum.preferencias,destaques=comum.destaques,
            segmentos={str(cid):list(comum.por_cliente[cid].values()) for cid in ids})
        from .rua_paginas import preparar_paginas
        data['paginas']=preparar_paginas(data,user,produtos,comum,environment)
        if not user.has_perm('estoque.view_venda'):
            # Cobranças e entregas possuem projeções próprias, sem a nota integral.
            data['notas']=[]
            data['itens_notas']=[]
        data['interface_version']=2
    data['medicoes']={**estatisticas,'preparacao_ms':round((perf_counter()-inicio)*1000,2)}
    return data


@require_http_methods(['GET', 'POST'])
@never_cache
def snapshot(request):
    if not autorizado(request.user):
        return JsonResponse({'erro':'Entre com um usuário autorizado a consultar os dados do Modo Rua.'},status=403 if request.user.is_authenticated else 401)
    try:
        from uuid import UUID
        device=UUID(request.GET.get('device_id',''))
    except (ValueError,TypeError,AttributeError):return JsonResponse({'erro':'Dispositivo inválido.'},status=400)
    try:
        from uuid import UUID
        request.rua_tentativa=str(UUID(request.headers.get('X-Modo-Rua-Tentativa','')))
        idempotente=request.method=='POST'
    except (ValueError, TypeError, AttributeError):
        request.rua_tentativa=str(uuid4())
        idempotente=False
    from .rua_preparacoes import Tentativa
    if request.GET.get('incremental')=='1':
        from .rua_incremental import commercial_day
        day= commercial_day()
        if request.headers.get('X-Modo-Rua-Dia',day)!=day:
            return JsonResponse({'code':'virada_dia'},status=409)
    tentativa=Tentativa(request,device) if idempotente else None
    logger.info('modo_rua_requisicao tentativa=%s evento=recebida metodo=%s protocolo=%s',request.rua_tentativa,request.method,request.GET.get('paginas')=='blocos1')
    if tentativa and (anterior:=tentativa.answer()) is not None:
        logger.info('modo_rua_requisicao tentativa=%s evento=recuperada status=%s',request.rua_tentativa,anterior.status_code)
        return anterior
    if not _carga_em_preparacao.acquire(blocking=False):
        if tentativa and (anterior:=tentativa.answer(running=True)) is not None:
            return anterior
        logger.info('modo_rua_requisicao tentativa=%s evento=recusada bloqueio=processo',request.rua_tentativa)
        response=JsonResponse({'erro':'Outra carga do Modo Rua está sendo preparada. Aguarde a conclusão e tente novamente. A carga anterior foi preservada.'},status=429)
        response['Retry-After']='10'
        response['X-Modo-Rua-Ocupado']='1'
        return response
    try:
        # Xact lock também funciona com o pool transacional do Neon. Não usar
        # lock de sessão nem adquirir locks sobre registros comerciais.
        with transaction.atomic():
            if connection.vendor=='postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                    cursor.execute('SELECT pg_try_advisory_xact_lock(%s)',[0x4D4F444F525541])
                    admitida=cursor.fetchone()[0]
                if not admitida:
                    if tentativa and (anterior:=tentativa.answer(running=True)) is not None:
                        return anterior
                    logger.info('modo_rua_requisicao tentativa=%s evento=recusada bloqueio=banco',request.rua_tentativa)
                    response=JsonResponse({'erro':'Outra carga do Modo Rua está sendo preparada. Aguarde a conclusão e tente novamente. A carga anterior foi preservada.'},status=429)
                    response['Retry-After']='10'
                    response['X-Modo-Rua-Ocupado']='1'
                    return response
            if tentativa:
                # Reconfere após os dois bloqueios: uma tentativa já pronta
                # não deve ser recalculada, e uma órfã não fica em 202 eterno.
                if (anterior:=tentativa.answer(interrupted=True)) is not None:
                    return anterior
                tentativa.begin()
            try:
                response=_snapshot(request,device)
                if tentativa:
                    tentativa.complete(response)
                return response
            except Exception:
                if tentativa:
                    tentativa.fail()
                raise
    finally:
        _carga_em_preparacao.release()
        logger.info('modo_rua_requisicao tentativa=%s evento=bloqueio_liberado',request.rua_tentativa)


def _snapshot(request,device):
    from .views import environment_id
    from .rua_recursos import recursos
    inicio=perf_counter();etapa='dados_e_paginas';tempos={}
    logger.info('modo_rua_preparacao inicio tentativa=%s',getattr(request,'rua_tentativa',''))
    try:
        agrupado=request.GET.get('paginas')=='blocos1'
        indice=None
        if agrupado and request.method=='POST' and request.GET.get('incremental')=='1':
            from .rua_incremental import Index, commercial_day
            indice=Index(request,device)
        data=preparar(request.user,environment_id(request),device,agrupar=agrupado,indice=indice)
        tempos[etapa]=round((perf_counter()-inicio)*1000,2)
        logger.info('modo_rua_preparacao etapa=%s ms=%.2f consultas=%s sql_ms=%.2f',etapa,tempos[etapa],data['medicoes']['consultas'],data['medicoes']['sql_ms'])
        if detalhes:=data.get('preparacao_paginas'):
            logger.info('modo_rua_preparacao paginas render_ms=%.2f adaptacao_ms=%.2f empacotamento_ms=%.2f grupos=%s',detalhes['render_ms'],detalhes['adaptacao_ms'],detalhes['empacotamento_ms'],len(data.get('blocos_paginas',[])))
        data['origin']=request.build_absolute_uri('/').rstrip('/')
        etapa='manifesto';start=perf_counter()
        data['recursos']=recursos(data,shell_content,indice)
        if indice:
            if not (indice.day == commercial_day(data['gerado_em']) == data['entregas_dia_padrao'] == commercial_day()):
                return JsonResponse({'code':'virada_dia'},status=409)
            indice.finish(data)
        tempos[etapa]=round((perf_counter()-start)*1000,2)
        logger.info('modo_rua_preparacao etapa=%s ms=%.2f paginas=%s blocos=%s',etapa,tempos[etapa],len(data['paginas']),len(data.get('fragmentos_paginas',{})))
        etapa='serializacao';start=perf_counter()
        body=json.dumps(data,cls=DjangoJSONEncoder,ensure_ascii=False,separators=(',',':')).encode()
        tempos[etapa]=round((perf_counter()-start)*1000,2)
        response=HttpResponse(body,content_type='application/json')
        response['X-Carga-SHA256']=hashlib.sha256(body).hexdigest()
        response['Cache-Control']='private, no-store'
        response['X-Modo-Rua-Tentativa']=getattr(request,'rua_tentativa','')
        logger.info('modo_rua_preparacao fim sucesso=1 total_ms=%.2f json_ms=%.2f bytes=%s tentativa=%s',(perf_counter()-inicio)*1000,tempos[etapa],len(body),getattr(request,'rua_tentativa',''))
        return response
    except Exception as exc:
        logger.error('modo_rua_preparacao fim sucesso=0 etapa=%s total_ms=%.2f erro=%s tentativa=%s',etapa,(perf_counter()-inicio)*1000,type(exc).__name__,getattr(request,'rua_tentativa',''))
        raise


def shell_content():
    return get_template('offline/rua.html').render({}).encode('utf-8')


@require_GET
@never_cache
def shell(request):
    return HttpResponse(shell_content(),content_type='text/html; charset=utf-8')


@require_GET
@never_cache
@login_required
def pagina(request):
    if not autorizado(request.user):return HttpResponse('Sem permissão para carregar o Modo Rua.',status=403)
    context={'actor_id':str(request.user.pk)}
    # Manifesto privado de regularização autorizada; nunca integra a carga/produção.
    if settings.DEBUG and request.get_host() in ('127.0.0.1:8000','localhost:8000') and request.GET.get('conferir_testes')=='1':
        path=Path(settings.BASE_DIR)/'artifacts/modo-rua-pedidos-20261208/pedidos-teste-autorizados.json'
        if path.is_file():context['pedidos_teste_autorizados']=json.loads(path.read_text(encoding='utf-8'))
        path=Path(settings.BASE_DIR)/'artifacts/modo-rua-recebimentos-20261208/recebimentos-teste-autorizados.json'
        if path.is_file():context['recebimentos_teste_autorizados']=json.loads(path.read_text(encoding='utf-8'))
        path=Path(settings.BASE_DIR)/'artifacts/modo-rua-descarga-20261208/checklists-teste-autorizados.json'
        if path.is_file():context['checklists_teste_autorizados']=json.loads(path.read_text(encoding='utf-8'))
    return HttpResponse(get_template('offline/rua.html').render(context,request))

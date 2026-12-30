"""Consulta de Entregas do Dia preparada em lote, somente leitura.

Mesmos critérios do GET online: data da venda e, separadamente, data da rota.
Não usa o conjunto de notas de cobrança como lista de vendas do dia.
"""
from collections import defaultdict
from datetime import date

from django.urls import reverse
from django.utils import timezone

from estoque import models as m

LIMITE_CHECKLISTS_CONCLUIDOS=5


def preparar(data, render, *, render_nota=None, notas_preparadas=()):
    from estoque.views import (entrega_rota_item_ativo,resumo_pendencia_rota_item,
        checklists_validos_rota_item,checklist_fase_salva)
    from estoque.services.andamento_entregas import preparar_andamento
    from estoque.services.gestao_pendencias_entrega import preparar_cards, EVENTO, CONFERENCIA
    from estoque.services.regularizacao_pendencias_entrega import TIPOS as TIPOS_ADMINISTRATIVOS
    hoje=timezone.localdate()
    # Datas operacionais da carga, sem transportar todo o histórico de vendas.
    datas={hoje}|{e['rota__data'] for e in data['entregas']}|{
        date.fromisoformat(n['data']) for n in data.get('notas',())}
    # A classificação é global: uma pendência antiga não pode depender das
    # datas das contas ou do status textual da rota (219 continuava "aberta").
    rotas=list(m.EntregaRota.objects.exclude(status=m.EntregaRota.STATUS_SUBSTITUIDA).order_by('-id'))
    itens=list(m.EntregaRotaItem.objects.exclude(rota__status=m.EntregaRota.STATUS_SUBSTITUIDA).select_related('rota','venda','venda__cliente')
        .order_by('-rota__data','-rota_id','-id'))
    por_id={i.pk:i for i in itens}
    while faltantes := {i.origem_pendencia_id for i in por_id.values() if i.origem_pendencia_id}-set(por_id):
        origens=list(m.EntregaRotaItem.objects.filter(pk__in=faltantes).select_related('rota','venda','venda__cliente'))
        if not origens:break
        por_id.update({i.pk:i for i in origens})
    checks=defaultdict(list)
    for ck in m.EntregaChecklistItem.objects.filter(rota_item_id__in=por_id).select_related('item_venda__produto'):
        checks[ck.rota_item_id].append(ck)
    vendas_por_id={i.venda_id:i.venda for i in por_id.values()}
    itens_venda=defaultdict(list)
    for iv in m.ItemVenda.objects.filter(venda_id__in=vendas_por_id).select_related('produto'):
        itens_venda[iv.venda_id].append(iv)
    eventos=defaultdict(list)
    for ev in m.EventoVenda.objects.filter(venda_id__in=vendas_por_id,tipo_evento__in=(
        'observacao_offline','checklist_cliente_enviado','checklist_cliente_atualizado',EVENTO,CONFERENCIA,'conferencia_entrega_registrada','pendencia_parcial_corrigida',
        'quantidade_item_alterada','item_adicionado_na_nota','produto_adicionado_na_nota',
        *TIPOS_ADMINISTRATIVOS)).order_by('-criado_em','-id').values(
            'id','venda_id','tipo_evento','descricao','canal','criado_em','usuario'):
        eventos[ev['venda_id']].append(ev)
    for venda in vendas_por_id.values():venda._prefetched_objects_cache={'itens':itens_venda[venda.pk]}
    for item in por_id.values():
        item._prefetched_objects_cache={'checklist_itens':checks[item.pk]}
        if item.origem_pendencia_id:item.origem_pendencia=por_id.get(item.origem_pendencia_id)
    from estoque.services.checklist_entrega import preparar_quantidades
    preparar_quantidades(por_id.values(),eventos=[e for lista in eventos.values() for e in lista])
    status={};por_rota=defaultdict(list);por_data_venda=defaultdict(list);por_data_rota=defaultdict(list)
    for item in itens:
        if not entrega_rota_item_ativo(item):continue
        status.setdefault(item.venda_id,f'{item.rota.get_tipo_display()} #{item.rota_id} - {item.get_status_display()}')
        item.venda=vendas_por_id[item.venda_id]
        if not item.is_pendencia:
            existentes={ck.item_venda_id for ck in checks[item.pk]}
            # O GET online cria esses campos pendentes. Na carga são apenas
            # objetos de exibição não salvos, sem inventar conferências/datas.
            checks[item.pk].extend(m.EntregaChecklistItem(rota_item=item,item_venda=iv)
                for iv in itens_venda[item.venda_id] if iv.pk not in existentes)
        validos={ck.item_venda_id:ck for ck in checklists_validos_rota_item(item,checklists_por_origem=checks)}
        item.checklists_ordenados=[validos[iv.pk] for iv in itens_venda[item.venda_id] if iv.pk in validos]
        item.resumo_pendencia=resumo_pendencia_rota_item(item)
        item.carregamento_salvo=checklist_fase_salva(item,'carregamento')
        item.entrega_salva=checklist_fase_salva(item,'entrega')
        item.carregamento_completo=bool(item.checklists_ordenados) and all(c.carregado for c in item.checklists_ordenados)
        item.entrega_completa=bool(item.checklists_ordenados) and all(c.entregue for c in item.checklists_ordenados)
        item.carregamento_conferido=item.carregamento_salvo or item.carregamento_completo
        item.entrega_conferida=item.entrega_salva or item.conferido_cliente or item.entrega_concluida or item.entrega_completa
        item.carregamento_pendente_salva=item.carregamento_conferido and bool(item.checklists_ordenados) and not item.carregamento_completo
        item.entrega_pendente_salva=item.entrega_conferida and bool(item.checklists_ordenados) and not item.entrega_completa
        item.checklist_url=reverse('estoque:entrega_rota_checklist_item',kwargs={'rota_id':item.rota_id,'rota_item_id':item.pk})
        item.observacoes_sincronizadas=[];item.checklist_cliente_enviado=False
        for evento in eventos[item.venda_id]:
            contexto,separador,texto=evento['descricao'].partition(': ')
            if evento['tipo_evento']=='observacao_offline' and evento['canal']=='offline' and contexto==f'Rota #{item.rota_id}, bloco #{item.pk}' and separador:
                item.observacoes_sincronizadas.append(dict(texto=texto,criado_em=evento['criado_em'],usuario=evento['usuario']))
        ultimo=next((e for e in eventos[item.venda_id] if e['canal']=='whatsapp_checklist' and
            f'rota/entrega #{item.rota_id}, bloco #{item.pk}' in e['descricao']),None)
        item.checklist_cliente_enviado=bool(ultimo and ultimo['tipo_evento']=='checklist_cliente_enviado')
        por_rota[item.rota_id].append(item)
    for rota in rotas:
        rota._prefetched_objects_cache={'itens':sorted(por_rota[rota.pk],key=lambda i:(i.ordem_entrega,i.pk))}
    preparar_andamento(rotas,itens_por_venda=itens_venda,checklists_por_origem=checks)
    preparar_cards(rotas,todos_blocos=por_id,eventos=[e for lista in eventos.values() for e in lista])
    pendentes=[];concluidas=[]
    for rota in rotas:
        ativos=[i for i in por_rota[rota.pk] if not getattr(i,'reprogramada_ativa',False) and not getattr(i,'encerrada_administrativamente',False) and not getattr(i,'corrigida_documentalmente',False)]
        if not ativos:continue
        # Uma nota pode ganhar itens após a conclusão. Respeitar a fila
        # operacional antes de aplicar o limite do histórico conferido.
        fila = {p['bloco'].pk for p in rota.pendencias_cards}
        if any(i.pk in fila or (not i.entrega_original_concluida if i.is_pendencia and i.gestao_historico else
               not i.entrega_concluida and i.status!=m.EntregaRotaItem.STATUS_ENTREGUE and
               (not i.entrega_conferida or i.entrega_pendente_salva)) for i in ativos):
            pendentes.append(rota)
        else:concluidas.append(rota)
    def instante_conclusao(rota):
        # Não há campo exclusivo de conclusão. Usar a conferência persistida
        # mais recente; atualização da rota é o fallback para registros legados.
        instantes=[c.atualizado_em for i in por_rota[rota.pk] for c in i.checklists_ordenados if c.atualizado_em]
        return (max(instantes) if instantes else rota.atualizado_em,rota.data,rota.pk)
    concluidas=sorted(concluidas,key=instante_conclusao,reverse=True)[:LIMITE_CHECKLISTS_CONCLUIDOS]
    selecionadas={r.pk for r in pendentes+concluidas}
    rotas=[r for r in rotas if r.pk in selecionadas]
    datas.update(r.data for r in rotas)
    notas_necessarias=set(notas_preparadas)|{i.venda_id for r in rotas for i in por_rota[r.pk]}
    vendas=list(m.Venda.objects.filter(data_venda__in=datas).select_related('cliente').order_by('-id'))
    for venda in vendas:
        venda.tem_entrega_criada=venda.pk in status
        venda.entrega_status_texto=status.get(venda.pk,'Sem entrega criada')
        venda.modo_rua_nota_disponivel=venda.pk in notas_necessarias
        por_data_venda[venda.data_venda].append(venda)
    for rota in rotas:
        # A ordem de itens do template online é a ordenação do próprio modelo.
        rota.itens_entrega=sorted((i for i in por_rota[rota.pk] if not getattr(i,'reprogramada_ativa',False)),key=lambda i:(i.ordem_entrega,i.pk))
        rota.itens_carregamento=list(reversed(rota.itens_entrega))
        rota.checklist_path=reverse('estoque:entrega_rota_checklist',kwargs={'pk':rota.pk})
        rota.checklist_url=rota.checklist_path
        rota.pode_excluir=False  # Gravações continuam indisponíveis nesta etapa.
        por_data_rota[rota.data].append(rota)
    # Índice de URLs de consulta inclui os concluídos; não muda a fila pendente.
    data['entregas_consulta']=[dict(id=i.pk,rota_id=r.pk,venda_id=i.venda_id)
        for r in rotas for i in r.itens_entrega]
    selecionados=[i for r in rotas for i in r.itens_entrega]
    data['entregas']=[dict(id=i.pk,rota_id=i.rota_id,rota__data=i.rota.data,rota__status=i.rota.status,
        venda_id=i.venda_id,venda__cliente_id=i.venda.cliente_id,venda__cliente__nome=i.venda.cliente.nome if i.venda.cliente else '',
        status=i.status,ordem_entrega=i.ordem_entrega,observacao=i.observacao,conferido_cliente=i.conferido_cliente,
        entrega_concluida=i.entrega_concluida) for i in selecionados]
    data['checklists']=[dict(id=c.pk,rota_item_id=i.pk,item_venda_id=c.item_venda_id,carregado=c.carregado,entregue=c.entregue)
        for i in selecionados for c in i.checklists_ordenados if c.pk is not None]
    data['checklists_operacionais']={}
    for rota in rotas:
        blocos=[]
        for i in rota.itens_entrega:
            for c in i.checklists_ordenados:c.rua_campo=str(c.pk) if c.pk else 'local_'+str(c.item_venda_id)
            blocos.append(dict(id=i.pk,venda_id=i.venda_id,cliente=i.venda.cliente.nome if i.venda.cliente else 'Consumidor',
                status=i.status,is_pendencia=i.is_pendencia,origem_pendencia_id=i.origem_pendencia_id,
                observacao_original=i.observacao,criado_em=i.criado_em,conferido_cliente=i.conferido_cliente,entrega_concluida=i.entrega_concluida,
                carregamento_salvo=i.carregamento_salvo,entrega_salva=i.entrega_salva,
                itens=[dict(campo=c.rua_campo,id=c.pk,item_venda_id=c.item_venda_id,carregado=c.carregado,entregue=c.entregue,
                    atualizado_em=c.atualizado_em,produto=c.item_venda.produto.nome if c.item_venda.produto else 'Produto nao identificado',
                    quantidade=str(c.item_venda.quantidade),unidade=c.item_venda.unidade,
                    quantidade_entregue=str(c.quantidade_entregue) if c.quantidade_entregue is not None else None,
                    quantidade_original=str(c.quantidade_original),quantidade_faltante=str(c.quantidade_faltante) if c.quantidade_faltante is not None else None) for c in i.checklists_ordenados]))
        delegadas=[i for i in rota.itens.all() if getattr(i,'reprogramada_ativa',False)]
        data['checklists_operacionais'][str(rota.pk)]=dict(id=rota.pk,status=rota.status,atualizado_em=rota.atualizado_em,blocos=blocos,
            data=rota.data.isoformat(),documentos={str(i.pk):dict(total=str(i.venda.total),telefone=(i.venda.cliente.whatsapp_normalizado or i.venda.cliente.whatsapp or '') if i.venda.cliente else '') for i in rota.itens_entrega},
            progresso_delegado=dict(total=len(delegadas),concluidas=sum(i.resolvida_posteriormente or i.entrega_original_concluida for i in delegadas),encerradas_administrativamente=rota.andamento['encerradas_administrativamente'],
                iniciadas=sum(i.entrega_conferida for i in delegadas)))
    ids_itens={i['id'] for i in data.get('itens_notas',())}
    for venda_id in {i.venda_id for i in selecionados}:
        for iv in itens_venda[venda_id]:
            if iv.pk not in ids_itens:
                data.setdefault('itens_notas',[]).append(dict(id=iv.pk,venda_id=iv.venda_id,produto_id=iv.produto_id,
                    produto__nome=iv.produto.nome if iv.produto else '',quantidade=iv.quantidade,unidade=iv.unidade,
                    preco_unitario=iv.preco_unitario,valor_total=iv.valor_total))
                ids_itens.add(iv.pk)
    data['retencao_checklists']=dict(limite_concluidos=LIMITE_CHECKLISTS_CONCLUIDOS,pendentes=len(pendentes),
        concluidos=len(concluidas),total=len(rotas),ids_concluidos=[r.pk for r in concluidas],
        consultas_individuais=len(selecionados),itens_checklist=len(data['checklists']))
    data['entregas_dia_datas']=[d.isoformat() for d in sorted(datas)]
    data['entregas_dia_padrao']=hoje.isoformat()
    for dia in sorted(datas):
        ctx=dict(data_entrega=dia,vendas=por_data_venda[dia],rotas=por_data_rota[dia],total_vendas=len(por_data_venda[dia]))
        render('/entregas/?data='+dia.isoformat(),'estoque/entregas_dia.html',**ctx)
        if dia==hoje:render('/entregas/','estoque/entregas_dia.html',**ctx)
    for rota in rotas:
        itens_rota=rota.itens_entrega;carregamento=rota.itens_carregamento
        ctx=dict(rota=rota,itens_entrega=itens_rota,itens_carregamento=carregamento,
            itens_entrega_pendentes=[i for i in itens_rota if not i.entrega_conferida],
            itens_entrega_conferidos=[i for i in itens_rota if i.entrega_conferida],
            itens_carregamento_pendentes=[i for i in carregamento if not i.carregamento_conferido],
            itens_carregamento_conferidos=[i for i in carregamento if i.carregamento_conferido],checklist_url=rota.checklist_path)
        render(reverse('estoque:entrega_rota_detalhe',args=[rota.pk]),'estoque/entrega_rota_detalhe.html',**ctx)
        render(rota.checklist_path,'estoque/entrega_checklist.html',**ctx)
        for item in itens_rota:
            estados=[]
            if item.conferido_cliente:estados.append('Entrega conferida com cliente')
            if item.entrega_concluida:estados.append('Entrega concluída')
            render(item.checklist_url,'estoque/entrega_checklist_cliente.html',rota=rota,item_rota=item,
                venda=item.venda,cliente=item.venda.cliente,checklist_url=item.checklist_url,final_statuses=estados,
                itens=[dict(item_venda_id=c.item_venda_id,produto_nome=c.item_venda.produto.nome if c.item_venda.produto else 'Produto nao identificado',
                    quantidade=c.item_venda.quantidade,unidade=c.item_venda.unidade,carregado=c.carregado,entregue=c.entregue,
                    quantidade_original=c.quantidade_original,quantidade_entregue=c.quantidade_entregue,quantidade_faltante=c.quantidade_faltante,entrega_parcial=c.entrega_parcial,parcial_corrigida=c.parcial_corrigida,
                    status='Entregue' if c.entregue else 'Carregado' if c.carregado else 'Pendente',
                    registro_criado_em=c.criado_em,registro_atualizado_em=c.atualizado_em) for c in item.checklists_ordenados])
    if render_nota:
        for venda in vendas_por_id.values():
            if venda.pk in notas_necessarias and venda.pk not in notas_preparadas:render_nota(venda,itens_venda[venda.pk])

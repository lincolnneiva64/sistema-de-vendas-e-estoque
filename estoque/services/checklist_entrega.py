"""Gravação da fase original compartilhada pelas telas online e Modo Rua."""
from django.db import transaction
from estoque import models as m
from decimal import Decimal, InvalidOperation
import json

CONFERENCIA = 'conferencia_entrega_registrada'
CORRECAO_PARCIAL = 'pendencia_parcial_corrigida'


def preparar_quantidades(blocos, *, eventos=None):
    """Quantidades conferidas no histórico existente, sem inferir entregas antigas."""
    blocos = list(blocos)
    if eventos is None:
        eventos = m.EventoVenda.objects.filter(venda_id__in={b.venda_id for b in blocos},
            tipo_evento__in=(CONFERENCIA, CORRECAO_PARCIAL)).values('id', 'descricao', 'tipo_evento')
    quantidades = {}; resolvidas = set()
    for evento in sorted(eventos, key=lambda e:e['id']):
        try:
            d = json.loads(evento['descricao'])
            if evento.get('tipo_evento') == CORRECAO_PARCIAL:
                resolvidas.add((d['bloco_id'], d['item_id'], d['conferencia_id']))
            elif 'quantidades' in d:
                for pk, q in d['quantidades'].items():
                    quantidades[d['bloco_id'], int(pk)] = dict(q, conferencia_id=evento['id'])
        except (ValueError, TypeError, KeyError):
            continue
    for bloco in blocos:
        bloco.tem_parciais = False
        cache=getattr(bloco,'_prefetched_objects_cache',{})
        existentes=cache.get('checklist_itens')
        checks=existentes if isinstance(existentes,list) else list(bloco.checklist_itens.all())
        bloco._prefetched_objects_cache={**getattr(bloco,'_prefetched_objects_cache',{}),'checklist_itens':checks}
        for c in checks:
            c.referencia_entrega=f'{c.item_venda.produto_id}|{c.item_venda.quantidade:.3f}|{c.item_venda.unidade}|{c.atualizado_em.isoformat() if c.atualizado_em else ""}'
            q = quantidades.get((bloco.pk, c.item_venda_id))
            c.quantidade_original = c.item_venda.quantidade
            c.quantidade_entregue = None
            c.quantidade_faltante = None
            c.entrega_parcial = False;c.parcial_corrigida = False;c.conferencia_quantidade_id = None
            if q:
                c.quantidade_original = Decimal(q['original'])
                c.quantidade_entregue = Decimal(q['entregue'])
                c.quantidade_faltante = c.quantidade_original - c.quantidade_entregue
                c.conferencia_quantidade_id = q['conferencia_id']
                c.entrega_parcial = 0 < c.quantidade_entregue < c.quantidade_original
                c.parcial_corrigida = (bloco.pk,c.item_venda_id,q['conferencia_id']) in resolvidas
                c.produto_conferido_id = q['produto_id'];c.unidade_conferida = q['unidade']
                bloco.tem_parciais |= c.entrega_parcial and not c.parcial_corrigida
            from estoque.views import _quantidade_valida_para_produto_unidade, _normalizar_unidade_estoque
            # Passos de digitação/apresentação; a validação autoritativa continua
            # usando a conversão e as regras do cadastro no servidor.
            c.unidade_quantidade = _normalizar_unidade_estoque(c.item_venda.unidade)
            c.passo_quantidade = '0.001' if c.unidade_quantidade in {'KG','MIL'} else '1'
            produto = c.item_venda._state.fields_cache.get('produto')
            c.unidade_base_quantidade = _normalizar_unidade_estoque(produto.unidade_venda_1 or produto.unidade_compra) if produto else ''
            c.unidade_avulsa_quantidade = _normalizar_unidade_estoque(produto.unidade_venda_2) if produto else ''
            if c.passo_quantidade == '1' and produto:
                fator=Decimal(produto.fator_conversao or 0)
                conversao=Decimal(1)/fator if fator>0 else Decimal(1)
                passos = [conversao] if conversao==conversao.quantize(Decimal('.001')) else []
                for passo in sorted(set([*passos,Decimal('.125'),Decimal('.25'),Decimal('.5')])):
                    if _quantidade_valida_para_produto_unidade(produto,c.item_venda.unidade,Decimal(passo)):
                        c.passo_quantidade=str(passo);break


def quantidades_da_conferencia(checklists, marcacoes, quantidades):
    from estoque.views import _validar_quantidade_produto_unidade
    resultado = {}
    quantidades = quantidades or {}
    if set(quantidades) - {c.item_venda_id for c in checklists}:
        raise ValueError('Há quantidade de produto que não pertence a este checklist.')
    for c in checklists:
        iv = c.item_venda
        try:
            q = Decimal(str(quantidades.get(iv.pk, iv.quantidade if marcacoes.get(iv.pk,False) else 0)).replace(',', '.'))
            if not q.is_finite() or q < 0 or q > iv.quantidade or q != q.quantize(Decimal('.001')):
                raise ValueError('Informe uma quantidade entre zero e a prevista, com até três casas decimais.')
        except (InvalidOperation, TypeError):
            raise ValueError('Quantidade entregue inválida.')
        if marcacoes.get(iv.pk,False):
            q = iv.quantidade
        if q and q!=q.to_integral_value() and iv.produto_id:
            _validar_quantidade_produto_unidade(iv.produto,q,iv.unidade)
        resultado[iv.pk] = dict(original=str(iv.quantidade), entregue=str(q), faltante=str(iv.quantidade-q),
            unidade=iv.unidade,produto_id=iv.produto_id)
    return resultado

@transaction.atomic
def salvar_fase(bloco,checklists,fase,marcacoes,*,conferido=False,concluida=False,registrar_fase=True,usuario=None,observacao=None,bloqueado=False,data_efetiva=None,fonte='checklist online',quantidades=None,referencias=None):
    from estoque import views as v
    if not bloqueado:
        m.Venda.objects.select_for_update().get(pk=bloco.venda_id)
        itens_atuais={i.pk:i for i in m.ItemVenda.objects.select_for_update(of=('self',)).filter(venda_id=bloco.venda_id).select_related('produto').order_by('pk')}
        for c in checklists:
            if c.rota_item_id!=bloco.pk or c.item_venda_id not in itens_atuais:
                raise ValueError('A composição da nota mudou. Reabra o checklist; nenhuma conferência foi gravada.')
            c.item_venda=itens_atuais[c.item_venda_id]
        atual = m.EntregaRotaItem.objects.select_for_update().filter(pk=bloco.pk).first()
        if not atual:
            raise ValueError('O planejamento mudou. Nenhuma conferência foi gravada; reabra a rota vigente.')
        bloco.observacao = atual.observacao
        bloco.rota = m.EntregaRota.objects.get(pk=atual.rota_id)
        ids = [c.pk for c in checklists]
        checks_atuais={c.pk:c for c in m.EntregaChecklistItem.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
        if len(checks_atuais) != len(ids):
            raise ValueError('Os itens da entrega mudaram. Nenhuma conferência foi gravada.')
        for c in checklists:c.atualizado_em=checks_atuais[c.pk].atualizado_em
    if bloco.rota.status == m.EntregaRota.STATUS_SUBSTITUIDA:
        raise ValueError('Rota substituída. Nenhuma conferência foi gravada; utilize a rota vigente.')
    if m.EntregaRotaItem.objects.filter(origem_pendencia=bloco).exclude(
            rota__status=m.EntregaRota.STATUS_SUBSTITUIDA).exclude(status='cancelada').exists():
        raise ValueError('Entrega reprogramada. Nenhuma conferência foi gravada na programação anterior; utilize o checklist da nova data.')
    if fase not in v.CHECKLIST_FASE_MARKERS:raise ValueError('Fase de checklist inválida.')
    from .gestao_pendencias_entrega import programacoes_pendentes
    if fonte != 'confirmação no card' and bloco.pk in programacoes_pendentes([bloco.pk]):
        raise ValueError('Reentrega aguardando inclusão na próxima rota. Use o checklist da nova programação; nenhuma conferência foi gravada.')
    campo='carregado' if fase=='carregamento' else 'entregue'
    if fase=='entrega' and referencias:
        for c in checklists:
            iv=c.item_venda
            if referencias.get(iv.pk)!=f'{iv.produto_id}|{iv.quantidade:.3f}|{iv.unidade}|{c.atualizado_em.isoformat() if c.atualizado_em else ""}':
                raise ValueError('O produto ou a quantidade da nota mudou. Reabra o checklist antes de confirmar.')
    conferidas = quantidades_da_conferencia(checklists,marcacoes,quantidades) if fase=='entrega' else {}
    if fase=='entrega' and quantidades and not getattr(usuario,'is_authenticated',False):
        raise ValueError('Identifique o responsável autenticado antes de registrar quantidades entregues.')
    for item in checklists:
        valor = Decimal(conferidas[item.item_venda_id]['entregue']) == item.item_venda.quantidade if fase=='entrega' else marcacoes.get(item.item_venda_id,False)
        setattr(item,campo,valor)
        item.save(update_fields=[campo,'atualizado_em'])
    if fase=='entrega':
        bloco.conferido_cliente=conferido;bloco.entrega_concluida=concluida
        if checklists:
            bloco.status = 'entregue' if all(c.entregue for c in checklists) else 'parcial' if any(Decimal(q['entregue'])>0 for q in conferidas.values()) else 'pendente'
        bloco.save(update_fields=['conferido_cliente','entrega_concluida','status'])
    if observacao and len(observacao) > 500:
        raise ValueError('Use até 500 caracteres no motivo da pendência.')
    if observacao:
        origem = 'checklist' if fonte == 'checklist online' else 'Modo Rua'
        bloco.observacao=((bloco.observacao or '').rstrip()+'\nObservação '+origem+' ('+fase+'): '+observacao).strip()
        bloco.save(update_fields=['observacao'])
    if registrar_fase:
        v.marcar_checklist_fase_salva(bloco,fase)
        if fase=='entrega' and m.EventoVenda.objects.filter(venda=bloco.venda,tipo_evento='checklist_cliente_enviado',canal='whatsapp_checklist',descricao__icontains=f'bloco #{bloco.pk}').exists():
            v._registrar_evento_venda(bloco.venda,'checklist_cliente_atualizado',f'Checklist atualizado apos envio ao cliente (rota/entrega #{bloco.rota_id}, bloco #{bloco.pk}).',canal='whatsapp_checklist')
    if fase=='entrega' and registrar_fase and bloco.is_pendencia:
        from .gestao_pendencias_entrega import registrar_checklist
        registrar_checklist(bloco,checklists,usuario,data_efetiva,fonte)
    if fase == 'entrega' and registrar_fase and usuario:
        import json
        m.EventoVenda.objects.create(venda_id=bloco.venda_id, tipo_evento='conferencia_entrega_registrada',
            canal='sistema', usuario=usuario.get_username(), descricao=json.dumps(dict(
                bloco_id=bloco.pk, rota_id=bloco.rota_id, fonte=fonte,
                entregues=[c.item_venda_id for c in checklists if c.entregue],
                pendentes=[c.item_venda_id for c in checklists if not c.entregue],
                motivo=observacao or '',quantidades=conferidas), ensure_ascii=False))

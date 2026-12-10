"""Gravação da fase original compartilhada pelas telas online e Modo Rua."""
from django.db import transaction
from estoque import models as m

@transaction.atomic
def salvar_fase(bloco,checklists,fase,marcacoes,*,conferido=False,concluida=False,registrar_fase=True,usuario=None,observacao=None,bloqueado=False,data_efetiva=None,fonte='checklist online'):
    from estoque import views as v
    if not bloqueado:
        m.Venda.objects.select_for_update().get(pk=bloco.venda_id)
        atual = m.EntregaRotaItem.objects.select_for_update().filter(pk=bloco.pk).first()
        if not atual:
            raise ValueError('O planejamento mudou. Nenhuma conferência foi gravada; reabra a rota vigente.')
        bloco.observacao = atual.observacao
        bloco.rota = m.EntregaRota.objects.get(pk=atual.rota_id)
        ids = [c.pk for c in checklists]
        if len(list(m.EntregaChecklistItem.objects.select_for_update().filter(pk__in=ids).order_by('pk'))) != len(ids):
            raise ValueError('Os itens da entrega mudaram. Nenhuma conferência foi gravada.')
    if bloco.rota.status == m.EntregaRota.STATUS_SUBSTITUIDA:
        raise ValueError('Rota substituída. Nenhuma conferência foi gravada; utilize a rota vigente.')
    if m.EntregaRotaItem.objects.filter(origem_pendencia=bloco).exclude(
            rota__status=m.EntregaRota.STATUS_SUBSTITUIDA).exclude(status='cancelada').exists():
        raise ValueError('Entrega reprogramada. Nenhuma conferência foi gravada na programação anterior; utilize o checklist da nova data.')
    if fase not in v.CHECKLIST_FASE_MARKERS:raise ValueError('Fase de checklist inválida.')
    campo='carregado' if fase=='carregamento' else 'entregue'
    for item in checklists:
        setattr(item,campo,marcacoes.get(item.item_venda_id,False))
        item.save(update_fields=[campo,'atualizado_em'])
    if fase=='entrega':
        bloco.conferido_cliente=conferido;bloco.entrega_concluida=concluida
        bloco.save(update_fields=['conferido_cliente','entrega_concluida'])
    if observacao:
        bloco.observacao=((bloco.observacao or '').rstrip()+'\nObservação Modo Rua ('+fase+'): '+observacao).strip()
        bloco.save(update_fields=['observacao'])
    if registrar_fase:
        v.marcar_checklist_fase_salva(bloco,fase)
        if fase=='entrega' and m.EventoVenda.objects.filter(venda=bloco.venda,tipo_evento='checklist_cliente_enviado',canal='whatsapp_checklist',descricao__icontains=f'bloco #{bloco.pk}').exists():
            v._registrar_evento_venda(bloco.venda,'checklist_cliente_atualizado',f'Checklist atualizado apos envio ao cliente (rota/entrega #{bloco.rota_id}, bloco #{bloco.pk}).',canal='whatsapp_checklist')
    if fase=='entrega' and registrar_fase and bloco.is_pendencia:
        from .gestao_pendencias_entrega import registrar_checklist
        registrar_checklist(bloco,checklists,usuario,data_efetiva,fonte)

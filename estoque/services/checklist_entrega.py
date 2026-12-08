"""Gravação da fase original compartilhada pelas telas online e Modo Rua."""
from django.db import transaction
from estoque import models as m

@transaction.atomic
def salvar_fase(bloco,checklists,fase,marcacoes,*,conferido=False,concluida=False,registrar_fase=True,usuario=None,observacao=None):
    from estoque import views as v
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

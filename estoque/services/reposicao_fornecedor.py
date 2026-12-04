"""Quantidade e elegibilidade comercial da reposição; sem gravações ou cache."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Max, Q
from django.utils import timezone

from estoque.models import Compra, ItemCompra, ItemVenda, Venda

DIAS_AUTOMATICOS = 30
DIAS_REVISAO = 40
DIAS_CADASTRO_RECENTE = 30
FATOR_RESERVA = Decimal('1.20')
ZERO = Decimal('0.000')


def quantidade_reposicao(estoque_atual, estoque_minimo, quantidade_vendida,
                        quantidade_pedidos_abertos, dias_lista=None, ciclo_fornecedor=None):
    # Período/ciclo continuam aceitos por compatibilidade; nunca escalam o mínimo.
    estoque = Decimal(estoque_atual or 0)
    minimo = Decimal(estoque_minimo or 0)
    vendidos = Decimal(quantidade_vendida or 0)
    pedidos = Decimal(quantidade_pedidos_abertos or 0)
    consumo = vendidos * FATOR_RESERVA
    if pedidos <= ZERO and estoque >= minimo:
        if vendidos <= ZERO or estoque > consumo:
            return False, ZERO
    necessidade = max(ZERO, pedidos - estoque)
    disponivel = max(ZERO, estoque - pedidos)
    reserva = max(minimo, consumo)
    return True, (necessidade + max(ZERO, reserva - disponivel)).quantize(ZERO)


def atividades_comerciais(produto_ids, hoje=None):
    """Duas agregações para todos os produtos, inclusive fora do período da lista."""
    ids = list(produto_ids)
    if not ids:
        return {}
    hoje = hoje or timezone.localdate()
    vendas = dict(ItemVenda.objects.filter(
        produto_id__in=ids, quantidade__gt=0, venda__cancelada=False,
        venda__data_venda__lte=hoje,
    ).exclude(venda__tipo_pagamento=Venda.TIPO_PAGAMENTO_CONSUMO_PROPRIO)
        .order_by().values('produto_id').annotate(data=Max('venda__data_venda'))
        .values_list('produto_id', 'data'))
    compras = dict(ItemCompra.objects.filter(
        Q(compra__status=Compra.STATUS_FINALIZADA) | Q(compra__estoque_entrada_realizada=True),
        produto_id__in=ids, quantidade__gt=0, compra__cancelada=False,
        compra__data_compra__lte=hoje,
    ).exclude(compra__status=Compra.STATUS_CANCELADA)
        .order_by().values('produto_id').annotate(data=Max('compra__data_compra'))
        .values_list('produto_id', 'data'))
    return {pk: {'compra': compras.get(pk), 'venda': vendas.get(pk)} for pk in ids}


def classificar_reposicao(produto, atividade, pedidos=ZERO, hoje=None):
    hoje = hoje or timezone.localdate()
    compra, venda = atividade.get('compra'), atividade.get('venda')
    datas = [d for d in (compra, venda) if d]
    ultima = max(datas) if datas else None
    dias = (hoje - ultima).days if ultima else None
    cadastro = timezone.localtime(produto.criado_em).date() if produto.criado_em else None
    novo = bool(cadastro and hoje-timedelta(days=DIAS_CADASTRO_RECENTE) <= cadastro <= hoje)
    if Decimal(pedidos or 0) > ZERO or novo or (dias is not None and dias <= DIAS_AUTOMATICOS):
        faixa = 'automatica'
    elif dias is not None and dias <= DIAS_REVISAO:
        faixa = 'revisar'
    else:
        faixa = 'manual'
    return {'faixa_reposicao': faixa, 'ultima_compra': compra.strftime('%d/%m/%Y') if compra else '—',
            'ultima_venda': venda.strftime('%d/%m/%Y') if venda else '—', 'dias_sem_movimentacao': dias}

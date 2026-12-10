"""Apresentação das entregas; não altera estados, pendências ou estoque."""
from collections import defaultdict

from estoque import models as m

TEXTOS = {'aguardando': 'Aguardando conferência', 'parcial': 'Parcialmente conferida',
          'concluida': 'Entregas concluídas e conferidas'}


def andamento(blocos, itens_por_venda, checklists_por_origem):
    from estoque.views import entrega_rota_item_ativo, checklist_fase_salva, checklists_validos_rota_item
    total = concluidas = iniciadas = 0
    for bloco in blocos:
        if not entrega_rota_item_ativo(bloco):
            continue
        total += 1
        checks = checklists_validos_rota_item(bloco, checklists_por_origem=checklists_por_origem)
        bloco.checklists_ordenados = checks
        esperados = ({c.item_venda_id for c in checks} if bloco.is_pendencia else
                     {i.pk for i in itens_por_venda.get(bloco.venda_id, ())})
        salva = (checklist_fase_salva(bloco, 'entrega') or bloco.conferido_cliente
                 or bloco.entrega_concluida or bloco.status == m.EntregaRotaItem.STATUS_ENTREGUE)
        completo = (salva and bool(esperados) and bloco.status != m.EntregaRotaItem.STATUS_PARCIAL
                    and {c.item_venda_id for c in checks} == esperados
                    and all(c.entregue for c in checks))
        bloco.entrega_original_concluida = bool(completo)
        bloco.itens_esperados_ids = esperados
        bloco.itens_planejados = [(i.pk, str(i.quantidade), i.unidade, i.produto_id)
                                 for i in itens_por_venda.get(bloco.venda_id, ())]
        concluidas += bool(completo)
        iniciadas += bool(salva or any(c.entregue for c in checks)
                          or bloco.status == m.EntregaRotaItem.STATUS_PARCIAL)
    codigo = 'concluida' if total and concluidas == total else 'parcial' if iniciadas else 'aguardando'
    return dict(codigo=codigo, texto=TEXTOS[codigo], total=total, concluidas=concluidas)


def preparar_andamento(rotas, *, itens_por_venda=None, checklists_por_origem=None):
    rotas = list(rotas)
    for rota in rotas:
        if rota.status == m.EntregaRota.STATUS_SUBSTITUIDA:
            rota.andamento = dict(codigo='substituida', texto='Substituída', total=0, concluidas=0)
    rotas = [r for r in rotas if r.status != m.EntregaRota.STATUS_SUBSTITUIDA]
    for rota in rotas:
        for bloco in rota.itens.all():
            bloco.rota = rota
    blocos = {b.pk: b for r in rotas for b in r.itens.all()}
    if not blocos:
        for rota in rotas:
            rota.andamento = andamento([], {}, {})
        return
    if itens_por_venda is None:
        itens_por_venda = defaultdict(list)
        for item in m.ItemVenda.objects.filter(venda_id__in={b.venda_id for b in blocos.values()}).only('id', 'venda_id', 'quantidade', 'unidade', 'produto_id'):
            itens_por_venda[item.venda_id].append(item)
    if checklists_por_origem is None:
        checklists_por_origem = {b.pk: list(b.checklist_itens.all()) for b in blocos.values()}
        # Carrega a cadeia de reentregas em lote por nível, nunca por linha da tela.
        while faltantes := {b.origem_pendencia_id for b in blocos.values() if b.origem_pendencia_id} - set(blocos):
            origens = list(m.EntregaRotaItem.objects.filter(pk__in=faltantes)
                           .only('id', 'is_pendencia', 'origem_pendencia_id').prefetch_related('checklist_itens'))
            if not origens:
                break
            for origem in origens:
                blocos[origem.pk] = origem
                checklists_por_origem[origem.pk] = list(origem.checklist_itens.all())
        for bloco in blocos.values():
            if bloco.origem_pendencia_id in blocos:
                bloco.origem_pendencia = blocos[bloco.origem_pendencia_id]
    for rota in rotas:
        rota.andamento = andamento(rota.itens.all(), itens_por_venda, checklists_por_origem)

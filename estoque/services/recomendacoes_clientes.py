"""Recomendações de leitura. Não grava preços, estoque, pedidos ou crédito."""
from decimal import Decimal

from django.utils import timezone
from inventario.conversao import snapshot
from .relatorios_produtos import vendas_comerciais
from estoque.models import ItemVenda

CENTAVO = Decimal('.01')


def numero(valor):
    return format(Decimal(valor).normalize(), 'f')


def moeda(valor):
    return 'R$ ' + format(Decimal(valor), '.2f').replace('.', ',')


def apresentacoes_produto(produto):
    """Preço vigente por apresentação; equivalente não autoriza venda avulsa.

    O fator é exclusivamente cadastral, nunca inferido do nome do produto.
    Os preços canônicos já contêm a política dos grupos vinculados.
    """
    try:
        cadastro = snapshot(produto)
    except ValueError:
        return None
    base, secundaria = cadastro['base'], cadastro['secundaria']
    fator = Decimal(cadastro['fator'])
    vista = Decimal(produto.preco_vista or 0)
    prazo = Decimal(produto.preco_prazo or 0)
    # Compatibilidade com produtos antigos que só têm preço de venda.
    if not produto.precos_canonicos_adotados and not vista:
        vista = Decimal(produto.preco_venda_1 or produto.preco_venda or 0)
    precos = {base: {'vista': vista, 'prazo': prazo}}
    if cadastro['fracionado'] and secundaria and secundaria != base and fator > 0:
        avista = Decimal(produto.preco_vista_fracionado or 0)
        if not produto.precos_canonicos_adotados and not avista:
            avista = Decimal(produto.preco_venda_2 or 0)
        precos[secundaria] = {'vista': avista,
                            'prazo': Decimal(produto.preco_prazo_fracionado or 0)}
    equivalente = {}
    # Uma relação conhecida pode ser apenas informativa, sem autorizar avulsos.
    unidade_equivalente = (produto.unidade_venda_2 or '').strip().upper()
    conversao_informativa = bool(base != 'UN' and unidade_equivalente and unidade_equivalente != base
                                and fator.is_finite() and fator > 1)
    if conversao_informativa:
        equivalente = {condicao: (valor / fator).quantize(CENTAVO)
                       for condicao, valor in precos[base].items() if valor > 0}
    return dict(base=base, secundaria=secundaria, fator=fator,
                precos=precos, equivalente=equivalente,
                unidade_equivalente=unidade_equivalente, conversao_informativa=conversao_informativa)


def recomendar_produtos_cliente(cliente_id, *, condicao='vista', contexto='pedido',
                                produtos_incluidos=(), hoje=None):
    """Duas consultas em lote. Pedido futuro aceita falta; venda imediata não.

    Mantém a janela operacional de seis notas. Recuperação, reposição e finanças
    serão evoluções deste serviço, sem recalcular relatórios no lançamento.
    """
    # Adaptadores de leitura das regras oficiais, como no serviço de vendas.
    # Import local evita ciclo durante o carregamento das views legadas.
    from estoque.views import (_quantidade_estoque_para_unidade_base,
                               _estoque_disponivel_na_unidade,
                               _custo_produto_para_unidade_venda)
    if condicao not in ('vista', 'prazo') or contexto not in ('pedido', 'venda'):
        raise ValueError('Condição ou contexto inválido.')
    incluidos = {str(pk) for pk in produtos_incluidos}
    vendas = list(vendas_comerciais().filter(cliente_id=cliente_id,
        data_venda__lte=hoje or timezone.localdate()).order_by('-data_venda', '-id')
        .values_list('id', flat=True)[:6])
    if not vendas:
        return []
    itens = (ItemVenda.objects.filter(venda_id__in=vendas, produto__ativo=True,
        produto__excluido=False).select_related('venda', 'produto')
        .order_by('-venda__data_venda', '-venda_id', '-id'))
    grupos = {}
    catalogo = {}
    for item in itens:
        produto = item.produto
        if str(produto.pk) in incluidos:
            continue
        if produto.pk not in catalogo:
            catalogo[produto.pk] = apresentacoes_produto(produto)
        apresentacao = catalogo[produto.pk]
        unidade = (item.unidade or '').strip().upper()
        if not apresentacao or unidade not in apresentacao['precos'] or item.quantidade <= 0:
            continue
        try:
            _quantidade_estoque_para_unidade_base(produto, item.quantidade, unidade)
        except ValueError:
            continue
        if (unidade != apresentacao['base'] and unidade not in ('KG', 'MIL')
                and item.quantidade != item.quantidade.to_integral_value()):
            continue
        # Mantém o par histórico quantidade/unidade. Nunca troca UN por PCT.
        g = grupos.setdefault(produto.pk, dict(item=item, produto=produto,
            apresentacao=apresentacao, unidade=unidade, notas=set()))
        g['notas'].add(item.venda_id)
    resultado = []
    for g in grupos.values():
        item, produto, a, u = g['item'], g['produto'], g['apresentacao'], g['unidade']
        preco = a['precos'][u][condicao]
        estoque = produto.quantidade
        disponivel = (None if estoque is None else
                      max(_estoque_disponivel_na_unidade(produto, u), Decimal(0)))
        atende = disponivel is not None and disponivel >= item.quantidade
        linhas_precos = []
        for cond, rotulo in (('vista', 'À vista'), ('prazo', 'A prazo')):
            principal = a['precos'][a['base']][cond]
            texto = f'{rotulo}: {moeda(principal)} / {a["base"]}' if principal > 0 else f'{rotulo}: preço não informado'
            if cond in a['equivalente']:
                texto += f' · equivalente {moeda(a["equivalente"][cond])} / {a["unidade_equivalente"]}'
            if a['secundaria'] in a['precos'] and a['secundaria'] != a['base']:
                avulso = a['precos'][a['secundaria']][cond]
                if avulso > 0:
                    texto += f' · avulso {moeda(avulso)} / {a["secundaria"]}'
            linhas_precos.append(texto)
        relacao = (f'1 {a["base"]} = {numero(a["fator"])} {a["unidade_equivalente"]}'
                   if a['conversao_informativa'] else '')
        resultado.append(dict(produto_id=produto.pk, produto=produto.nome,
            quantidade=numero(item.quantidade), unidade=u, preco=moeda(preco),
            preco_valor=str(preco), preco_historico=moeda(item.preco_unitario),
            unidade_historica=u, condicao=condicao, contexto=contexto,
            data=item.venda.data_venda.strftime('%d/%m/%Y'), frequencia=len(g['notas']),
            estoque=numero(disponivel) if disponivel is not None else None,
            estoque_unidade=u, atende_estoque=atende,
            pode_adicionar=preco > 0 and (contexto == 'pedido' or atende),
            precos_exibicao=linhas_precos, relacao_embalagem=relacao,
            _ordem=(len(g['notas']), item.venda.data_venda, item.venda_id)))
        if contexto == 'venda':
            # A tela pode estar aberta desde cedo. Atualiza apenas o produto aceito,
            # com os dados da consulta, antes de chamar o lançamento normal.
            secundaria = a['secundaria'] if a['secundaria'] in a['precos'] else ''
            resultado[-1]['catalogo_atual'] = dict(
                unidade1=a['base'], unidade2=secundaria,
                fracionado=bool(secundaria), fator=str(a['fator']),
                estoque_base=str(estoque) if estoque is not None else None,
                preco_base=str(a['precos'][a['base']][condicao]),
                preco_avulso=str(a['precos'].get(secundaria, {}).get(condicao, 0)),
                custo_base=str(_custo_produto_para_unidade_venda(produto, a['base'])),
                custo_avulso=str(_custo_produto_para_unidade_venda(produto, secundaria)) if secundaria else '0',
                estoque_conferido=produto.estoque_conferido,
                preco_conferido=produto.preco_conferido)
    resultado.sort(key=lambda r: r['_ordem'], reverse=True)
    for r in resultado:
        r.pop('_ordem')
    return resultado

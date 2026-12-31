from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import Trim, Upper
from estoque import models as m
from estoque.services.coleta_lista import ESTADOS as ESTADOS_COLETA
from estoque.services.compras_origem_consulta import anotar_compras_listas_desktop
from estoque.services.relatorios import _grupo_pagamento
from estoque.services.relatorios_produtos import itens_comerciais, vendas_comerciais
from estoque.services.relatorios_produtos_indicadores import validar_custos
from locacoes.consulta import faturamento_locacoes
from .pacote import agregados, por_id


def documentos(p, consumo=False):
    if consumo:
        notas = m.Venda.objects.filter(cancelada=False).annotate(forma=_grupo_pagamento()).filter(forma='consumoproprio')
        itens = m.ItemVenda.objects.filter(venda__in=notas).annotate(unidade_comercial=Upper(Trim('unidade')))
        nome = 'consumo_proprio'
    else:
        notas, itens, nome = vendas_comerciais(), itens_comerciais(), 'vendas'
    p.detalhes(nome,p.filtrar(notas,'data_venda'),
        'venda_id=id data_venda cliente_id tipo_pagamento total data_vencimento criado_em',
        'Uma linha por nota vigente, pela data comercial. Consumo separado da receita comercial.')
    p.detalhes(nome+'_itens',p.filtrar(itens,'venda__data_venda'),
        'item_venda_id=id venda_id data_venda=venda__data_venda cliente_id=venda__cliente_id produto_id '
        'quantidade unidade preco_unitario valor_total estoque_movimentado estoque_unidade_snapshot',
        'Uma linha por item vigente. Estoque movimentado usa a unidade registrada na baixa.')
    p.grupos(nome+'_cliente_produto',itens,'venda__data_venda',
        'cliente_id=venda__cliente_id produto_id unidade=unidade_comercial',
        dict(notas=Count('venda_id',distinct=True),quantidade=Sum('quantidade'),valor=Sum('valor_total')),
        'Itens por mês da venda, cliente, produto e apresentação. Notas distintas dentro de cada combinação.')
    p.grupos(nome,notas,'data_venda','cliente_id tipo_pagamento',dict(valor=Sum('total')),
             'Notas por mês de venda, cliente e modalidade de pagamento.')


def vendas(p):
    documentos(p)


def consumo(p):
    documentos(p,True)


def faturamento(p):
    qs = vendas_comerciais()
    p.grupos('faturamento',qs,'data_venda','tipo_pagamento',dict(faturamento=Sum('total')),
             'Mercadorias por modalidade e mês de venda, sem consumo nem cancelamentos.')
    def totais():
        from locacoes.models import Locacao
        from django.db.models.functions import TruncMonth
        def meses(base,campo):
            return {mes.strftime('%Y-%m'):(n,v) for mes,n,v in
                    p.filtrar(base,campo,True).order_by().annotate(mes=TruncMonth(campo))
                    .values('mes').annotate(n=Count('pk'),v=Sum('total')).values_list('mes','n','v')}
        merc = meses(qs,'data_venda')
        loc = meses(Locacao.objects.exclude(status=Locacao.STATUS_CANCELADA),'data_entrega')
        for mes in sorted(merc.keys() | loc.keys()):
            n,v = merc.get(mes,(0,None))
            l,t = loc.get(mes,(0,None))
            yield mes,n,v,l,t,(v or 0)+(t or 0)
        n,v = p.filtrar(qs,'data_venda').aggregate(n=Count('pk'),v=Sum('total')).values()
        locacoes = faturamento_locacoes(p.inicio,p.fim)
        l,t = locacoes['quantidade'],locacoes['faturamento']
        yield 'detalhe',n,v,l,t if l else None,(v or 0)+t
    p.tabela('faturamento_negocio','periodo notas mercadorias contratos locacoes total_registrado',
             totais(),'Meses e total do recorte detalhado em linha separada. Locações por entrega prevista, sem canceladas.')


def listas_compras(p):
    """Fotografia integral e autônoma. As notas podem conter produtos fora do plano."""
    listas = anotar_compras_listas_desktop(
        m.ListaCompraFornecedor.objects.select_related('fornecedor').only(
            'fornecedor__nome', 'data_lista', 'data_visita_fornecedor', 'data_chegada_prevista',
            'status', 'total_sugerido_original', 'total_lista', 'atualizado_em', 'coleta_mobile',
            'observacao').annotate(n_itens=Count('itens')).order_by('pk'))
    coletas = {l.pk: l.coleta_mobile for l in listas}
    realizadas = {l.compra_gerada.pk: l.pk for l in listas
                  if l.compra_gerada and l.compra_gerada.status == m.Compra.STATUS_FINALIZADA}

    def cabecalhos():
        for lista in listas:
            compra = lista.compra_gerada
            if lista.status == m.ListaCompraFornecedor.STATUS_CANCELADA:
                situacao = 'cancelada'
            elif compra:
                situacao = 'convertida'
            elif lista.status == m.ListaCompraFornecedor.STATUS_FINALIZADA:
                situacao = 'finalizada'
            else:
                situacao = 'ativa'
            nome = lista.fornecedor.nome if lista.fornecedor else None
            coleta = lista.coleta_mobile
            yield (lista.pk, str(lista), lista.data_lista, lista.fornecedor_id, nome, lista.status,
                   situacao, lista.data_visita_fornecedor, lista.data_chegada_prevista, lista.n_itens,
                   lista.total_sugerido_original, lista.total_lista, bool(lista.observacao),
                   None if coleta is None else bool(coleta.get('iniciada')),
                   compra.pk if compra else None, compra.status if compra else None,
                   lista.atualizado_em, p.agora)

    def planejados():
        campos = ('id lista_id produto_id produto__nome quantidade_sugerida quantidade_final unidade '
                  'produto__unidade_compra produto__unidade_venda_1 preco_compra preco_unitario total '
                  'quantidade_recebida status_conferencia conferido conferido_em observacao_conferencia')
        for item, lista, produto, nome, sugerida, final, unidade, uc, uv, *dados in por_id(
                m.ItemListaCompraFornecedor.objects.all(), campos.split()):
            coleta = coletas[lista]
            if coleta is None:
                estado = 'sem_controle'
            elif not coleta.get('iniciada'):
                estado = 'nao_iniciada'
            else:
                estado = coleta.get('itens', {}).get(str(produto))
                if estado not in ESTADOS_COLETA:
                    estado = 'sem_registro'
            origem = 'lista' if unidade else ('cadastro' if uc or uv else 'ausente')
            yield (lista, item, produto, nome, sugerida, final, unidade or uc or uv, origem,
                   *dados[:-1], bool(dados[-1]), estado)

    def comprados():
        itens = m.ItemCompra.objects.filter(compra_id__in=realizadas.keys())
        campos = 'id compra_id compra__data_compra produto_id produto__nome quantidade unidade preco_unitario valor_total'
        for item, compra, *dados in por_id(itens, campos.split()):
            yield (realizadas[compra], compra, item, *dados)

    p.tabela('listas_compras',
        'lista_id identificacao data_lista fornecedor_id fornecedor_nome status_cadastral situacao_operacional '
        'data_visita_fornecedor data_chegada_prevista quantidade_itens total_sugerido_original total_lista '
        'tem_observacao coleta_iniciada compra_id status_compra atualizado_em gerado_em',
        cabecalhos(), 'Todas as listas e seus vínculos válidos, inclusive históricos.', incluir_cadastros=False)
    p.tabela('listas_compras_itens',
        'lista_id item_id produto_id produto_nome quantidade_sugerida quantidade_final unidade origem_unidade '
        'preco_compra preco_unitario subtotal quantidade_recebida status_conferencia conferido conferido_em '
        'tem_observacao_conferencia situacao_coleta',
        planejados(), 'Planejamento e conferência por item. Textos livres privados omitidos.', incluir_cadastros=False)
    p.tabela('listas_compras_realizadas',
        'lista_id compra_id item_compra_id data_compra produto_id produto_nome quantidade unidade preco_unitario valor_total',
        comprados(), 'Produtos das compras finalizadas vinculadas, sem notas canceladas.', incluir_cadastros=False)


def compras(p):
    notas = m.Compra.objects.filter(cancelada=False,status=m.Compra.STATUS_FINALIZADA)
    itens = m.ItemCompra.objects.filter(compra__in=notas)
    p.detalhes('compras',p.filtrar(notas,'data_compra'),
        'compra_id=id fornecedor_id data_compra lista_fornecedor_id tipo_pagamento total_produtos ajuste_total total estoque_entrada_realizada',
        'Notas finalizadas não canceladas por data de compra. Total da nota inclui ajustes.')
    p.detalhes('compras_itens',p.filtrar(itens,'compra__data_compra'),
        'item_compra_id=id compra_id data_compra=compra__data_compra fornecedor_id=compra__fornecedor_id produto_id quantidade unidade preco_unitario valor_total',
        'Itens de notas válidas. Preço unitário registrado, sem rateio dos ajustes.')
    p.grupos('compras',notas,'data_compra','fornecedor_id',dict(valor=Sum('total')),'Notas por fornecedor e mês de compra.')
    p.grupos('compras_itens',itens,'compra__data_compra','fornecedor_id=compra__fornecedor_id produto_id unidade',
        dict(quantidade=Sum('quantidade'),valor=Sum('valor_total')),'Compras por apresentação, mês e fornecedor.')
    p.detalhes('vinculos_fornecedor',m.ProdutoFornecedor.objects.filter(ativo=True,produto__ativo=True,produto__excluido=False),
        'produto_id fornecedor_id ultima_compra_em ultimo_preco_compra',
        'Vínculos ativos do catálogo atual. Data e preço são referências auxiliares, sem prova de nota.')


def margens(p):
    import itertools
    dados = p.filtrar(itens_comerciais(),'venda__data_venda',True).order_by('venda_id','pk').values(
        'pk','produto_id','venda_id','venda__cliente_id','venda__data_venda','quantidade','unidade_comercial','valor_total',
        'estoque_antes','estoque_depois','estoque_movimentado','estoque_unidade_snapshot',
        'custo_unitario_snapshot','custo_total_snapshot','custo_unidade_snapshot','custo_origem_snapshot')
    from django.db.models.functions import TruncMonth
    notas = {mes.strftime('%Y-%m'):(valor,n,conhecidas) for mes,valor,n,conhecidas in
        p.filtrar(vendas_comerciais(),'data_venda',True).annotate(mes=TruncMonth('data_venda'))
        .values('mes').annotate(valor=Sum('total'),n=Count('pk'),conhecidas=Count('total'))
        .values_list('mes','valor','n','conhecidas')}
    resumo = defaultdict(lambda:[0,0,Decimal(0),Decimal(0),Decimal(0)])
    def linhas():
        # Nunca dividir uma mesma nota entre dois lotes de validação.
        lote = []
        for _,grupo in itertools.groupby(agregados(dados),lambda r:r['venda_id']):
            lote.extend(grupo)
            if len(lote)>=3000:
                yield from validar(lote)
                lote = []
        if lote:
            yield from validar(lote)

    def validar(lote):
        custos = validar_custos(lote)
        for r in lote:
            d = r['venda__data_venda']
            custo = custos[r['pk']]['custo']
            receita = r['valor_total']
            lucro = receita-custo if custo is not None and receita is not None else None
            linha = resumo[d.strftime('%Y-%m')]
            linha[0] += 1
            linha[2] += receita or 0
            if lucro is not None:
                linha[1] += 1
                linha[3] += receita
                linha[4] += custo
            if not p.inicio or d >= p.inicio:
                yield (r['pk'],r['venda_id'],d,r['venda__cliente_id'],r['produto_id'],receita,custo,lucro,
                       lucro/receita if lucro is not None and receita else None)
    p.tabela('margens','item_venda_id venda_id data_venda cliente_id produto_id receita cmv_validado lucro_bruto margem',
        linhas(),'Itens comerciais com validação histórica dos relatórios. Margem = lucro / receita, em fração. Sem estimativas de setembro.')
    p.tabela('margens_mensal','mes itens itens_cobertos receita_itens receita_coberta cmv_coberto lucro_coberto lucro_integral',
        ((mes,n,k,v,r if k else None,c if k else None,r-c if k else None,r-c if n==k and mes in notas and notas[mes][0]==v and notas[mes][1]==notas[mes][2] else None)
         for mes,(n,k,v,r,c) in sorted(resumo.items())),
        'Somente custos comprovados por item. Lucro integral exige cobertura de todos os itens do mês e conciliação com as notas.')


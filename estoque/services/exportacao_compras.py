"""Leitura comercial por catálogo, sem dados individuais de clientes."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

from django.db.models import F, Max, Q, Window
from django.db.models.functions import DenseRank
from .relatorios import _grupo_pagamento
from .relatorios_produtos import itens_comerciais

from inventario.models import MovimentoObservado, SequenciaEstoque
from estoque import models as m
from . import reposicao_fornecedor as reposicao
from .inteligencia_clientes import coletivos_confirmados

BELEM = ZoneInfo('America/Belem')
ZERO = Decimal('0')
DIA = timedelta(days=1)


def unidade(valor):
    return (valor or '').strip().upper()


def base(p):
    return unidade(p.unidade_venda_1 or p.unidade_compra)


def quantidade(item, p, venda=False):
    """Evita aplicar a conversão atual a uma venda histórica sem evidência."""
    u = unidade(item.unidade)
    if not u or not base(p):
        return None
    if venda and item.estoque_movimentado is not None:
        if unidade(item.estoque_unidade_snapshot) != base(p):
            return None
        if item.estoque_movimentado <= 0 and item.quantidade:
            return None
        return item.estoque_movimentado
    if u == base(p):
        return item.quantidade
    if not venda and p.vende_fracionado and u == unidade(p.unidade_venda_2) and p.fator_conversao > 0:
        return item.quantidade / p.fator_conversao
    return None


def periodos(inicio, fim, hoje):
    return [('Escolhido', inicio, fim)] + [
        (f'{n} dias', hoje - DIA * (n-1), hoje) for n in (7, 15, 30, 60, 90)
    ] + [('30 anteriores', hoje-59*DIA, hoje-30*DIA)]


def giro_vazio():
    return dict(qtd=ZERO, receita=ZERO, consumo=ZERO, dias=set(), clientes=set())


def vendas(produtos, janelas):
    from estoque.views import _quantidade_vendida_base
    coletivos = coletivos_confirmados()
    giro = defaultdict(giro_vazio)
    por_unidade = defaultdict(lambda: [ZERO, ZERO, ZERO])
    diario = defaultdict(dict)
    usados = defaultdict(Decimal)
    _, inicio, fim = janelas[0]
    hoje = janelas[1][2]
    itens = m.ItemVenda.objects.filter(
        Q(venda__data_venda__range=(inicio, fim)) | Q(venda__data_venda__range=(hoje-89*DIA, hoje)),
        produto_id__in=produtos, venda__cancelada=False,
    ).annotate(forma=_grupo_pagamento('venda__tipo_pagamento')).select_related('venda').only(
        'produto_id', 'quantidade', 'unidade', 'valor_total', 'estoque_movimentado',
        'estoque_unidade_snapshot', 'venda__data_venda', 'venda__cliente_id',
        'venda__tipo_pagamento').order_by()
    for item in itens.iterator(chunk_size=4000):
        pk, v = item.produto_id, item.venda
        p = produtos[pk]
        dia = v.data_venda
        if inicio <= dia <= fim:
            usados[pk] += _quantidade_vendida_base(item, p)
        quantidade_base = quantidade(item, p, True)
        proprio = item.forma == 'consumoproprio'
        if not proprio and item.quantidade > 0 and hoje-89*DIA <= dia <= hoje:
            anterior = diario[pk].get(dia, ZERO)
            diario[pk][dia] = (anterior + quantidade_base
                               if anterior is not None and quantidade_base is not None else None)
        for chave, de, ate in janelas:
            if not de <= dia <= ate:
                continue
            apresentacao = por_unidade[pk, chave, unidade(item.unidade)]
            if proprio:
                apresentacao[2] += item.quantidade
            else:
                apresentacao[0] += item.quantidade
                apresentacao[1] += item.valor_total
            g = giro[pk, chave]
            campo = 'consumo' if proprio else 'qtd'
            if quantidade_base is None:
                g[campo] = None
            elif g[campo] is not None:
                g[campo] += quantidade_base
            if not proprio:
                g['receita'] += item.valor_total
                if item.quantidade > 0:
                    g['dias'].add(dia)
                    if v.cliente_id and v.cliente_id not in coletivos:
                        g['clientes'].add(v.cliente_id)
    detalhe = [(pk, chave, un, q if un else None, valor, consumo if un else None)
               for (pk, chave, un), (q, valor, consumo) in sorted(por_unidade.items())]
    return giro, usados, detalhe, diario


def estoque_observado(produtos, hoje):
    """Exige âncora anterior, sequência contínua e conciliação com o saldo atual."""
    inicio = hoje - 89*DIA
    corte = datetime.combine(inicio, time.min, BELEM)
    finais = dict(SequenciaEstoque.objects.filter(produto_id__in=produtos).values_list('produto_id', 'sequencia'))
    movimentos = MovimentoObservado.objects.filter(produto_id__in=produtos)
    # Uma reposição posterior pode ser a âncora e ocultar a última ruptura.
    rupturas = dict(movimentos.filter(antes__gt=0, depois=0, registrado_em__lt=corte)
                    .order_by().values('produto_id').annotate(ultima=Max('registrado_em'))
                    .values_list('produto_id', 'ultima'))
    ancoras = movimentos.filter(registrado_em__lt=corte).order_by(
        'produto_id', '-sequencia').distinct('produto_id').values_list('pk', flat=True)
    trilhas = defaultdict(list)
    for pk, seq, dt, antes, depois in movimentos.filter(
            Q(registrado_em__gte=corte) | Q(pk__in=ancoras)).order_by(
                'produto_id', 'sequencia').values_list('produto_id', 'sequencia', 'registrado_em', 'antes', 'depois'):
        trilhas[pk].append((seq, dt.astimezone(BELEM), antes, depois))
    resultado = {}
    for pk, eventos in trilhas.items():
        seq, dt, antes, saldo = eventos[0]
        motivo = None
        if eventos[-1][0] != finais.get(pk):
            motivo = 'Sequência final divergente'
        elif eventos[-1][3] != produtos[pk].quantidade:
            motivo = 'Saldo final divergente'
        elif any(t.date() > hoje or s is None or s < 0 for _, t, _, s in eventos):
            motivo = 'Data futura ou saldo inválido'
        for numero, instante, anterior, novo in eventos[1:]:
            if motivo:
                break
            if numero != seq+1 or instante < dt:
                motivo = 'Sequência ou ordem temporal inválida'
            elif anterior != saldo:
                motivo = 'Descontinuidade de saldo'
            seq, dt, saldo = numero, instante, novo
        if motivo:
            resultado[pk] = (None, None, None, set(), motivo)
            continue

        # Sem âncora, não projetar o saldo para trás. No primeiro dia,
        # uma entrada prova disponibilidade, mas um zero isolado não prova ruptura integral.
        primeiro = eventos[0][1].date()
        conhecidos_de = max(inicio, primeiro + DIA)
        positivos = set()
        zerou = rupturas[pk].astimezone(BELEM).date() if pk in rupturas else None
        for indice, (_, instante, anterior, novo) in enumerate(eventos):
            dia = instante.date()
            if anterior and anterior > 0 and novo == 0:
                zerou = dia
            if novo > 0:
                fim = eventos[indice+1][1].date() if indice+1 < len(eventos) else hoje
                dia = max(dia, inicio)
                while dia <= fim:
                    positivos.add(dia)
                    dia += DIA
        if primeiro in positivos:
            conhecidos_de = primeiro
        dias = 0 if saldo > 0 else ((hoje-zerou).days if zerou else None)
        resultado[pk] = (zerou, dias, conhecidos_de, positivos, None)
    return resultado


def disponibilidade(trilha, diario, de, ate):
    _, _, inicio, positivos, erro = trilha
    total = (ate-de).days + 1
    if erro:
        return (None, None, total, None, ZERO, 'Indisponível', erro)
    com = {d for d in positivos if de <= d <= ate}
    inicio = max(de, inicio)
    conflitos = {d for d in diario if inicio <= d <= ate and d not in com}
    conhecidos = (ate-inicio).days + 1 - len(conflitos)
    motivos = []
    if inicio > de:
        motivos.append('Sem âncora anterior')
    if conflitos:
        motivos.append('Venda em dia sem saldo observado')
    media = None
    if any(diario.get(d) is None for d in com if d in diario):
        motivos.append('Unidade da venda incerta')
    elif com:
        media = sum((diario.get(d, ZERO) for d in com), ZERO) / len(com)
    grau = 'Parcial' if motivos else 'Conciliado'
    return (len(com) if conhecidos else None, conhecidos-len(com) if conhecidos else None,
            total-conhecidos, media, Decimal(conhecidos)/total,
            grau if conhecidos else 'Indisponível', ' / '.join(motivos))


def historico(produtos, hoje):
    # Uma posição por nota. Retemos também as duas últimas de cada apresentação.
    ordem = [F('compra__data_compra').desc(), F('compra_id').desc()]
    itens = m.ItemCompra.objects.filter(
        produto_id__in=produtos, compra__status=m.Compra.STATUS_FINALIZADA,
        compra__cancelada=False, compra__data_compra__lte=hoje, quantidade__gt=0,
    ).annotate(
        pos=Window(DenseRank(), partition_by=['produto_id'], order_by=ordem),
        pos_un=Window(DenseRank(), partition_by=['produto_id', 'unidade'], order_by=ordem),
    ).filter(Q(pos__lte=3) | Q(pos_un__lte=2) | Q(compra__data_compra__gte=hoje-89*DIA))
    return itens.order_by('produto_id', 'pos', 'id').values_list(
        'produto_id', 'pos', 'compra_id', 'compra__data_compra', 'compra__fornecedor_id',
        'compra__fornecedor__nome', 'quantidade', 'unidade', 'preco_unitario', 'valor_total',
        'compra__tipo_pagamento', 'id', 'compra__fornecedor__codigo_legado')


def compras(produtos, hoje):
    notas = defaultdict(dict)
    ultimas = {}
    detalhes = []
    for pk, pos, cid, data, fid, nome, qtd, un, preco, total, forma, item, codigo in historico(produtos, hoje):
        ultimas.setdefault(pk, data)
        chave = (pk, unidade(un))
        nota = notas[chave].setdefault(cid, [data, nome, ZERO, ZERO])
        nota[2] += qtd
        # O subtotal financeiro já foi arredondado a centavos. Para frações,
        # ponderar o custo de origem antes desse arredondamento.
        nota[3] += qtd * preco
        if pos <= 3:
            detalhes.append((pk, produtos[pk].nome, cid, data, fid, nome, qtd, un, preco, total, forma, item, codigo))
    historicos = []
    for linha in detalhes:
        pk, _, cid, _, _, _, _, un, *_ = linha
        _, _, q, valor = notas[pk, unidade(un)][cid]
        historicos.append((*linha, valor/q if unidade(un) else None))
    custos = []
    for (pk, un), grupo in notas.items():
        if not un:
            custos.append((pk, None, 'Sem unidade comparável'))
            continue
        dados = [(valor/q, data, nome, q, valor) for data, nome, q, valor in grupo.values()]
        recentes = [r for r in dados if (hoje-r[1]).days < 90]
        menor = min(recentes, key=lambda r:r[0], default=None)
        media = sum(r[4] for r in recentes)/sum(r[3] for r in recentes) if recentes else None
        variacao = dados[0][0]/dados[1][0]-1 if len(dados)>1 and dados[1][0] else None
        custos.append((pk, un, 'Mesma unidade registrada', dados[0][0], dados[0][1],
                       min((r[0] for r in recentes if (hoje-r[1]).days < 30), default=None),
                       menor[0] if menor else None, max((r[0] for r in recentes), default=None),
                       media, menor[2] if menor else None, menor[1] if menor else None,
                       variacao, len(recentes)))
    return ultimas, historicos, custos


def pendencias(produtos):
    from .compras_origem_consulta import anotar_compras_listas_desktop
    pedidos = defaultdict(Decimal)
    linhas = []
    itens = m.ItemPedido.objects.filter(produto_id__in=produtos, quantidade__gt=0, pedido__status__in=(
        m.Pedido.STATUS_ABERTO, m.Pedido.STATUS_PARCIAL)).select_related('pedido').only(
            'pedido__status', 'pedido__data_pedido', 'pedido__data_prevista_entrega',
            'produto_id', 'quantidade', 'unidade').order_by('produto_id', 'id')
    for i in itens:
        pk = i.produto_id
        q = quantidade(i, produtos[pk])
        if q is None:
            pedidos[pk] = None
        elif pedidos[pk] is not None:
            pedidos[pk] += q
        linhas.append((pk, 'Pedido de cliente', i.pedido_id, i.pedido.status, i.pedido.data_pedido,
                       i.quantidade, i.unidade, q, base(produtos[pk]), None, i.pedido.data_prevista_entrega))
    listas = m.ListaCompraFornecedor.objects.filter(
        status__in=('aberta', 'enviada'), itens__produto_id__in=produtos
    ).order_by('pk').distinct().select_related('fornecedor')
    intencoes = {l.pk:l for l in anotar_compras_listas_desktop(listas)
                 if not l.compra_gerada or l.compra_gerada.status == m.Compra.STATUS_RASCUNHO}
    for i in m.ItemListaCompraFornecedor.objects.filter(
            lista_id__in=intencoes, produto_id__in=produtos).order_by('produto_id', 'id'):
        l = intencoes[i.lista_id]
        if ((l.coleta_mobile or {}).get('itens') or {}).get(str(i.produto_id)) == 'removido':
            continue
        linhas.append((i.produto_id, 'Intenção de compra', l.pk, l.status, l.data_lista,
                       i.quantidade_final, i.unidade, None, None, l.fornecedor.nome if l.fornecedor else None,
                       l.data_chegada_prevista))
    return pedidos, linhas


def margens(p):
    custo = p.preco_compra
    for tipo, venda in [('À vista', p.preco_vista), ('A prazo', p.preco_prazo)]:
        ok = custo is not None and custo > 0 and venda > 0 and base(p) and unidade(p.unidade_compra) == base(p)
        delta = venda-custo if ok else None
        yield (p.pk, tipo, base(p), custo, venda, delta, delta/venda if ok else None,
               delta/custo if ok else None, None, None)


def coletar(fornecedor, inicio, fim, agora):
    from estoque.views import _ciclo_fornecedor_sugestao_compra
    hoje = agora.date()
    janelas = periodos(inicio, fim, hoje)
    catalogo = m.Produto.objects.filter(ativo=True, excluido=False)
    if fornecedor:
        catalogo = catalogo.filter(pk__in=m.ProdutoFornecedor.objects.filter(
            fornecedor=fornecedor, ativo=True).values('produto_id'))
    produtos = {p.pk:p for p in catalogo.order_by('nome', 'pk')}
    from estoque.views import _produtos_importados_revisao_qs
    migrados = set(_produtos_importados_revisao_qs().filter(
        revisado_importacao=True, pk__in=produtos).values_list('pk', flat=True))
    referencias = {}
    vinculos = defaultdict(list)
    for v in m.ProdutoFornecedor.objects.filter(produto_id__in=produtos, ativo=True,
            fornecedor__ativo=True).select_related('fornecedor').order_by('fornecedor_id'):
        vinculos[v.produto_id].append(v.fornecedor)
        if v.ultima_compra_em and v.ultima_compra_em <= hoje and v.ultimo_preco_compra is not None:
            anterior = referencias.get(v.produto_id)
            if not anterior or v.ultima_compra_em > anterior[0]:
                referencias[v.produto_id] = (v.ultima_compra_em, v.fornecedor_id,
                                             v.fornecedor.nome, v.ultimo_preco_compra)
    atividades = reposicao.atividades_comerciais(produtos, hoje)
    vendas_recentes = dict(itens_comerciais().filter(
        produto_id__in=produtos, venda__data_venda__lte=hoje, quantidade__gt=0
    ).values('produto_id').annotate(ultima=Max('venda__data_venda')).values_list('produto_id', 'ultima'))
    pedidos, linhas = pendencias(produtos)
    giro, usados, detalhe, diario = vendas(produtos, janelas)
    saldos = estoque_observado(produtos, hoje)
    ultimas, historicos, custos = compras(produtos, hoje)
    cadastro, vendas_linhas, estoque, precos = [], [], [], []
    for pk, p in produtos.items():
        fs = vinculos[pk]
        principal = next((f for f in fs if f.nome == p.fornecedor), None)
        ciclo = _ciclo_fornecedor_sugestao_compra(fornecedor or principal or (fs[0] if len(fs)==1 else None))
        pend = pedidos[pk]
        if pend is not None:
            pend = pend.quantize(Decimal('.001'))
        livre = p.quantidade-pend if p.quantidade is not None and pend is not None else None
        atividade = atividades.get(pk, {})
        faixa = reposicao.classificar_reposicao(p, atividade, pend, hoje)['faixa_reposicao'] if pend is not None else None
        vendido = usados[pk].quantize(Decimal('.001'))
        sugestao = None
        compativel = base(p) and unidade(p.unidade_compra or base(p)) == base(p)
        escolhido = giro[pk, 'Escolhido']
        seguro = escolhido['qtd'] is not None and escolhido['consumo'] is not None
        if livre is not None and compativel and p.estoque_minimo is not None and seguro:
            incluir, valor = reposicao.quantidade_reposicao(p.quantidade, p.estoque_minimo, vendido, pend)
            sugestao = valor if incluir and faixa == 'automatica' else ZERO
        compra = ultimas.get(pk)
        venda = vendas_recentes.get(pk)
        cadastro.append((pk, p.codigo, None, p.nome, p.categoria, p.fornecedor,
                         ' | '.join(f.nome for f in fs), p.unidade_compra, p.unidade_venda_1,
                         p.unidade_venda_2, p.fator_conversao, p.descricao_conversao, base(p),
                         p.quantidade, p.estoque_minimo, pend, livre, p.preco_compra, p.preco_vista,
                         p.preco_prazo, p.preco_vista_fracionado if p.vende_fracionado else None,
                         p.preco_prazo_fracionado if p.vende_fracionado else None, compra, venda,
                         (hoje-venda).days if venda else None, (hoje-compra).days if compra else None,
                         p.criado_em.astimezone(BELEM).date(), faixa, sugestao, ciclo, vendido if seguro else None, p.codigo_legado,
                         'Lote revisado sem nota' if pk in migrados and compra is None else None,
                         *referencias.get(pk, (None,)*4)))
        trilha = saldos.get(pk, (None, None, None, set(), 'Sem movimentações observadas'))
        for nome, de, ate in janelas:
            g = giro[pk,nome]
            media = g['qtd'] / (1+(ate-de).days) if g['qtd'] is not None else None
            cobertura = max(ZERO, livre)/media if media and media > 0 and livre is not None else None
            indicadores = (disponibilidade(trilha, diario[pk], de, ate)
                           if nome.endswith(' dias') else (None,)*7)
            vendas_linhas.append((pk, base(p), nome, de, ate, g['qtd'], g['receita'], media,
                                  len(g['dias']), len(g['clientes']), cobertura, g['consumo'], *indicadores))
            if nome == '30 dias':
                com, sem, incertos, media_disp, fracao, grau, motivo = indicadores
                estoque.append((pk, base(p), *trilha[:2], com, sem, media_disp, grau,
                                incertos, len(g['dias']), fracao, motivo))
        precos.extend(margens(p))
    guia = [
        ('Estrutura', 'Consulta de compras · 1.1'),
        ('Geração em Belém', agora.replace(tzinfo=None, microsecond=0)),
        ('Escopo', f'{fornecedor.pk} · {fornecedor.nome}' if fornecedor else 'Todos os produtos ativos'),
        ('Produtos exportados', len(produtos)), ('Início escolhido', inicio), ('Fim escolhido', fim),
        ('Chave', 'ID produto liga todas as abas. Célula vazia = desconhecido ou não aplicável. Valores em reais.'),
        ('Cadastro', 'Fornecedor principal = campo do cadastro. Vínculos ativos em separado. Sem campo próprio de código de barras.'),
        ('Ciclo', 'Dias do fornecedor escolhido, do principal identificado ou do único vínculo.'),
        ('Quantidade', 'Unidade base = venda principal ou compra. Estoque livre = saldo menos pedidos uma vez. Negativo indica falta.'),
        ('Giro', 'Datas inclusivas em Belém. Janelas móveis terminam hoje, dia parcial. Média por dia corrido.'),
        ('Vendas', 'Itens vigentes de vendas não canceladas, após correções. Consumo próprio separado. Receita = soma dos itens.'),
        ('Clientes', 'Distintos identificados no período, exceto balcão e coletivos confirmados. Nenhum dado individual.'),
        ('Vendas por apresentação', 'Desdobramento do giro por unidade original, apenas onde houve movimento. Não somar novamente ao giro.'),
        ('Conversões', 'Venda usa movimento histórico em unidade base ou quantidade na mesma unidade. Sem prova, quantidade indisponível.'),
        ('Reposição', 'Regra da tela, inclusive consumo próprio e fator atual. Zero indica ausência de sugestão automática.'),
        ('Cobertura', 'Máximo entre livre e zero dividido pela média diária positiva. Sem vendas não significa ausência de demanda.'),
        ('Histórico', 'Três últimas notas finalizadas não canceladas por produto, todos os fornecedores. Todas as linhas das notas.'),
        ('Custos', 'Preços unitários originais ponderados pela quantidade na mesma nota, produto e unidade. Sem ratear ajustes da nota.'),
        ('Comparabilidade', 'Mesmo ID e unidade registrada. Não há prova de mudanças de embalagem sob o mesmo nome. Verifique antes de comparar.'),
        ('Períodos de custo', '30 e 90 dias até hoje. Extremos por nota. Média ponderada por quantidade. Variação entre as duas últimas notas sem limite de data.'),
        ('Fontes de preço', 'Produtos traz custo cadastrado e referência auxiliar. Histórico e Análise de Custos usam somente compras efetivadas.'),
        ('Referência auxiliar', 'Último preço datado de vínculo ativo até hoje. Empate pelo menor ID de fornecedor. Unidade não comprovada. Não comprova nota.'),
        ('Migração', 'Lote de 27/07/2026 com código legado e revisão confirmada, sem nota válida no sistema até hoje. Nada presume sobre compras antigas.'),
        ('Estoque', 'Resumo de 30 dias. Vendas e Giro detalha 7, 15, 30, 60 e 90 dias. Hoje é parcial. Datas em Belém.'),
        ('Disponibilidade', 'Disponível se houve saldo positivo em algum momento. Zerado exige saldo zero durante todo o tempo observado do dia.'),
        ('Cobertura histórica', 'Dias disponíveis mais zerados divididos pelos dias da janela. Sem prova, o dia é desconhecido. Sem cobertura, contagens de saldo ficam vazias.'),
        ('Confiança', 'Conciliado exige sequência e saldo conferidos. Parcial indica dias desconhecidos ou média incerta. Indisponível indica ausência de dias seguros.'),
        ('Âncora', 'Antes do primeiro movimento não se presume saldo. No primeiro dia só se conta disponibilidade comprovada. Quebras invalidam a trilha.'),
        ('Vendas retroativas', 'Venda usa data comercial e estoque usa instante da alteração. Venda em dia aparentemente zerado torna o dia desconhecido.'),
        ('Média disponível', 'Quantidade comercial nos dias disponíveis dividida por todos esses dias. Sem dias disponíveis ou conversão segura, fica vazia.'),
        ('Dias com venda', 'Incluem todas as datas comerciais com venda, mesmo sem cobertura. Ausência de venda não comprova falta de demanda ou decisão de parar compras.'),
        ('Ruptura', 'Última passagem observada de positivo a zero, inclusive antes dos 30 dias. Dias desde então se ainda zerado.'),
        ('Margens', 'Diferença = venda − compra cadastrada na mesma unidade. Margem bruta = diferença / venda. Markup = diferença / custo.'),
        ('Meta', 'Sem metas por categoria. Para simular, preço máximo = preço de venda × (1 − margem desejada).'),
        ('Pendências', 'Pedidos abertos e parciais usam os itens remanescentes. Listas abertas ou enviadas são intenções.'),
        ('Pedidos parciais', 'Usa o saldo armazenado, como na sugestão. Pedidos legados podem divergir do detalhe que estima abatimentos por vendas próximas.'),
        ('Em trânsito', 'Sem confirmação confiável de aquisição pendente de entrada. Chegada de lista é previsão, não estoque.'),
    ]
    return [
        ('Guia', 'Campo|Definição ou valor', guia),
        ('Produtos', 'ID produto|Código comercial|Código de barras|Descrição|Categoria|Fornecedor principal|Fornecedores ativos|Un. compra|Un. venda|Un. fracionada|Fator|Embalagem|Un. base|Estoque|Mínimo|Pedidos|Livre|Custo cadastrado|Vista|Prazo|Vista fração|Prazo fração|Última compra|Última venda comercial|Dias sem venda|Dias sem compra|Cadastro|Reposição|Sugestão (base)|Ciclo (dias)|Vendido para sugestão|Código legado|Migração sem compra|Data ref. auxiliar|ID fornecedor ref.|Fornecedor ref.|Preço ref. auxiliar', cadastro),
        ('Vendas e Giro', 'ID produto|Un. base|Janela|Início|Fim|Quantidade|Faturamento|Média diária|Dias com venda|Clientes distintos|Cobertura (dias)|Consumo próprio|Dias disponíveis|Dias zerados|Dias desconhecidos|Média por dia disponível|Cobertura histórica %|Confiança|Motivo', vendas_linhas),
        ('Vendas por apresentação', 'ID produto|Janela|Un. original|Quantidade|Faturamento|Consumo próprio', detalhe),
        ('Histórico de Compras', 'ID produto|Descrição|Compra|Data|ID fornecedor|Fornecedor|Quantidade|Un. original|Custo unitário|Total item|Pagamento|ID item|Código fornecedor|Custo ponderado da nota', historicos),
        ('Análise de Custos', 'ID produto|Un. original|Critério|Último custo|Data última|Menor 30d|Menor 90d|Maior 90d|Média 90d|Fornecedor mínimo 90d|Data mínimo 90d|Variação %|Notas 90d', custos),
        ('Estoque', 'ID produto|Un. base|Zerou em|Dias zerado|Dias com 30d|Dias sem 30d|Média por dia disponível|Confiabilidade|Dias desconhecidos 30d|Dias com venda 30d|Cobertura histórica %|Motivo', estoque),
        ('Margens', 'ID produto|Modalidade|Un. base|Custo compra|Venda|Diferença|Margem %|Markup %|Meta %|Preço máximo', precos),
        ('Pendências', 'ID produto|Natureza|Nº documento|Status|Data|Quantidade|Un. original|Quantidade base|Un. base|Fornecedor|Previsão', linhas),
    ]


def xlsx(abas):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    livro = Workbook(write_only=True)
    fonte = Font(bold=True, color='FFFFFF')
    fundo = PatternFill('solid', fgColor='861B32')
    quebra = Alignment(wrap_text=True, vertical='center')
    for nome, cabecalho, linhas in abas:
        folha = livro.create_sheet(nome)
        campos = cabecalho.split('|')
        folha.freeze_panes = 'B2'
        folha.auto_filter.ref = f'A1:{get_column_letter(len(campos))}{len(linhas)+1}'
        titulos = []
        for indice, campo in enumerate(campos, 1):
            largura = 46 if campo in ('Descrição', 'Fornecedores ativos', 'Embalagem', 'Confiabilidade', 'Motivo', 'Fornecedor ref.') else max(18, len(campo)+5)
            if nome == 'Guia':
                largura = 30 if indice == 1 else 90
            folha.column_dimensions[get_column_letter(indice)].width = largura
            titulo = WriteOnlyCell(folha, value=campo)
            titulo.font, titulo.fill = fonte, fundo
            titulos.append(titulo)
        folha.append(titulos)
        for numero, linha in enumerate(linhas, 2):
            valores = []
            if nome == 'Guia':
                folha.row_dimensions[numero].height = 37
            for campo, valor in zip(campos, linha):
                if valor is None or valor == '':
                    valores.append(None)
                    continue
                if isinstance(valor, str):
                    celula = WriteOnlyCell(folha, value=ILLEGAL_CHARACTERS_RE.sub('', valor))
                    celula.data_type = 's'
                    if nome == 'Guia':
                        celula.alignment = quebra
                else:
                    celula = WriteOnlyCell(folha, value=valor)
                    if campo.endswith('%'):
                        celula.number_format = '0.00%'
                    elif isinstance(valor, Decimal):
                        celula.number_format = '0.00####'
                valores.append(celula)
            folha.append(valores)
    arquivo = BytesIO()
    livro.save(arquivo)
    return arquivo.getvalue()


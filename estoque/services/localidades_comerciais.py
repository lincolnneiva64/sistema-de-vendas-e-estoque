"""Read-only customer/locality aggregates. Sales and receivables never join each other."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Min, Q, Sum
from django.urls import reverse

from estoque.analise_evolucao import variacao
from estoque.models import Cliente, ContaReceber
from estoque.utils import normalize_category_key, normalize_product_name
from .inteligencia_clientes import coletivos_confirmados
from .relatorios_produtos import vendas_comerciais
from .resumo_dividas_cliente import STATUS_DIVIDAS_ABERTAS

ZERO = Decimal('0.00')
VALORES_FINANCEIROS = ('saldo', 'vencido', 'saldo_sem_vencimento')
CONTAGENS_FINANCEIRAS = ('contas', 'contas_vencidas', 'sem_vencimento', 'alertas_10_20',
                        'alertas_mais_20', 'parciais', 'clientes_vencidos')
CLASSIFICACOES = {
    'aumentaram': 'Comprou mais', 'reduziram': 'Comprou menos',
    'apenas_anterior': 'Não comprou no período atual',
    'apenas_atual': 'Comprou apenas no período atual',
    'sem_compras': 'Sem compras nos dois períodos', 'iguais': 'Manteve o valor comprado',
    'sem_comparacao': 'Sem comparação disponível',
}


def _financeiro_vazio():
    return {**dict.fromkeys(VALORES_FINANCEIROS, ZERO),
            **dict.fromkeys(CONTAGENS_FINANCEIRAS, 0), 'maior_atraso': 0}


def _somar_financeiro(destino, origem):
    for campo in (*VALORES_FINANCEIROS, *CONTAGENS_FINANCEIRAS):
        destino[campo] += origem[campo]
    destino['maior_atraso'] = max(destino['maior_atraso'], origem['maior_atraso'])


def _classificacao(notas_anterior, notas_atual, anterior, atual):
    # A recorded zero-value sale still distinguishes presence from absence.
    if not notas_anterior and not notas_atual:
        return 'sem_compras'
    if not notas_atual:
        return 'apenas_anterior'
    if not notas_anterior:
        return 'apenas_atual'
    return 'aumentaram' if atual > anterior else 'reduziram' if atual < anterior else 'iguais'


def analisar_localidades(desempenho, *, hoje, incluir_carteira=False):
    """Three bounded aggregate/catalog queries, independent of locality/customer count.

    The caller supplies the existing report's verified comparison periods/totals.
    The financial snapshot is current, regardless of those sales periods.
    """
    comercial_disponivel = desempenho.get('atual') is not None
    comparavel = bool(desempenho.get('comparavel'))
    vendas = []
    if comercial_disponivel:
        atual = Q(data_venda__range=(desempenho['inicio'], desempenho['fim']))
        anterior = (Q(data_venda__range=(desempenho['referencia_inicio'], desempenho['referencia_fim']))
                    if comparavel else Q(pk__in=[]))
        vendas = list(vendas_comerciais().filter(anterior | atual).values('cliente_id').annotate(
            anterior=Sum('total', filter=anterior), atual=Sum('total', filter=atual),
            notas_anterior=Count('pk', filter=anterior), notas_atual=Count('pk', filter=atual),
            sem_total=Count('pk') - Count('total'),
            **({'dias_atual': Count('data_venda', distinct=True, filter=atual)} if incluir_carteira else {}),
        ).order_by())
        if (any(v['sem_total'] for v in vendas)
                or sum((v['atual'] or ZERO for v in vendas), ZERO) != desempenho['atual']
                or (comparavel and sum((v['anterior'] or ZERO for v in vendas), ZERO) != desempenho['anterior'])):
            desempenho = {**desempenho, 'motivo':
                'Os totais mudaram durante a consulta ou há notas sem valor. Consulte novamente antes de interpretar as vendas.'}
            comercial_disponivel = comparavel = False
            vendas = []

    campos_cliente = ['id', 'nome', 'cidade', 'bairro', 'ativo', 'acerto_mensal', 'dia_acerto_mensal']
    if incluir_carteira:
        campos_cliente.append('codigo_legado')
    clientes = list(Cliente.objects.order_by('nome', 'pk').values(*campos_cliente))
    vencidas = Q(data_vencimento__lt=hoje)
    faixa_10_20 = Q(data_vencimento__range=(hoje - timedelta(days=20), hoje - timedelta(days=10)))
    mais_20 = Q(data_vencimento__lt=hoje - timedelta(days=20))
    sem_data = Q(data_vencimento__isnull=True)
    contas = list(ContaReceber.objects.filter(
        status__in=STATUS_DIVIDAS_ABERTAS, valor_em_aberto__gt=0,
    ).values('cliente_id').annotate(
        saldo=Sum('valor_em_aberto'), vencido=Sum('valor_em_aberto', filter=vencidas),
        contas=Count('pk'), contas_vencidas=Count('pk', filter=vencidas),
        primeiro_vencimento=Min('data_vencimento', filter=vencidas),
        sem_vencimento=Count('pk', filter=sem_data),
        saldo_sem_vencimento=Sum('valor_em_aberto', filter=sem_data),
        alertas_10_20=Count('pk', filter=faixa_10_20),
        alertas_mais_20=Count('pk', filter=mais_20),
        parciais=Count('pk', filter=Q(valor_em_aberto__lt=F('valor_original'))),
    ).order_by())
    por_cliente_financeiro = {}
    financeiro_geral = _financeiro_vazio()
    for conta in contas:
        financeiro = {k: conta[k] or ZERO for k in VALORES_FINANCEIROS}
        financeiro.update({k: conta[k] for k in CONTAGENS_FINANCEIRAS if k != 'clientes_vencidos'})
        financeiro['maior_atraso'] = ((hoje - conta['primeiro_vencimento']).days
                                       if conta['primeiro_vencimento'] else 0)
        financeiro['clientes_vencidos'] = int(conta['cliente_id'] is not None and financeiro['vencido'] > ZERO)
        por_cliente_financeiro[conta['cliente_id']] = financeiro
        _somar_financeiro(financeiro_geral, financeiro)

    coletivos = coletivos_confirmados()
    vendas_cliente = {v['cliente_id']: v for v in vendas}
    cadastro_por_id = {c['id']: c for c in clientes}
    buckets = {chave: {'chave': chave, 'rotulo': rotulo, 'anterior': ZERO, 'atual': ZERO}
               for chave, rotulo in (
                   ('localidades', 'Clientes com localidade cadastrada'),
                   ('sem_localizacao', 'Clientes com localidade pendente'),
                   ('balcao', 'Venda de Balcão'),
                   ('outros_coletivos', 'Outros cadastros coletivos'),
                   ('sem_cliente', 'Vendas sem cadastro de cliente identificado'),
               )}
    for venda in vendas:
        cid = venda['cliente_id']
        cliente = cadastro_por_id.get(cid)
        if cid == 1126:
            chave = 'balcao'
        elif cid in coletivos:
            chave = 'outros_coletivos'
        elif cliente is None:
            chave = 'sem_cliente'
        elif not normalize_product_name(cliente['cidade']) or not normalize_product_name(cliente['bairro']):
            chave = 'sem_localizacao'
        else:
            chave = 'localidades'
        for periodo in ('anterior', 'atual'):
            buckets[chave][periodo] += venda[periodo] or ZERO

    grupos = {}
    for cliente in clientes:
        if cliente['id'] in coletivos:
            continue
        cidade, bairro = (normalize_product_name(cliente[k]) for k in ('cidade', 'bairro'))
        identificada = bool(cidade and bairro)
        chave = (normalize_category_key(cidade), normalize_category_key(bairro)) if identificada else ('', '')
        if chave not in grupos:
            grupos[chave] = {'cidade': cidade if identificada else '',
                'bairro': bairro if identificada else '', 'identificada': identificada,
                'rotulo': f'{cidade} / {bairro}' if identificada else 'Clientes com localidade pendente',
                'clientes': [], 'anterior': ZERO, 'atual': ZERO,
                'compradores_anterior': 0, 'compradores_atual': 0,
                'classificacoes': dict.fromkeys(CLASSIFICACOES, 0), 'financeiro': _financeiro_vazio()}
        grupo = grupos[chave]
        venda = vendas_cliente.get(cliente['id'], {})
        a, b = venda.get('anterior') or ZERO, venda.get('atual') or ZERO
        na, nb = venda.get('notas_anterior', 0), venda.get('notas_atual', 0)
        classificacao = _classificacao(na, nb, a, b) if comparavel else 'sem_comparacao'
        financeiro = por_cliente_financeiro.get(cliente['id'], _financeiro_vazio())
        alerta_comercial = comparavel and classificacao in ('apenas_anterior', 'reduziram')
        # Without a comparable reference, absence in both periods is not known.
        grupo['clientes'].append({**cliente, 'anterior': a, 'atual': b, 'diferenca': b-a if comparavel else None,
            'na_lista_principal': bool(na or nb or financeiro['saldo'] > ZERO) or not comparavel,
            'queda': max(a-b, ZERO) if comparavel else ZERO, 'alerta_comercial': alerta_comercial,
            'tem_alerta': alerta_comercial or financeiro['vencido'] > ZERO,
            'classificacao': CLASSIFICACOES[classificacao], 'classificacao_chave': classificacao,
            'financeiro': financeiro, 'localidade_incompleta': not identificada,
            'cidade_ausente': not cidade, 'bairro_ausente': not bairro,
            'receber_url': reverse('estoque:receber_cliente', args=[cliente['id']])})
        if incluir_carteira:
            grupo['clientes'][-1].update(notas_anterior=na, notas_atual=nb,
                                       dias_atual=venda.get('dias_atual', 0))
        grupo['anterior'] += a
        grupo['atual'] += b
        grupo['compradores_anterior'] += bool(na)
        grupo['compradores_atual'] += bool(nb)
        grupo['classificacoes'][classificacao] += 1
        _somar_financeiro(grupo['financeiro'], financeiro)

    financeiro_localidades = _financeiro_vazio()
    for grupo in grupos.values():
        grupo['clientes'].sort(key=lambda c: (not c['tem_alerta'], -c['financeiro']['maior_atraso'],
                                             -c['queda'], c['nome'].casefold(), c['id']))
        grupo.update(diferenca=grupo['atual']-grupo['anterior'] if comparavel else None,
                     percentual=variacao(grupo['atual'], grupo['anterior']) if comparavel else None,
                     cadastros=len(grupo['clientes']))
        grupo['clientes_principais'] = [c for c in grupo['clientes'] if c['na_lista_principal']]
        grupo['clientes_sem_movimento'] = [c for c in grupo['clientes'] if not c['na_lista_principal']]
        _somar_financeiro(financeiro_localidades, grupo['financeiro'])
    financeiro_nao_atribuido = _financeiro_vazio()
    for cid, financeiro in por_cliente_financeiro.items():
        if cid in coletivos or cid not in cadastro_por_id:
            _somar_financeiro(financeiro_nao_atribuido, financeiro)
    if any(financeiro_localidades[k] + financeiro_nao_atribuido[k] != financeiro_geral[k]
           for k in (*VALORES_FINANCEIROS, *CONTAGENS_FINANCEIRAS)):
        return {'disponivel': False, 'motivo': 'Não foi possível conciliar os saldos. Consulte novamente.'}

    lista = sorted(grupos.values(), key=lambda g: (
        not g['identificada'], -abs(g['diferenca'] or ZERO), -g['atual'], g['rotulo'].casefold()))
    for numero, grupo in enumerate(lista, 1):
        grupo['detalhe_id'] = f'localidade-clientes-{numero}'
        grupo['chave'] = f'localidade-{numero}'
    # Presentation only: reuse each reconciled neighbourhood exactly once.
    # Incomplete locations and collective customers never enter city totals.
    cidades = {}
    for grupo in lista:
        if not grupo['identificada']:
            continue
        chave_cidade = normalize_category_key(grupo['cidade'])
        if chave_cidade not in cidades:
            cidades[chave_cidade] = {'nome': grupo['cidade'], 'grupos': [],
                'anterior': ZERO, 'atual': ZERO, 'financeiro': _financeiro_vazio()}
        cidade = cidades[chave_cidade]
        cidade['grupos'].append(grupo)
        cidade['anterior'] += grupo['anterior']
        cidade['atual'] += grupo['atual']
        _somar_financeiro(cidade['financeiro'], grupo['financeiro'])
    cidades = sorted(cidades.values(), key=lambda c: normalize_category_key(c['nome']))
    for numero, cidade in enumerate(cidades, 1):
        cidade['chave'] = f'localidades-cidade-{numero}'
        cidade['grupos'].sort(key=lambda g: normalize_category_key(g['bairro']))
        cidade['diferenca'] = cidade['atual'] - cidade['anterior'] if comparavel else None
        cidade['percentual'] = variacao(cidade['atual'], cidade['anterior']) if comparavel else None
    for origem in buckets.values():
        origem['visivel'] = (origem['chave'] in ('localidades', 'balcao')
                             or origem['atual'] != ZERO
                             or (comparavel and origem['anterior'] != ZERO))
        origem['detalhe_id'] = ''
        if origem['chave'] == 'sem_localizacao':
            origem['detalhe_id'] = next((g['detalhe_id'] for g in lista if not g['identificada']), '')
    identificadas = [g for g in lista if g['identificada']] if comparavel else []
    alta = max((g for g in identificadas if g['diferenca'] > ZERO),
               key=lambda g: g['diferenca'], default=None)
    queda = min((g for g in identificadas if g['diferenca'] < ZERO),
                key=lambda g: g['diferenca'], default=None)
    return {'disponivel': True, 'desempenho': desempenho, 'data_financeira': hoje,
            'comercial_disponivel': comercial_disponivel, 'comparavel': comparavel,
            'grupos': lista, 'resumo': list(buckets.values()), 'alta': alta, 'queda': queda,
            'cidades': cidades, 'grupos_pendentes': [g for g in lista if not g['identificada']],
            'total_anterior': desempenho.get('anterior') if comparavel else None,
            'total_atual': desempenho['atual'] if comercial_disponivel else None,
            'total_diferenca': desempenho['atual']-desempenho['anterior'] if comparavel else None,
            'total_individual_anterior': sum((g['anterior'] for g in lista), ZERO) if comparavel else None,
            'total_individual_atual': sum((g['atual'] for g in lista), ZERO) if comercial_disponivel else None,
            'total_individual_diferenca': sum((g['diferenca'] for g in lista), ZERO) if comparavel else None,
            'compradores_anterior': sum(g['compradores_anterior'] for g in lista) if comparavel else None,
            'compradores_atual': sum(g['compradores_atual'] for g in lista),
            'financeiro': financeiro_localidades, 'financeiro_nao_atribuido': financeiro_nao_atribuido,
            'financeiro_geral': financeiro_geral}

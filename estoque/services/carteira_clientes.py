"""Projeção da análise conciliada existente; não apura custos ou recebimentos."""
from decimal import Decimal

from django.core.paginator import Paginator

from estoque.analise_evolucao import variacao
from estoque.utils import normalize_category_key
from .inteligencia_clientes import historico_ausencias
from .investigacao_comercial import ordenar_coluna

ZERO = Decimal('0.00')


def selecionar_carteira(localidades, filtros, *, pagina=1):
    """Filtra antes dos totais; filtros rápidos recortam somente a tabela.

    Financeiro e classificação vêm de analisar_localidades. O histórico é
    carregado em lote apenas para os 25 clientes da página, nunca por cliente.
    """
    if not localidades['disponivel']:
        return localidades
    comparavel = localidades['comparavel']
    comercial = localidades['comercial_disponivel']
    linhas = []
    termo = filtros.get('q', '').strip().casefold()
    for g in localidades['grupos']:
        for c in g['clientes']:
            if any(filtros.get(k) and normalize_category_key(c[k]) != normalize_category_key(filtros[k])
                   for k in ('cidade', 'bairro')):
                continue
            codigo = str(c.get('codigo_legado') or '')
            if termo and not (termo in c['nome'].casefold() or termo == codigo.casefold()
                              or termo.removeprefix('#') == str(c['id'])):
                continue
            linha = dict(c)
            linha['variacao_percentual'] = variacao(c['atual'], c['anterior']) if comparavel else None
            linhas.append(linha)
    totais = dict(compradores=sum(bool(c['notas_atual']) for c in linhas) if comercial else None,
        anterior=sum(bool(c['notas_anterior']) for c in linhas) if comparavel else None,
        ambos=sum(bool(c['notas_anterior'] and c['notas_atual']) for c in linhas) if comparavel else None,
        ausentes=sum(bool(c['notas_anterior'] and not c['notas_atual']) for c in linhas) if comparavel else None,
        somente_atual=sum(bool(c['notas_atual'] and not c['notas_anterior']) for c in linhas) if comparavel else None,
        saldo=sum((c['financeiro']['saldo'] for c in linhas), ZERO),
        vencido=sum((c['financeiro']['vencido'] for c in linhas), ZERO))
    grupo = filtros.get('grupo', '')
    def incluir(c):
        if grupo == 'atraso':
            return c['financeiro']['vencido'] > ZERO
        if grupo in ('reducao', 'crescimento', 'ausentes') and not comparavel:
            return False
        if grupo == 'reducao':
            return c['diferenca'] < ZERO
        if grupo == 'crescimento':
            return c['diferenca'] > ZERO
        if grupo == 'ausentes':
            return c['notas_anterior'] > 0 and not c['notas_atual']
        return True
    selecionadas = [c for c in linhas if incluir(c)]
    ordem = filtros.get('ordem', 'impacto')
    def chave(c):
        diferenca = c['diferenca'] or ZERO
        valor = {'impacto': -abs(diferenca), 'diferenca': -diferenca,
            'reducao': diferenca, 'crescimento': -diferenca,
            'faturamento': -c['atual'], 'vencido': -c['financeiro']['vencido']}.get(ordem, ZERO)
        return valor, c['nome'].casefold(), c['id']
    colunas = {'nome': ('nome', 'asc'), 'faturamento': ('atual', 'desc'),
               'diferenca': ('diferenca', 'desc'), 'reducao': ('diferenca', 'asc'),
               'crescimento': ('diferenca', 'desc')}
    if ordem in colunas:
        coluna, sentido = colunas[ordem]
        selecionadas = ordenar_coluna(selecionadas, coluna, sentido)
    else:
        selecionadas.sort(key=chave)
    paginadas = Paginator(selecionadas, 25).get_page(pagina)
    if paginadas.object_list and localidades['desempenho']['inicio'] <= localidades['desempenho']['fim']:
        # Reutiliza somente a evidência de frequência/última compra. A ausência
        # comparativa permanece indisponível quando a referência não é comprovada.
        desempenho = dict(localidades['desempenho'])
        desempenho.setdefault('referencia_inicio', desempenho['inicio'])
        historico_ausencias({'impactos': list(paginadas), 'ausentes': []}, desempenho)
        for c in paginadas:
            h = c.get('historico', {})
            c['frequencia'] = h.get('leitura_frequencia', {}).get('rotulo')
            c['ultima_compra'] = h.get('ultima_observada')
            c['dias_observados'] = h.get('dias_observados', 0)
    return dict(disponivel=True, comparavel=comparavel, comercial_disponivel=comercial,
        desempenho=localidades['desempenho'], data_financeira=localidades['data_financeira'],
        totais=totais, pagina=paginadas, total_cadastros=len(linhas),
        origens=[g for g in localidades['resumo'] if g['chave'] in ('balcao', 'outros_coletivos', 'sem_cliente') and g['visivel']])

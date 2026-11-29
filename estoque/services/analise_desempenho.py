"""Narrativa comercial de leitura, independente dos controles do gráfico."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum

from estoque.analise_evolucao import analisar_historico, referencia_historica, variacao
from .relatorios_produtos import vendas_comerciais


def analisar_desempenho(dias, inicio, fim, hoje, comparacao='anterior'):
    fim_encerrado = min(fim, hoje - timedelta(days=1))
    resultado = dict(inicio=inicio, fim=fim_encerrado, inclui_hoje=inicio <= hoje <= fim,
                     motivo='', comparavel=False)
    if inicio > fim_encerrado:
        resultado['motivo'] = 'Sem dias encerrados no intervalo selecionado.'
        return resultado
    if (inicio.year, inicio.month) != (fim_encerrado.year, fim_encerrado.month):
        resultado['motivo'] = 'O intervalo abrange mais de um mês. A análise mensal desta entrega requer um recorte dentro de um único mês.'
        return resultado
    item = analisar_historico(dias, inicio, fim_encerrado, hoje, 'mensal',
                             comparacao=comparacao)['itens'][0]
    ref = referencia_historica(inicio, fim_encerrado, item['parcial'], 'mensal', -1, comparacao)
    resultado.update(atual=item['valor'], motivo=item['motivo'])
    if ref:
        resultado.update(referencia_inicio=ref[0], referencia_fim=ref[1])
        referencia = analisar_historico(dias, ref[0], ref[1], hoje, 'mensal')['itens'][0]
        resultado['anterior'] = referencia['valor']
    if not item['comparacao']:
        return resultado
    atual = item['indicadores']
    anterior = item['indicadores_referencia']
    medidas = []
    for chave, rotulo in (('quantidade', 'Quantidade de vendas'), ('ticket_medio', 'Ticket médio')):
        a, b = atual[chave], anterior[chave]
        medidas.append(dict(chave=chave, rotulo=rotulo, atual=a, anterior=b,
                            diferenca=a-b, percentual=variacao(Decimal(a), Decimal(b)),
                            direcao='aumentou' if a > b else 'caiu' if a < b else 'permaneceu igual'))
    resultado.update(comparavel=True, diferenca=item['diferenca'], percentual=item['variacao'],
                     medidas=medidas)
    return resultado


def desempenho_comercial(inicio, fim, hoje, comparacao='anterior'):
    fim_encerrado = min(fim, hoje - timedelta(days=1))
    if inicio > fim_encerrado or (inicio.year, inicio.month) != (fim_encerrado.year, fim_encerrado.month):
        return analisar_desempenho([], inicio, fim, hoje, comparacao)
    from calendar import monthrange
    parcial = inicio.day != 1 or fim_encerrado.day != monthrange(inicio.year, inicio.month)[1]
    referencia = referencia_historica(inicio, fim_encerrado, parcial, 'mensal', -1, comparacao)
    consulta_inicio = min(inicio, referencia[0]) if referencia else inicio
    dias = list(vendas_comerciais().filter(data_venda__range=(consulta_inicio, fim_encerrado))
                .values('data_venda').annotate(faturamento=Sum('total'), quantidade=Count('pk'),
                    sem_valor=Count('pk')-Count('total')).order_by('data_venda'))
    return analisar_desempenho(dias, inicio, fim, hoje, comparacao)


def _referencia_intervalo(inicio, fim, comparacao):
    duracao = (fim - inicio).days
    if comparacao == 'ano_anterior':
        try:
            referencia_inicio = inicio.replace(year=inicio.year - 1)
            referencia_fim = fim.replace(year=fim.year - 1)
        except ValueError:
            return None, None, 'Não existe intervalo com as mesmas datas no ano anterior.'
        if (referencia_fim - referencia_inicio).days != duracao:
            return None, None, 'O intervalo equivalente do ano anterior tem duração diferente.'
    else:
        if inicio.toordinal() <= duracao + 1:
            return None, None, 'O intervalo anterior equivalente está fora do calendário válido.'
        referencia_fim = inicio - timedelta(days=1)
        referencia_inicio = referencia_fim - timedelta(days=duracao)
    return referencia_inicio, referencia_fim, ''


def analisar_intervalo_comercial(inicio, fim, hoje, comparacao, dias):
    """Apura o realizado e só compara intervalos com cobertura diária comprovada."""
    fim_encerrado = min(fim, hoje - timedelta(days=1))
    resultado = dict(inicio=inicio, fim=fim_encerrado, inclui_hoje=inicio <= hoje <= fim,
                     atual=None, comparavel=False, motivo='')
    if inicio > fim_encerrado:
        resultado['motivo'] = 'Sem dias encerrados no intervalo selecionado.'
        return resultado
    def linhas_periodo(a, b):
        return [linha for linha in dias if a <= linha['data_venda'] <= b]

    atuais = linhas_periodo(inicio, fim_encerrado)
    if not atuais:
        resultado['motivo'] = 'Sem vendas comerciais registradas no período consultado.'
        return resultado
    if any(linha['sem_valor'] for linha in atuais):
        resultado['motivo'] = 'Há documentos sem total; o faturamento do período está incompleto.'
        return resultado
    total_atual = sum((linha['faturamento'] or Decimal('0.00') for linha in atuais), Decimal('0.00'))
    resultado['atual'] = total_atual

    referencia_inicio, referencia_fim, motivo = _referencia_intervalo(
        inicio, fim_encerrado, comparacao)
    if motivo:
        resultado['motivo'] = motivo
        return resultado
    resultado.update(referencia_inicio=referencia_inicio, referencia_fim=referencia_fim)

    def cobertura_completa(a, b, periodo):
        return (len(periodo) == (b - a).days + 1
                and all(not linha['sem_valor'] for linha in periodo))

    if not cobertura_completa(inicio, fim_encerrado, atuais):
        resultado['motivo'] = 'A cobertura diária do período consultado não foi comprovada.'
        return resultado

    anteriores = linhas_periodo(referencia_inicio, referencia_fim)
    if not cobertura_completa(referencia_inicio, referencia_fim, anteriores):
        resultado['motivo'] = 'A cobertura diária da referência não foi comprovada.'
        return resultado

    total_anterior = sum((linha['faturamento'] or Decimal('0.00') for linha in anteriores), Decimal('0.00'))
    resultado.update(
        anterior=total_anterior,
        diferenca=total_atual - total_anterior,
        percentual=variacao(total_atual, total_anterior),
        comparavel=True,
        motivo=('Percentual não calculável: faturamento anterior zero ou negativo.'
                if total_anterior <= Decimal('0.00') else ''),
    )
    return resultado


def desempenho_intervalo_localidades(inicio, fim, hoje, comparacao='anterior'):
    """Keep the established monthly comparison; extend locality reports to ranges."""
    fim_encerrado = min(fim, hoje - timedelta(days=1))
    if inicio > fim_encerrado or (inicio.year, inicio.month) == (fim_encerrado.year, fim_encerrado.month):
        return desempenho_comercial(inicio, fim, hoje, comparacao)

    referencia_inicio, referencia_fim, _ = _referencia_intervalo(inicio, fim_encerrado, comparacao)
    periodo = Q(data_venda__range=(inicio, fim_encerrado))
    if referencia_inicio is not None:
        periodo |= Q(data_venda__range=(referencia_inicio, referencia_fim))
    linhas = list(vendas_comerciais().filter(periodo).values('data_venda').annotate(
        faturamento=Sum('total'),
        sem_valor=Count('pk') - Count('total'),
    ).order_by())
    return analisar_intervalo_comercial(inicio, fim, hoje, comparacao, linhas)

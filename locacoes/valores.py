"""O total negociado é exato; seu preço unitário é equivalente."""
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from django.core.exceptions import ValidationError

CENTAVO = Decimal('0.01')


def total_monetario(valor):
    try:
        texto = str(valor).strip().replace('R$', '').replace(' ', '')
        if ',' in texto:
            texto = texto.replace('.', '').replace(',', '.')
        total = Decimal(texto)
        if not total.is_finite() or not 0 < total < Decimal('10000000000') or total != total.quantize(CENTAVO):
            raise ValueError
        return total.quantize(CENTAVO)
    except (ValueError, InvalidOperation):
        raise ValidationError('Informe um total contratado positivo, com no máximo duas casas decimais.')


def calcular_itens(itens, diarias, total_contratado=None, *, validar_unitario=True):
    linhas = [dict(i) for i in itens if int(i.get('quantidade') or 0) > 0]
    for i in linhas:
        i['preco_diaria'] = Decimal(i.get('preco_diaria') or '0').quantize(CENTAVO)
        i['valor_total'] = (int(i['quantidade']) * diarias * i['preco_diaria']).quantize(CENTAVO)
    if total_contratado is None:
        return linhas
    total = total_monetario(total_contratado)
    if not linhas or diarias <= 0:
        raise ValidationError('Informe os itens e as datas antes de definir o total contratado.')
    pesos = [i['valor_total'] for i in linhas]
    if not sum(pesos):
        pesos = [Decimal(int(i['quantidade']) * diarias) for i in linhas]
    soma = sum(pesos)
    distribuido = Decimal('0.00')
    for n, (i, peso) in enumerate(zip(linhas, pesos)):
        valor = total - distribuido if n == len(linhas)-1 else (total * peso / soma).quantize(CENTAVO, rounding=ROUND_DOWN)
        equivalente = valor / (int(i['quantidade']) * diarias)
        if validar_unitario and equivalente.quantize(CENTAVO) >= Decimal('100000000'):
            raise ValidationError('O preço unitário equivalente ultrapassa o limite permitido.')
        i.update(valor_total=valor, preco_diaria=equivalente.quantize(CENTAVO), preco_equivalente=equivalente, ajuste_manual=True)
        distribuido += valor
    return linhas

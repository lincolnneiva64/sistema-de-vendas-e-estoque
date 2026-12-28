from decimal import Decimal
from django import template
from django.utils.formats import number_format

register=template.Library()


@register.filter
def reais(v):
    if v is None or v=='':
        return 'Sem dados'
    return 'R$ '+number_format(Decimal(v),2,force_grouping=True)


@register.filter
def qtd(v):
    if v is None or v=='':
        return 'Sem dados'
    n=Decimal(v)
    return number_format(n,max(0,-n.normalize().as_tuple().exponent),force_grouping=True)


@register.filter
def claro(v):
    return {'SEM BASE':'Sem dados','Sem registro':'Sem informação suficiente','Indisponível':'Sem informação suficiente',
        'Não aberta':'Não abriu','Sem elegíveis':'Sem produtos disponíveis','Sem tratamento':'Abriu sem trabalhar produtos',
        'Parcial':'Trabalhou parte dos produtos','Completa':'Trabalhou todos os produtos',
        'Recusou':'Recusa presumida','Aceitou':'Aceitação presumida','Vendidos com vínculo':'Produtos oferecidos e faturados',
        'Conversão identificada':'Ofertas que viraram venda','Recusas':'Recusas presumidas'}.get(v,v)

"""Filtros da carteira; períodos e datas seguem os relatórios existentes."""
from django import forms

from .forms_relatorios import PeriodoRankingProdutosForm


class CarteiraClientesForm(PeriodoRankingProdutosForm):
    comparacao = forms.ChoiceField(label='Comparar com', choices=(
        ('anterior', 'Período anterior'), ('ano_anterior', 'Mesmo período do ano anterior')))
    cidade = forms.ChoiceField(label='Cidade', required=False)
    bairro = forms.ChoiceField(label='Bairro', required=False)
    q = forms.CharField(label='Nome ou código do cliente', required=False, max_length=140,
        widget=forms.TextInput(attrs={'type': 'search', 'placeholder': 'Nome, código ou #ID'}))
    grupo = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('reducao', 'Redução'),
        ('ausentes', 'Sem compras no período atual'), ('crescimento', 'Crescimento'), ('atraso', 'Com atraso')))
    ordem = forms.ChoiceField(label='Ordenar por', choices=(
        ('impacto', 'Maior mudança em reais (aumento ou redução)'), ('nome', 'Nome (A–Z)'),
        ('faturamento', 'Maior faturamento atual'),
        ('reducao', 'Maior redução'), ('crescimento', 'Maior crescimento'), ('vencido', 'Maior valor vencido')))

    def __init__(self, data=None, *, cidades=(), bairros=(), **kwargs):
        if data is not None:
            data = data.copy()
            if data.get('ordem') == 'diferenca':
                data['ordem'] = 'crescimento'
            if not data:
                data['periodo'] = 'mes_anterior'
            data.setdefault('comparacao', 'anterior')
            data.setdefault('ordem', 'impacto')
        super().__init__(data, **kwargs)
        self.fields['cidade'].choices = [('', 'Todas as cidades'), *((c, c) for c in cidades)]
        self.fields['bairro'].choices = [('', 'Todos os bairros'), *((b, b) for b in bairros)]

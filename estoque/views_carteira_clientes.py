"""Carteira administrativa: leitura dos serviços comerciais já conciliados."""
from time import perf_counter

from django.db import connection
from django.utils import timezone

from .forms_carteira_clientes import CarteiraClientesForm
from .forms_relatorios import BELEM
from .services.analise_desempenho import desempenho_intervalo_localidades
from .services.carteira_clientes import selecionar_carteira
from .services.localidades_comerciais import analisar_localidades
from .utils import normalize_category_key, normalize_product_name
from .views_relatorios import somente_administrador, _resposta, TempoSQL


@somente_administrador
def carteira(request):
    comeco, sql = perf_counter(), TempoSQL()
    hoje = timezone.localdate(timezone=BELEM)
    # Catálogo estreito para os selects; sem carregar dados financeiros para
    # períodos inválidos. Usa a mesma padronização das localidades existentes.
    from .models import Cliente
    with connection.execute_wrapper(sql):
        locais = list(Cliente.objects.order_by().values_list('cidade', 'bairro').distinct())
        cidades = sorted({normalize_product_name(c) for c, _ in locais if c}, key=normalize_category_key)
        bairros = sorted({normalize_product_name(b) for _, b in locais if b}, key=normalize_category_key)
        bairros_por_cidade = {cidade: sorted({normalize_product_name(b) for c, b in locais
            if b and normalize_category_key(c) == normalize_category_key(cidade)}, key=normalize_category_key)
            for cidade in cidades}
        form = CarteiraClientesForm(request.GET, cidades=cidades, bairros=bairros)
        contexto = dict(form=form, periodos_datas=form.periodos_datas, bairros_por_cidade=bairros_por_cidade)
        if form.is_valid():
            dados = form.cleaned_data
            desempenho = desempenho_intervalo_localidades(dados['inicio'], dados['fim'], hoje, dados['comparacao'])
            localidades = analisar_localidades(desempenho, hoje=hoje, incluir_carteira=True)
            resultado = selecionar_carteira(localidades, dados, pagina=request.GET.get('pagina', 1))
            parametros = request.GET.copy()
            for nome, campo in form.fields.items():
                parametros[nome] = form[nome].value() or ''
            parametros.pop('pagina', None)
            parametros.pop('secao', None)
            parametros.pop('localidade', None)
            parametros.pop('visao', None)
            rapidos = []
            for chave, rotulo in form.fields['grupo'].choices:
                destino = parametros.copy()
                destino['grupo'] = chave
                rapidos.append(dict(chave=chave, rotulo=rotulo, selecionado=dados.get('grupo', '') == chave,
                    disponivel=chave in ('', 'atraso') or resultado.get('comparavel'),
                    url='?' + destino.urlencode() + '#carteira'))
            contexto.update(carteira=resultado, inicio=dados['inicio'], fim=dados['fim'],
                rapidos=rapidos, filtros_query=parametros.urlencode(),
                ordem_campos=[(k, v) for k, v in parametros.items() if k not in ('ordem', 'grupo')])
    return _resposta(request, 'estoque/relatorios/carteira_clientes.html', contexto, comeco, sql)

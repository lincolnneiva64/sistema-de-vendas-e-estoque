"""Consultas privadas da carga. Nenhuma ação de compra é sincronizada."""
from django.db.models import Prefetch, prefetch_related_objects
from django.urls import reverse

from estoque.models import ItemListaCompraFornecedor, ListaCompraFornecedor as Lista
from estoque.services.compras_origem_consulta import anotar_compras_listas_desktop
from estoque.views import _ultimas_compras_produtos_para_lista_fornecedor


def preparar_compras(user, produtos, render):
    # As três views de consulta não estão na lista de exceções de sistema.acesso.
    if not (user.is_active and user.is_superuser):
        return False

    candidatas = Lista.objects.filter(
        status__in=(Lista.STATUS_ABERTA, Lista.STATUS_ENVIADA, Lista.STATUS_FINALIZADA)
    ).select_related('fornecedor').order_by('-data_lista', '-pk')
    listas = [lista for lista in anotar_compras_listas_desktop(candidatas) if not lista.compra_gerada]
    # Finalizadas sem compra podem ser reabertas online. Exibir por último, com o estado original.
    listas.sort(key=lambda lista: lista.status == Lista.STATUS_FINALIZADA)

    # Manter inclusive linhas antigas sem produto ou fora do catálogo ativo.
    prefetch_related_objects(listas, Prefetch(
        'itens', queryset=ItemListaCompraFornecedor.objects.select_related('produto'),
        to_attr='itens_rua',
    ))
    ids = set(produtos)
    ids.update(i.produto_id for lista in listas for i in lista.itens_rua if i.produto_id)
    historicos = _ultimas_compras_produtos_para_lista_fornecedor(ids, limitar_no_banco=True)
    for produto in produtos.values():
        produto.compras_rua = historicos[produto.pk]

    render(reverse('estoque:compras_listas_fornecedor'), 'estoque/compras_listas_fornecedor.html',
           listas_mobile=listas, listas_desktop=listas)
    for lista in listas:
        for item in lista.itens_rua:
            item.historico_ultimas_compras = historicos.get(item.produto_id, [])
        render(reverse('estoque:compras_lista_fornecedor_ver', args=[lista.pk]),
               'estoque/compras_lista_fornecedor_ver.html', lista=lista, itens_lista=lista.itens_rua)
    return True

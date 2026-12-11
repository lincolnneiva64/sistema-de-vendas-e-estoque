"""Compatibilidade de URLs antigas, sem formulário ou escritor paralelo."""
from urllib.parse import urlencode

from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from estoque.models import Venda, ItemVenda


def abrir_editor_atual(request, venda_id, *, item_id=None):
    if request.method not in ('GET', 'HEAD'):
        # Não transportar POST antigo para outro escritor nem confirmar operação
        # que não passou pelo editor e por suas validações atuais.
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    venda = get_object_or_404(Venda.objects.only('pk'), pk=venda_id)
    parametros = {'editar': venda.pk}
    if item_id is not None:
        item = get_object_or_404(ItemVenda.objects.only('pk'), pk=item_id, venda_id=venda.pk)
        parametros['item_foco'] = item.pk
        from estoque.views import listar_pendencias_entrega
        pendencia = next((p for p in listar_pendencias_entrega(venda_ids=[venda.pk])
                         if p['item_venda_id'] == item.pk and p['id']), None)
        if pendencia:
            parametros['pendencia'] = pendencia['id']
    from estoque.views import _url_retorno_segura
    retorno = _url_retorno_segura(request)
    if retorno:
        parametros['next'] = retorno
    return redirect(reverse('estoque:vendas') + '?' + urlencode(parametros))

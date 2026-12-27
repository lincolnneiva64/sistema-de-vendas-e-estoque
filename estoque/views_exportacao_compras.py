from datetime import timedelta

from django.db import connection, transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Fornecedor
from .services import exportacao_compras as exportacao


@never_cache
@require_GET
def exportar_compras(request):
    if not (request.user.is_active and request.user.is_superuser):
        return HttpResponseForbidden()
    escopo = request.GET.get('escopo')
    chave = request.GET.get('fornecedor', '')
    if escopo not in ('todos', 'fornecedor') or (escopo == 'fornecedor' and
            (not chave.isascii() or not chave.isdigit() or len(chave)>18)):
        return HttpResponseBadRequest('Selecione um fornecedor ou todos os produtos ativos.')
    from .views import _periodo_sugestao_compra
    agora = timezone.localtime(timezone.now(), exportacao.BELEM)
    try:
        _, inicio, fim = _periodo_sugestao_compra(request)
    except (ValueError, OverflowError):
        return HttpResponseBadRequest('Confira o período.')
    if not inicio and not fim and not any(request.GET.get(k) for k in ('data_inicio','data_fim','periodo')):
        fim = agora.date()
        inicio = fim - timedelta(days=29)
    if not inicio or not fim or fim > agora.date():
        return HttpResponseBadRequest('Informe o período de vendas até hoje.')
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        fornecedor = get_object_or_404(Fornecedor, pk=chave, ativo=True) if escopo=='fornecedor' else None
        abas = exportacao.coletar(fornecedor, inicio, fim, agora)
    arquivo = exportacao.xlsx(abas)
    resposta = HttpResponse(arquivo, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resposta['Content-Disposition'] = f'attachment; filename="Consulta_Compras_{agora:%Y-%m-%d_%H-%M}.xlsx"'
    return resposta

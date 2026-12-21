import json
import logging
from uuid import UUID
from functools import wraps

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from locacoes.models import TarefaOperacionalLocacao
from estoque.models import EntregaRotaItem
from .services import ACTIVE_STATUSES, PROTOCOL_VERSION, process_operation, validate_command, command_hash, revision_chain
from .models import OperacaoSincronizacao
from .commercial import build_commercial_snapshot
from .closures import close_conflict, checked_original, closure_result
from .models import EncerramentoVendaOffline


@require_GET
@never_cache
def versioned_asset(request, filename):
    if getattr(settings, "OFFLINE_SUSPENDED", False) and filename not in {"online-only.js", "core.js", "sales-costs.js", "presentation.js"}:
        return HttpResponse("Modo offline suspenso. Reabra a página online.", status=503)
    # A distinct path bypasses older workers that ignore static query versions.
    allowed = {"online-only.js", "local-sales.js", "app.js", "core.js", "presentation.js", "sales.js", "sales-drafts.js",
               "sales-draft-ui.js", "operation-details.js", "commercial.js",
               "commercial-ui.js", "checklist.js", "checklist-restore.js",
               "sales-revisions.js", "sales-revision-ui.js", "sales-stock.js", "sales-closures.js", "sales-costs.js"}
    if filename not in allowed:
        return HttpResponse(status=404)
    return HttpResponse((settings.BASE_DIR / "static/offline" / filename).read_bytes(),
                        content_type="application/javascript")


@require_GET
def sales_shell(request):
    if getattr(settings, "OFFLINE_SUSPENDED", False):
        return HttpResponse("Modo offline suspenso. Conecte-se ao servidor e reabra Vendas.", status=503)
    # Deliberately render without request/context processors: no session, CSRF,
    # customer, financial or user data may enter the shared worker cache.
    from django.template.loader import get_template
    html = get_template('estoque/vendas_layout_teste.html').render({
        'offline_sales_shell': True, 'offline_environment_id': environment_id(request), 'cliente_inicial': None,
        'pedido_importado': None, 'venda_edicao': None,
    })
    return HttpResponse(html)


@require_GET
@never_cache
def revision_shell(request):
    if getattr(settings, "OFFLINE_SUSPENDED", False):
        return HttpResponse("Modo offline suspenso. Operações anteriores preservadas.", status=503)
    # Shared shell contains no actor, token, operation or commercial data.
    from django.template.loader import get_template
    return HttpResponse(get_template('offline/sale_revision.html').render({
        'offline_environment_id': environment_id(request),
    }))


def environment_id(request):
    return settings.OFFLINE_ENVIRONMENT_ID or request.get_host().lower()


def authorized(view):
    @wraps(view)
    @never_cache
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"erro": "Autentique-se novamente; dados locais preservados."}, status=401)
        if not request.user.has_perm("offline.registrar_observacao"):
            return JsonResponse({"erro": "Sem permissao para o piloto offline."}, status=403)
        return view(request, *args, **kwargs)
    return wrapped


@require_GET
@never_cache
def session(request):
    authenticated = request.user.is_authenticated
    data = {
        "authenticated": authenticated,
        "local_sales_owner": getattr(request, "local_sales_owner", None),
        "environment_id": environment_id(request),
        "actor_id": str(request.user.pk) if authenticated else "",
        "can_prepare": authenticated and request.user.has_perm("offline.registrar_observacao"),
        "username": request.user.get_username() if authenticated else "",
    }
    if authenticated and request.GET.get('csrf') == '1':
        data['csrf_token'] = get_token(request)
    if authenticated and request.GET.get('rua') == '1':
        from django.utils import timezone
        from .rua_incremental import scope, commercial_day
        data['escopo_rua'] = scope(request)
        now = timezone.now()
        data.update(dia_rua=commercial_day(now), relogio_rua=now.isoformat())
    return JsonResponse(data)


@require_GET
@never_cache
def health(request):
    # Conectividade do navegador com o sistema não depende do banco remoto.
    # Preservar a sondagem legada de banco para os demais consumidores.
    if request.GET.get('conectividade') == '1':
        return JsonResponse({'ok': True, 'conectividade': True})
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            ok = cursor.fetchone()[0] == 1
    except DatabaseError:
        ok = False
    return JsonResponse({"ok": ok, "environment": environment_id(request), "protocol_version": PROTOCOL_VERSION,
                         "offline_suspended": getattr(settings, "OFFLINE_SUSPENDED", False)}, status=200 if ok else 503)


@require_GET
@authorized
def snapshot(request):
    rota_id = request.GET.get("rota")
    if rota_id is not None:
        if not rota_id.isdigit() or len(rota_id) > 18:
            return JsonResponse({"erro": "Rota invalida."}, status=400)
        items = EntregaRotaItem.objects.filter(rota_id=rota_id).exclude(status="cancelada").select_related("venda")
        return JsonResponse({
            "environment_id": environment_id(request), "protocol_version": 1,
            "actor": {"id": str(request.user.pk), "name": request.user.get_username()},
            "csrf_token": get_token(request),
            "tasks": [{"id": str(i.pk), "kind": "entrega_venda", "rota_id": str(i.rota_id),
                       "venda_id": str(i.venda_id), "status": i.status,
                       "label": f"Entrega · Venda #{i.venda_id}"} for i in items if not i.venda.cancelada],
        })
    tasks = TarefaOperacionalLocacao.objects.filter(status__in=ACTIVE_STATUSES).exclude(
        locacao__status__in=["cancelada", "devolvida", "devolvida_com_avaria"]
    ).select_related("locacao").order_by("data_agendada", "pk")
    task_id = request.GET.get("task")
    if task_id is not None:
        if not task_id.isdigit() or len(task_id) > 18:
            return JsonResponse({"erro": "Tarefa invalida."}, status=400)
        tasks = tasks.filter(pk=task_id)
    tasks = tasks[:200]
    return JsonResponse({
        "environment_id": environment_id(request), "protocol_version": 1,
        "actor": {"id": str(request.user.pk), "name": request.user.get_username()},
        "csrf_token": get_token(request),
        "tasks": [{"id": str(t.pk), "locacao_id": str(t.locacao_id), "status": t.status,
                   "label": f"{t.get_tipo_display()} · Locacao #{t.locacao_id} · {t.data_agendada:%d/%m/%Y}"} for t in tasks],
    })


@require_POST
@authorized
def synchronize(request):
    if getattr(settings, "OFFLINE_SUSPENDED", False):
        return JsonResponse({"erro": "Modo offline suspenso. Operações preservadas.", "code": "offline_suspenso"}, status=503)
    if len(request.body) > 20000:
        return JsonResponse({"erro": "Operacao muito grande."}, status=413)
    try:
        data = json.loads(request.body)
        command = validate_command(data, request.user, environment_id(request))
    except (ValueError, TypeError, ValidationError, OverflowError, UnicodeError):
        return JsonResponse({"erro": "Operacao invalida: confira identidade, formato e hash."}, status=400)
    result, status = process_operation(command, request.user)
    return JsonResponse(result, status=status)


@require_GET
@authorized
def operation_result(request, operation_id):
    return _operation_result(request, operation_id)


@require_POST
@never_cache
@authorized
def close_sale_conflict(request, operation_id):
    if len(request.body) > 12000:
        return JsonResponse({'erro':'Solicitação muito grande.'},status=413)
    try:
        data = json.loads(request.body)
        result = close_conflict(operation_id,data,request.user,environment_id(request))
    except (ValueError,TypeError,ValidationError,OverflowError,UnicodeError) as exc:
        return JsonResponse({'code':'encerramento_recusado','operation_id':str(operation_id),
                             'erro':str(exc)},status=409)
    except DatabaseError:
        return JsonResponse({'erro':'Resultado do encerramento indeterminado. Consulte o servidor.'},status=503)
    return JsonResponse({'lookup':'encontrada','closure':result})


@require_GET
@never_cache
@authorized
def sale_closure_result(request, operation_id):
    try:
        op = checked_original(operation_id,request.GET,request.user,environment_id(request))
        closure = EncerramentoVendaOffline.objects.select_related('original').filter(original=op).first()
        return JsonResponse({'lookup':'encontrada' if closure else 'nao_encontrada',
                             'operation_id':str(op.operation_id),'hash':op.payload_hash,
                             'closure':closure_result(closure) if closure else None})
    except (ValueError,TypeError,ValidationError):
        return JsonResponse({'erro':'Consulta de encerramento incompatível.'},status=409)
    except DatabaseError:
        return JsonResponse({'erro':'Consulta indisponível. Estado preservado.'},status=503)


@require_GET
@never_cache
def online_sale_result(request, operation_id):
    if request.headers.get("X-Local-Sales") == "1":
        from .local_sales import lookup
        return lookup(request, operation_id)
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Autentique-se para consultar a venda."}, status=401)
    if request.GET.get("type") != "criar_venda":
        return JsonResponse({"erro": "Consulta exclusiva de vendas."}, status=400)
    return _operation_result(request, operation_id, online=True)


@require_POST
@never_cache
def sale_cost_preflight(request):
    from .sale_costs import inspect_costs
    if not getattr(request, 'local_sales_owner', None):
        if not request.user.is_authenticated:
            return JsonResponse({'erro': 'Entre no sistema para conferir os custos.'}, status=401)
        if not request.user.has_perm('estoque.view_produto'):
            return JsonResponse({'erro': 'Sem permissão para consultar produtos.'}, status=403)
    if len(request.body) > 100000:
        return JsonResponse({'erro': 'Confira os produtos da venda.'}, status=413)
    try:
        items = inspect_costs(json.loads(request.body).get('itens'))
    except (ValueError, TypeError, AttributeError, ValidationError):
        return JsonResponse({'erro': 'Não foi possível conferir os custos. Revise os produtos e preços.'}, status=400)
    return JsonResponse({'itens': items, 'referencia': 'atual'})


sale_log = logging.getLogger("django.vendas.online")
SALE_DECISIONS = {"retry", "delivered", "close"}


def _decision_scope(request, operation_id, device, digest, decision):
    return [str(operation_id), str(request.user.pk), environment_id(request), device, digest, decision]


def _online_decision(request, command, closing):
    """A confirmação é externa ao comando imutável e não serve para outro envio."""
    from django.core import signing
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    from zoneinfo import ZoneInfo

    action = request.headers.get("X-Sale-Decision")
    if action:
        if action not in SALE_DECISIONS or closing != (action == "close"):
            return {"lookup_only": True}
        scope = _decision_scope(request, command["operation_id"], command["device_id"],
                                command_hash(command), action)
        try:
            verified = signing.loads(request.headers.get("X-Sale-Confirmation", ""),
                                     salt="vendas.decisao.v1", max_age=30)
        except signing.BadSignature:
            return {"lookup_only": True}
        if verified != scope:
            return {"lookup_only": True}
        return {"delivered": True} if action == "delivered" else {}
    created = parse_datetime(command["created_at"])
    now = timezone.now()
    belem = ZoneInfo("America/Belem")
    if (not 0 <= (now - created).total_seconds() < 15
            or created.astimezone(belem).date() != now.astimezone(belem).date()):
        return {"lookup_only": True}
    return {}


@require_POST
@never_cache
def online_sale(request):
    if getattr(settings, "OFFLINE_SUSPENDED", False) and request.headers.get("X-Online-Only") != "1":
        return JsonResponse({"erro": "Reabra Vendas para usar o modo exclusivamente online.", "code": "offline_suspenso"}, status=503)
    if request.headers.get("X-Local-Sales") == "1":
        from .local_sales import submit
        return submit(request)
    # Same authenticated actor as the ordinary sale; no pilot permission added.
    if not request.user.is_authenticated:
        return JsonResponse({"erro": "Autentique-se para gravar a venda."}, status=401)
    from .services import InvalidSalePayload
    online = request.headers.get("X-Online-Only") == "1"
    if len(request.body) > 20100:
        sale_log.warning("venda_online etapa=tamanho http=413")
        return JsonResponse({"erro": "Venda muito grande. Revise a quantidade de itens."}, status=413)
    stop = None
    op_id = None
    try:
        raw = json.loads(request.body)
        closing = online and isinstance(raw, dict) and set(raw) == {"encerrar_sem_gravar"}
        if closing:
            raw = raw["encerrar_sem_gravar"]
            stop = ("encerrada_sem_venda", "Tentativa encerrada sem gravar venda.")
        elif len(request.body) > 20000:
            return JsonResponse({"erro": "Venda muito grande. Revise os itens."}, status=413)
        if isinstance(raw, dict) and "operation_id" in raw:
            op_id = UUID(str(raw["operation_id"]))
        try:
            command = validate_command(raw, request.user, environment_id(request))
        except InvalidSalePayload as exc:
            if not online:
                raise
            command = {k: v for k, v in raw.items() if k != "payload_hash"}
            stop = stop or ("dados_invalidos", exc.messages[0])
        if (command["type"] != "criar_venda" or not isinstance(command["payload"], dict)
                or "revisao" in command["payload"]):
            raise ValidationError("Somente nova venda comum.")
    except (ValueError, TypeError, ValidationError, OverflowError, UnicodeError) as exc:
        sale_log.warning("venda_online id=%s etapa=validacao http=400 motivo=%s", op_id,
                         exc.messages[0] if isinstance(exc, ValidationError) else type(exc).__name__)
        return JsonResponse({"erro": "Identificação ou conteúdo inválido. Confira a sessão e os dados."}, status=400)
    try:
        options = _online_decision(request, command, closing) if op_id else {}
        if stop:
            options["sale_stop"] = stop
        receipt, status = process_operation(command, request.user, **options)
        sale_log.info("venda_online id=%s etapa=%s http=%s resultado=%s", op_id,
                      "encerramento" if closing else "gravar", status, receipt.get("code", receipt.get("status")))
        return JsonResponse(_sale_response(request, command, receipt), status=status)
    except Exception as exc:
        sale_log.error("venda_online id=%s etapa=processamento erro=%s", op_id, type(exc).__name__)
        raise


def _sale_response(request, command, receipt):
    result = {"receipt": receipt, "sucesso": receipt.get("status") == "confirmada"}
    if result["sucesso"]:
        from django.urls import reverse
        from estoque.models import Venda
        from estoque.views import _separacao_venda_payload, _produtos_estoque_atualizados_payload
        sale = Venda.objects.get(pk=receipt["record_id"])
        result.update(venda_id=sale.pk, visualizar_url=reverse("estoque:venda_detalhe", args=[sale.pk]),
                      mensagem=f"Venda #{sale.pk} gravada com sucesso." + (
                          " Mercadoria já entregue." if receipt.get("ja_entregue") else ""),
                      separacao=_separacao_venda_payload(sale, request),
                      produtos_estoque_atualizados=_produtos_estoque_atualizados_payload(
                          [int(item["produto_id"]) for item in command["payload"]["itens"]]))
    else:
        result["mensagem"] = receipt.get("erro", "Venda nao confirmada.")
    return result


def _operation_result(request, operation_id, *, online=False):
    """Read only: absence is not permission to change the original command."""
    expected = request.GET
    # Schema-independent guard: also backportable before the additive migration.
    if expected.get("type") == "venda_local":
        return JsonResponse({"lookup": "incompativel", "code": "modalidade_incompativel",
                             "erro": "Consulta local exige autorizacao propria."}, status=409)
    if (expected.get("actor_id") != str(request.user.pk)
            or expected.get("environment_id") != environment_id(request)):
        return JsonResponse({"lookup": "incompativel", "code": "identidade_divergente",
                             "erro": "Usuario/ambiente da consulta incompatível."}, status=409)
    try:
        operation = OperacaoSincronizacao.objects.filter(operation_id=operation_id).first()
    except DatabaseError:
        return JsonResponse({"lookup": "indeterminada", "erro": "Consulta temporariamente indisponível. Operação preservada."}, status=503)
    recovery = online and expected.get("recuperar") == "1"
    if recovery:
        from django.utils import timezone
        failure = expected.get("falha")
        if failure not in {"retomada", "timeout", "sem_resposta", "http_200", "http_400", "http_401",
                           "http_403", "http_409", "http_413", "http_429", "http_500", "http_502", "http_503", "http_504"}:
            failure = "outro"
        sale_log.info("venda_online id=%s etapa=consulta localizado=%s origem=%s",
                      operation_id, operation is not None, failure)
    if operation is None:
        extra = {"server_time": timezone.now().isoformat()} if recovery else {}
        decision = expected.get("decisao")
        if recovery and decision in SALE_DECISIONS:
            from django.core import signing
            scope = _decision_scope(request, operation_id, expected.get("device_id"), expected.get("hash"), decision)
            extra["confirmacao"] = signing.dumps(scope, salt="vendas.decisao.v1")
        return JsonResponse({"lookup": "nao_encontrada", "operation_id": str(operation_id), **extra,
                             "hash": expected.get("hash")})
    compatible = (operation.origin == "authenticated" and operation.actor_id == request.user.pk
                  and operation.environment_id == environment_id(request)
                  and operation.type == expected.get("type")
                  and str(operation.device_id) == expected.get("device_id")
                  and operation.payload_hash == expected.get("hash")
                  and command_hash(operation.comando) == operation.payload_hash)
    if not compatible:
        # Do not expose another actor's receipt, sale ID or commercial contents.
        return JsonResponse({"lookup": "incompativel", "code": "uuid_comando_divergente",
                             "erro": "UUID encontrado com identidade ou comando divergente. Revisão técnica necessária."}, status=409)
    receipt = operation.resultado
    if (operation.status not in {"confirmada", "conflito"}
            or not isinstance(receipt, dict)
            or receipt.get("status") != operation.status
            or receipt.get("operation_id") != str(operation.operation_id)
            or receipt.get("hash") != operation.payload_hash):
        return JsonResponse({"lookup": "indeterminada", "erro": "Operação sem resultado definitivo."}, status=503)
    try:
        chain = revision_chain(operation)
        closure = EncerramentoVendaOffline.objects.select_related('original').filter(original=operation).first()
    except (DatabaseError, ValidationError):
        return JsonResponse({"lookup": "indeterminada", "erro": "Vinculo de revisao indisponível."}, status=503)
    extra = _sale_response(request, operation.comando, receipt) if recovery else {}
    return JsonResponse({**extra, "lookup": "encontrada", "operation_id": str(operation.operation_id),
                         "hash": operation.payload_hash, "actor_id": str(operation.actor_id),
                         "environment_id": operation.environment_id, "type": operation.type,
                         "device_id": str(operation.device_id), "receipt": receipt, "revisions": chain,
                         "closure": closure_result(closure) if closure else None})


@require_GET
@authorized
def commercial_snapshot(request):
    if not request.user.has_perms(["estoque.view_cliente", "estoque.view_produto"]):
        return JsonResponse({"erro": "Sem permissão para consultar o catálogo comercial."}, status=403)
    device_id = request.GET.get("device_id")
    if device_id is not None:
        try:
            if str(UUID(device_id)) != device_id:
                raise ValueError
        except ValueError:
            return JsonResponse({"erro": "Device inválido."}, status=400)
    response = JsonResponse(build_commercial_snapshot(request.user, environment_id(request), device_id))
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
@never_cache
def shell(request):
    if getattr(settings, "OFFLINE_SUSPENDED", False):
        return HttpResponse("Modo offline suspenso. Operações anteriores preservadas. Reabra o sistema online.", status=503)
    from django.template import engines
    # Resolve navigation routes without request/context processors or user data
    # in this shared offline shell.
    template = engines['django'].from_string((settings.BASE_DIR / "static/offline/pilot.html").read_text(encoding='utf-8'))
    return HttpResponse(template.render({}), content_type="text/html; charset=utf-8")


@require_GET
@never_cache
def service_worker(request):
    policy = "self.OFFLINE_SUSPENDED = " + ("true" if getattr(settings, "OFFLINE_SUSPENDED", False) else "false") + ";\n"
    response = HttpResponse(policy.encode() + (settings.BASE_DIR / "static/offline/service-worker.js").read_bytes(), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response

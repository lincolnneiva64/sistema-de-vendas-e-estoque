"""Comprovante idempotente exclusivo da tela Receber do cliente."""
import hashlib
import json
from uuid import UUID

from django.db import transaction
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from offline.models import OperacaoSincronizacao
from offline.views import environment_id


TIPO = "recebimento_cliente.online"


def escopo(request, cliente_id):
    if not request.user.is_authenticated or not request.user.is_active:
        return ""
    return salted_hmac(TIPO, json.dumps([environment_id(request), request.user.pk, cliente_id]),
                       algorithm="sha256").hexdigest()


def processar(request, cliente_id, gravar):
    # A consulta passa pelo mesmo middleware de escrita, sessão e CSRF da baixa.
    acao = request.headers.get("X-Recebimento")
    chave = escopo(request, cliente_id)
    if not chave or not constant_time_compare(chave, request.POST.get("escopo_online", "")):
        return JsonResponse({"estado": "identidade"}, status=403)
    try:
        identificador = UUID(request.POST.get("operacao_online", ""))
    except ValueError:
        return JsonResponse({"estado": "invalida"}, status=400)
    if (identificador.version != 4 or acao not in {"consultar", "gravar"}
            or len(request.POST.getlist("operacao_online")) != 1 or request.FILES):
        return JsonResponse({"estado": "invalida"}, status=400)

    ambiente = environment_id(request)
    dados = {k: v for k, v in request.POST.lists()
             if k not in {"csrfmiddlewaretoken", "escopo_online", "operacao_online"}}
    comando = {"cliente": cliente_id, "campos": dados, "consulta": dict(request.GET.lists())}
    resumo = hashlib.sha256(json.dumps(comando, sort_keys=True).encode()).hexdigest()
    contexto = {"operacao": str(identificador), "escopo": chave}

    def resposta(registro):
        if (registro.type != TIPO or registro.origin != "authenticated"
                or registro.actor_id != request.user.pk or registro.environment_id != ambiente
                or registro.payload_hash != resumo or registro.comando != comando):
            return JsonResponse({"estado": "divergente"}, status=409)
        resultado = registro.resultado
        if registro.status == "confirmada" and resultado.get("record_id"):
            numero = resultado["record_id"]
            url = reverse("estoque:receber_cliente_confirmado", args=[cliente_id, numero])
            return JsonResponse(dict(contexto, estado="confirmada", recibo=numero, url=url))
        if registro.status == "recusada":
            return JsonResponse(dict(contexto, estado="recusada", aviso=resultado["aviso"]))
        return JsonResponse({"estado": "indeterminada"}, status=503)

    if acao == "consultar":
        registro = OperacaoSincronizacao.objects.filter(operation_id=identificador).first()
        if registro is None:
            return JsonResponse(dict(contexto, estado="ausente"))
        return resposta(registro)

    # UNIQUE arbitra duas requisições concorrentes. Nenhuma reserva fica
    # visível antes do commit conjunto de baixa, Pix, crédito e comprovante.
    with transaction.atomic():
        registro, novo = OperacaoSincronizacao.objects.get_or_create(
            operation_id=identificador,
            defaults=dict(type=TIPO, device_id=identificador, aggregate_id=str(cliente_id),
                          schema_version=1, actor=request.user, environment_id=ambiente,
                          comando=comando, payload=dados, payload_hash=resumo, status="enviando"),
        )
        if novo:
            numero, aviso = gravar(request, cliente_id, protegido=True)
            registro.status = "confirmada" if numero else "recusada"
            registro.resultado = {"record_id": numero, "aviso": aviso}
            registro.concluido_em = timezone.now()
            registro.save(update_fields=["status", "resultado", "concluido_em"])
        return resposta(registro)

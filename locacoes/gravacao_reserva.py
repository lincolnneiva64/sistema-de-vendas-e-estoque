"""Protocolo online das reservas. Nenhum dado do formulário vai para o recibo."""
import base64
import hashlib
import json
import logging
import re
import time
from uuid import UUID

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.debug import sensitive_post_parameters

from offline.views import _decision_scope, environment_id
from .models import OperacaoReserva

logger = logging.getLogger(__name__)
SALT = 'locacoes.reserva.repetir.v1'


def contexto(request, locacao=None):
    # Estável entre logins, distinto por origem, instalação e conta (inclusive recriada).
    identidade = json.dumps([environment_id(request), request.get_host().lower(),
                             request.user.pk, str(request.user.date_joined)])
    ambito = hashlib.sha256(identidade.encode()).hexdigest()
    return {'ambito': ambito, 'alvo': locacao.pk if locacao else 0,
            'versao': locacao.atualizado_em.isoformat() if locacao else ''}


def resposta(status=200, **dados):
    r = JsonResponse(dados, status=status)
    r['Cache-Control'] = 'private, no-store'
    return r


def resultado(op, erros=None):
    dados = dict(uuid=str(op.uuid), hash=op.digest, ambito=op.ambito, alvo=op.alvo,
                 dispositivo=str(op.dispositivo), estado=op.estado)
    if op.estado == 'confirmada':
        if op.pagamento:
            destino = reverse('locacoes:recibo_pagamento', args=[op.pagamento])
        elif op.alvo:
            destino = reverse('locacoes:lista')
        else:
            destino = reverse('locacoes:detalhe', args=[op.reserva])
        dados.update(reserva=op.reserva, pagamento=op.pagamento, destino=destino)
    elif erros:
        dados['erros'] = erros
    return resposta(**dados)


@sensitive_post_parameters()
def processar(request, alvo, executar):
    acao = request.headers.get('X-Reserva')
    ambito = contexto(request)['ambito']
    post = request.POST
    if not acao:
        return resposta(409, erro='Formulário antigo. Preserve os dados e reabra a reserva.')
    if post.get('ambito') != ambito:
        return resposta(403, erro='Entre novamente com a conta original.')
    if acao == 'identidade':
        return resposta(ambito=ambito)
    if acao == 'chave':
        # Só no POST autenticado com CSRF. Não colocar chave no HTML, cookie ou storage.
        key = salted_hmac('locacoes.rascunho.aes.v1', ambito, algorithm='sha256').digest()
        return resposta(ambito=ambito, chave=base64.b64encode(key).decode())
    try:
        uid, dispositivo = UUID(post['uuid']), UUID(post['dispositivo'])
        digest = post['hash']
        if not re.fullmatch('[a-f0-9]{64}', digest) or uid.version != 4 or dispositivo.version != 4:
            raise ValueError
        if acao == 'gravar':
            raw = post['comando']
            if hashlib.sha256(raw.encode()).hexdigest() != digest:
                raise ValueError
            comando = json.loads(raw)
            campos = comando['campos']
            if (not isinstance(campos, dict) or not all(isinstance(v, str) for v in campos.values())
                    or not isinstance(comando['versao'], str) or type(comando['criado']) is not int):
                raise ValueError
        elif acao not in ('consultar', 'encerrar'):
            raise ValueError
    except (KeyError, ValueError, TypeError):
        return resposta(400, erro='Identificação da reserva inválida.')

    identidade = dict(dispositivo=dispositivo, usuario_id=request.user.pk, ambito=ambito,
                      alvo=alvo, digest=digest)
    escopo = _decision_scope(request, uid, str(dispositivo), digest, 'repetir') + [ambito, alvo]
    try:
        with transaction.atomic():
            if acao == 'consultar':
                op = OperacaoReserva.objects.filter(uuid=uid).first()
                if op is None:
                    # Ausência não é rejeição. Só uma decisão explícita pode reenviar.
                    return resposta(estado='incerta', uuid=str(uid), hash=digest, alvo=alvo,
                                    dispositivo=str(dispositivo), ambito=ambito,
                                    autorizacao=signing.dumps(escopo, salt=SALT))
                criada = False
            else:
                # A mesma PK arbitra criação, repetição e encerramento tardio.
                op, criada = OperacaoReserva.objects.get_or_create(
                    uuid=uid, defaults={**identidade, 'estado': 'encerrada'})
            if any(getattr(op, k) != v for k, v in identidade.items()):
                return resposta(409, erro='Identidade ou conteúdo divergente. Confira a tentativa original.')
            if not criada or acao == 'encerrar':
                return resultado(op)

            agora = time.time()
            criado = comando['criado'] / 1000
            if post.get("autorizacao") or not (0 <= agora - criado < 15 and
                    timezone.localdate() == timezone.localdate(timezone.now() - timezone.timedelta(seconds=agora-criado))):
                try:
                    if signing.loads(post.get('autorizacao', ''), salt=SALT, max_age=30) != escopo:
                        raise signing.BadSignature()
                except signing.BadSignature:
                    transaction.set_rollback(True)
                    return resposta(409, erro='Confira os dados e confirme o reenvio.')
            erros = None
            try:
                with transaction.atomic():
                    op.reserva, op.pagamento = executar(campos, comando['versao'])
                    op.estado = 'confirmada'
            except ValidationError as exc:
                op.estado = 'recusada'
                erros = exc.message_dict if hasattr(exc, 'message_dict') else {'__all__': exc.messages}
            op.save(update_fields=['estado', 'reserva', 'pagamento'])
        logger.info('reserva uuid=%s estado=%s', uid, op.estado)
        return resultado(op, erros)
    except Exception as exc:
        # Uma exceção no COMMIT não permite afirmar que houve rollback.
        logger.error('reserva uuid=%s resultado_incerto tipo=%s', uid, type(exc).__name__)
        return resposta(503, erro='Gravação não confirmada. Consulte a tentativa original.')

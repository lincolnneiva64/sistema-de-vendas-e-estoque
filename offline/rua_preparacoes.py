"""Resultados privados e temporários; não contém fila nem gravações comerciais."""
import hashlib
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.http import FileResponse, JsonResponse

TTL = 15 * 60
MAX_RESULTS = 2
logger = logging.getLogger('offline.rua')


class Tentativa:
    def __init__(self, request, device):
        from .views import environment_id
        database = settings.DATABASES['default']
        namespace = json.dumps([str(settings.BASE_DIR), settings.SECRET_KEY,
                               database.get('HOST'), database.get('PORT'), str(database.get('NAME'))])
        token = hashlib.sha256(namespace.encode()).hexdigest()[:24]
        self.root = Path(getattr(settings, 'MODO_RUA_PREPARACOES_DIR',
                                 Path(tempfile.gettempdir()) / ('modo-rua-preparacoes-' + token)))
        self.id = request.rua_tentativa
        identity = [str(request.user.pk), environment_id(request),
                    request.build_absolute_uri('/'), str(device), request.GET.get('paginas', ''),
                    '*' if request.user.is_superuser else sorted(request.user.get_all_permissions())]
        if request.GET.get('incremental') == '1':
            from .rua_incremental import scope, commercial_day
            identity.extend(['incremental-2', scope(request), commercial_day(),
                             hashlib.sha256(request.body).hexdigest()])
        self.owner = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        self.meta = self.root / (self.id + '.json')
        self.body = self.root / (self.id + '.bin')

    def read(self):
        try:
            return json.loads(self.meta.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return None

    def write(self, state, destination=None):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination = destination or self.meta
        temporary = self.root / (self.id + '.' + uuid4().hex + '.part')
        try:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as file:
                json.dump(state, file)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    def answer(self, *, running=False, interrupted=False):
        state = self.read()
        if state is None:
            return None
        if state['owner'] != self.owner:
            return JsonResponse({'code': 'preparacao_indisponivel',
                                 'erro': 'Esta tentativa pertence a outro usuário, dispositivo ou contexto.'}, status=403)
        if time.time() - state['created'] > TTL or state['state'] == 'failed':
            return self.unavailable()
        if state['state'] == 'ready':
            try:
                file = self.body.open('rb')
            except FileNotFoundError:
                return self.unavailable()
            if os.fstat(file.fileno()).st_size != state['bytes']:
                file.close()
                return self.unavailable()
            response = FileResponse(file, content_type='application/json')
            response['X-Carga-SHA256'] = state['sha256']
            response['X-Modo-Rua-Tentativa'] = self.id
            response['Cache-Control'] = 'private, no-store'
            return response
        if interrupted:
            # Quem possui o advisory lock sabe que não há preparação anterior
            # executando. Um processo interrompido não pode deixar 202 eterno.
            self.fail()
            return self.unavailable()
        if running:
            logger.info('modo_rua_requisicao tentativa=%s evento=acompanhando status=202', self.id)
            response = JsonResponse({'status': 'preparando', 'tentativa': self.id}, status=202)
            response['Retry-After'] = '10'
            return response
        return None

    def unavailable(self):
        return JsonResponse({'code': 'preparacao_indisponivel',
                             'erro': 'Esta preparação não está mais disponível. A carga local foi preservada. Tente carregar novamente.'}, status=409)

    def begin(self):
        self.write({'owner': self.owner, 'created': time.time(), 'state': 'running'})

    def fail(self):
        state = self.read()
        if state:
            self.write({**state, 'state': 'failed'})

    def complete(self, response):
        if response.status_code != 200 or not response.has_header('X-Carga-SHA256'):
            self.fail()
            return
        temporary = self.root / (self.id + '.' + uuid4().hex + '.part')
        try:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as file:
                file.write(response.content)
            os.replace(temporary, self.body)
            self.write({**self.read(), 'state': 'ready', 'bytes': len(response.content),
                        'sha256': response['X-Carga-SHA256']})
        finally:
            temporary.unlink(missing_ok=True)
        self.cleanup()

    def cleanup(self):
        # Executado sob o bloqueio global, nunca por uma consulta concorrente.
        records = []
        for path in self.root.glob('*.json'):
            state = json.loads(path.read_text(encoding='utf-8'))
            records.append((state['created'], path, state))
        ready = sorted((r for r in records if r[2]['state'] == 'ready'), reverse=True)
        discard = {r[1] for r in ready[MAX_RESULTS:]}
        for created, path, state in records:
            expired = time.time() - created > TTL
            if expired or path in discard:
                try:
                    path.with_suffix('.bin').unlink(missing_ok=True)
                except PermissionError:
                    # Windows não remove um arquivo ainda em transmissão.
                    # A próxima preparação tenta novamente; não falhar a nova.
                    logger.info('modo_rua_preparacao limpeza_adiada arquivo_em_uso')
                    continue
                if expired:
                    path.unlink(missing_ok=True)
                else:
                    # Tombstone impede que uma repetição gere outra fotografia.
                    self.write({**state, 'state': 'failed'}, path)

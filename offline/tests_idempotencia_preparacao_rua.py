"""Repetição real da preparação: somente PostgreSQL e perfis descartáveis."""
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import skipUnless
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.http import HttpResponse
from django.test import LiveServerTestCase, TransactionTestCase, override_settings

from . import rua, tests_modo_rua as prev
from .browser_support import Chrome
from .models import OperacaoSincronizacao
from .rua_preparacoes import Tentativa, TTL


class CacheFixture(prev.Fixtures):
    def setUp(self):
        super().setUp()
        self.folder = self.enterContext(TemporaryDirectory(prefix='rua-idempotencia-'))
        self.enterContext(override_settings(MODO_RUA_PREPARACOES_DIR=self.folder))
        self.device, self.attempt = str(uuid4()), str(uuid4())

    @staticmethod
    def prepared(*args):
        response = HttpResponse(b'{"snapshot":"mesma fotografia"}', content_type='application/json')
        response['X-Carga-SHA256'] = hashlib.sha256(response.content).hexdigest()
        return response


@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class RepeticaoHTTPTests(CacheFixture, LiveServerTestCase):
    def test_dois_posts_mesma_tentativa_um_processamento_recuperacao_e_outra_recusada(self):
        identity = self.client.get('/api/offline/session/?csrf=1').json()
        cookies = '; '.join(k + '=' + v.value for k, v in self.client.cookies.items())
        entered, release = Event(), Event()

        def prepare(*args):
            entered.set()
            if not release.wait(15):
                raise RuntimeError('Teste não liberou a preparação')
            return self.prepared()

        def post(attempt):
            request = Request(self.live_server_url + '/api/modo-rua/carga/?device_id=' + self.device,
                              data=b'', method='POST', headers={'Cookie': cookies,
                              'X-CSRFToken': identity['csrf_token'], 'X-Modo-Rua-Tentativa': attempt})
            with urlopen(request, timeout=20) as response:
                return response.status, dict(response.headers), response.read()

        with patch('offline.rua._snapshot', side_effect=prepare) as build, ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(post, self.attempt)
            try:
                self.assertTrue(entered.wait(5))
                duplicate = post(self.attempt)
                self.assertEqual(duplicate[0], 202)
                self.assertIn(self.attempt.encode(), duplicate[2])
                self.assertEqual(build.call_count, 1)
                with self.assertRaises(HTTPError) as error:
                    post(str(uuid4()))
                self.assertEqual(error.exception.code, 429)
                with urlopen(self.live_server_url + '/api/offline/health/?conectividade=1') as health:
                    self.assertEqual(health.status, 200)
            finally:
                release.set()
            original = first.result()
            recovered = post(self.attempt)
            self.assertEqual((original[0], recovered[0]), (200, 200))
            self.assertEqual(original[2], recovered[2])
            self.assertEqual(recovered[1]['X-Carga-SHA256'], hashlib.sha256(original[2]).hexdigest())
            self.assertEqual(build.call_count, 1)
        self.assertFalse(rua._carga_em_preparacao.locked())
        self.assertEqual(OperacaoSincronizacao.objects.count(), 0)


@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ResultadoTests(CacheFixture, TransactionTestCase):
    def post(self, attempt=None, device=None):
        return self.client.post('/api/modo-rua/carga/?device_id=' + (device or self.device),
                                HTTP_X_MODO_RUA_TENTATIVA=attempt or self.attempt)

    def test_resultado_em_arquivo_isolamento_expiracao_e_retencao_limitada(self):
        with patch('offline.rua._snapshot', side_effect=self.prepared) as build:
            original = self.post()
            self.assertEqual(original.status_code, 200)
            replay = self.post()
            self.assertTrue(replay.streaming)
            self.assertLessEqual(replay.block_size, 64 * 1024)
            self.assertEqual(b''.join(replay.streaming_content), original.content)
            replay.close()
            self.assertEqual(build.call_count, 1)
            self.assertEqual(self.post(device=str(uuid4())).status_code, 403)
            other = get_user_model().objects.create_superuser('outro-preparo', password='fixture')
            self.client.force_login(other)
            self.assertEqual(self.post().status_code, 403)
            self.client.force_login(self.user)
            with patch('offline.rua_preparacoes.time.time', return_value=time.time() + TTL + 1):
                self.assertEqual(self.post().status_code, 409)
            for _ in range(2):
                self.assertEqual(self.post(attempt=str(uuid4())).status_code, 200)
            self.assertEqual(len(list(Path(self.folder).glob('*.bin'))), 2)
            self.assertEqual(self.post().status_code, 409)
            self.assertEqual(build.call_count, 3)

    def test_falha_e_interrupcao_nao_reexecutam_mesma_tentativa(self):
        with patch('offline.rua._snapshot', side_effect=RuntimeError('Interrupção isolada')):
            with self.assertRaises(RuntimeError):
                self.post()
        with patch('offline.rua._snapshot', side_effect=self.prepared) as build:
            self.assertEqual(self.post().status_code, 409)
            self.assertEqual(build.call_count, 0)
            self.assertEqual(self.post(attempt=str(uuid4())).status_code, 200)
        # Simula processo encerrado depois de reservar a tentativa.
        from django.test import RequestFactory
        self.attempt = str(uuid4())
        request = RequestFactory().post('/api/modo-rua/carga/?device_id=' + self.device)
        request.user, request.rua_tentativa = self.user, self.attempt
        Tentativa(request, self.device).begin()
        with patch('offline.rua._snapshot') as build:
            self.assertEqual(self.post().status_code, 409)
            build.assert_not_called()
        self.assertFalse(rua._carga_em_preparacao.locked())


@skipUnless(Path(prev.CHROME).is_file(), 'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class RecuperacaoBrowserTests(CacheFixture, StaticLiveServerTestCase):
    open = prev.ModoRuaBrowserTests.open
    loaded = prev.ModoRuaBrowserTests.loaded

    def test_espera_429_dois_usuarios_acima_de_um_minuto_sem_duplicar(self):
        from django.db import connections
        from django.test import Client
        other = Client()
        other.force_login(get_user_model().objects.create_superuser('outro_rua',password='teste'))
        started = Event()
        original = rua._snapshot
        prepared = []

        def hold(request, device):
            prepared.append((request.user.pk,request.rua_tentativa))
            if len(prepared)==1:
                started.set()
                time.sleep(62)
            return original(request,device)

        def first():
            try:
                return other.post('/api/modo-rua/carga/?paginas=blocos1&incremental=1&device_id='+self.device,
                                  HTTP_X_MODO_RUA_TENTATIVA=self.attempt).status_code
            finally:
                connections.close_all()

        with TemporaryDirectory(prefix='rua-fila-') as profile, patch.object(rua,'_snapshot',side_effect=hold):
            chrome=Chrome(prev.CHROME,profile).start()
            try:
                tab=self.open(chrome)
                tab.socket.settimeout(150)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    job=pool.submit(first)
                    self.assertTrue(started.wait(15))
                    result=tab.evaluate("""(async()=>{
                        const m=await import('/static/offline/rua-store.js'),repo=await m.repository();
                        const original=window.fetch,calls=[];
                        window.fetch=async(u,o)=>{
                            const r=await original(u,o);
                            if(String(u).startsWith('/api/modo-rua/carga/'))
                                calls.push([r.status,o.headers['X-Modo-Rua-Tentativa'],performance.now()]);
                            return r;
                        };
                        const record=await m.load(repo,document.body.dataset.ruaActor,()=>{});
                        return [calls,record.data.carga_id===(await m.current(repo)).data.carga_id];
                    })()""")
                    self.assertEqual(job.result(),200)
                calls,active=result
                self.assertTrue(active)
                self.assertEqual(calls[-1][0],200)
                self.assertTrue(all(c[0]==429 for c in calls[:-1]))
                self.assertGreater(calls[-1][2]-calls[0][2],60000)
                self.assertEqual(len({c[1] for c in calls}),1)
                self.assertEqual(len(prepared),2)
                self.assertNotEqual(prepared[0][0],prepared[1][0])
                self.assertEqual(prepared[1][1],calls[0][1])
            finally:
                chrome.stop()

    def test_post_repetido_acompanha_original_ate_ativacao(self):
        original = rua._snapshot

        def prepare(*args):
            time.sleep(1)
            return original(*args)

        with TemporaryDirectory(prefix='rua-post-repetido-') as profile, patch('offline.rua._snapshot', side_effect=prepare) as build:
            chrome = Chrome(prev.CHROME, profile).start()
            try:
                tab = self.open(chrome)
                tab.evaluate('''window.savedFetch=fetch;window.attempts=[];window.injected=false;
                    window.fetch=async(u,o)=>{if(String(u).startsWith('/api/modo-rua/carga/')){
                        attempts.push(o.headers['X-Modo-Rua-Tentativa']);sessionStorage.setItem('fixture:tentativas',JSON.stringify(attempts));
                        if(!injected){injected=true;const original=savedFetch(u,o);
                            await new Promise(r=>setTimeout(r,200));const repeated=await savedFetch(u,o);
                            sessionStorage.setItem('fixture:repetida-status',String(repeated.status));await (await original).arrayBuffer();return repeated;}
                    }return savedFetch(u,o)};true''')
                self.loaded(tab)
                self.assertEqual(build.call_count, 1)
                self.assertEqual(tab.evaluate('sessionStorage.getItem("fixture:repetida-status")'), '202')
                attempts = tab.evaluate('JSON.parse(sessionStorage.getItem("fixture:tentativas"))')
                self.assertEqual(len(attempts), 2)
                self.assertEqual(len(set(attempts)), 1)
                # loaded navega para a gestão; persistência é verificada no IndexedDB.
                result = tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository();
                    return {active:!!await s.current(r),pending:(await r.all('operations')).filter(s.isPending).length,
                        attempts:(await r.all('metadata')).filter(x=>x.key.startsWith('modo-rua:preparacao:')).length};})()''')
                self.assertEqual(result, {'active': True, 'pending': 0, 'attempts': 0})
            finally:
                chrome.stop()

    def test_resposta_perdida_reabertura_recupera_mesmo_resultado(self):
        with TemporaryDirectory(prefix='rua-preparo-perdido-') as profile, patch('offline.rua._snapshot', wraps=rua._snapshot) as build:
            chrome = Chrome(prev.CHROME, profile).start()
            try:
                tab = self.open(chrome)
                tab.evaluate('''window.savedFetch=fetch;window.fetch=async(u,o)=>{const r=await savedFetch(u,o);
                    if(String(u).startsWith('/api/modo-rua/carga/')){await r.arrayBuffer();throw new TypeError('Resposta perdida');}return r;};
                    document.getElementById('rua-load').click();true''')
                tab.wait('document.getElementById("rua-status")?.textContent.includes("tentativa foi preservada") && document.getElementById("rua-load")?.disabled===false')
                self.assertEqual(build.call_count, 1)
                chrome.stop()
                chrome = Chrome(prev.CHROME, profile).start()
                tab = self.open(chrome)
                self.loaded(tab)
                self.assertEqual(build.call_count, 1)
                self.assertTrue(tab.evaluate('document.getElementById("rua-load").disabled'))
            finally:
                chrome.stop()

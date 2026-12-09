"""Build real de estáticos e ciclo offline em PostgreSQL descartável."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command
from django.test import LiveServerTestCase, SimpleTestCase, override_settings

from . import tests_modo_rua as prev
from . import tests_descarga_rua as descarga
from .browser_support import Chrome
from .rua_recursos import arquivo


class CaminhosTests(SimpleTestCase):
    def test_rejeita_escape_e_recurso_ausente(self):
        for url in ('/static/../manage.py', '/static/%2e%2e/manage.py',
                    '/static/a\\manage.py', '/static/%00', '/fora/arquivo.js'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                arquivo(url)
        with override_settings(DEBUG=False, STATIC_ROOT=TemporaryDirectory().name):
            with self.assertRaises(ValueError):
                arquivo('/static/nao-existe.js')

    @override_settings(DEBUG=True)
    def test_desenvolvimento_utiliza_fonte(self):
        self.assertEqual(arquivo('/static/offline/rua-store.js'),
                         (Path(settings.BASE_DIR)/'static/offline/rua-store.js').read_bytes())


@skipUnless(Path(prev.CHROME).is_file(), 'Chrome indisponível')
class ProducaoRuaBrowserTests(descarga.Common, LiveServerTestCase):
    open = prev.ModoRuaBrowserTests.open
    loaded = prev.ModoRuaBrowserTests.loaded
    prepare = descarga.DescargaRuaBrowserTests.prepare

    @classmethod
    def setUpClass(cls):
        cls.collected = TemporaryDirectory(prefix='rua-collectstatic-')
        cls.addClassCleanup(cls.collected.cleanup)
        cls.config = override_settings(
            DEBUG=False, STATIC_ROOT=cls.collected.name,
            STORAGES={**settings.STORAGES, 'staticfiles': {
                'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}},
            WHITENOISE_USE_FINDERS=False, WHITENOISE_AUTOREFRESH=False,
            SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False,
            CSRF_COOKIE_SECURE=False, OFFLINE_SUSPENDED=True,
            PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
            MIDDLEWARE=[*settings.MIDDLEWARE, 'offline.tests_modo_rua.CapturarPedidosRua'])
        cls.config.enable()
        # LIFO: o contexto da classe Django deve encerrar antes deste contexto
        # externo; só depois remover os arquivos. Evita vazar ManifestStorage
        # para a classe seguinte quando os testes são selecionados por método.
        cls.addClassCleanup(cls.config.disable)
        call_command('collectstatic', interactive=False, verbosity=0)
        super().setUpClass()

    def test_hashes_carga_operacao_sem_rede_e_encerramento(self):
        url = staticfiles_storage.url('estoque/home.css')
        self.assertNotEqual(url, '/static/estoque/home.css')
        self.assertEqual(arquivo(url), Path(self.collected.name, url.removeprefix('/static/')).read_bytes())
        with TemporaryDirectory(prefix='rua-producao-browser-') as profile:
            chrome = Chrome(prev.CHROME, profile).start()
            try:
                tab = self.open(chrome)
                self.loaded(tab)
                remote = tab.evaluate('(async()=>{const r=await fetch('+repr(url)+');return {status:r.status,hash:[...new Uint8Array(await crypto.subtle.digest("SHA-256",await r.arrayBuffer()))].map(n=>n.toString(16).padStart(2,"0")).join("")}})()')
                self.assertEqual(remote, {'status':200, 'hash':hashlib.sha256(arquivo(url)).hexdigest()})
                worker = chrome.worker(self.live_server_url+'/service-worker.js')
                for target in (tab, worker):
                    target.call('Network.enable')
                    target.call('Network.emulateNetworkConditions', {'offline':True, 'latency':0, 'downloadThroughput':0, 'uploadThroughput':0})
                for path in ('/', '/entregas/%s/checklist/'%self.rota.pk, '/pedidos/criar/', '/modo-rua/'):
                    tab.call('Page.navigate', {'url':self.live_server_url+path})
                    condition = 'document.getElementById("rua-mode")?.textContent==="Modo Rua carregado"' if path=='/modo-rua/' else '!!window.ModoRua?.ativo'
                    tab.wait('document.readyState==="complete" && location.pathname==='+repr(path)+' && ('+condition+')')
                    self.assertEqual(tab.evaluate('location.pathname'), path)
                self.prepare(tab)
                self.assertEqual(tab.evaluate('(async()=>{const s=await import("/static/offline/rua-store.js");return (await(await s.repository()).all("operations")).filter(s.isPending).length})()'), 4)
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride', {'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                for target in (tab, worker):
                    target.call('Network.emulateNetworkConditions', {'offline':False,'latency':0,'downloadThroughput':-1,'uploadThroughput':-1})
                result = tab.evaluate('(async()=>await(await import("/static/offline/rua-descarga.js")).unload())()')
                self.assertEqual(result['confirmadas'],4,result)
                self.assertTrue(result['encerrado'],result)
                self.assertEqual(result['pendentes'],0,result)
                tab.call('Page.navigate', {'url':self.live_server_url+'/'})
                tab.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua descarregado"')
            finally:
                chrome.stop()

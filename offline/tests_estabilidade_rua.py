"""Conexão da preparação e ciclo operacional; somente fixtures isoladas."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.http import JsonResponse
from django.test import Client, TransactionTestCase, override_settings

from . import tests_modo_rua as prev
from .browser_support import Chrome


@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class PreparacaoSeguraTests(prev.Fixtures, TransactionTestCase):
    def test_post_exige_csrf_autenticacao_e_preserva_get_anterior(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        url = '/api/modo-rua/carga/?device_id=' + str(uuid4())
        with patch('offline.rua._snapshot', return_value=JsonResponse({'ok': True})) as build:
            self.assertEqual(client.post(url).status_code, 403)
            build.assert_not_called()
            identity = client.get('/api/offline/session/?csrf=1').json()
            self.assertEqual(client.post(url, HTTP_X_CSRFTOKEN=identity['csrf_token']).status_code, 200)
            self.assertEqual(client.get(url).status_code, 200)
            self.assertEqual(build.call_count, 2)
        client.logout()
        self.assertEqual(client.get(url).status_code, 401)


@skipUnless(Path(prev.CHROME).is_file(), 'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class EstabilidadeBrowserTests(prev.Fixtures, StaticLiveServerTestCase):
    open = prev.ModoRuaBrowserTests.open
    loaded = prev.ModoRuaBrowserTests.loaded

    def test_carga_direta_sem_repeticao_falha_recuperacao_e_encerramento(self):
        with TemporaryDirectory(prefix='rua-estabilidade-') as profile:
            chrome = Chrome(prev.CHROME, profile).start()
            try:
                tab = self.open(chrome)
                self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-load")).backgroundColor'), 'rgb(21, 128, 61)')
                self.assertTrue(tab.evaluate('document.getElementById("rua-unload").disabled'))
                self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-unload")).backgroundColor'), 'rgb(229, 231, 235)')
                # Registrar o worker antes: o teste também cobre uma aba controlada.
                tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js');await s.workerReady();return true})()''')
                tab.evaluate('window.paginaAnterior=true;true')
                tab.call('Page.reload')
                tab.wait('!window.paginaAnterior && document.readyState==="complete" && !!navigator.serviceWorker.controller && document.getElementById("rua-load")?.disabled===false')
                # Falha de transporte não dispara segunda preparação, não ativa carga.
                tab.evaluate('''window.savedFetch=window.fetch;window.buildCalls=[];
                    window.fetch=(u,o)=>{if(String(u).startsWith('/api/modo-rua/carga/')){
                        buildCalls.push({method:o.method,csrf:!!o.headers['X-CSRFToken']});return Promise.reject(new TypeError('Failed to fetch'));
                    }return savedFetch(u,o)};document.getElementById('rua-load').click();true''')
                try:
                    tab.wait('document.getElementById("rua-status")?.textContent.includes("tentativa foi preservada")')
                except AssertionError:
                    self.fail(str(tab.evaluate('({status:document.getElementById("rua-status")?.textContent,calls:buildCalls,busy:document.getElementById("rua-load")?.getAttribute("aria-busy")})')))
                tab.wait('!document.getElementById("rua-load").disabled')
                self.assertEqual(tab.evaluate('buildCalls'), [{'method': 'POST', 'csrf': True}])
                self.assertTrue(tab.evaluate('!document.getElementById("rua-load").disabled'))
                tab.evaluate('window.fetch=savedFetch;true')
                self.loaded(tab)
                self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-load")).backgroundColor'), 'rgb(229, 231, 235)')
                self.assertEqual(tab.evaluate('document.getElementById("rua-load").textContent'), 'Modo Rua carregado')
                # Uma carga anterior pode conservar o HTML com a versão antiga.
                # O worker atualiza somente as referências do gerenciamento.
                shell = tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository(),a=await r.get('metadata',s.ACTIVE),c=await caches.open(a.cache_name);
                    const old=(await (await c.match('/modo-rua/shell/')).text()).replaceAll('incremental-2','gestao-3');
                    await c.put('/modo-rua/shell/',new Response(old,{headers:{'Content-Type':'text/html; charset=utf-8'}}));
                    const response=await fetch('/modo-rua/');return {local:response.headers.get('X-Modo-Rua'),html:await response.text(),same:(await r.get('metadata',s.ACTIVE)).carga_id===a.carga_id};})()''')
                self.assertEqual(shell['local'], 'local')
                self.assertTrue(shell['same'])
                self.assertIn('/static/offline/rua.js?v=incremental-2', shell['html'])
                self.assertNotIn('gestao-3', shell['html'])
                # Nem botão nem API local permitem substituir uma carga ativa vazia.
                result = tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository(),a=await r.get('metadata',s.ACTIVE);
                    const saved=window.fetch;let calls=0,error='';window.fetch=(...args)=>{calls++;return saved(...args)};
                    document.getElementById('rua-load').click();
                    try{await s.load(r,a.actor_id,()=>{})}catch(e){error=e.message}finally{window.fetch=saved}
                    return {calls,error,active:(await r.get('metadata',s.ACTIVE)).carga_id===a.carga_id,
                        disabled:document.getElementById('rua-load').disabled,unload:!document.getElementById('rua-unload').disabled};})()''')
                self.assertEqual(result['calls'], 0)
                self.assertIn('Conclua a descarga', result['error'])
                self.assertTrue(result['active'] and result['disabled'] and result['unload'])
                # POST real passa pela rede nativa, não pelo handler do worker.
                worker = chrome.worker(self.live_server_url + '/service-worker.js')
                worker.evaluate("self.preparacoesIntermediadas=0;self.fetchOriginal=fetch;self.fetch=(u,...args)=>{if(String(u.url||u).includes('/api/modo-rua/carga/'))self.preparacoesIntermediadas++;return self.fetchOriginal(u,...args)};true")
                response = tab.evaluate('''(async()=>{const s=await (await fetch('/api/offline/session/?csrf=1')).json();
                    const r=await fetch('/api/modo-rua/carga/?device_id=invalido',{method:'POST',headers:{'X-CSRFToken':s.csrf_token}});return r.status})()''')
                self.assertEqual(response, 400)
                self.assertEqual(worker.evaluate('self.preparacoesIntermediadas'), 0)
                tab.evaluate('document.getElementById("rua-unload").click();true')
                tab.wait('document.getElementById("rua-status")?.textContent.includes("Descarga concluída")')
                tab.wait('!document.getElementById("rua-load").disabled')
                self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-load")).backgroundColor'), 'rgb(21, 128, 61)')
                self.assertTrue(tab.evaluate('document.getElementById("rua-unload").disabled'))
                self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-unload")).backgroundColor'), 'rgb(229, 231, 235)')
                self.loaded(tab)
                for width in (1366, 390, 320):
                    tab.call('Emulation.setDeviceMetricsOverride', {'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            finally:
                chrome.stop()

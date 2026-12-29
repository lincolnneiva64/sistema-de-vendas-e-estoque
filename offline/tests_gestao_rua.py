"""Gestão local: servidor/Neon indisponível não invalida uma carga ativa."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from django.conf import settings
from django.http import HttpResponse
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from . import tests_modo_rua as prev
from .browser_support import Chrome

FALHAR = False
ACESSOS = []

class FalhaNeon:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        if FALHAR and request.path in ('/', '/modo-rua/'):
            ACESSOS.append(request.path)
            return HttpResponse('OperationalError: could not translate host name', status=500)
        return self.get_response(request)

@skipUnless(Path(prev.CHROME).is_file(), 'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
    MIDDLEWARE=[*settings.MIDDLEWARE, 'offline.tests_gestao_rua.FalhaNeon',
                'offline.tests_modo_rua.CapturarPedidosRua'])
class GestaoRuaBrowserTests(prev.Fixtures, StaticLiveServerTestCase):
    open = prev.ModoRuaBrowserTests.open
    loaded = prev.ModoRuaBrowserTests.loaded

    def test_falha_apos_verificacao_reinicia_worker_com_painel_pendente(self):
        with TemporaryDirectory(prefix='rua-painel-reinicio-') as profile:
            chrome=Chrome(prev.CHROME,profile).start()
            try:
                tab=self.open(chrome)
                tab.evaluate("""(async()=>{const s=await import('/static/offline/rua-store.js');
                    await s.workerReady();return true})()""")
                sw=chrome.worker(self.live_server_url+'/service-worker.js')
                # O arquivo existe e passa no manifesto. Falha apenas na abertura real.
                sw.evaluate("""const original=ruaRequest;
                    ruaRequest=async function(req,url,active){
                        if(url.pathname==='/static/offline/rua-operacional.js' &&
                           !req.headers.has('X-Modo-Rua-Preparar'))return Response.error();
                        return original(req,url,active);
                    };true""")
                tab.evaluate("document.querySelector('#rua-load').click();true")
                tab.wait("location.pathname==='/' && document.body?.innerText.includes('Não foi possível confirmar o painel local')",timeout=60)
                self.assertFalse(tab.evaluate("!!document.documentElement.dataset.ruaPainel"))
                self.assertEqual(tab.evaluate("JSON.parse(localStorage.getItem('modo-rua:falha-painel')).etapa"),'inicializacao')
            finally:
                chrome.stop()
            chrome=Chrome(prev.CHROME,profile).start()
            try:
                tab=chrome.tab()
                tab.call('ServiceWorker.enable')
                tab.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
                sw=chrome.worker(self.live_server_url+'/service-worker.js')
                for target in (tab,sw):
                    target.call('Network.enable')
                    target.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
                tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
                tab.wait("document.querySelector('#rua-mode')?.textContent.includes('pendente')")
                tab.evaluate("document.querySelector('#rua-return').click();true")
                tab.wait("location.pathname==='/' && document.documentElement.dataset.ruaPainel==='confirmado'")
                self.assertTrue(tab.evaluate("!!window.ModoRua?.ativo"))
            finally:
                chrome.stop()

    def test_painel_pendente_falha_leitura_reconstrucao_e_retomada_sem_rede(self):
        with TemporaryDirectory(prefix='rua-painel-') as profile:
            chrome = Chrome(prev.CHROME, profile).start()
            try:
                tab = self.open(chrome)
                prev.REQUISICOES_RUA.clear()
                # Interrompe a confirmação já com a carga salva, antes da navegação.
                tab.evaluate("""const enviar=ServiceWorker.prototype.postMessage;
                    ServiceWorker.prototype.postMessage=function(msg,ports){
                        if(msg.type==='modo-rua-verificar-painel'){
                            ServiceWorker.prototype.postMessage=enviar;
                            ports[0].postMessage({active:false});return;
                        }
                        return enviar.apply(this,arguments);
                    };
                    document.getElementById('rua-load').click();true""")
                tab.wait("document.querySelector('#rua-status.rua-error') && !document.querySelector('#rua-return').hidden",timeout=60)
                self.assertIn('pendente',tab.evaluate("document.querySelector('#rua-mode').textContent"))
                before=tab.evaluate("""(async()=>{
                    const s=await import('/static/offline/rua-store.js'),r=await s.repository();
                    const a=await r.get('metadata',s.ACTIVE);
                    await r.put('operations',{operation_id:crypto.randomUUID(),...a,type:'modo_rua.pedido',modo_rua:true,status:'pendente'});
                    return [a.carga_id,await r.all('operations')];
                })()""")
                sw=chrome.worker(self.live_server_url+'/service-worker.js')
                for target in (tab,sw):
                    target.call('Network.enable')
                    target.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
                sw.evaluate("""self.matchOriginal=Cache.prototype.match;self.lerOriginal=RuaConteudo.pagina;
                    Cache.prototype.match=function(key,...opts){
                        if(key==='/')throw new DOMException('teste','UnknownError');
                        return matchOriginal.call(this,key,...opts);
                    };
                    RuaConteudo.pagina=()=>{throw Error('teste')};true""")
                tab.evaluate("document.querySelector('#rua-return').click();true")
                tab.wait("""(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository();
                    return (await r.get('metadata','modo-rua:diagnostico-painel'))?.etapa==='painel_reconstrucao' &&
                        (await r.get('metadata',s.ACTIVE)).painel_pendente;})()""")
                self.assertEqual(tab.evaluate("location.pathname"),'/modo-rua/')
                sw.evaluate('RuaConteudo.pagina=lerOriginal;true')
                tab.evaluate("document.querySelector('#rua-return').click();true")
                tab.wait("location.pathname==='/' && document.documentElement.dataset.ruaPainel==='confirmado'")
                self.navegar(tab,'/modo-rua/')
                after=tab.evaluate("""(async()=>{
                    const s=await import('/static/offline/rua-store.js'),r=await s.repository();
                    return [(await r.get('metadata',s.ACTIVE)).carga_id,await r.all('operations')];
                })()""")
                self.assertEqual(before,after)
                self.assertEqual(prev.REQUISICOES_RUA.count(('POST','/api/modo-rua/carga/')),1)
            finally:
                chrome.stop()

    def test_sondagem_conectividade_nao_consulta_banco(self):
        session_before=dict(self.client.session)
        with self.assertNumQueries(0):
            response=self.client.get('/api/offline/health/',{'conectividade':'1'})
            worker=self.client.get('/service-worker.js')
            shell=self.client.get('/modo-rua/shell/')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{'ok':True,'conectividade':True})
        self.assertEqual(worker.status_code,200);self.assertEqual(shell.status_code,200)
        self.assertEqual(dict(self.client.session),session_before)
    def navegar(self, tab, path):
        if path != '/modo-rua/':
            return prev.ModoRuaIntegracaoBrowserTests.navegar(self,tab,path)
        tab.call('Page.navigate',{'url':self.live_server_url+path})
        tab.wait('document.readyState==="complete" && document.getElementById("rua-mode")?.textContent==="Modo Rua carregado"')

    def test_gestao_painel_sem_neon_sem_sessao_reabertura_preserva_operacoes(self):
        global FALHAR
        with TemporaryDirectory(prefix='rua-gestao-local-') as profile:
            chrome = Chrome(prev.CHROME, profile).start()
            try:
                tab = self.open(chrome); self.loaded(tab)
                initial = tab.evaluate('''(async()=>{
                  const s=await import('/static/offline/rua-store.js'),r=await s.repository(),a=await r.get('metadata',s.ACTIVE);
                  for(const [type,status,test] of [['modo_rua.pedido','teste_preservado',true],['modo_rua.recebimento','teste_preservado',true],['modo_rua.checklist_entrega','pendente',false]])
                    await r.put('operations',{operation_id:crypto.randomUUID(),...a,type,status,modo_rua:true,nao_descarregar:test});
                  return {ops:await r.all('operations'),snapshots:await r.all('snapshots')};
                })()''')
                FALHAR=True; ACESSOS.clear(); prev.REQUISICOES_RUA.clear()
                # O servidor continua acessível, mas essas telas devolveriam HTTP 500.
                self.navegar(tab,'/'); self.navegar(tab,'/modo-rua/')
                tab.wait('document.getElementById("rua-mode")?.textContent==="Modo Rua carregado"')
                response=tab.evaluate('''(async()=>{const r=await fetch('/modo-rua/');return {status:r.status,local:r.headers.get('X-Modo-Rua'),html:await r.text()}})()''')
                self.assertEqual(response['status'],200);self.assertEqual(response['local'],'local')
                self.assertNotIn('OperationalError',response['html']);self.assertEqual(ACESSOS,[])
                self.assertEqual(tab.evaluate('document.getElementById("rua-count-pending").textContent'),'1')
                # A ausência de cookie não transforma a navegação em login remoto.
                tab.call('Network.deleteCookies',{'name':'sessionid','url':self.live_server_url})
                self.navegar(tab,'/modo-rua/');tab.wait('document.getElementById("rua-mode")?.textContent==="Modo Rua carregado"')
                chrome.stop();chrome=Chrome(prev.CHROME,profile).start();tab=chrome.tab()
                tab.call('Network.enable');tab.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                tab.call('ServiceWorker.enable');tab.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
                worker=chrome.worker(self.live_server_url+'/service-worker.js')
                worker.call('Network.enable');worker.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                self.navegar(tab,'/');self.navegar(tab,'/modo-rua/')
                tab.wait('document.getElementById("rua-mode")?.textContent==="Modo Rua carregado"')
                tab.wait('document.getElementById("rua-connection")?.textContent==="Offline"')
                final=tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository();return {ops:await r.all('operations'),snapshots:await r.all('snapshots')}})()''')
                self.assertEqual(initial,final);self.assertEqual(ACESSOS,[])
                self.assertFalse([r for r in prev.REQUISICOES_RUA if r[0]=='POST' or r[1] in ('/api/offline/session/','/api/modo-rua/carga/')])
            finally:
                FALHAR=False;chrome.stop()

    def test_atualizacao_explicita_exige_sessao_sem_apagar_carga(self):
        with TemporaryDirectory(prefix='rua-gestao-sessao-') as profile:
            chrome=Chrome(prev.CHROME,profile).start()
            try:
                tab=self.open(chrome);carga=self.loaded(tab)
                tab.evaluate('document.getElementById("rua-unload").click();true')
                tab.wait('!document.getElementById("rua-load").disabled')
                tab.call('Network.deleteCookies',{'name':'sessionid','url':self.live_server_url})
                prev.REQUISICOES_RUA.clear()
                result=tab.evaluate('''(async()=>{
                  const s=await import('/static/offline/rua-store.js'),r=await s.repository();
                  let rejected=false;try{await s.load(r,document.body.dataset.ruaActor,()=>{})}catch{rejected=true}
                  return {rejected,cargas:(await r.all('snapshots')).filter(s=>s.key.startsWith('modo-rua:carga:')).map(s=>s.data.carga_id)};
                })()''')
                self.assertTrue(result['rejected']);self.assertIn(carga,result['cargas'])
                self.assertIn(('GET','/api/offline/session/'),prev.REQUISICOES_RUA)
                self.assertNotIn(('GET','/api/modo-rua/carga/'),prev.REQUISICOES_RUA)
            finally:chrome.stop()

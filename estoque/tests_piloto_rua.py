from tempfile import TemporaryDirectory
from django.test import override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline import tests_descarga_rua as rua
from estoque.models import Atendimento


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class Rua(rua.Common,StaticLiveServerTestCase):
    open=rua.DescargaRuaBrowserTests.open
    loaded=rua.DescargaRuaBrowserTests.loaded

    def test_sem_rede(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome=rua.Chrome(rua.prev.CHROME,perfil).start()
            try:
                tab=self.open(chrome)
                self.loaded(tab)
                worker=chrome.worker(self.live_server_url+'/service-worker.js')
                worker.call('Network.enable')
                for alvo in (tab,worker):
                    alvo.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
                tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
                tab.wait("!!window.ModoRua?.ativo && !!window.piloto")
                tab.evaluate(f"document.getElementById('cliente_id').value='{self.cliente.pk}';document.querySelector('#btn-sugestoes-usar').click();true")
                tab.wait("!!document.querySelector('[data-suggestion-remove]')")
                tab.evaluate("document.querySelector('[data-suggestion-remove]').click();document.querySelector('[data-aba=sem]').click();true")
                tab.wait("document.querySelector('#visitaDlg').open")
                tab.evaluate("document.querySelector('#motivosVisita button').click();true")
                tab.wait("document.querySelector('#visitaBar').textContent.includes('aguarda descarga')")
                self.assertFalse(Atendimento.objects.exists())
                tab.call('Page.navigate',dict(url=self.live_server_url+'/modo-rua/'))
                tab.wait("document.getElementById('rua-count-pending')?.textContent==='1'")
                for alvo in (tab,worker):
                    alvo.call('Network.emulateNetworkConditions',dict(offline=False,latency=0,downloadThroughput=-1,uploadThroughput=-1))
                result=tab.evaluate("""(async()=>{const m=await import('/static/offline/rua-descarga.js'),original=window.fetch;
                  window.fetch=async(u,o)=>{const r=await original(u,o);if(String(u)==='/api/modo-rua/descarga/')throw Error('resposta perdida');return r};
                  await m.unload();window.fetch=original;return await m.unload()})()""")
                self.assertEqual(result['confirmadas'],1,result)
                self.assertEqual(Atendimento.objects.get().acoes.filter(dados__tipo='Recusou').count(),1)
                self.assertEqual(Atendimento.objects.get().motivo,'Cliente abastecido')
            finally:
                chrome.stop()

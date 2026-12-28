from tempfile import TemporaryDirectory
from django.test import override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline import tests_descarga_rua as rua
from estoque.models import Atendimento


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class Fluxo78(rua.Common,StaticLiveServerTestCase):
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
                import json
                from uuid import uuid4
                from django.utils import timezone
                from .fixtures_testes_comerciais import acao
                ev=[]
                for origem in ['Oportunidades','Destaques']:
                    ev.extend([acao('Consulta',origem=origem,base=[]),
                        acao('Lista',origem=origem,elegiveis=[self.p1.pk],jaIncluidos=[]),
                        acao('Aceitou',origem=origem,produto=self.p1.pk,qtd='1',preco='8',unidade='UN'),
                        acao('Desistiu',origem=origem,produto=self.p1.pk)])
                ev.extend([acao('Procura',produto=self.p1.pk,qtd='1',preco='8',unidade='UN',motivo='Falta de estoque'),
                           acao('Sem pedido',motivo='Cliente desistiu após aceitar')])
                pacote=dict(id=str(uuid4()),versao=2,cliente=str(self.cliente.pk),usuario=str(self.user.pk),
                    inicio=timezone.now().isoformat(),canal='Presencial',acoes=ev)
                self.assertTrue(tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-pedidos.js');
                    const p='''+json.dumps(pacote)+''';await m.visita(p);await m.visita(p);return true})()'''))
                self.assertFalse(Atendimento.objects.exists())
                tab.call('Page.navigate',dict(url=self.live_server_url+'/modo-rua/'))
                tab.wait("document.getElementById('rua-count-pending')?.textContent==='2'")
                for alvo in (tab,worker):
                    alvo.call('Network.emulateNetworkConditions',dict(offline=False,latency=0,downloadThroughput=-1,uploadThroughput=-1))
                result=tab.evaluate("""(async()=>{const m=await import('/static/offline/rua-descarga.js'),original=window.fetch;
                  window.fetch=async(u,o)=>{const r=await original(u,o);if(String(u)==='/api/modo-rua/descarga/')throw Error('resposta perdida');return r};
                  await m.unload();window.fetch=original;return await m.unload()})()""")
                self.assertEqual(result['confirmadas'],2,result)
                self.assertEqual(Atendimento.objects.get(motivo='Cliente abastecido').acoes.filter(dados__tipo='Recusou').count(),1)
                self.assertEqual(Atendimento.objects.count(),2)
                self.assertEqual(list(Atendimento.objects.get(pk=pacote['id']).acoes.values_list('dados',flat=True)),ev)
            finally:
                chrome.stop()

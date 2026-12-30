"""Testes com operações fictícias e compartilhamento simulado, sem WhatsApp real."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from estoque import models as m
from . import tests_descarga_rua as descarga
from .browser_support import Chrome
from .models import OperacaoSincronizacao


@skipUnless(Path(descarga.prev.CHROME).is_file(), 'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True, OFFLINE_ENVIRONMENT_ID='testserver')
class ComprovantesRuaTests(descarga.Common, StaticLiveServerTestCase):
    open = descarga.DescargaRuaBrowserTests.open
    loaded = descarga.DescargaRuaBrowserTests.loaded
    prepare = descarga.DescargaRuaBrowserTests.prepare
    lista = '/recebimentos/recibos-pendentes/'

    def test_pendencia_online_e_confirmacao_repetida(self):
        item = m.EntregaChecklistItem.objects.get(rota_item=self.entrega)
        bloco = str(self.entrega.pk)
        self.client.post(f'/entregas/{self.rota.pk}/checklist/', {
            'salvar_bloco': bloco + ':entrega',
            f'entregue_{item.pk}': 'on', f'conferido_{bloco}': 'on',
        })
        self.assertEqual(len(self.client.get(self.lista).context['checklists_sem_envio']), 1)
        url = reverse('estoque:confirmar_checklist_whatsapp', args=[self.entrega.venda_id])
        for repetido in (False, True):
            resposta = self.client.post(url, {'rota_id':self.rota.pk,'rota_item_id':bloco},
                                        content_type='application/json')
            self.assertEqual(resposta.json()['already_exists'], repetido)
        self.assertFalse(self.client.get(self.lista).context['checklists_sem_envio'])

    def ir(self, tab, path):
        tab.call('Page.navigate', {'url': self.live_server_url + path})
        tab.wait('document.readyState==="complete" && location.pathname==="'+path.split('?')[0]+'"')
        self.assertEqual(tab.evaluate('performance.getEntriesByType("navigation")[0].responseStatus'),200)

    def abrir(self, tab, seletor):
        tab.wait('!!document.querySelector("'+seletor+'")')
        tab.evaluate('document.querySelector("'+seletor+'").click(); true')
        tab.wait('document.querySelector("#rua-documento img")?.naturalWidth>0')

    def rede(self, chrome, tab, offline):
        for target in (tab, chrome.worker(self.live_server_url+'/service-worker.js')):
            target.call('Network.enable')
            target.call('Network.emulateNetworkConditions',dict(offline=offline,latency=0,
                downloadThroughput=0 if offline else -1,uploadThroughput=0 if offline else -1))

    def confirmar(self, tab):
        tab.evaluate('document.querySelector("#rua-confirmar-envio").click();true')
        tab.wait('!document.querySelector("#rua-documento")')

    def botoes(self, tab):
        for width in (390,1366):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=850,deviceScaleFactor=1,mobile=width<500))
            gap=tab.evaluate("""(()=>{const s=document.querySelector('.save.entrega'),b=s.nextElementSibling;
                b.click();return [b.getBoundingClientRect().top-s.getBoundingClientRect().bottom,
                s.closest('.check-stop').querySelector('[data-save-feedback]').textContent,
                s.offsetWidth,b.offsetWidth,s.parentElement.clientWidth,s.offsetHeight,b.offsetHeight]})()""")
            self.assertAlmostEqual(gap[0],12,delta=1)
            self.assertIn('Salve',gap[1])
            self.assertEqual(gap[2:4], [gap[4], gap[4]])
            self.assertEqual(gap[5], gap[6])

    def test_documentos(self):
        path='/entregas/%s/checklist/'%self.rota.pk
        with TemporaryDirectory(prefix='comprovantes-rua-') as profile:
            chrome=Chrome(descarga.prev.CHROME,profile).start()
            try:
                tab=self.open(chrome)
                self.ir(tab,path)
                self.botoes(tab)
                tab=self.open(chrome)
                self.loaded(tab)
                self.ir(tab,path)
                self.botoes(tab)
                dados=self.prepare(tab)
                ops=dados['ops']
                recibos=[o for o in ops if o['type']=='modo_rua.recebimento']
                self.rede(chrome,tab,True)
                self.ir(tab,'/contas-a-receber/cliente/%s/receber/?rua_recebido=%s'%(dados['cliente'],recibos[0]['operation_id']))
                self.abrir(tab,'#btn-copiar-comprovante-whatsapp')
                self.assertEqual(tab.evaluate('document.querySelector("#rua-documento img").naturalWidth'),800)
                tab.evaluate("""navigator.canShare=()=>true;navigator.share=async()=>{throw new DOMException('cancel','AbortError')};
                    document.querySelector('#rua-documento .btn-success').click();true""")
                tab.wait("document.querySelector('#rua-documento p').innerText.includes('cancelado')")
                self.ir(tab,self.lista)
                tab.wait('document.querySelectorAll(".recibo-card").length===3')
                self.ir(tab,path)
                self.abrir(tab,'[data-send-client-checklist]')
                self.assertEqual(tab.evaluate('document.querySelector("#rua-documento img").naturalWidth'),720)
                self.rede(chrome,tab,False)
                tab.evaluate("""navigator.canShare=()=>true;navigator.share=async({files})=>window.arquivo=files[0].type;
                    document.querySelector('#rua-documento .btn-success').click();true""")
                tab.wait("window.arquivo==='image/png'")
                self.confirmar(tab)
                self.assertFalse(OperacaoSincronizacao.objects.exists())
            finally:
                chrome.stop()
            chrome=Chrome(descarga.prev.CHROME,profile).start()
            try:
                tab=chrome.tab()
                tab.call('ServiceWorker.enable')
                tab.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
                self.rede(chrome,tab,True)
                self.ir(tab,self.lista)
                tab.wait('document.querySelectorAll(".recibo-card").length===2')
                self.abrir(tab,'.recibo-card .whatsapp')
                self.confirmar(tab)
                tab.wait('document.querySelectorAll(".recibo-card").length===1')
                self.rede(chrome,tab,False)
                self.ir(tab,path)
                self.abrir(tab,'[data-send-client-checklist]')
                self.assertTrue(tab.evaluate("document.querySelector('#rua-confirmar-envio').hidden"))
                tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                result=tab.evaluate("""(async()=>{const m=await import('/static/offline/rua-descarga.js');return m.unload()})()""")
                self.assertTrue(result['encerrado'],result)
                self.assertEqual(result['por_tipo']['envios'],2)
                self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),2)
                self.assertEqual(m.OperacaoRecebimentoCliente.objects.filter(status_recibo='enviado').count(),1)
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='checklist_cliente_enviado').count(),1)
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='checklist_modo_rua').count(),1)
                for o in OperacaoSincronizacao.objects.filter(type__startswith='modo_rua.envio_'):
                    self.assertIn(o.resultado['original'],[i['operation_id'] for i in ops])
                    self.assertEqual(self.send(o.comando).status_code,200)
                self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),2)
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='checklist_cliente_enviado').count(),1)
                response=self.client.get(self.lista)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.context['pendencias_qtd'],1)
                op=m.OperacaoRecebimentoCliente.objects.get(status_recibo='pendente')
                url=reverse('estoque:receber_cliente_confirmar_recibo',args=[op.cliente_id,op.pk])
                self.assertTrue(self.client.post(url).json()['ok'])
                self.assertTrue(self.client.post(url).json()['ja_confirmado'])
            finally:
                chrome.stop()

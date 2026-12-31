"""Testes com operações fictícias e compartilhamento simulado, sem WhatsApp real."""
from pathlib import Path
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest import skipUnless
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from estoque import models as m
from . import tests_descarga_rua as descarga
from .browser_support import Chrome
from .models import OperacaoSincronizacao
from .rua_recursos import validar_links


class AtalhosPainelTests(SimpleTestCase):
    def test_receber_e_consultar_nao_sao_intercambiaveis(self):
        caminhos = ['/', '/receber-cliente/', '/vendas/consultar/']
        data = dict(paginas=dict.fromkeys(caminhos), permissions=['estoque.view_venda'])
        painel = ('<a id="btnReceberClientePainel" href="{}">Receber Cliente</a>'
                  '<a id="btnConsultarVendasPainel" href="{}">Consultar Vendas</a>')
        def conferir(receber, consultar):
            return validar_links(data, [painel.format(receber, consultar)], origens=['/'])

        self.assertEqual(conferir(*caminhos[1:]), set(caminhos[1:]))
        with self.assertRaisesRegex(ValueError, 'Destino incorreto'):
            conferir(caminhos[2], caminhos[1])
        del data['paginas'][caminhos[2]]
        with self.assertRaisesRegex(ValueError, 'Destino de consulta ausente'):
            conferir(*caminhos[1:])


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

    def test_parcial_envio_reenvio_e_novo_recebimento_explicito(self):
        conta = m.ContaReceber.objects.get(cliente=self.cliente)
        for indice, (saldo, dias) in enumerate(((127,80), (229,50), (400,25), (493,2))):
            dados = dict(valor_original=saldo, valor_em_aberto=saldo, status='aberta',
                         data_emissao=self.hoje-timedelta(days=dias+1),
                         data_vencimento=self.hoje-timedelta(days=dias))
            if indice:
                m.ContaReceber.objects.create(cliente=self.cliente, **dados)
            else:
                m.ContaReceber.objects.filter(pk=conta.pk).update(**dados)
        path = f'/contas-a-receber/cliente/{self.cliente.pk}/receber/'
        with TemporaryDirectory(prefix='parcial-rua-') as profile:
            chrome = Chrome(descarga.prev.CHROME,profile).start()
            try:
                tab = self.open(chrome)
                self.loaded(tab)
                self.ir(tab,path)
                tab.wait("!!document.getElementById('rua-recebimento')")
                def pagar(valor, saldo):
                    inicial = '1249,00' if valor == '200,00' else '1049,00'
                    self.assertTrue(tab.evaluate(f"""valorRecebidoCliente.focus();valorRecebidoCliente.click();
                        valorRecebidoCliente.value==='{inicial}' && valorRecebidoCliente.enterKeyHint==='done'
                        && btnConfirmarRecebimentoCliente.disabled && !enterValorRua.offsetWidth"""))
                    for tipo in ('keyDown','keyUp'):
                        tab.call('Input.dispatchKeyEvent',{'type':tipo,'key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
                    self.assertTrue(tab.evaluate("""!btnConfirmarRecebimentoCliente.disabled &&
                        !receberClienteModalOverlay.classList.contains('visivel')"""))
                    self.assertTrue(tab.evaluate("document.activeElement.matches('[data-forma-pagamento].selecionada')"))
                    tab.evaluate(f"""document.activeElement.click();valorRecebidoCliente.value='{valor}';
                        valorRecebidoCliente.dispatchEvent(new Event('input',{{bubbles:true}}));
                        window.dispatchEvent(new Event('focus'));btnConfirmarRecebimentoCliente.click();true""")
                    self.assertTrue(tab.evaluate("btnConfirmarRecebimentoCliente.disabled && !receberClienteModalOverlay.classList.contains('visivel')"))
                    tab.evaluate("""valorRecebidoCliente.focus();
                        valorRecebidoCliente.dispatchEvent(new InputEvent('beforeinput',{inputType:'insertLineBreak',cancelable:true}));
                        document.activeElement.click();true""")
                    self.assertEqual(tab.evaluate("document.activeElement.id"),"dataRecebimentoCliente")
                    for tipo in ('keyDown','keyUp'):
                        tab.call('Input.dispatchKeyEvent',{'type':tipo,'key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
                    self.assertTrue(tab.evaluate("document.activeElement===btnConfirmarRecebimentoCliente && !receberClienteModalOverlay.classList.contains('visivel')"))
                    for tipo in ('keyDown','keyUp'):
                        tab.call('Input.dispatchKeyEvent',{'type':tipo,'key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
                    self.assertTrue(tab.evaluate("!btnConfirmarRecebimentoCliente.disabled && !receberClienteModalOverlay.classList.contains('visivel')"))
                    tab.evaluate("btnConfirmarRecebimentoCliente.click();true")
                    tab.wait('receberClienteModalOverlay.classList.contains("visivel")')
                    tab.evaluate('receberClienteModalPrimary.click();true')
                    tab.wait(f"""!!document.querySelector('#btn-copiar-comprovante-whatsapp') &&
                        JSON.parse(document.getElementById('rua-recebimento').textContent).total==={saldo}""")
                    return tab.evaluate("document.getElementById('btn-copiar-comprovante-whatsapp').dataset.operacao")
                def fila():
                    return tab.evaluate("""(async()=>{
                        const r=await (await import('/static/offline/rua-store.js')).repository();
                        return (await r.all('operations')).sort((a,b)=>a.sequence-b.sequence)
                        .map(o=>[o.type,o.operation_id,o.payload.saldo_apos,o.payload.depende_de])
                    })()""")
                primeiro = pagar('200,00',104900)
                self.assertIn('50 dias', tab.evaluate("document.querySelector('.rc-maior-atraso').textContent"))
                self.assertEqual(fila(), [['modo_rua.recebimento',primeiro,'1049.00',[]]])
                tab.evaluate("""valorRecebidoCliente.focus();
                    for(const tipo of ['focus','change','input','touchend','click'])
                        valorRecebidoCliente.dispatchEvent(new Event(tipo,{bubbles:true}));
                    window.dispatchEvent(new Event('focus')); formReceberCliente.requestSubmit();true""")
                self.assertTrue(tab.evaluate("""btnConfirmarRecebimentoCliente.disabled &&
                    btnConfirmarRecebimentoCliente.hidden && !valorRecebidoCliente.value &&
                    !receberClienteModalOverlay.classList.contains('visivel')"""))
                self.abrir(tab,'#btn-copiar-comprovante-whatsapp')
                self.confirmar(tab)
                tab.wait("document.getElementById('btn-copiar-comprovante-whatsapp').textContent.includes('Reenviar')")
                self.abrir(tab,'#btn-copiar-comprovante-whatsapp')
                tab.evaluate("document.querySelector('#rua-documento .btn-light').click();true")
                tab.wait('!document.querySelector("#rua-documento")')
                antes = fila()
                self.assertEqual(len(antes),2)
                self.assertEqual(antes[1][0],'modo_rua.envio_recibo')
                self.assertEqual(antes[1][3],[primeiro])
                tab.evaluate('novoRecebimentoCliente.click();true')
                tab.wait("!location.search.includes('rua_recebido') && !!document.getElementById('rua-recebimento') && !btnConfirmarRecebimentoCliente.hidden")
                self.assertEqual(fila(), antes)
                segundo = pagar('49,00',100000)
                self.assertNotEqual(primeiro,segundo)
                self.assertEqual(fila()[2],['modo_rua.recebimento',segundo,'1000.00',[primeiro]])
                resultado = tab.evaluate("""(async()=>await (await import('/static/offline/rua-descarga.js')).unload())()""")
                self.assertTrue(resultado['encerrado'],resultado)
                self.assertEqual(resultado['confirmadas'],3)
                self.assertEqual(list(m.OperacaoRecebimentoCliente.objects.order_by('pk')
                    .values_list('valor_recebido','saldo_atual','status_recibo')),
                    [(200,1049,'enviado'),(49,1000,'pendente')])
                self.assertEqual(m.MovimentoFinanceiro.objects.count(),2)
            finally:
                chrome.stop()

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
                tab.wait("document.getElementById('btn-copiar-comprovante-whatsapp')?.offsetWidth>0")
                self.assertTrue(tab.evaluate("""document.getElementById('btnConfirmarRecebimentoCliente').hidden &&
                    !!document.querySelector('.rc-confirmar-cliente-acoes .rc-pendentes-rua') &&
                    !document.activeElement.matches('input, textarea')"""))
                self.assertEqual(tab.evaluate("document.getElementById('btn-copiar-comprovante-whatsapp').dataset.operacao"),
                                 recibos[0]['operation_id'])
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

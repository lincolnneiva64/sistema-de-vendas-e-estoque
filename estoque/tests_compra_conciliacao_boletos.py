"""Conciliação da tela original com dados e bancos exclusivamente descartáveis."""
from decimal import Decimal
from tempfile import TemporaryDirectory
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from estoque import models as m
from estoque.tests_compra_pre_revisao import CompraPreRevisaoFixture, CHROME
from estoque.tests_edicao_compra import EdicaoFixture
from offline.browser_support import Chrome


class ConciliacaoUI:
    def abrir(self,tab,largura):
        tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<600})
        tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':self.live_server_url+(getattr(self,'url',None) or self.editar_url)})
        tab.wait("document.readyState==='complete' && !!document.getElementById('compraListaBoletos')")
        tab.evaluate("""window.quantidadeBoletosTeste=q=>{
            const forma=document.getElementById('compraFormaCobrancaNota');
            forma.value=q===1?'boleto_unico':'varios_boletos';forma.dispatchEvent(new Event('change',{bubbles:true}));
            const campo=document.getElementById('compraQuantidadeBoletos');campo.value=String(q);campo.dispatchEvent(new Event('change',{bubbles:true}));
        };
        window.boletoTeste=(n,valor)=>{const el=document.querySelector('[name=compra_parcela_valor_'+n+']');
            el.value=valor;el.dispatchEvent(new Event('input',{bubbles:true}));
            const data=document.querySelector('[name=compra_parcela_vencimento_'+n+']');data.value='2026-12-20';data.dispatchEvent(new Event('change',{bubbles:true}));};
        document.getElementById('tipoPagamentoCompra').value='aprazo';
        document.getElementById('tipoPagamentoCompra').dispatchEvent(new Event('change',{bubbles:true}));
        quantidadeBoletosTeste(2);""")

    def conferir(self,tab,total,produtos,valores):
        estado=tab.evaluate("""({total:compraNumeroMoeda(document.getElementById('valorCobradoCompra').value),
            nota:compraNumeroMoeda(document.getElementById('compraValorNotaBoleto').value),
            diferenca:compraNumeroMoeda(document.getElementById('diferencaCompra').textContent),
            diferencaPainel:compraNumeroMoeda(document.getElementById('compraDiferencaBoletos').textContent),
            produtos:compraNumeroMoeda(document.getElementById('totalCompra').textContent),
            valores:Array.from(document.querySelectorAll('#compraListaBoletos [name^=compra_parcela_valor_]')).map(n=>n.value),
            editaveis:Array.from(document.querySelectorAll('#compraListaBoletos [name^=compra_parcela_valor_]')).every(n=>!n.readOnly)})""")
        self.assertEqual(estado,dict(total=total,nota=total,diferenca=round(total-produtos,2),
            diferencaPainel=round(total-produtos,2),produtos=produtos,valores=valores,editaveis=True))

    def exercitar(self,tab,produtos):
        for segundo in (40,20,30):
            tab.evaluate(f"boletoTeste(1,'60,00');boletoTeste(2,'{segundo},00');")
            self.conferir(tab,60+segundo,produtos,['60,00',f'{segundo},00'])
        tab.evaluate("quantidadeBoletosTeste(3)")
        self.conferir(tab,90,produtos,['60,00','30,00',''])
        tab.evaluate("boletoTeste(3,'1,23')")
        self.conferir(tab,91.23,produtos,['60,00','30,00','1,23'])
        tab.evaluate("quantidadeBoletosTeste(2)")
        self.conferir(tab,90,produtos,['60,00','30,00'])
        tab.evaluate("boletoTeste(1,'1.512,74');boletoTeste(2,'816.64')")
        self.conferir(tab,2329.38,produtos,['1.512,74','816.64'])


class LancamentoBoletosBrowserTests(CompraPreRevisaoFixture,ConciliacaoUI,StaticLiveServerTestCase):
    def test_lancamento_desktop_diferencas_e_persistencia(self):self.fluxo(1366,False)
    def test_lancamento_mobile_diferencas_e_persistencia(self):self.fluxo(390,True)

    def fluxo(self,largura,direta):
        if direta:
            self.compra.lista_fornecedor=None;self.compra.save(update_fields=['lista_fornecedor'])
        with TemporaryDirectory(prefix='conciliacao-lancamento-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=chrome.tab();self.abrir(tab,largura);self.exercitar(tab,90)
                tab.evaluate("boletoTeste(1,'60,00');boletoTeste(2,'25,50');document.getElementById('btnSalvarCompra').click()")
                tab.wait("document.getElementById('modalConferenciaPrecosCompra').classList.contains('visivel')")
                self.compra.refresh_from_db();self.produto.refresh_from_db()
                self.assertEqual((self.compra.total,self.compra.total_produtos,self.compra.ajuste_total),(Decimal('85.50'),Decimal('90'),Decimal('-4.50')))
                origem=self.compra if direta else self.lista
                self.assertEqual(list(origem.parcelas_nota.order_by('numero').values_list('valor',flat=True)),[Decimal('60'),Decimal('25.50')])
                self.assertEqual(self.produto.preco_compra,Decimal('5'))
                self.assertEqual(self.compra.itens.get().preco_unitario,Decimal('10'))
                self.assertFalse(self.compra.estoque_entrada_realizada)
                self.assertFalse(m.ContaPagar.objects.filter(compra=self.compra).exists())
            finally:chrome.stop()

    def test_a_vista_permanece_editavel_e_nao_soma_boletos(self):
        with TemporaryDirectory(prefix='conciliacao-avista-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=chrome.tab();self.abrir(tab,1366)
                tab.evaluate("document.getElementById('tipoPagamentoCompra').value='avista';document.getElementById('tipoPagamentoCompra').dispatchEvent(new Event('change',{bubbles:true}));const valor=document.getElementById('valorCobradoCompra');valor.value='77,77';valor.dispatchEvent(new Event('input',{bubbles:true}));")
                self.assertFalse(tab.evaluate("document.getElementById('valorCobradoCompra').readOnly"))
                self.assertEqual(tab.evaluate("document.getElementById('valorCobradoCompra').value"),'77,77')
                self.assertTrue(tab.evaluate("Array.from(document.querySelectorAll('#compraListaBoletos input')).every(n=>n.disabled)"))
                self.produto.refresh_from_db();self.assertEqual(self.produto.preco_compra,Decimal('5'))
            finally:chrome.stop()


class EdicaoBoletosBrowserTests(EdicaoFixture,ConciliacaoUI,StaticLiveServerTestCase):
    def test_edicao_desktop_diferencas_e_financeiro(self):self.fluxo(1366,110)
    def test_edicao_mobile_diferencas_e_financeiro(self):self.fluxo(390,90)

    def fluxo(self,largura,cobrado):
        produto_antes=m.Produto.objects.values().get(pk=self.produto.pk)
        item_antes=m.ItemCompra.objects.values().get(pk=self.item.pk)
        with TemporaryDirectory(prefix='conciliacao-edicao-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=chrome.tab();self.abrir(tab,largura)
                for segundo in (50,30,40):
                    tab.evaluate(f"boletoTeste(1,'60,00');boletoTeste(2,'{segundo},00')")
                    self.conferir(tab,60+segundo,100,['60,00',f'{segundo},00'])
                tab.evaluate(f"boletoTeste(2,'{cobrado-60},00');document.getElementById('motivoEdicaoCompra').value='Conferencia automatica dos boletos';document.getElementById('btnSalvarCompra').click()")
                tab.wait('location.pathname==='+repr(reverse('estoque:compras_detalhe',args=[self.compra.pk])),timeout=20)
                self.compra.refresh_from_db()
                self.assertEqual(self.compra.total,Decimal(cobrado))
                self.assertEqual(self.compra.total_produtos,Decimal('100'))
                self.assertEqual(self.compra.ajuste_total,Decimal(cobrado-100))
                self.assertEqual(list(self.compra.parcelas_nota.order_by('numero').values_list('valor',flat=True)),[Decimal('60'),Decimal(cobrado-60)])
                self.assertEqual(sum(self.compra.contas_pagar.exclude(status='cancelada').values_list('valor_original',flat=True)),Decimal(cobrado))
                self.assertEqual(m.Produto.objects.values().get(pk=self.produto.pk),produto_antes)
                self.assertEqual(m.ItemCompra.objects.values().get(pk=self.item.pk),item_antes)
            finally:chrome.stop()

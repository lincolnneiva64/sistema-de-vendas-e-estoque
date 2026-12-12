"""Incidente 349 reproduzido somente com compras e produtos fictícios."""
import json
from decimal import Decimal
from tempfile import TemporaryDirectory
from django.test import TestCase, LiveServerTestCase
from django.urls import reverse
from estoque import models as m, views
from estoque.tests_compra_pre_revisao import CompraPreRevisaoFixture, CHROME
from estoque.services.decisoes_precos_compra import preparar
from estoque.services.precos_vinculados import diagnosticar_grupo
from offline.browser_support import Chrome


class IncidenteFixture(CompraPreRevisaoFixture):
    def setUp(self):
        super().setUp()
        self.compra.itens.all().delete()
        # Mesmas quantidades/custos do incidente, sem reutilizar registros reais.
        linhas=[('Coca LS',8,'52.75','52.75'),('Coca lata',10,'42.87','38.71'),
            ('Coca zero',6,'42.87','45'),('Fanta Laranja 6/2L',2,'51.05','51.05'),
            ('Fanta lata',3,'35.68','35.68'),('Fanta Uva 6/2L',1,'50.76','51.05'),
            ('Fanta Uva lata',4,'34.68','34.68'),('Glacial 24/600Ml',6,'86.90','78.21'),
            ('Heineken',8,'37.68','37.68')]
        self.itens=[]
        for nome,q,custo,anterior in linhas:
            p=m.Produto.objects.create(nome=nome,quantidade=10,unidade_compra='CX',unidade_venda_1='CX',
                preco_compra=anterior,preco_vista=105 if nome.startswith('Glacial') else 63,
                preco_prazo=108 if nome.startswith('Glacial') else 65)
            self.itens.append(m.ItemCompra.objects.create(compra=self.compra,produto=p,quantidade=q,
                unidade='CX',preco_unitario=custo,valor_total=Decimal(custo)*q))
        self.uva=self.itens[5].produto;self.glacial=self.itens[7].produto
        self.grupo=m.GrupoProdutoVinculado.objects.create(nome='Fanta fictícia',precos_regularizados=True)
        for p in (self.itens[3].produto,self.uva):m.MembroGrupoProduto.objects.create(grupo=self.grupo,produto=p)
        self.compra.total=Decimal('2329.38');self.compra.save()

    def dados(self,uva='64,00'):
        dados=super().payload()
        dados.update({'produto_id[]':[str(i.produto_id) for i in self.itens],
            'quantidade[]':[str(i.quantidade) for i in self.itens],
            'preco_unitario[]':[str(i.preco_unitario) for i in self.itens],
            'unidade[]':['CX']*len(self.itens),'compra_quantidade_boletos':'2',
            'compra_valor_nota_boleto':'2.329,38','compra_parcela_valor_1':'1.512,74',
            'compra_parcela_valor_2':'816,64','acao_compra':'confirmar_financeiro',
            'atualizar_custo_produto_ids[]':[str(i.produto_id) for i in self.itens]})
        for key in list(dados):
            if key.startswith('compra_parcela_') and key.endswith('_3'):del dados[key]
        dados['previa_decisao_precos']=preparar(self.compra,self.user)['previa']
        dados['decisoes_precos_itens']=json.dumps({f'p:{self.itens[1].produto_id}':'manter',
            f'p:{self.itens[2].produto_id}':'manter',f'p:{self.glacial.pk}':'alterar',f'g:{self.grupo.pk}':'alterar'})
        dados.update({'atualizar_preco_venda_produto_ids[]':[str(self.uva.pk),str(self.uva.pk),str(self.glacial.pk)],
            'atualizar_preco_venda_nomes[]':['preco_vista','preco_prazo','preco_vista'],
            'atualizar_preco_venda_valores[]':[uva,'66,00','106,00'],
            f'versao_grupo_produto_{self.uva.pk}':str(self.grupo.versao_precos),
            f'confirmar_precos_produto_{self.uva.pk}':'1',
            f'assinatura_precos_produto_{self.uva.pk}':diagnosticar_grupo(list(self.grupo.produtos.all()),validar_precos=False)['assinatura_precos'],
            f'destinatarios_precos_produto_{self.uva.pk}':[str(p.pk) for p in self.grupo.produtos.all()]})
        return dados


class FinalizacaoIncidenteTests(IncidenteFixture,TestCase):
    def test_decimal_moeda_nao_trunca_digitos(self):
        for texto,esperado in [('106','106'),('106,00','106'),('106.00','106'),('2.329,38','2329.38')]:
            self.assertEqual(views._decimal_compra(texto),Decimal(esperado))

    def test_valido_finaliza_dois_boletos_e_reenvio_nao_duplica(self):
        dados=self.dados()
        self.assertEqual(self.client.post(self.finalizar_url,dados).status_code,302)
        self.assertEqual(self.client.post(self.finalizar_url,dados).status_code,302)
        self.compra.refresh_from_db();self.assertTrue(self.compra.estoque_entrada_realizada)
        self.assertEqual(list(m.ContaPagar.objects.filter(compra=self.compra).order_by('numero_parcela').values_list('valor_original',flat=True)),[Decimal('1512.74'),Decimal('816.64')])
        self.glacial.refresh_from_db();self.uva.refresh_from_db()
        self.assertEqual(self.glacial.preco_vista,Decimal('106'))
        self.assertEqual(self.uva.preco_vista,Decimal('64'))
        for item in self.itens:
            item.produto.refresh_from_db();self.assertEqual(item.produto.quantidade,Decimal('10')+item.quantidade)
        self.assertFalse(m.MovimentoFinanceiro.objects.filter(compra=self.compra).exists())

    def test_invalido_identifica_fanta_e_valor_sem_gravacao_parcial(self):
        ids=[i.produto_id for i in self.itens]
        antes=list(m.Produto.objects.filter(pk__in=ids).order_by('pk').values())
        itens_antes=list(self.compra.itens.order_by('pk').values())
        r=self.client.post(self.finalizar_url,self.dados('6,00'),HTTP_X_COMPRA_DECISAO='1')
        self.assertGreaterEqual(r.status_code,400)
        self.assertIn('Fanta Uva 6/2L',r.json()['erro'])
        self.assertIn('6,00',r.json()['erro'])
        self.compra.refresh_from_db();self.assertFalse(self.compra.estoque_entrada_realizada)
        self.assertFalse(m.ContaPagar.objects.filter(compra=self.compra).exists())
        self.assertFalse(m.MovimentoFinanceiro.objects.filter(compra=self.compra).exists())
        self.assertEqual(list(m.Produto.objects.filter(pk__in=ids).order_by('pk').values()),antes)
        self.assertEqual(list(self.compra.itens.order_by('pk').values()),itens_antes)
        for item in self.itens:
            item.produto.refresh_from_db();self.assertEqual(item.produto.quantidade,Decimal('10'))


class RevisaoIncidenteBrowserTests(IncidenteFixture,LiveServerTestCase):
    def abrir(self,tab,mobile=False):
        self.client.post(self.salvar_url,self.dados())
        tab.call('Emulation.setDeviceMetricsOverride',{'width':390 if mobile else 1366,'height':900,'deviceScaleFactor':1,'mobile':mobile})
        tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':self.live_server_url+self.editar_url})
        tab.wait("document.readyState==='complete'")
        tab.evaluate("document.getElementById('btnSalvarCompra').click()")
        tab.wait("document.getElementById('modalConferenciaPrecosCompra').classList.contains('visivel')")
        if mobile:tab.evaluate("document.getElementById('btnRevisarPrecosAgoraCompra').click()")
        tab.wait("!!document.querySelector('.campoNovoPrecoVendaCompra')")

    def test_fluxo_completo_erro_voltar_reabrir_enter_e_dois_boletos_desktop(self):
        self.fluxo_completo(False)

    def test_fluxo_completo_erro_voltar_reabrir_enter_e_dois_boletos_mobile(self):
        self.fluxo_completo(True)

    def fluxo_completo(self,mobile):
        with TemporaryDirectory(prefix='compra-ciclo-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=chrome.tab();self.abrir(tab,mobile)
                primeiro_nome=tab.evaluate("document.querySelector('.compras-preco-produto').textContent")
                tab.evaluate("window.precoTeste=(campo,valor)=>{const el=document.querySelector('[data-campo-preco='+campo+'] .campoNovoPrecoVendaCompra');el.value=valor;el.dispatchEvent(new Event('input',{bubbles:true}));};window.proximoTeste=()=>document.getElementById('btnAtualizarPrecosContinuarCompra').click();")
                tab.evaluate("precoTeste('preco_vista','71,23');proximoTeste();proximoTeste();")
                tab.wait("document.querySelector('.compras-preco-produto')?.textContent.includes('Fanta Uva')")
                tab.evaluate("precoTeste('preco_vista','6,00');precoTeste('preco_prazo','54,00');proximoTeste();")
                tab.wait("!document.getElementById('erroSalvarPreRevisaoCompra').hidden")
                erro=tab.evaluate("document.getElementById('erroSalvarPreRevisaoCompra').textContent")
                self.assertIn('Fanta Uva',erro);self.assertIn('6,00',erro)
                self.assertFalse(tab.evaluate("!!document.querySelector('dialog[open]')"))
                self.assertEqual(tab.evaluate("document.activeElement.closest('[data-campo-preco]').dataset.campoPreco"),'preco_vista')
                tab.evaluate("precoTeste('preco_vista','64,00');precoTeste('preco_prazo','66,00');proximoTeste();")
                tab.wait("document.querySelector('.compras-preco-produto')?.textContent.includes('Glacial')")
                tab.evaluate("precoTeste('preco_vista','106,00');precoTeste('preco_prazo','108,00');proximoTeste();proximoTeste();")
                tab.wait("!!document.querySelector('dialog[open]')")
                self.assertEqual(tab.evaluate("document.querySelectorAll('dialog[open]').length"),1)
                self.assertIn('64,00',tab.evaluate("document.querySelector('dialog').textContent"))
                tab.evaluate("document.querySelector('dialog .ps-confirm-footer button').click();")
                tab.wait("!document.querySelector('dialog')")
                self.assertEqual(tab.evaluate("document.querySelector('[data-campo-preco=preco_vista] .campoNovoPrecoVendaCompra').value"),'106,00')
                tab.evaluate("document.getElementById('btnCancelarConferenciaPrecosCompra').click();document.getElementById('btnSalvarCompra').click();")
                tab.wait("document.getElementById('modalConferenciaPrecosCompra').classList.contains('visivel') && !document.getElementById('formCompra').dataset.salvandoPreRevisao")
                if mobile:tab.evaluate("document.getElementById('btnRevisarPrecosAgoraCompra').click()")
                self.assertEqual(tab.evaluate("document.querySelector('.compras-preco-produto')?.textContent"),primeiro_nome,
                    tab.evaluate("document.getElementById('erroSalvarPreRevisaoCompra').textContent"))
                self.assertEqual(tab.evaluate("document.querySelector('[data-campo-preco=preco_vista] .campoNovoPrecoVendaCompra').value"),'71,23')
                tab.evaluate("proximoTeste();proximoTeste();proximoTeste();proximoTeste();")
                tab.wait("!!document.querySelector('dialog[open]')")
                tab.evaluate("document.querySelector('dialog .ps-confirm-primary').focus()")
                tab.call('Input.dispatchKeyEvent',{'type':'keyDown','key':'Enter','code':'Enter','windowsVirtualKeyCode':13,'text':'\r'})
                tab.call('Input.dispatchKeyEvent',{'type':'keyUp','key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
                try:
                    tab.wait('location.pathname==='+json.dumps(reverse('estoque:compras_lista')),timeout=20)
                except AssertionError:
                    self.fail(tab.evaluate("JSON.stringify({url:location.href,erro:document.getElementById('erroSalvarPreRevisaoCompra')?.textContent,grupo:document.querySelector('dialog')?.textContent,form:document.getElementById('formCompra')?.dataset})"))
                self.compra.refresh_from_db();self.assertEqual(self.compra.status,'finalizada')
                self.assertEqual(m.ContaPagar.objects.filter(compra=self.compra).count(),2)
                self.glacial.refresh_from_db();self.uva.refresh_from_db()
                self.assertEqual((self.glacial.preco_vista,self.uva.preco_vista),(Decimal('106'),Decimal('64')))
                self.assertFalse(m.MovimentoFinanceiro.objects.filter(compra=self.compra).exists())
            finally:chrome.stop()

    def test_digitacao_rapida_nao_perde_prefixo_por_selecao_agendada(self):
        with TemporaryDirectory(prefix='compra-incidente-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=chrome.tab();self.abrir(tab)
                valor=tab.evaluate("""(async()=>{
                    await new Promise(r=>setTimeout(r,300));
                    const campo=document.querySelector('.campoNovoPrecoVendaCompra');
                    campo.blur();campo.focus();campo.value='10';campo.setSelectionRange(2,2);
                    campo.dispatchEvent(new Event('input',{bubbles:true}));
                    await new Promise(r=>setTimeout(r,20));
                    campo.setRangeText('6',campo.selectionStart,campo.selectionEnd,'end');
                    return campo.value;
                })()""")
                self.assertEqual(valor,'106')
            finally:chrome.stop()

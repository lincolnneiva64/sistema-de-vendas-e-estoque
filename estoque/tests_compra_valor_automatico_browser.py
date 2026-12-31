"""Regressões do formulário de compras com produtos e contas fictícios."""
from django.urls import reverse

from . import tests_decisoes_precos_browser as browser


class ValorAutomaticoTests(browser.DecisoesFixture, browser.StaticLiveServerTestCase):
    navegador = browser.DecisoesBrowserTests.navegador

    def nova(self):
        tab = self.navegador()
        tab.call("Page.navigate", {"url": self.live_server_url + reverse("estoque:compras_nova")})
        tab.wait("document.readyState==='complete' && !!document.querySelector('#btnSalvarCompra')")
        # A abertura agenda o foco do fornecedor após 150 ms.
        tab.evaluate("(async()=>{await new Promise(resolve=>setTimeout(resolve,250))})()")
        tab.evaluate("""
          window.campo = nome => document.getElementsByName(nome)[0];
          window.digitar = (el, valor, evento='input') => {
            el.value = valor;
            el.dispatchEvent(new Event(evento,{bubbles:true}));
          };
          window.pagar = tipo => digitar(campo('tipo_pagamento'),tipo,'change');
          window.boleto = (n=1) => campo('compra_parcela_valor_'+n);
          window.cobrado = campo('valor_cobrado');
          window.item = seletor => document.querySelector('#tabelaItensCompra tbody .linha-item '+seletor);
          window.qtd = valor => digitar(item('[name="quantidade[]"]'),valor);
          document.querySelector('#tbodyAdicionarProdutoMobile [name="produto_busca[]"]').focus();
        """)
        tab.call("Input.insertText", {"text": self.produto.nome})
        tab.wait("!!document.querySelector('#tbodyAdicionarProdutoMobile .produto-sugestao')")
        tab.evaluate("""
          document.querySelector('#tbodyAdicionarProdutoMobile .produto-sugestao').click();
          const linhaNova = document.querySelector('#tbodyAdicionarProdutoMobile .linha-item');
          digitar(linhaNova.querySelector('[name="quantidade[]"]'),'2');
          digitar(linhaNova.querySelector('.campo-preco-unitario-compra'),'37,00');
          document.querySelector('#btnAdicionarItem').click();
        """)
        return tab

    def test_boleto_automatico_desconto_acrescimo_e_retomada(self):
        t = self.nova()
        self.assertEqual(t.evaluate("[boleto().value,cobrado.value,cobrado.readOnly]"), ["74,00","74,00",True])
        self.assertEqual(t.evaluate("qtd('3'); boleto().value"), "111,00")
        self.assertEqual(t.evaluate("digitar(item('.campo-preco-unitario-compra'),'35,00'); cobrado.value"), "105,00")
        self.assertEqual(t.evaluate("digitar(boleto(),'104,96'); qtd('4'); cobrado.value"), "104,96")
        self.assertIn("35,04", t.evaluate("document.querySelector('#diferencaCompra').textContent"))
        self.assertEqual(t.evaluate("pagar('avista'); qtd('5'); cobrado.value"), "104,96")
        self.assertEqual(t.evaluate("digitar(cobrado,'180,01'); pagar('cartao_credito'); pagar('aprazo'); boleto().value"), "180,01")
        self.assertEqual(t.evaluate("boleto().focus(); digitar(boleto(),''); boleto().blur(); cobrado.value"), "175,00")
        self.assertEqual(t.evaluate("pagar('avista'); digitar(cobrado,'150'); cobrado.focus(); digitar(cobrado,''); cobrado.blur(); qtd('2'); cobrado.value"), "70,00")
        t.evaluate("pagar('aprazo'); item('.btn-remover').click(); document.querySelector('#btnConfirmarRemoverItemCompra').click()")
        self.assertEqual(t.evaluate("[cobrado.value,boleto().value,errosTeste]"), ["0,00","0,00",[]])

    def test_parcelas_manuais_preservadas(self):
        t = self.nova()
        t.evaluate("""
          digitar(campo('compra_forma_cobranca_nota'),'varios_boletos','change');
          digitar(boleto(),'30,00'); digitar(boleto(2),'44,03');
          qtd('3'); pagar('avista'); pagar('aprazo');
        """)
        self.assertEqual(t.evaluate("[boleto().value,boleto(2).value,cobrado.value,errosTeste]"),
                         ["30,00","44,03","74,03",[]])

    def test_troca_sem_edicao_continua_automatica(self):
        t = self.nova()
        t.evaluate("""
          digitar(campo('compra_forma_cobranca_nota'),'varios_boletos','change');
          digitar(campo('compra_forma_cobranca_nota'),'boleto_unico','change');
        """)
        self.assertEqual(t.evaluate("pagar('avista'); qtd('3'); pagar('aprazo'); boleto().value"), "111,00")
        self.assertEqual(t.evaluate("pagar('cartao_debito'); qtd('4'); cobrado.value"), "148,00")
        self.assertEqual(t.evaluate("pagar('aprazo'); digitar(boleto(),'148,00'); qtd('5'); cobrado.value"), "148,00")

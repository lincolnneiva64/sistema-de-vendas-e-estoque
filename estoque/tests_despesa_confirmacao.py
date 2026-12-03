"""Success feedback must come from committed rows, never from submitted values."""
from decimal import Decimal
from unittest.mock import patch
from django.test import TransactionTestCase
from .tests_despesa_retroativa import DespesaRetroativaTests
from .models import DespesaDiaria, MovimentoFinanceiro, LancamentoCartao


class ConfirmacaoDespesaTests(TransactionTestCase):
    setUp = DespesaRetroativaTests.setUp
    dados = DespesaRetroativaTests.dados

    def test_sucesso_reflete_despesa_e_movimento_gravados(self):
        self.catalogo.grupo = 'Depósito'
        self.catalogo.categoria = self.catalogo.nome = 'Aluguel'
        self.catalogo.save()
        response = self.client.post(self.url,self.dados(valor='35,50'),follow=True)
        despesa = DespesaDiaria.objects.get()
        dados = response.context['confirmacao_despesa']
        self.assertEqual(dados,dict(id=despesa.pk,valor='R$ 35,50',classificacao='Empresa › Depósito › Aluguel',
                                   data='02/12/2026',origem=self.caixa.nome,retroativo=True))
        self.assertEqual(MovimentoFinanceiro.objects.get(origem='despesa_diaria').valor,Decimal('35.50'))
        self.assertContains(response,'Despesa lançada com sucesso!')
        self.assertNotContains(response,'Despesa salva com sucesso.')
        self.assertContains(response,'value="2026-12-15" max="2026-12-15"')

    def test_cartao_informado_e_o_vinculado_ao_registro(self):
        response = self.client.post(self.url,self.dados(modalidade_pagamento='cartao',cartao_id=self.cartao.pk),follow=True)
        self.assertEqual(response.context['confirmacao_despesa']['origem'],f'Cartão: {self.cartao.nome} — {self.cartao.titular}')
        self.assertEqual(LancamentoCartao.objects.count(),1)
        self.assertEqual(MovimentoFinanceiro.objects.filter(origem='despesa_diaria').count(),0)

    def test_falha_no_ledger_rollback_nao_produz_confirmacao(self):
        from django.core.exceptions import ValidationError
        with patch('estoque.views._registrar_movimento_despesa_diaria',side_effect=ValidationError('Falha de validação.')):
            response = self.client.post(self.url,self.dados(),follow=True)
        self.assertIsNone(response.context['confirmacao_despesa'])
        self.assertEqual(DespesaDiaria.objects.count(),0)
        self.assertContains(response,'Falha de validação.')

    def test_get_com_id_nao_inventa_confirmacao(self):
        response = self.client.get(self.url,{'despesa_lancada':'123'})
        self.assertIsNone(response.context['confirmacao_despesa'])


from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from .tests_despesa_retroativa import DespesaOperacionalBrowserTests


class ConfirmacaoDespesaBrowserTests(StaticLiveServerTestCase):
    setUp = DespesaOperacionalBrowserTests.setUp

    def test_confirmacao_persiste_e_some_so_ao_novo_lancamento(self):
        import base64
        import tempfile
        from datetime import timedelta
        from pathlib import Path
        from django.conf import settings
        from django.urls import reverse
        from django.utils import timezone
        from offline.browser_support import Chrome
        out = Path(__file__).resolve().parents[1]/'artifacts/despesa-sucesso-20261203'
        ontem = timezone.localdate()-timedelta(days=1)
        for width in (1366,390):
            with tempfile.TemporaryDirectory(prefix='despesa-sucesso-') as profile:
                chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    t = chrome.tab()
                    t.call('Network.enable')
                    t.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                    t.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=950,deviceScaleFactor=1,mobile=width<700))
                    t.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.errosConfirmacao=[];addEventListener('error',e=>errosConfirmacao.push(e.message));window.alert=()=>{throw Error('Modal inesperado')};"})
                    t.call('Page.navigate',{'url':self.live_server_url+reverse('estoque:despesas_diarias')})
                    t.wait("document.readyState==='complete' && !!document.getElementById('confirmacaoLancamentoDespesa')")
                    self.assertTrue(t.evaluate("document.getElementById('confirmacaoLancamentoDespesa').hidden"))
                    t.evaluate("document.querySelector('[data-tipo-despesa=empresa]').click();document.querySelector('[data-grupo-chave=alimentacao]').click();document.querySelector('.despesa-atalho-empresa:not([hidden])').click();document.getElementById('valorDespesaDiaria').value='35,50';document.getElementById('dataDespesaDiaria').value='"+ontem.isoformat()+"';document.getElementById('contaSaidaDespesaDiaria').value='"+str(self.caixa.pk)+"';document.getElementById('operadorDespesaDiaria').value='"+self.operador.nome+"';document.getElementById('btnSalvarDespesaDiaria').click()")
                    t.wait("document.readyState==='complete' && !!document.getElementById('confirmacaoLancamentoDespesa') && !document.getElementById('confirmacaoLancamentoDespesa').hidden",timeout=30)
                    texto = t.evaluate("document.getElementById('confirmacaoLancamentoDespesa').textContent")
                    for valor in ('Despesa lançada com sucesso!','R$ 35,50','Almoço',ontem.strftime('%d/%m/%Y'),self.caixa.nome,'Lançamento retroativo'):
                        self.assertIn(valor,texto)
                    self.assertEqual(t.evaluate("document.getElementById('valorDespesaDiaria').value"),'')
                    self.assertEqual(t.evaluate("document.getElementById('dataDespesaDiaria').value"),timezone.localdate().isoformat())
                    self.assertTrue(t.evaluate("!!document.querySelector('#formDespesaDiaria #confirmacaoLancamentoDespesa')"))
                    self.assertEqual(t.evaluate("document.querySelectorAll('.despesa-alert').length"),0)
                    t.call('Page.reload')
                    t.wait("document.readyState==='complete' && !!document.getElementById('dadosConfirmacaoDespesa') && document.getElementById('dadosConfirmacaoDespesa').textContent.trim()==='null' && !document.getElementById('confirmacaoLancamentoDespesa').hidden",timeout=30)
                    (out/f'sucesso-{width}.png').write_bytes(base64.b64decode(t.call('Page.captureScreenshot',{'format':'png'})['data']))
                    self.assertEqual(t.evaluate('window.errosConfirmacao'),[])
                    t.evaluate("document.getElementById('valorDespesaDiaria').value='10';document.getElementById('valorDespesaDiaria').dispatchEvent(new Event('input',{bubbles:true}))")
                    self.assertTrue(t.evaluate("document.getElementById('confirmacaoLancamentoDespesa').hidden"))
                    t.call('Page.reload')
                    t.wait("document.readyState==='complete' && document.getElementById('confirmacaoLancamentoDespesa')?.hidden===true")
                finally:
                    chrome.stop()

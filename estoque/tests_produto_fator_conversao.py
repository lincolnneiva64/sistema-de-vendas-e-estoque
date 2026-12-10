from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase
from django.urls import reverse

from offline.browser_support import Chrome
from .forms import ProdutoForm
from .models import Produto
from .tests_protecao_custos_cadastro import CadastroCustosTests


class FatorConversaoTests(TestCase):
    setUp = CadastroCustosTests.setUp
    dados = CadastroCustosTests.dados

    def test_cadastro_recusa_fator_invalido_sem_gravar(self):
        for fator in ['', '0', '-1', '-0.5']:
            with self.subTest(fator=fator):
                response = self.client.post(reverse('estoque:cadastrar_produto'),
                    self.dados(vende_fracionado='True', fator_conversao=fator))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['form'].errors['fator_conversao'],
                                 ['Informe um fator de conversão maior que zero.'])
                self.assertFalse(Produto.objects.exists())

    def test_edicao_recusa_fator_invalido_sem_alterar(self):
        form = ProdutoForm(self.dados(vende_fracionado='True'))
        self.assertTrue(form.is_valid(), form.errors)
        produto = form.save()
        antes = Produto.objects.values().get(pk=produto.pk)
        for fator in ['', '0', '-1']:
            with self.subTest(fator=fator):
                response = self.client.post(reverse('estoque:produto_editar', args=[produto.pk]),
                    self.dados(vende_fracionado='True', fator_conversao=fator))
                self.assertEqual(response.status_code, 200)
                self.assertIn('fator_conversao', response.context['form'].errors)
                self.assertEqual(Produto.objects.values().get(pk=produto.pk), antes)

    def test_decimais_positivos_e_nao_fracionados_preservados(self):
        for fator in ['0.5', '2.75', '12']:
            with self.subTest(fator=fator):
                form = ProdutoForm(self.dados(nome='Fracionado fator ' + fator,
                                              vende_fracionado='True', fator_conversao=fator))
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.save().fator_conversao, Decimal(fator))
        for fator in ['', '0', '-1']:
            with self.subTest(nao_fracionado=fator):
                form = ProdutoForm(self.dados(nome='Sem fracionamento fator ' + (fator or 'vazio'),
                                              vende_fracionado='False', fator_conversao=fator))
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.save().fator_conversao, 0)


CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


@skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
class FatorConversaoBrowserTests(StaticLiveServerTestCase):
    host = '127.0.0.1'
    setUp = CadastroCustosTests.setUp
    dados = CadastroCustosTests.dados

    def test_aviso_bloqueio_e_correcao_no_cadastro_e_edicao(self):
        form = ProdutoForm(self.dados(vende_fracionado='True'))
        self.assertTrue(form.is_valid(), form.errors)
        produto = form.save()
        with TemporaryDirectory(prefix='produto-fator-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value, 'url': self.live_server_url})
                for rota in [reverse('estoque:cadastrar_produto'),
                             reverse('estoque:produto_editar', args=[produto.pk])]:
                    tab.call('Page.navigate', {'url': self.live_server_url + rota})
                    tab.wait('document.readyState === "complete" && !!document.getElementById("fator_visual")')
                    resultado = tab.evaluate('''(() => {
                        const fator = document.getElementById('fator_visual');
                        const fracionado = document.getElementById('vende_fracionado_visual');
                        const aviso = document.getElementById('erro-fator-conversao');
                        const form = document.getElementById('form-produto');
                        let envios = 0;
                        form.addEventListener('submit', e => { envios++; e.preventDefault(); });
                        const mudar = (campo, valor) => {
                            campo.value = valor;
                            campo.dispatchEvent(new Event('input', {bubbles:true}));
                            campo.dispatchEvent(new Event('change', {bubbles:true}));
                        };
                        mudar(fracionado, 'True');
                        const invalidos = ['', '0', '-1', '-0,5'].map(valor => {
                            mudar(fator, valor);
                            const bloqueado = !fator.checkValidity() && !aviso.hidden
                                && aviso.textContent === 'Informe um fator de conversão maior que zero.'
                                && getComputedStyle(fator).borderTopColor === 'rgb(220, 53, 69)'
                                && getComputedStyle(aviso).color === 'rgb(176, 42, 55)'
                                && getComputedStyle(aviso).fontWeight === '700';
                            form.dispatchEvent(new Event('submit', {bubbles:true, cancelable:true}));
                            return bloqueado && envios === 0;
                        });
                        const validos = ['0,5', '2.75', '12'].map(valor => {
                            mudar(fator, valor);
                            return fator.checkValidity() && aviso.hidden
                                && fator.getAttribute('aria-invalid') === 'false';
                        });
                        mudar(fator, '');
                        mudar(fracionado, 'False');
                        return {invalidos, validos, semFracionamento: fator.checkValidity() && aviso.hidden && !fator.required};
                    })()''')
                    self.assertEqual(resultado, {'invalidos': [True]*4, 'validos': [True]*3,
                                                 'semFracionamento': True}, rota)
            finally:
                chrome.stop()

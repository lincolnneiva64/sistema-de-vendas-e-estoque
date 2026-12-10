"""Validação de cadastro e feedback de criação; nunca usa o Neon operacional."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase
from django.urls import reverse

from estoque.models import Fornecedor, ProdutoFornecedor, Produto
from .models import Inventario, ItemInventario, RodadaContagem, EventoInventario
from .tests import produto
from .tests_browser import CHROME
from offline.browser_support import Chrome


class FornecedorFixture:
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_superuser('criacao-fornecedor', '', 'fixture')
        self.client.force_login(self.user)
        self.fornecedor = Fornecedor.objects.create(nome='Fornecedor ficticio')
        self.valido = produto(nome='Produto valido ficticio')
        self.invalido = produto(nome='Produto UN duplicada ficticio', unidade_compra='UN', unidade_venda_1='UN',
                                unidade_venda_2='UN', vende_fracionado=True, fator_conversao=12)
        for p in (self.valido, self.invalido):
            ProdutoFornecedor.objects.create(produto=p, fornecedor=self.fornecedor)
        self.url = reverse('inventario:lista')


class CriacaoFornecedorFeedbackTests(FornecedorFixture, TestCase):
    def test_bloqueio_informa_produto_preserva_selecao_e_reverte_criacao_inteira(self):
        antes = list(Produto.objects.order_by('pk').values())
        response = self.client.post(self.url, {'criterio':'fornecedor','fornecedor':self.fornecedor.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-criacao-rejeitada')
        self.assertContains(response, f'Produto #{self.invalido.pk}')
        self.assertContains(response, self.invalido.nome)
        self.assertContains(response, 'A unidade fracionada (UN) é igual à unidade principal (UN).')
        self.assertContains(response, 'confira a unidade de compra e a unidade fracionada, que devem ser diferentes')
        self.assertContains(response, 'Nenhuma conferência foi criada.')
        self.assertContains(response, 'id="nova-conferencia" open')
        self.assertEqual(response.context['criterio_criacao'], 'fornecedor')
        self.assertEqual(response.context['fornecedor_criacao'], str(self.fornecedor.pk))
        for model in (Inventario, ItemInventario, RodadaContagem, EventoInventario):
            self.assertEqual(model.objects.count(), 0)
        self.assertEqual(antes, list(Produto.objects.order_by('pk').values()))

    def test_selecao_manual_preservada_no_retorno_sem_javascript(self):
        response = self.client.post(self.url, {'criterio': 'manual',
            'produtos': [self.valido.pk, self.invalido.pk], 'categoria': self.valido.categoria,
            'fornecedor': self.fornecedor.pk})
        self.assertEqual(response.status_code, 200)
        for produto in (self.valido, self.invalido):
            self.assertContains(response, f'value="{produto.pk}" checked')
        self.assertEqual(response.context['criterio_criacao'], 'manual')
        self.assertEqual(response.context['fornecedor_criacao'], str(self.fornecedor.pk))
        self.assertEqual(response.context['categoria_criacao'], self.valido.categoria)
        self.assertFalse(Inventario.objects.exists())

    def test_erro_explicita_unidade_ausente_e_fator_invalido(self):
        casos = [
            ({'unidade_venda_2': ''}, 'A unidade fracionada não foi informada.', 'informe a unidade fracionada'),
            ({'unidade_venda_2': 'UN', 'fator_conversao': 0}, 'O fator de conversão está vazio, zerado ou negativo.', 'informe um fator de conversão maior que zero'),
            ({'fator_conversao': -1}, 'O fator de conversão está vazio, zerado ou negativo.', 'informe um fator de conversão maior que zero'),
            ({'unidade_venda_1': '', 'unidade_compra': ''}, 'unidade principal não informada', 'informe a unidade de compra'),
        ]
        for alteracoes, problema, correcao in casos:
            with self.subTest(alteracoes=alteracoes):
                Produto.objects.filter(pk=self.invalido.pk).update(unidade_venda_1='CX', unidade_compra='CX',
                    unidade_venda_2='UN', fator_conversao=12)
                Produto.objects.filter(pk=self.invalido.pk).update(**alteracoes)
                response = self.client.post(self.url, {'criterio': 'fornecedor', 'fornecedor': self.fornecedor.pk})
                self.assertContains(response, self.invalido.nome)
                self.assertContains(response, problema)
                self.assertContains(response, correcao)
                self.assertContains(response, 'Nenhuma conferência foi criada.')
                for model in (Inventario, ItemInventario, RodadaContagem, EventoInventario):
                    self.assertFalse(model.objects.exists())

    def test_cadastro_valido_cria_conferencia_normalmente_sem_mudar_estoque(self):
        Produto.objects.filter(pk=self.invalido.pk).update(unidade_compra='CX', unidade_venda_1='CX')
        antes = list(Produto.objects.order_by('pk').values())
        response = self.client.post(self.url, {'criterio':'fornecedor','fornecedor':self.fornecedor.pk})
        self.assertEqual(response.status_code, 302)
        conferencia = Inventario.objects.get()
        self.assertEqual(response.url, reverse('inventario:detalhe', args=[conferencia.pk]))
        self.assertEqual(conferencia.itens.count(), 2)
        self.assertEqual(RodadaContagem.objects.count(), 2)
        self.assertEqual(EventoInventario.objects.filter(acao='criado').count(), 1)
        self.assertEqual(antes, list(Produto.objects.order_by('pk').values()))


@skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
class CriacaoFornecedorBrowserTests(FornecedorFixture, StaticLiveServerTestCase):
    def test_erro_visivel_sem_duplo_post_e_nova_tentativa_valida_desktop_mobile(self):
        with TemporaryDirectory(prefix='criacao-fornecedor-') as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                tab.call('Page.navigate', {'url':self.live_server_url+self.url+'?nova=1'})
                tab.wait('window.inventarioFeedbackPronto && !!document.querySelector("[data-criar-conferencia]")')
                tab.evaluate('''document.querySelectorAll('input[name=produtos]').forEach(c => {c.checked = true;});
                    const busca = document.getElementById('busca-produtos'); busca.value = 'ficticio';
                    busca.dispatchEvent(new Event('input', {bubbles:true}));''')
                tab.evaluate('window.originalFetch=fetch;window.posts=0;window.fetch=(...args)=>{if(args[1]?.method==="POST")posts++;return originalFetch(...args)};true')
                for n, width in enumerate((1366, 390, 320), 1):
                    tab.call('Emulation.setDeviceMetricsOverride', {'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
                    tab.evaluate('document.querySelector("select[name=criterio]").value="fornecedor";document.querySelector("select[name=fornecedor]").value='+repr(str(self.fornecedor.pk))+';const b=document.querySelector("[data-criar-conferencia] button");b.click();b.click();true')
                    tab.wait('document.querySelector("[data-criar-conferencia] [data-feedback][role=alert]")?.textContent.includes("Nenhuma conferência foi criada") && !document.querySelector("[data-criar-conferencia] button").disabled')
                    text = tab.evaluate('document.querySelector("[data-feedback]").textContent')
                    self.assertIn(f'Produto #{self.invalido.pk}', text)
                    self.assertIn(self.invalido.nome, text)
                    self.assertIn('A unidade fracionada (UN) é igual à unidade principal (UN).', text)
                    self.assertIn('confira a unidade de compra e a unidade fracionada', text)
                    estilo = tab.evaluate('''(() => {
                        const aviso = document.querySelector('[data-feedback]');
                        const css = getComputedStyle(aviso);
                        return [css.color, css.fontWeight, css.borderTopColor,
                            getComputedStyle(aviso, '::before').content.includes('⚠')];
                    })()''')
                    self.assertEqual(estilo, ['rgb(176, 42, 55)', '700', 'rgb(220, 53, 69)', True])
                    self.assertNotIn('pode ter sido registrada', text)
                    self.assertEqual(tab.evaluate('posts'), n)
                    self.assertEqual(tab.evaluate('document.querySelector("select[name=fornecedor]").value'), str(self.fornecedor.pk))
                    self.assertEqual(tab.evaluate('document.querySelectorAll("input[name=produtos]:checked").length'), 2)
                    self.assertEqual(tab.evaluate('document.getElementById("busca-produtos").value'), 'ficticio')
                    self.assertTrue(tab.evaluate('document.getElementById("nova-conferencia").open'))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    self.assertEqual(Inventario.objects.count(), 0)
                # Correção exclusivamente da fixture, simulando revisão pelo operador.
                Produto.objects.filter(pk=self.invalido.pk).update(unidade_compra='CX', unidade_venda_1='CX')
                tab.evaluate('document.querySelector("[data-criar-conferencia] button").click();true')
                tab.wait('location.pathname.includes("/sessao/") && !!document.querySelector(".painel-inventario")')
                self.assertEqual(Inventario.objects.count(), 1)
                self.assertEqual(ItemInventario.objects.count(), 2)
                self.assertEqual(Produto.objects.get(pk=self.valido.pk).quantidade, 10)
                self.assertEqual(Produto.objects.get(pk=self.invalido.pk).quantidade, 10)
            finally:
                chrome.stop()

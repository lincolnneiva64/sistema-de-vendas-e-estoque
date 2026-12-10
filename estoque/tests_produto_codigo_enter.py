from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse

from offline.browser_support import Chrome
from .forms import ProdutoForm
from .tests_protecao_custos_cadastro import CadastroCustosTests


CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


@skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
class ProdutoCodigoEnterTests(StaticLiveServerTestCase):
    host = '127.0.0.1'
    setUp = CadastroCustosTests.setUp
    dados = CadastroCustosTests.dados

    def test_resposta_tardia_do_nome_nao_rouba_foco_da_categoria(self):
        form = ProdutoForm(self.dados(vende_fracionado='True'))
        self.assertTrue(form.is_valid(), form.errors)
        produto = form.save()
        with TemporaryDirectory(prefix='produto-enter-race-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value, 'url': self.live_server_url})
                for rota in [reverse('estoque:cadastrar_produto'), reverse('estoque:produto_editar', args=[produto.pk])]:
                    tab.call('Page.navigate', {'url': self.live_server_url + rota})
                    tab.wait('document.readyState === "complete" && !!document.getElementById("id_codigo")')
                    tab.evaluate('''window.pendentes = []; window.fetch = () => new Promise(resolve => {
                    pendentes.push((existe = false) => resolve({json: async () => ({existe})}));
                    });''')
                    for ciclo in range(20):
                        with self.subTest(rota=rota, ciclo=ciclo):
                            tab.evaluate('''pendentes = []; document.getElementById('id_nome').value = 'Nome fictício';
                                document.getElementById('id_nome').dispatchEvent(new Event('input', {bubbles:true}));
                                document.getElementById('id_nome').focus();''')
                            self.tecla(tab, 'Enter', 13)
                            self.tecla(tab, 'Enter', 13)
                            self.assertEqual(tab.evaluate('pendentes.length'), 1)
                            # O usuário continua com Tab enquanto a consulta está pendente.
                            self.tecla(tab, 'Tab', 9)
                            self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_codigo')
                            self.tecla(tab, 'Enter', 13)
                            self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_categoria')
                            tab.evaluate('(async () => { pendentes.forEach(resolve => resolve()); await new Promise(requestAnimationFrame); })()')
                            self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_categoria')
                    # Nome duplicado atual continua impedindo o avanço.
                    tab.evaluate('''pendentes = []; document.getElementById('id_nome').focus();
                        document.getElementById('id_nome').dispatchEvent(new Event('input', {bubbles:true}));''')
                    self.tecla(tab, 'Enter', 13)
                    tab.evaluate('(async () => { pendentes[0](true); await new Promise(requestAnimationFrame); })()')
                    self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_nome')
                    self.assertIn('Já existe', tab.evaluate('document.getElementById("erro-nome").textContent'))
                    # Uma resposta de nome anterior não valida nem reposiciona o novo nome.
                    tab.evaluate('''pendentes = []; document.getElementById('id_nome').dispatchEvent(new Event('input', {bubbles:true}));''')
                    self.tecla(tab, 'Enter', 13)
                    tab.evaluate('''document.getElementById('id_nome').value = 'Nome alterado enquanto consulta';
                        document.getElementById('id_nome').dispatchEvent(new Event('input', {bubbles:true}));''')
                    tab.evaluate('(async () => { pendentes[0](true); await new Promise(requestAnimationFrame); })()')
                    self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_nome')
                    self.assertEqual(tab.evaluate('document.getElementById("erro-nome").textContent'), '')
            finally:
                chrome.stop()

    @staticmethod
    def tecla(tab, tecla, codigo):
        for tipo in ['keyDown', 'keyUp']:
            tab.call('Input.dispatchKeyEvent', {'type': tipo, 'key': tecla, 'code': tecla,
                                              'windowsVirtualKeyCode': codigo})

    def test_vinte_ciclos_consecutivos_nome_codigo_categoria(self):
        form = ProdutoForm(self.dados(vende_fracionado='True'))
        self.assertTrue(form.is_valid(), form.errors)
        produto = form.save()
        antes = type(produto).objects.values().get(pk=produto.pk)
        with TemporaryDirectory(prefix='produto-enter-20-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value, 'url': self.live_server_url})
                for rota in [reverse('estoque:cadastrar_produto'), reverse('estoque:produto_editar', args=[produto.pk])]:
                    tab.call('Page.navigate', {'url': self.live_server_url + rota})
                    tab.wait('document.readyState === "complete" && !!document.getElementById("id_codigo")')
                    tab.evaluate('''window.focos = []; document.addEventListener('focusin', e => focos.push(e.target.id));
                        window.consultas = 0; const originalFetch = window.fetch;
                        window.fetch = (...args) => { consultas++; return originalFetch(...args); };''')
                    for ciclo in range(20):
                        with self.subTest(rota=rota, ciclo=ciclo):
                            tab.evaluate('''document.getElementById('id_nome').value = 'Produto fictício Enter';
                                document.getElementById('id_nome').dispatchEvent(new Event('input', {bubbles:true}));
                                document.getElementById('id_nome').focus(); focos = [];
                                document.getElementById('id_codigo').value = ''' + repr('ABC-123' if ciclo % 2 else '') + ';')
                            self.tecla(tab, 'Enter', 13)
                            tab.wait('document.activeElement.id === "id_codigo"')
                            self.tecla(tab, 'Enter', 13)
                            tab.evaluate('(async () => { await new Promise(requestAnimationFrame); })()')
                            self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_categoria')
                            self.assertEqual(tab.evaluate('focos'), ['id_codigo', 'id_categoria'])
                    self.assertEqual(tab.evaluate('consultas'), 20)
                self.assertEqual(type(produto).objects.count(), 1)
                self.assertEqual(type(produto).objects.values().get(pk=produto.pk), antes)
            finally:
                chrome.stop()

    def test_enter_codigo_opcional_no_cadastro_e_edicao(self):
        form = ProdutoForm(self.dados(vende_fracionado='True'))
        self.assertTrue(form.is_valid(), form.errors)
        produto = form.save()
        with TemporaryDirectory(prefix='produto-codigo-enter-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {
                    'name': 'sessionid', 'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                })
                for rota in [reverse('estoque:cadastrar_produto'),
                             reverse('estoque:produto_editar', args=[produto.pk])]:
                    tab.call('Page.navigate', {'url': self.live_server_url + rota})
                    tab.wait('document.readyState === "complete" && !!document.getElementById("id_codigo")')
                    tab.evaluate('document.getElementById("id_nome").value = "Produto teste Enter"; document.getElementById("id_nome").focus()')
                    tab.call('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13})
                    tab.call('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13})
                    tab.wait('document.activeElement.id === "id_codigo"')
                    for codigo in ['', 'ABC-123']:
                        with self.subTest(rota=rota, codigo=codigo):
                            tab.evaluate('document.getElementById("id_codigo").value = ' + repr(codigo)
                                         + '; document.getElementById("id_codigo").focus()')
                            self.assertFalse(tab.evaluate('document.getElementById("id_codigo").required'))
                            tab.call('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13})
                            tab.call('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13})
                            tab.evaluate('(async () => { await new Promise(requestAnimationFrame); })()')
                            self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_categoria',
                                             tab.evaluate('document.activeElement.outerHTML'))
                    # F2 continua voltando de Categoria para Código.
                    tab.call('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'F2', 'code': 'F2', 'windowsVirtualKeyCode': 113})
                    self.assertEqual(tab.evaluate('document.activeElement.id'), 'id_codigo')
                    tab.call('Emulation.setDeviceMetricsOverride', {
                        'width': 390, 'height': 844, 'deviceScaleFactor': 1, 'mobile': True,
                    })
                    for codigo in ['', 'ABC-123']:
                        with self.subTest(rota=rota, codigo=codigo, mobile=True):
                            tab.evaluate('document.getElementById("id_codigo").value = ' + repr(codigo)
                                         + '; document.getElementById("id_codigo").focus()')
                            tab.call('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13})
                            tab.call('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13})
                            tab.evaluate('(async () => { await new Promise(requestAnimationFrame); })()')
                            self.assertEqual(tab.evaluate('document.activeElement.dataset.produtoSelectTrigger'), 'id_categoria')
                    tab.call('Emulation.clearDeviceMetricsOverride')
            finally:
                chrome.stop()

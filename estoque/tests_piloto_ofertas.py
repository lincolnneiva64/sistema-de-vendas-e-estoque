from tempfile import TemporaryDirectory
from pathlib import Path
from base64 import b64decode
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline.browser_support import Chrome
from . import tests_sugestoes_vendas as s
from .models import Atendimento


class Ofertas(StaticLiveServerTestCase):
    reset_sequences=True
    nota=s.SugestoesVendasBrowserTests.nota
    setUp=s.SugestoesVendasBrowserTests.setUp
    abrir=s.SugestoesVendasBrowserTests.abrir

    def test_espontaneo_e_recusa(self):
        self.nota(self.outro,'UN',1,'5')
        with TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab()
                self.abrir(tab,390)
                self.assertFalse(Atendimento.objects.exists())
                s.SugestoesVendasBrowserTests.lancar_manual(self,tab)
                tab.wait("!!document.querySelector('.origemVisita')")
                tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click();true")
                tab.wait("!!document.querySelector('.recusarSugestao')")
                self.assertEqual(tab.evaluate("document.querySelectorAll('.sugestoes-venda article').length"),1)
                self.assertEqual(tab.evaluate("piloto.pacote().acoes.find(e=>e.tipo==='Consulta').base[0].preco"),'5')
                pasta=Path(self.enterContext(TemporaryDirectory()))
                (pasta/'venda-390.png').write_bytes(b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                tab.evaluate("document.querySelector('.recusarSugestao').click();true")
                tab.wait("!document.querySelector('.sugestoes-venda article')")
                tab.evaluate("document.querySelector('[data-fechar]').click();document.querySelector('[data-aba=tratados]').click();true")
                tab.wait("!!document.querySelector('#tratados button')")
                tab.evaluate("document.querySelector('#tratados button').click();document.querySelector('#fecharVisita').click();document.querySelector('#btnSugestoesProdutosVenda').click();true")
                tab.wait("!!document.querySelector('.sugestoes-venda-adicionar')")
                tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').click();true")
                tab.wait("!!document.querySelector('.origemVisita[data-oferta]')")
                tab.evaluate("document.querySelector('.origemVisita[data-oferta]').closest('tr').click();true")
                tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Delete',code='Delete',windowsVirtualKeyCode=46))
                tab.wait("!!document.querySelector('#btn-confirmar-excluir')")
                tab.evaluate("document.querySelector('#btn-confirmar-excluir').click();true")
                tab.wait("piloto.pacote().acoes.at(-1).tipo==='Retirado'")
                tab.wait("document.querySelector('#visitaBar span').textContent==='Salvo'")
                visita=Atendimento.objects.get()
                self.assertEqual(visita.acoes.filter(dados__tipo='Recusou').count(),1)
                self.assertEqual(visita.acoes.filter(dados__tipo='Retirado').count(),1)
                self.assertEqual(tab.evaluate('window.errosJS'),[])
            finally:
                browser.stop()

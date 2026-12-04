"""Browser-only calculator, exercised on the full purchase page in isolated PostgreSQL."""
import base64
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection

from offline.browser_support import Chrome
from .tests_compra_pre_revisao import CompraPreRevisaoFixture


class CalculadoraCompraBrowserTests(CompraPreRevisaoFixture, StaticLiveServerTestCase):
    def tecla(self, tab, key, code=None):
        dados = {'key': key, 'code': code or key}
        if code and code.startswith('Numpad'):
            dados.update(location=3, isKeypad=True)
        tab.call('Input.dispatchKeyEvent', {'type': 'keyDown', **dados})
        tab.call('Input.dispatchKeyEvent', {'type': 'keyUp', **dados})

    def conta(self, tab, conta, esperado, numerico=False):
        tab.evaluate("document.querySelector('#calculadoraCompra [data-calc=limpar]').click();document.getElementById('visorCalculadoraCompra').focus()")
        codigos = {'.': 'NumpadDecimal', '/': 'NumpadDivide', '*': 'NumpadMultiply',
                   '+': 'NumpadAdd', '-': 'NumpadSubtract'}
        for key in conta:
            code = ('Numpad' + key if key.isdigit() else codigos.get(key)) if numerico else None
            self.tecla(tab, key, code)
        self.tecla(tab, 'Enter', 'NumpadEnter' if numerico else 'Enter')
        self.assertEqual(tab.evaluate("document.getElementById('visorCalculadoraCompra').value"), esperado,
                         tab.evaluate("({foco:document.activeElement.id,status:statusCalculadoraCompra.textContent,erros:errosCalc})"))

    def test_desktop_teclado_arrasto_e_isolamento_da_compra(self):
        self.verificar(False)

    def test_mobile_toque_preservacao_e_copia(self):
        self.verificar(True)

    def verificar(self, mobile):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['USER'], 'inventario_fixture')
        with TemporaryDirectory(prefix='calculadora-compra-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.setCookie', {'name': settings.SESSION_COOKIE_NAME,
                    'value': self.client.cookies[settings.SESSION_COOKIE_NAME].value, 'url': self.live_server_url})
                tab.call('Emulation.setDeviceMetricsOverride', {'width': 390 if mobile else 1366,
                    'height': 844 if mobile else 900, 'deviceScaleFactor': 1, 'mobile': mobile})
                tab.call('Page.navigate', {'url': self.live_server_url + self.editar_url + '?continuar_itens=1'})
                tab.wait("document.readyState==='complete' && !!document.getElementById('calculadoraCompra')")
                tab.wait("performance.now()>2000")
                self.assertTrue(tab.evaluate("document.getElementById('calculadoraCompra').hidden"))
                self.assertEqual(tab.evaluate("document.querySelectorAll('[data-abrir-calculadora]').length"), 1)
                self.assertEqual(tab.evaluate("document.querySelectorAll('[data-abrir-calculadora-compra]').length"), 0)
                self.assertTrue(tab.evaluate("(()=>{const e=document.querySelector('[data-abrir-calculadora]'),r=e.getBoundingClientRect();return r.width===44&&r.height===44&&getComputedStyle(e).borderRadius==='50%'&&!!e.querySelector('svg')&&e.title==='Calculadora'&&e.textContent.trim()===''})()"))
                self.assertTrue(tab.evaluate("document.querySelector('[data-abrir-calculadora]').getBoundingClientRect().bottom<document.getElementById('botao-voltar-topo').getBoundingClientRect().top"))
                pasta = Path('artifacts/calculadora-padrao-final-20261204')
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta/('compras-mobile-fechada.png' if mobile else 'compras-desktop-fechada.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot', {'format':'png'})['data']))
                # Any unexpected submission or HTTP request during calculator use is a failure.
                tab.evaluate("""window.chamadasCalc=[];window.enviosCalc=0;window.errosCalc=[];
                    addEventListener('error',e=>errosCalc.push(e.message));
                    addEventListener('unhandledrejection',e=>errosCalc.push(String(e.reason)));
                    window.fetch=(...args)=>{chamadasCalc.push(String(args[0]));return Promise.reject(Error('Requisicao inesperada'))};
                    XMLHttpRequest.prototype.send=function(){chamadasCalc.push('XHR');throw Error('XHR inesperado')};
                    formCompra.addEventListener('submit',e=>{e.preventDefault();enviosCalc++},true);
                    window.formularioAntes=JSON.stringify(Array.from(new FormData(formCompra)));
                    window.itensAntes=document.getElementById('totalCompra').textContent;
                    document.querySelector('[data-abrir-calculadora]').click();true""")
                if not mobile:
                    self.assertEqual(tab.evaluate('document.documentElement.clientWidth-calculadoraCompra.getBoundingClientRect().right'), 8)
                    self.assertTrue(tab.evaluate("(()=>{const r=document.createRange();r.selectNodeContents(document.querySelector('.valor-total-item'));return r.getBoundingClientRect().right<calculadoraCompra.getBoundingClientRect().left})()"))
                # Mouse/touch use the actual rendered keys, including the multiplication button.
                for teclas, esperado in [('23×2=', '46'), ('C23×2=', '46'), ('C23+2=', '25'),
                                          ('C23−2=', '21'), ('C23÷2=', '11,5'), ('C200-10%=', '180')]:
                    for tecla in teclas.replace('−', '-'):
                        valor = 'limpar' if tecla == 'C' else tecla
                        ponto = tab.evaluate("(()=>{const b=document.querySelector('#calculadoraCompra [data-calc=\"" + valor + "\"]');const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                        if mobile:
                            tab.call('Input.dispatchTouchEvent', {'type':'touchStart', 'touchPoints':[ponto]})
                            tab.call('Input.dispatchTouchEvent', {'type':'touchEnd', 'touchPoints':[]})
                        else:
                            tab.call('Input.dispatchMouseEvent', {'type':'mousePressed', **ponto, 'button':'left', 'clickCount':1})
                            tab.call('Input.dispatchMouseEvent', {'type':'mouseReleased', **ponto, 'button':'left', 'clickCount':1})
                    tab.wait("visorCalculadoraCompra.value===" + repr(esperado))
                    self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), esperado)
                self.conta(tab, '23*2', '46')
                self.conta(tab, '23*2', '46', numerico=True)
                pasta = Path('artifacts/ajustes-compras-20261204')
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / ('46-mobile.png' if mobile else '46-desktop.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot', {'format':'png'})['data']))
                for conta, esperado in [('100+25,5', '125,5'), ('200-10%', '180'),
                        ('200+10%', '220'), ('200*10%', '20'), ('49/6', '8,1666666667'),
                        ('1000+2', '1002'), ('2+3*4', '14'), ('0,1+0,2', '0,3'),
                        ('5-10', '-5')]:
                    self.conta(tab, conta, esperado)
                self.conta(tab, '12.5*2', '25', numerico=True)
                self.conta(tab, '7/0', '7÷0')
                self.assertIn('zero', tab.evaluate("document.getElementById('statusCalculadoraCompra').textContent"))
                tab.evaluate("document.querySelector('#calculadoraCompra [data-calc=limpar]').click();document.getElementById('visorCalculadoraCompra').focus()")
                for key in '123': self.tecla(tab, key)
                self.tecla(tab, 'Backspace')
                self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '12')
                # Close/reopen using the same circular shortcut, retaining unfinished arithmetic.
                self.tecla(tab, '+')
                self.tecla(tab, 'Escape')
                self.assertTrue(tab.evaluate('calculadoraCompra.hidden'))
                self.assertTrue(tab.evaluate("document.activeElement===document.querySelector('[data-abrir-calculadora]')"))
                tab.evaluate("document.querySelector('[data-abrir-calculadora]').click()")
                self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '12+')
                for value in ('3', '='):
                    tab.evaluate("document.querySelector('#calculadoraCompra [data-calc=\"" + value + "\"]').click()")
                self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '15')
                tab.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:t=>{window.copiadoCalc=t;return Promise.resolve()}}});document.querySelector('#calculadoraCompra [data-calc=copiar]').click()")
                tab.wait("document.getElementById('statusCalculadoraCompra').textContent==='Resultado copiado.'")
                self.assertEqual(tab.evaluate('copiadoCalc'), '15')
                tab.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:()=>Promise.reject(Error('negado'))}});document.querySelector('#calculadoraCompra [data-calc=copiar]').click()")
                tab.wait("document.getElementById('statusCalculadoraCompra').textContent.includes('Ctrl+C')")
                self.assertEqual(tab.evaluate('visorCalculadoraCompra.selectionEnd-visorCalculadoraCompra.selectionStart'), 2)
                if not mobile:
                    rect = tab.evaluate("(()=>{const r=document.querySelector('#calculadoraCompra header').getBoundingClientRect();return {x:r.x+60,y:r.y+20}})()")
                    tab.call('Input.dispatchMouseEvent', {'type':'mouseMoved', **rect})
                    tab.call('Input.dispatchMouseEvent', {'type':'mousePressed', **rect, 'button':'left', 'clickCount':1})
                    tab.call('Input.dispatchMouseEvent', {'type':'mouseMoved', 'x':rect['x']-350, 'y':rect['y']+80, 'button':'left', 'buttons':1})
                    tab.call('Input.dispatchMouseEvent', {'type':'mouseReleased', 'x':rect['x']-350, 'y':rect['y']+80, 'button':'left', 'clickCount':1})
                    self.assertLess(tab.evaluate('calculadoraCompra.getBoundingClientRect().left'), rect['x']-250)
                self.assertTrue(tab.evaluate("(()=>{const r=calculadoraCompra.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()"))
                self.assertEqual(tab.evaluate('chamadasCalc'), [])
                self.assertEqual(tab.evaluate('enviosCalc'), 0)
                self.assertEqual(tab.evaluate('errosCalc'), [])
                self.assertTrue(tab.evaluate('formularioAntes===JSON.stringify(Array.from(new FormData(formCompra)))'))
                self.assertTrue(tab.evaluate("itensAntes===document.getElementById('totalCompra').textContent"))
                self.assert_sem_efeitos()
                pasta = Path('artifacts/calculadora-compra-20261204')
                pasta.mkdir(parents=True, exist_ok=True)
                foto = tab.call('Page.captureScreenshot', {'format':'png'})
                (pasta / ('mobile.png' if mobile else 'desktop.png')).write_bytes(base64.b64decode(foto['data']))
            finally:
                chrome.stop()

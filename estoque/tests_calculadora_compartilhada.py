"""Shared calculator on the complete operational screens; isolated PostgreSQL."""
import base64
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from offline.browser_support import Chrome
from .tests_coleta_lista_mobile import ColetaFixture
from . import tests_calculadora_compra as compras


class CalculadoraCompartilhadaTests(ColetaFixture, StaticLiveServerTestCase):
    tecla = compras.CalculadoraCompraBrowserTests.tecla

    def setUp(self):
        super().setUp()
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'], 'inventario_fixture')
        self.pasta = Path('artifacts/calculadora-compartilhada-20261204')
        self.pasta.mkdir(parents=True, exist_ok=True)

    def telas(self):
        return [('produtos', reverse('estoque:home')), ('vendas', reverse('estoque:vendas')),
                ('lista-nova', reverse('estoque:sugestao_compra_fornecedor')),
                ('lista-edicao', self.url)]

    def test_medicao_abertura(self):
        resultados = []
        for nome, url in self.telas():
            self.assertEqual(self.client.get(url).status_code, 200)
            amostras = []
            for _ in range(3):
                inicio = time.perf_counter()
                with CaptureQueriesContext(connection) as sql:
                    resposta = self.client.get(url)
                self.assertEqual(resposta.status_code, 200)
                amostras.append(dict(ms=(time.perf_counter()-inicio)*1000, sql=len(sql), bytes=len(resposta.content)))
            resultados.append(dict(tela=nome, amostras=amostras))
        fase = os.environ.get('CALCULADORA_COMPARTILHADA_FASE', 'depois')
        (self.pasta / (fase + '.json')).write_text(json.dumps(resultados, indent=2), encoding='utf8')
        if fase == 'antes':
            with TemporaryDirectory(prefix='calc-layout-antes-', ignore_cleanup_errors=True) as perfil:
                chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', perfil).start()
                try:
                    tab = chrome.tab()
                    tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                        value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=390, height=844, deviceScaleFactor=1, mobile=True))
                    for nome, url in self.telas()[:3]:
                        tab.call('Page.navigate', {'url': self.live_server_url + url})
                        tab.wait("document.readyState==='complete' && performance.now()>2000")
                        foto = tab.call('Page.captureScreenshot', {'format':'png'})
                        (self.pasta / (nome+'-antes.png')).write_bytes(base64.b64decode(foto['data']))
                finally:
                    chrome.stop()

    def test_vendas_desktop_e_celular(self):
        self.verificar_telas([self.telas()[1]])

    def test_produtos_desktop_e_celular(self):
        self.verificar_telas([self.telas()[0]])

    def test_listas_criacao_edicao_desktop_e_celular(self):
        self.verificar_telas(self.telas()[2:])

    def clicar(self, tab, seletor, mobile):
        ponto = tab.evaluate("(()=>{const e=document.querySelector(" + json.dumps(seletor) + ");const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
        self.assertTrue(tab.evaluate("(()=>{const e=document.querySelector("+json.dumps(seletor)+");const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()"))
        if mobile:
            tab.call('Input.dispatchTouchEvent', dict(type='touchStart', touchPoints=[ponto]))
            tab.call('Input.dispatchTouchEvent', dict(type='touchEnd', touchPoints=[]))
        else:
            tab.call('Input.dispatchMouseEvent', dict(type='mousePressed', **ponto, button='left', clickCount=1))
            tab.call('Input.dispatchMouseEvent', dict(type='mouseReleased', **ponto, button='left', clickCount=1))

    def foto(self, tab, nome):
        (self.pasta / (nome+'.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot', {'format':'png'})['data']))

    def verificar_telas(self, telas):
        with TemporaryDirectory(prefix='calc-compartilhada-', ignore_cleanup_errors=True) as perfil:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', perfil).start()
            try:
                tab = chrome.tab()
                tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                for largura in (1366, 390, 320):
                    mobile = largura < 700
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=largura, height=844,
                             deviceScaleFactor=1, mobile=mobile))
                    for nome, url in telas:
                        with self.subTest(tela=nome, largura=largura):
                            tab.call('Page.navigate', {'url':self.live_server_url+url})
                            tab.wait("document.readyState==='complete' && performance.now()>2200 && (!document.getElementById('vendasAvisosSecundarios') || document.getElementById('vendasAvisosSecundarios').getAttribute('aria-busy')==='false')")
                            self.assertEqual(tab.evaluate("document.querySelectorAll('#calculadoraCompra').length"), 1)
                            self.assertTrue(tab.evaluate('calculadoraCompra.hidden'))
                            self.assertEqual(tab.evaluate("document.querySelector('[data-abrir-calculadora]').title"), 'Calculadora')
                            self.assertTrue(tab.evaluate("(()=>{const e=document.querySelector('[data-abrir-calculadora]'),r=e.getBoundingClientRect();return r.width===44&&r.height===44&&getComputedStyle(e).borderRadius==='50%'&&!!e.querySelector('svg')&&e.textContent.trim()===''})()"))
                            tab.call('Input.dispatchMouseEvent', dict(type='mouseMoved', x=2, y=2))
                            self.foto(tab, f'{nome}-{largura}-posicao')
                            posicao = tab.evaluate("(()=>{const ids=['calculadoraFerramentas','btn-topo-produtos','botao-voltar-topo','btnLocacoesOperacionaisVenda'];return ids.map(id=>{const e=document.getElementById(id);if(!e)return null;const r=e.getBoundingClientRect(),s=getComputedStyle(e);return {id,top:r.top,bottom:r.bottom,display:s.display,position:s.position,order:s.order}})})()")
                            if nome == 'vendas':
                                self.assertTrue(tab.evaluate("document.querySelector('[data-abrir-calculadora]').getBoundingClientRect().top>=document.getElementById('btnLocacoesOperacionaisVenda').getBoundingClientRect().bottom"), posicao)
                            else:
                                tab.evaluate("window.topoCalc=document.getElementById('btn-topo-produtos')||document.getElementById('botao-voltar-topo')")
                                self.assertTrue(tab.evaluate("document.getElementById('calculadoraFerramentas').contains(topoCalc)"))
                                self.assertTrue(tab.evaluate("document.querySelector('[data-abrir-calculadora]').getBoundingClientRect().bottom<topoCalc.getBoundingClientRect().top"), posicao)
                                cor = tab.evaluate("getComputedStyle(document.querySelector('[data-abrir-calculadora]')).backgroundColor")
                                self.assertEqual(cor, 'rgb(143, 29, 44)' if nome.startswith('lista') else 'rgb(37, 99, 235)')
                            self.assertTrue(tab.evaluate("(()=>{const r=document.querySelector('[data-abrir-calculadora]').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()"))
                            sobrepostos = tab.evaluate("""(()=>{const b=document.querySelector('[data-abrir-calculadora]').getBoundingClientRect();return [...document.querySelectorAll('input:not([type=hidden]),select,textarea,.valor-total-item')].filter(e=>!e.closest('#calculadoraCompra')&&e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.width&&r.height&&r.left<b.right&&r.right>b.left&&r.top<b.bottom&&r.bottom>b.top}).map(e=>e.id||e.name||e.className)})()""")
                            self.assertEqual(sobrepostos, [])
                            self.foto(tab, f'{nome}-{largura}-fechada')
                            tab.evaluate("""window.chamadasCalc=[];window.errosCalc=[];window.teclasForaCalc=0;window.enviosCalc=0;
                                addEventListener('error',e=>errosCalc.push(e.message));
                                addEventListener('unhandledrejection',e=>errosCalc.push(String(e.reason)));
                                document.addEventListener('keydown',()=>teclasForaCalc++,true);
                                document.addEventListener('submit',e=>{e.preventDefault();enviosCalc++},true);
                                const fetchOriginal=window.fetch;window.fetch=(url,...args)=>{chamadasCalc.push(String(url));return fetchOriginal(url,...args)};
                                const sendOriginal=XMLHttpRequest.prototype.send;XMLHttpRequest.prototype.send=function(...args){chamadasCalc.push('XHR');return sendOriginal.apply(this,args)};
                                window.estadoCalc=()=>JSON.stringify([...document.querySelectorAll('input,select,textarea')].filter(e=>!e.closest('#calculadoraCompra')).map(e=>[e.id,e.name,e.value,e.checked,e.disabled]));
                                window.estadoAntesCalc=estadoCalc();true""")
                            self.clicar(tab, '[data-abrir-calculadora]', mobile)
                            self.assertFalse(tab.evaluate('calculadoraCompra.hidden'))
                            for tecla in '23*2': self.tecla(tab, tecla)
                            self.tecla(tab, 'Enter', 'NumpadEnter')
                            self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '46')
                            self.foto(tab, f'{nome}-{largura}-aberta')
                            if not mobile:
                                ponto = tab.evaluate("(()=>{const r=document.querySelector('#calculadoraCompra header').getBoundingClientRect();return {x:r.x+60,y:r.y+20}})()")
                                esquerda = tab.evaluate('calculadoraCompra.getBoundingClientRect().left')
                                tab.call('Input.dispatchMouseEvent', dict(type='mouseMoved', **ponto))
                                tab.call('Input.dispatchMouseEvent', dict(type='mousePressed', **ponto, button='left', clickCount=1))
                                tab.call('Input.dispatchMouseEvent', dict(type='mouseMoved', x=ponto['x']-150, y=ponto['y']+20, button='left', buttons=1))
                                tab.call('Input.dispatchMouseEvent', dict(type='mouseReleased', x=ponto['x']-150, y=ponto['y']+20, button='left', clickCount=1))
                                self.assertLess(tab.evaluate('calculadoraCompra.getBoundingClientRect().left'), esquerda-100)
                            for valor in ('limpar', '2', '0', '0', '-', '1', '0', '%', '='):
                                self.clicar(tab, '#calculadoraCompra [data-calc="'+valor+'"]', mobile)
                            self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '180')
                            self.tecla(tab, 'Escape')
                            self.assertTrue(tab.evaluate('calculadoraCompra.hidden'))
                            self.assertTrue(tab.evaluate("document.activeElement===document.querySelector('[data-abrir-calculadora]')"))
                            self.clicar(tab, '[data-abrir-calculadora]', mobile)
                            self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '180')
                            self.tecla(tab, 'Delete')
                            for k, code in [('1','Numpad1'), ('.','NumpadDecimal'), ('5','Numpad5'), ('*','NumpadMultiply'), ('2','Numpad2')]:
                                self.tecla(tab, k, code)
                            self.tecla(tab, 'Backspace')
                            self.tecla(tab, '2', 'Numpad2')
                            self.tecla(tab, 'Enter', 'NumpadEnter')
                            self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '3')
                            # Ordinary fields remain usable while the calculator stays open.
                            tab.evaluate("window.campoForaCalc=[...document.querySelectorAll('input[type=text],input[type=search],textarea')].find(e=>!e.closest('#calculadoraCompra')&&!e.disabled&&!e.readOnly&&e.getClientRects().length);campoForaCalc.focus({preventScroll:true})")
                            self.tecla(tab, '9')
                            self.assertEqual(tab.evaluate('teclasForaCalc'), 1)
                            self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '3')
                            tab.evaluate('visorCalculadoraCompra.focus({preventScroll:true})')
                            self.tecla(tab, 'Escape')
                            self.clicar(tab, '[data-abrir-calculadora]', mobile)
                            self.clicar(tab, '[data-abrir-calculadora]', mobile)
                            self.assertTrue(tab.evaluate('calculadoraCompra.hidden'))
                            self.assertTrue(tab.evaluate('estadoCalc()===estadoAntesCalc'))
                            self.assertEqual(tab.evaluate('chamadasCalc'), [])
                            self.assertEqual(tab.evaluate('enviosCalc'), 0)
                            self.assertEqual(tab.evaluate('errosCalc'), [])
                            self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Rolagem horizontal nova')
                            if nome != 'vendas':
                                topo = '#btn-topo-produtos' if nome == 'produtos' else '#botao-voltar-topo'
                                altura = tab.evaluate('document.documentElement.scrollHeight-innerHeight')
                                if nome == 'produtos' or mobile or altura > 260:
                                    tab.evaluate("window.scrollTo({top:600,behavior:'instant'})")
                                    tab.wait("getComputedStyle(document.querySelector("+json.dumps(topo)+")).pointerEvents==='auto'")
                                    recolhido = tab.evaluate("document.querySelector("+json.dumps(topo)+").classList.contains('recolhido')")
                                    self.clicar(tab, topo, mobile)
                                    if recolhido:
                                        self.clicar(tab, topo, mobile)
                                    tab.wait('window.scrollY<3')
                            # Actual native text entry remains possible with the window open.
                            self.clicar(tab, '[data-abrir-calculadora]', mobile)
                            tab.evaluate("campoForaCalc.focus({preventScroll:true});campoForaCalc.select()")
                            tab.call('Input.dispatchKeyEvent', dict(type='keyDown', key='9', code='Digit9', text='9'))
                            tab.call('Input.dispatchKeyEvent', dict(type='keyUp', key='9', code='Digit9'))
                            self.assertEqual(tab.evaluate('campoForaCalc.value'), '9')
                            self.assertEqual(tab.evaluate('visorCalculadoraCompra.value'), '3')
                            self.assertEqual(tab.evaluate('enviosCalc'), 0)
                self.sem_operacoes()
            finally:
                chrome.stop()

"""Recibo e mensagem historica, somente no PostgreSQL descartavel."""
import base64
import json
import os
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from estoque import views
from estoque.models import Cliente, ContaReceber, OperacaoRecebimentoCliente, Venda
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque.tests_horarios_recebimentos_pedidos import Fixture
from offline.browser_support import Chrome


class SaldoMensagemTests(PostgreSQLIsoladoTests, TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_superuser('recibo-saldo','','fixture')
        self.client.force_login(self.user)
        self.hoje=timezone.localdate()

    def dividas(self, valores):
        cliente=Cliente.objects.create(nome='Cliente de recibo ficticio',whatsapp='91999999999')
        for valor in valores:
            venda=Venda.objects.create(cliente=cliente,data_venda=self.hoje,tipo_pagamento='A prazo',total=valor)
            ContaReceber.objects.create(cliente=cliente,venda=venda,data_emissao=self.hoje,
                data_vencimento=self.hoje,valor_original=valor,valor_em_aberto=valor)
        return cliente

    def receber(self, cliente, valor):
        return views._criar_operacao_recebimento_cliente(cliente,D(valor),self.hoje,'Dinheiro',usuario=self.user)['operacao']

    def test_parcial_distribuido_e_quitacao_preservam_divida_total(self):
        for valores,pago,restante,quantidade in [(['200','364'],'380','184',2),
                (['200','364'],'100','464',1),(['200','364'],'564','0',2)]:
            with self.subTest(pago=pago):
                cliente=self.dividas(valores)
                op=self.receber(cliente,pago)
                op.refresh_from_db()
                dados=views._dados_comprovante_operacao_recebimento(op)
                self.assertEqual(D(dados['saldo_anterior']),D('564'))
                self.assertEqual(D(dados['valor_pago']),D(pago))
                self.assertEqual(D(dados['saldo_atual']),D(restante))
                self.assertEqual(op.saldo_anterior-op.valor_aplicado,op.saldo_atual)
                self.assertEqual(len(dados['contas']),quantidade)
                with self.assertNumQueries(0):
                    mensagem=views._montar_mensagem_curta_confirmacao_recebimento(dados)
                linhas=mensagem.splitlines()
                i=next(i for i,l in enumerate(linhas) if l.startswith('Data informada:'))
                self.assertEqual(linhas[i+1],'Saldo anterior: R$ 564,00')
                self.assertEqual(linhas[i+2],f'Total pago: R$ {D(pago):.2f}'.replace('.',','))
                self.assertEqual(linhas[i+3],f'Saldo atual: R$ {D(restante):.2f}'.replace('.',','))

    def test_reenvio_apos_nova_compra_e_novo_pagamento_nao_mistura_saldos(self):
        cliente=self.dividas(['200','364'])
        op=self.receber(cliente,'380')
        congelado=deepcopy(op.comprovante_dados)
        conta=ContaReceber.objects.create(cliente=cliente,data_emissao=self.hoje,data_vencimento=self.hoje,
            valor_original=1000,valor_em_aberto=1000)
        self.receber(cliente,'50')
        op.refresh_from_db()
        self.assertEqual(op.comprovante_dados,congelado)
        r=self.client.get(reverse('estoque:receber_cliente_confirmado',args=[cliente.pk,op.pk]))
        texto=r.context['whatsapp_confirmacao']['mensagem']
        self.assertIn('Saldo anterior: R$ 564,00',texto)
        self.assertIn('Total pago: R$ 380,00',texto)
        self.assertIn('Saldo atual: R$ 184,00',texto)
        self.assertNotIn('1.134',texto)
        self.assertEqual(r.context['saldo_anterior_formatado'],'R$ 564,00')

    def test_snapshot_antigo_sem_chave_utiliza_campo_historico_da_operacao(self):
        cliente=self.dividas(['200','364']);op=self.receber(cliente,'380')
        dados=dict(op.comprovante_dados);dados.pop('saldo_anterior')
        op.comprovante_dados=dados
        self.assertEqual(views._dados_comprovante_operacao_recebimento(op)['saldo_anterior'],'564.00')

    def test_valor_historico_ausente_ou_invalido_nao_e_inventado(self):
        for valor in (None,'','invalido','NaN','Infinity','-1'):
            self.assertIn('Saldo anterior: Não registrado',views._montar_mensagem_curta_confirmacao_recebimento({'saldo_anterior':valor}))
        self.assertIn('Saldo anterior: R$ 0,00',views._montar_mensagem_curta_confirmacao_recebimento({'saldo_anterior':'0'}))


class ReciboCopiaBrowserTests(Fixture,PostgreSQLIsoladoTests,StaticLiveServerTestCase):
    host='127.0.0.1'

    def abrir(self,tab,width,modo='normal'):
        tab.call('Network.enable')
        tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
            value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=950,deviceScaleFactor=1,mobile=width<700))
        script=r'''
window.aberturas=[];window.posts=[];window.erros=[];
addEventListener('error',e=>erros.push(e.message));
window.open=()=>({opener:window,location:{set href(value){aberturas.push(value)}}});
const originalFetch=window.fetch.bind(window);
window.fetch=async(u,o)=>{
 if(o?.method==='POST')posts.push(String(u));
 const r=await originalFetch(u,o);
 if(r.headers.get('Content-Type')?.startsWith('image/png'))window.pngOrigem=r.clone().blob();
 return r;
};
window.pixels=async blob=>{
 const img=await createImageBitmap(blob),c=document.createElement('canvas');c.width=img.width;c.height=img.height;
 const ctx=c.getContext('2d');ctx.drawImage(img,0,0);
 const hash=await crypto.subtle.digest('SHA-256',ctx.getImageData(0,0,img.width,img.height).data);
 return {width:img.width,height:img.height,hash:Array.from(new Uint8Array(hash)).join(',')};
};
'''
        if modo=='sem-suporte':script+="Object.defineProperty(navigator,'clipboard',{value:undefined});"
        if modo=='permissao':script+="navigator.clipboard.write=()=>Promise.reject(new Error('permissao negada'));"
        if modo=='popup':script+="window.open=()=>null;"
        tab.call('Page.addScriptToEvaluateOnNewDocument',dict(source=script))
        tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:receber_cliente_confirmado',args=[self.cliente.pk,self.op.pk])))
        tab.wait("document.readyState==='complete'&&document.querySelector('#btn-copiar-comprovante-whatsapp')!==null")
        tab.wait("document.querySelector('#btn-copiar-comprovante-whatsapp').textContent.includes('comprovante')")

    def clicar(self,tab,selector,width):
        tab.evaluate('document.querySelector('+json.dumps(selector)+').scrollIntoView({block:"center",behavior:"instant"})')
        ponto=tab.evaluate('(()=>{const b=document.querySelector('+json.dumps(selector)+'),r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()')
        if width<700:
            tab.call('Emulation.setTouchEmulationEnabled',dict(enabled=True))
            tab.call('Input.dispatchTouchEvent',dict(type='touchStart',touchPoints=[ponto]))
            tab.call('Input.dispatchTouchEvent',dict(type='touchEnd',touchPoints=[]))
        else:
            for tipo in ('mousePressed','mouseReleased'):
                tab.call('Input.dispatchMouseEvent',dict(type=tipo,button='left',clickCount=1,**ponto))

    def captura(self,tab,nome):
        if os.environ.get('RECIBO_COPIA_VISUAL_OUT'):
            out=Path(os.environ['RECIBO_COPIA_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
            (out/(nome+'.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))

    def test_copia_png_real_abre_mensagem_sem_confirmar_e_preserva_financeiro(self):
        antes=self.retrato()
        for width in (1366,390,320):
            with self.subTest(width=width),TemporaryDirectory(prefix='recibo-copia-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                    self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('/comprovante/imagem/')).length"),0)
                    if width>700:
                        self.assertGreater(tab.evaluate("document.querySelector('#btn-ver-comprovante-visual').getBoundingClientRect().width"),200)
                        self.assertGreater(tab.evaluate("document.querySelector('#btn-copiar-comprovante-whatsapp').getBoundingClientRect().width"),200)
                    self.assertIn('Copiar comprovante e abrir WhatsApp',tab.evaluate("document.querySelector('#btn-copiar-comprovante-whatsapp').textContent"))
                    self.clicar(tab,'#btn-copiar-comprovante-whatsapp',width)
                    tab.wait('aberturas.length===1',timeout=30)
                    self.assertEqual(tab.evaluate('posts'),[])
                    self.op.refresh_from_db();self.assertEqual(self.op.status_recibo,'pendente')
                    self.assertEqual(self.retrato(),antes)
                    mensagem=unquote(tab.evaluate('aberturas[0]'))
                    self.assertIn('wa.me/5591999999999',mensagem)
                    self.assertIn('Saldo anterior: R$ 100,00',mensagem)
                    self.assertIn('Total pago: R$ 50,00',mensagem)
                    self.assertIn('Saldo atual: R$ 50,00',mensagem)
                    browser.browser.call('Browser.grantPermissions',dict(origin=self.live_server_url,
                        permissions=['clipboardReadWrite','clipboardSanitizedWrite']))
                    imagem=tab.evaluate("(async()=>{const item=(await navigator.clipboard.read()).find(i=>i.types.includes('image/png'));return {origem:await pixels(await pngOrigem),copia:await pixels(await item.getType('image/png'))}})()")
                    self.assertEqual(imagem['origem'],imagem['copia'])
                    self.captura(tab,f'{width}-copiado')
                    self.assertEqual(tab.evaluate('erros'),[])
                    self.assertFalse(tab.evaluate("document.querySelector('#btn-confirmar-recibo-enviado').disabled"))
                finally:browser.stop()

    def test_falhas_alternativas_e_confirmacao_exclusivamente_manual(self):
        antes=self.retrato()
        for modo in ('sem-suporte','permissao','popup'):
            with self.subTest(modo=modo),TemporaryDirectory(prefix='recibo-falhas-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,390,modo)
                    if modo=='sem-suporte':
                        self.assertTrue(tab.evaluate("document.querySelector('#btn-copiar-comprovante-whatsapp').disabled"))
                    else:
                        self.clicar(tab,'#btn-copiar-comprovante-whatsapp',390)
                        tab.wait("!document.querySelector('#btn-copiar-comprovante-whatsapp').disabled")
                    self.assertEqual(tab.evaluate('aberturas'),[])
                    self.assertEqual(tab.evaluate('posts'),[])
                    self.assertEqual(self.retrato(),antes)
                    self.assertTrue(tab.evaluate("document.querySelector('#btn-ver-comprovante-visual').href.includes('/comprovante/imagem/')"))
                    self.assertTrue(tab.evaluate("document.querySelector('#btn-enviar-confirmacao-whatsapp').href.startsWith('https://wa.me/')"))
                    texto=tab.evaluate("document.querySelector('#copiar-comprovante-status').textContent")
                    self.assertIn('bloqueou' if modo=='popup' else ('não permite' if modo=='sem-suporte' else 'Não foi possível'),texto)
                    self.captura(tab,'390-'+modo)
                    self.assertEqual(tab.evaluate('erros'),[])
                finally:browser.stop()
        with TemporaryDirectory(prefix='recibo-confirmar-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,390)
                self.clicar(tab,'#btn-confirmar-recibo-enviado',390)
                tab.wait("document.querySelector('.rcp-page').dataset.statusRecibo==='enviado'")
                self.assertEqual(len(tab.evaluate('posts')),1)
                self.op.refresh_from_db();self.assertEqual(self.op.status_recibo,'enviado')
                self.assertEqual(self.op.saldo_anterior,D('100'))
                self.conta.refresh_from_db()
                self.assertEqual(self.conta.valor_em_aberto,D('50'))
            finally:browser.stop()

    def test_sem_telefone_mantem_copia_e_confirmacao_por_outro_meio(self):
        self.cliente.whatsapp='';self.cliente.save()
        with TemporaryDirectory(prefix='recibo-sem-telefone-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,390)
                self.assertEqual(tab.evaluate("document.querySelector('#btn-copiar-comprovante-whatsapp').textContent"),'Copiar comprovante')
                self.assertIn('outro meio',tab.evaluate("document.querySelector('#btn-confirmar-recibo-enviado').textContent"))
                self.clicar(tab,'#btn-copiar-comprovante-whatsapp',390)
                tab.wait("document.querySelector('#copiar-comprovante-status').textContent.startsWith('Imagem copiada.')")
                self.assertEqual(tab.evaluate('aberturas'),[])
                self.assertEqual(tab.evaluate('posts'),[])
            finally:browser.stop()

"""Envio da lista ao vendedor, em banco descartavel e WhatsApp interceptado."""
import base64
import json
import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from estoque.models import (Fornecedor, Produto, ListaCompraFornecedor, ItemListaCompraFornecedor,
    FornecedorDestinatarioRecente, EnvioListaCompraFornecedor, ContaReceber, MovimentoFinanceiro,
    FornecedorContato, FornecedorContatoTelefone, FornecedorDestinatarioLista)
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque.tests_recibo_copia_whatsapp import ReciboCopiaBrowserTests
from offline.browser_support import Chrome


class DadosLista:
    def setUp(self):
        self.admin=get_user_model().objects.create_superuser('lista-copia','','fixture')
        self.client.force_login(self.admin)
        self.fornecedor=Fornecedor.objects.create(nome='Fornecedor ficticio de copia')
        self.lista=ListaCompraFornecedor.objects.create(fornecedor=self.fornecedor,
            data_lista=date(2026,12,2),data_inicio_periodo=date(2026,11,1),data_fim_periodo=date(2026,12,2),total_lista=250)
        p=Produto.objects.create(nome='Produto da lista detalhada',unidade_venda_1='UN',preco_compra=10,preco_vista=15,preco_prazo=16,quantidade=10)
        ItemListaCompraFornecedor.objects.bulk_create([ItemListaCompraFornecedor(lista=self.lista,produto=p,
            quantidade_final=1,unidade='UN',preco_compra=10,preco_unitario=10,total=10) for _ in range(25)])
        self.recente=FornecedorDestinatarioRecente.objects.create(fornecedor=self.fornecedor,nome='Vendedor Recente',
            telefone='5591988887777',ultima_utilizacao=timezone.now())
        self.url=reverse('estoque:compras_lista_fornecedor_whatsapp',args=[self.lista.pk])

    def financeiro(self):
        return [list(m.objects.order_by('pk').values()) for m in (Produto,ContaReceber,MovimentoFinanceiro,ItemListaCompraFornecedor)]


class ListaCopiaTests(DadosLista,PostgreSQLIsoladoTests,TestCase):
    def test_principal_estruturado_legado_ausente_e_sem_promocao_automatica(self):
        from estoque.views import _payload_destinatarios_lista_fornecedor
        contato=FornecedorContato.objects.create(fornecedor=self.fornecedor,nome='Vendedor Principal',principal=True)
        telefone=FornecedorContatoTelefone.objects.create(contato=contato,numero='91955554444',ativo=True,principal=True,whatsapp=True)
        with CaptureQueriesContext(connection) as consultas:
            dados=_payload_destinatarios_lista_fornecedor(self.fornecedor)
        self.assertEqual(dados['opcoes'][0]['nome'],'Vendedor Principal')
        self.assertEqual(dados['opcoes'][0]['telefoneId'],telefone.pk)
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in consultas))
        telefone.delete()
        contato.telefone_whatsapp='91977776666';contato.save()
        self.assertEqual(_payload_destinatarios_lista_fornecedor(self.fornecedor)['opcoes'][0]['numero'],'91977776666')
        contato.telefone_whatsapp='';contato.save()
        self.assertEqual(_payload_destinatarios_lista_fornecedor(self.fornecedor)['opcoes'],[])
        contato.telefone_whatsapp='91955554444';contato.principal=False;contato.save()
        self.assertEqual(_payload_destinatarios_lista_fornecedor(self.fornecedor)['opcoes'],[])
        contato.refresh_from_db();self.assertFalse(contato.principal)
        self.assertEqual(FornecedorContato.objects.filter(fornecedor=self.fornecedor).count(),1)

    def test_tela_reutiliza_controlador_e_nao_aumenta_consultas(self):
        import subprocess
        from unittest.mock import patch
        from django.template import engines,loader
        nome='estoque/compras_sugestao_fornecedor_whatsapp.html'
        antigo=engines['django'].from_string(subprocess.check_output(['git','show','HEAD:estoque/templates/'+nome]).decode())
        original=loader.get_template
        def template(name,using=None):return antigo if name==nome else original(name,using=using)
        with patch('django.template.loader.get_template',side_effect=template):
            with CaptureQueriesContext(connection) as antes:self.client.get(self.url)
        with CaptureQueriesContext(connection) as depois:r=self.client.get(self.url)
        self.assertEqual(r.status_code,200)
        self.assertEqual(len(antes),len(depois))
        self.assertContains(r,'Copiar lista e abrir WhatsApp')
        self.assertContains(r,'estoque/copia-imagem-whatsapp.js')
        self.assertContains(r,'id="btnImagemLista"')
        self.assertContains(r,'id="btnEnviarWhatsapp"')
        self.assertContains(r,'Confirmar que enviei ao vendedor')
        print('LISTA_COPIA_CONSULTAS',len(antes),len(depois))


class ListaCopiaBrowserTests(DadosLista,PostgreSQLIsoladoTests,StaticLiveServerTestCase):
    host='127.0.0.1'
    clicar=ReciboCopiaBrowserTests.clicar

    def abrir(self,tab,width,modo='normal'):
        tab.call('Network.enable')
        tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
            value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=950,deviceScaleFactor=1,mobile=width<700))
        script=r'''
window.aberturas=[];window.posts=[];window.erros=[];window.imagens=0;
addEventListener('error',e=>erros.push(e.message));
window.open=()=>({opener:window,location:{set href(v){aberturas.push(v)}}});
const originalFetch=window.fetch.bind(window);
window.fetch=async(u,o)=>{
 if(o?.method==='POST')posts.push(String(u));
 const r=await originalFetch(u,o);
 if(r.headers.get('Content-Type')?.startsWith('image/png')){imagens++;window.pngOrigem=r.clone().blob();}
 return r;
};
window.pixels=async blob=>{
 const img=await createImageBitmap(blob),c=document.createElement('canvas');c.width=img.width;c.height=img.height;
 const ctx=c.getContext('2d');ctx.drawImage(img,0,0);
 const h=await crypto.subtle.digest('SHA-256',ctx.getImageData(0,0,img.width,img.height).data);
 return {width:img.width,height:img.height,hash:Array.from(new Uint8Array(h)).join(',')};
};
'''
        if modo=='sem-suporte':script+="Object.defineProperty(navigator,'clipboard',{value:undefined});"
        if modo=='permissao':script+="navigator.clipboard.write=()=>Promise.reject(new Error('negado'));"
        if modo=='popup':script+="window.open=()=>null;"
        if modo=='atrasada':script+="window.fetch=async(u,o)=>{const r=await originalFetch(u,o);if(String(u).includes('whatsapp-imagem'))await new Promise(resolve=>{window.liberarImagem=resolve});return r;};"
        tab.call('Page.addScriptToEvaluateOnNewDocument',dict(source=script))
        tab.call('Page.navigate',dict(url=self.live_server_url+self.url))
        tab.wait("document.readyState==='complete'&&document.querySelectorAll('.produto-card').length===25")

    def telefone(self,tab,numero='91999998888'):
        tab.evaluate("(()=>{const i=document.querySelector('#whatsappDestinatario');i.value="+json.dumps(numero)+";i.dispatchEvent(new Event('input'));})()")

    def captura(self,tab,nome):
        if os.environ.get('LISTA_COPIA_VISUAL_OUT'):
            out=Path(os.environ['LISTA_COPIA_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
            (out/(nome+'.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))

    def test_copia_real_personalizado_recente_manual_e_confirmacao(self):
        antes=self.financeiro()
        for width in (1366,390,320):
            with self.subTest(width=width),TemporaryDirectory(prefix='lista-copia-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    self.assertEqual(tab.evaluate('imagens'),0)
                    self.telefone(tab)
                    tab.evaluate("document.querySelector('#whatsappDestinatarioNome').value='Personalizado';document.querySelector('#whatsappDestinatarioNome').dispatchEvent(new Event('input'))")
                    self.clicar(tab,'#btnCopiarListaWhatsapp',width)
                    tab.wait('aberturas.length===1',timeout=30)
                    tab.wait("posts.some(u=>u.includes('destinatario-recente'))")
                    self.assertTrue(all('confirmar-envio' not in p for p in tab.evaluate('posts')))
                    self.assertIn('5591999998888?text=Olá, segue lista de pedido para entrega.',unquote(tab.evaluate('aberturas[0]')))
                    self.assertEqual(EnvioListaCompraFornecedor.objects.count(),0)
                    self.assertEqual(antes,self.financeiro())
                    browser.browser.call('Browser.grantPermissions',dict(origin=self.live_server_url,permissions=['clipboardReadWrite','clipboardSanitizedWrite']))
                    pixels=tab.evaluate("(async()=>{const item=(await navigator.clipboard.read()).find(i=>i.types.includes('image/png'));return {origem:await pixels(await pngOrigem),copia:await pixels(await item.getType('image/png'))}})()")
                    self.assertEqual(pixels['origem'],pixels['copia'])
                    self.assertGreater(pixels['copia']['height'],2000)
                    tab.wait("document.querySelector('.destinatario-recente-btn[data-whatsapp=\"5591988887777\"]')!==null")
                    self.clicar(tab,'.destinatario-recente-btn[data-whatsapp="5591988887777"]',width)
                    self.clicar(tab,'#btnCopiarListaWhatsapp',width)
                    tab.wait('aberturas.length===2',timeout=30)
                    self.assertIn('5591988887777',tab.evaluate('aberturas[1]'))
                    self.assertEqual(EnvioListaCompraFornecedor.objects.count(),0)
                    tab.evaluate("document.querySelector('#alternativaManualLista').open=true")
                    self.assertTrue(tab.evaluate("document.querySelector('#btnImagemLista').href.includes('whatsapp-imagem')"))
                    # O caminho manual continua usando a mensagem e o destinatario escolhidos.
                    tab.evaluate("window.open=(u)=>{aberturas.push(u);return {}}")
                    self.clicar(tab,'#btnEnviarWhatsapp',width)
                    self.assertIn('5591988887777',tab.evaluate('aberturas[2]'))
                    self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                    self.assertEqual(tab.evaluate('erros'),[])
                    tab.evaluate("scrollTo(0,0)")
                    self.captura(tab,f'{width}-lista-vendedor')
                finally:browser.stop()
        with TemporaryDirectory(prefix='lista-confirmar-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,390);self.telefone(tab)
                self.clicar(tab,'#btnConfirmarEnvioVendedor',390)
                tab.wait("document.querySelector('#btnConfirmarEnvioVendedor').textContent==='Envio confirmado'")
                self.assertEqual(EnvioListaCompraFornecedor.objects.count(),1)
                self.assertEqual(self.financeiro(),antes)
            finally:browser.stop()

    def test_principal_automatico_alternativo_e_retorno_sem_alterar_cadastro(self):
        contato=FornecedorContato.objects.create(fornecedor=self.fornecedor,nome='Vendedor Principal',principal=True)
        telefone=FornecedorContatoTelefone.objects.create(contato=contato,numero='91955554444',ativo=True,principal=True,whatsapp=True)
        def cadastro():
            return [list(m.objects.order_by('pk').values()) for m in (Fornecedor,FornecedorContato,FornecedorContatoTelefone,FornecedorDestinatarioLista)]
        antes=cadastro()
        for width in (1366,390,320):
            with self.subTest(width=width),TemporaryDirectory(prefix='lista-principal-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    self.assertEqual(tab.evaluate("document.querySelector('#whatsappDestinatarioNome').value"),'Vendedor Principal')
                    self.assertTrue(tab.evaluate("document.querySelector('#whatsappDestinatario').readOnly"))
                    self.assertTrue(tab.evaluate("document.querySelector('#destinatariosRecentes').hidden"))
                    self.clicar(tab,'#btnCopiarListaWhatsapp',width)
                    tab.wait('aberturas.length===1',timeout=30)
                    self.assertIn('5591955554444',tab.evaluate('aberturas[0]'))
                    self.assertEqual(EnvioListaCompraFornecedor.objects.count(),0)
                    self.clicar(tab,'#btnOutroVendedor',width)
                    self.assertFalse(tab.evaluate("document.querySelector('#whatsappDestinatario').readOnly"))
                    self.assertFalse(tab.evaluate("document.querySelector('#destinatariosRecentes').hidden"))
                    self.clicar(tab,'.destinatario-recente-btn[data-whatsapp="5591988887777"]',width)
                    self.clicar(tab,'#btnCopiarListaWhatsapp',width)
                    tab.wait('aberturas.length===2',timeout=30)
                    self.assertIn('5591988887777',tab.evaluate('aberturas[1]'))
                    self.telefone(tab,'91977776666')
                    tab.evaluate("document.querySelector('#whatsappDestinatarioNome').value='Outro Vendedor';document.querySelector('#whatsappDestinatarioNome').dispatchEvent(new Event('input'));document.querySelector('#alternativaManualLista').open=true;window.abrirAutomatico=window.open;window.open=(u)=>{aberturas.push(u);return {}}")
                    self.clicar(tab,'#btnEnviarWhatsapp',width)
                    self.assertIn('5591977776666',tab.evaluate('aberturas[2]'))
                    tab.evaluate('window.open=window.abrirAutomatico')
                    self.clicar(tab,'#btnOutroVendedor',width)
                    self.assertEqual(tab.evaluate("document.querySelector('#whatsappDestinatarioNome').value"),'Vendedor Principal')
                    self.assertTrue(tab.evaluate("document.querySelector('#whatsappDestinatario').readOnly"))
                    self.clicar(tab,'#btnCopiarListaWhatsapp',width)
                    tab.wait('aberturas.length===4',timeout=30)
                    self.assertIn('5591955554444',tab.evaluate('aberturas[3]'))
                    self.assertEqual(cadastro(),antes)
                    self.assertEqual(tab.evaluate('erros'),[])
                    self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                    tab.evaluate('scrollTo(0,0)');self.captura(tab,f'{width}-vendedor-principal')
                finally:browser.stop()

    def test_telefone_invalido_falhas_e_troca_descartam_abertura(self):
        for modo in ('normal','sem-suporte','permissao','popup','atrasada'):
            with self.subTest(modo=modo),TemporaryDirectory(prefix='lista-falhas-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,390,modo)
                    if modo=='normal':
                        for numero in ('','123'):
                            self.telefone(tab,numero);self.clicar(tab,'#btnCopiarListaWhatsapp',390)
                            self.assertIn('WhatsApp válido',tab.evaluate("document.querySelector('#copiaListaStatus').textContent"))
                            self.assertEqual(tab.evaluate('imagens'),0)
                    elif modo=='sem-suporte':
                        self.assertTrue(tab.evaluate("document.querySelector('#btnCopiarListaWhatsapp').disabled"))
                        self.assertTrue(tab.evaluate("document.querySelector('#alternativaManualLista').open"))
                    else:
                        self.telefone(tab);self.clicar(tab,'#btnCopiarListaWhatsapp',390)
                        if modo=='atrasada':
                            tab.wait("typeof liberarImagem==='function'")
                            self.telefone(tab,'91988887777');tab.evaluate('liberarImagem()')
                        else:
                            tab.wait("!document.querySelector('#btnCopiarListaWhatsapp').disabled")
                            self.assertIn('bloqueou' if modo=='popup' else 'Não foi possível',tab.evaluate("document.querySelector('#copiaListaStatus').textContent"))
                    self.assertEqual(tab.evaluate('aberturas'),[])
                    self.assertEqual(tab.evaluate('posts'),[])
                    self.assertEqual(EnvioListaCompraFornecedor.objects.count(),0)
                    self.assertEqual(tab.evaluate('erros'),[])
                finally:browser.stop()

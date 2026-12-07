"""Note and billing copy regression using the existing browser/PNG fixture."""
from django.test import SimpleTestCase, TestCase
import json
from estoque import tests_localidades_copia_cobranca as copia_fixtures
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque import tests_localidades_comerciais as localidades_fixtures


class CopiaImagensBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    host = '127.0.0.1'
    setUp = localidades_fixtures.LocalidadesComerciaisTests.setUp
    nota = localidades_fixtures.LocalidadesComerciaisTests.nota
    conta = localidades_fixtures.LocalidadesComerciaisTests.conta

    def test_png_real_longo_e_botoes_acessiveis_sem_alterar_dados(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.conf import settings
        from django.urls import reverse
        from estoque.models import Venda, ContaReceber, EventoVenda, Produto, ItemVenda
        from offline.browser_support import Chrome
        self.c.whatsapp = '91988887777'
        self.c.save()
        sale = self.nota(self.c, 11, 50)
        product = Produto.objects.create(nome='Produto da nota longa', unidade_venda_1='UN', preco_vista=1, preco_prazo=1)
        ItemVenda.objects.bulk_create([ItemVenda(venda=sale, produto=product, quantidade=1,
            unidade='UN', preco_unitario=1, valor_total=1) for _ in range(50)])
        for _ in range(45):
            self.conta(self.c, saldo=10)
        self.client.force_login(self.admin)
        before = (list(Venda.objects.values()), list(ContaReceber.objects.values()), EventoVenda.objects.count())
        with TemporaryDirectory(prefix='copia-nota-browser-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                tab = chrome.tab()
                tab.socket.settimeout(60)
                tab.call('Network.enable')
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':r'''
window.copyOpens=[];window.copyPosts=[];
window.open=()=>({opener:window,location:{set href(value){copyOpens.push(value)}}});
const originalFetch=window.fetch.bind(window);
window.fetch=async(url,options)=>{
 if(options?.method==='POST')copyPosts.push(String(url));
 const response=await originalFetch(url,options);
 if(response.headers.get('Content-Type')?.startsWith('image/png'))window.copySource=response.clone().blob();
 return response;
};
window.copyPixels=async blob=>{
 const image=await createImageBitmap(blob),canvas=document.createElement('canvas');
 canvas.width=image.width;canvas.height=image.height;
 const context=canvas.getContext('2d');context.drawImage(image,0,0);
 const data=context.getImageData(0,0,image.width,image.height).data;
 const hash=await crypto.subtle.digest('SHA-256',data);
 return {width:image.width,height:image.height,hash:Array.from(new Uint8Array(hash)).map(b=>b.toString(16).padStart(2,'0')).join('')};
};
'''})
                def navigate(path):
                    tab.call('Page.navigate',{'url':'about:blank'})
                    tab.wait("location.href==='about:blank'")
                    tab.call('Page.navigate',{'url':self.live_server_url+path})
                    tab.wait("document.readyState==='complete'&&location.href!=='about:blank'",timeout=40)
                def click(selector):
                    tab.call('Page.bringToFront')
                    point=tab.evaluate("(()=>{const b=document.querySelector("+json.dumps(selector)+");b.scrollIntoView({block:'center',behavior:'instant'});const r=b.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;if(document.elementFromPoint(x,y)!==b)throw Error('Button not reachable');return {x,y}})()")
                    for event in ('mousePressed','mouseReleased'):
                        tab.call('Input.dispatchMouseEvent',dict(type=event,button='left',buttons=1 if event=='mousePressed' else 0,clickCount=1,**point))
                navigate(reverse('estoque:preparar_whatsapp_venda',args=[sale.pk]))
                click('#btnCopiarNotaWhatsapp')
                tab.wait("/Imagem copiada|Não foi possível|não permite/.test(document.getElementById('copiaNotaWhatsappStatus').textContent)",timeout=50)
                self.assertTrue(tab.evaluate("document.getElementById('copiaNotaWhatsappStatus').textContent.startsWith('Imagem copiada.')"),tab.evaluate("document.getElementById('copiaNotaWhatsappStatus').textContent"))
                chrome.browser.call('Browser.grantPermissions',{'origin':self.live_server_url,
                    'permissions':['clipboardReadWrite','clipboardSanitizedWrite']})
                pixels=tab.evaluate("(async()=>{const items=await navigator.clipboard.read();const item=items.find(i=>i.types.includes('image/png'));return {source:await copyPixels(await copySource),copied:await copyPixels(await item.getType('image/png'))}})()")
                self.assertEqual(pixels['source'],pixels['copied'])
                self.assertGreater(pixels['source']['height'],1500)
                tab.wait("copyPosts.length===1")
                self.assertIn('whatsapp',tab.evaluate('copyPosts[0]'))
                self.assertEqual(len(tab.evaluate('copyOpens')),1)
                self.assertIn('phone=5591988887777',tab.evaluate('copyOpens[0]'))
                from urllib.parse import urlsplit,parse_qs
                self.assertNotIn('text',parse_qs(urlsplit(tab.evaluate('copyOpens[0]')).query,keep_blank_values=True))
                self.assertEqual(tab.evaluate("document.querySelector('[data-copiar-chave-pix]').textContent"),'Enviar chave Pix')
                click('[data-copiar-chave-pix]')
                tab.wait("document.querySelector('[data-chave-pix-status]').textContent.includes('Chave copiada.')")
                self.assertEqual(parse_qs(urlsplit(tab.evaluate('copyOpens[1]')).query)['text'],['91984111011'])
                self.assertEqual(len(tab.evaluate('copyOpens')),2)
                self.assertEqual(tab.evaluate('(async()=>await navigator.clipboard.readText())()'),'91984111011')
                self.assertEqual(len(tab.evaluate('copyPosts')),1)  # Chave não confirma envio nem altera financeiro.
                for width, height in ((1366,768),(390,844),(320,700)):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=width<760))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    import base64
                    out=Path(settings.BASE_DIR)/'artifacts/refinamentos-nota-20261201'
                    out.mkdir(parents=True,exist_ok=True)
                    (out/f'preparo-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                    if width==1366:
                        self.assertTrue(tab.evaluate("[...document.querySelectorAll('.whatsapp-preparo-acoes a')].every(b=>b.getBoundingClientRect().bottom<=innerHeight)"))
                navigate(reverse('estoque:venda_detalhe',args=[sale.pk]))
                tab.wait("!!document.querySelector('[data-whatsapp-confirmar-envio].whatsapp-confirmacao-pendente')")
                click('[data-whatsapp-confirmar-envio]')
                tab.wait("!document.querySelector('[data-whatsapp-confirmar-envio].whatsapp-confirmacao-pendente')")
                navigate(reverse('estoque:preparar_whatsapp_venda',args=[sale.pk]))
                click('#btnCopiarNotaWhatsapp')
                tab.wait("document.getElementById('copiaNotaWhatsappStatus').textContent.startsWith('Imagem copiada.')")
                navigate(reverse('estoque:venda_detalhe',args=[sale.pk]))
                self.assertFalse(tab.evaluate("!!document.querySelector('[data-whatsapp-confirmar-envio].whatsapp-confirmacao-pendente')"))

                output=Path(settings.BASE_DIR)/'artifacts/copia-vendas-nota-20261130'
                output.mkdir(parents=True,exist_ok=True)
                (output/'clipboard-real.json').write_text(json.dumps(pixels,indent=2),encoding='utf-8')
                from estoque.views import _montar_whatsapp_cobranca_cliente
                mensagem_cobranca=_montar_whatsapp_cobranca_cliente(self.c,[],[])
                customer={'id':self.c.pk,'nome':self.c.nome,'whatsapp':self.c.whatsapp,'financeiro':{},
                    'whatsapp_cobranca':{'numero':'5591988887777','url':mensagem_cobranca['url'],
                        'visual_url':reverse('estoque:cliente_cobranca_imagem',args=[self.c.pk]),
                        'contas':[{'titulo':f'Conta {i}','valor':'R$ 10,00'} for i in range(45)]}}
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=800,deviceScaleFactor=1,mobile=width<760))
                    navigate(reverse('estoque:vendas'))
                    tab.evaluate('window.CobrancaCliente.abrir('+json.dumps(customer)+')')
                    for position in ('0','card.scrollHeight'):
                        tab.evaluate("(()=>{const card=document.querySelector('.cobranca-preview-card');card.scrollTop="+position+"})()")
                        self.assertTrue(tab.evaluate("(()=>{const b=document.getElementById('btnCopiarCobrancaLocalidades').getBoundingClientRect(),c=document.querySelector('.cobranca-preview-card').getBoundingClientRect();return b.width>c.width*.85&&b.top>=0&&b.bottom<=innerHeight&&document.documentElement.scrollWidth<=innerWidth})()"))
                    if width in (1366,390,320):
                        click('#btnCopiarCobrancaLocalidades')
                        tab.wait("document.getElementById('copiaCobrancaLocalidadesStatus').textContent.startsWith('Imagem copiada.')",timeout=50)
                        self.assertEqual(len(tab.evaluate('copyOpens')),1)
                        self.assertEqual(tab.evaluate('copyPosts'),[])
                        texto_pix=parse_qs(urlsplit(tab.evaluate('copyOpens[0]')).query)['text'][0]
                        self.assertNotIn('Facilite seu pagamento via Pix',texto_pix)
                        self.assertNotIn('91984111011',texto_pix)
                        click('#cobrancaPreviewOverlay [data-copiar-chave-pix]')
                        tab.wait("document.querySelector('#cobrancaPreviewOverlay [data-chave-pix-status]').textContent.includes('Chave copiada.')")
                        self.assertEqual(parse_qs(urlsplit(tab.evaluate('copyOpens[1]')).query)['text'],['91984111011'])
                        self.assertEqual(tab.evaluate('(async()=>await navigator.clipboard.readText())()'),'91984111011')
                        self.assertEqual(tab.evaluate('copyPosts'),[])
            except Exception:
                import base64
                output=Path(settings.BASE_DIR)/'artifacts/copia-vendas-nota-20261130'
                output.mkdir(parents=True,exist_ok=True)
                (output/'falha-browser.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                print(tab.evaluate("({status:document.getElementById('copiaNotaWhatsappStatus')?.textContent,disabled:document.getElementById('btnCopiarNotaWhatsapp')?.disabled,opened:window.copyOpens,posts:window.copyPosts})"))
                raise
            finally:
                chrome.stop()
        self.assertEqual(before[1],list(ContaReceber.objects.values()))
        sale.refresh_from_db()
        self.assertEqual(sale.whatsapp_status,'enviado_confirmado')
        self.assertEqual(EventoVenda.objects.filter(venda=sale,tipo_evento='whatsapp_confirmado').count(),1)

    def test_lembrete_apenas_para_envio_pendente_ou_nota_alterada(self):
        from tempfile import TemporaryDirectory
        from django.conf import settings
        from django.urls import reverse
        from estoque.models import Venda, EventoVenda, ContaReceber
        from offline.browser_support import Chrome
        self.c.whatsapp = '91988887777'
        self.c.save()
        self.client.force_login(self.admin)
        with TemporaryDirectory(prefix='lembrete-nota-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                tab.call('Page.addScriptToEvaluateOnNewDocument', {'source': "window.open=()=>({});"})
                def navigate(name, sale):
                    tab.call('Page.navigate', {'url':'about:blank'})
                    tab.wait("location.href==='about:blank'")
                    tab.call('Page.navigate', {'url':self.live_server_url+reverse(name,args=[sale.pk])})
                    tab.wait("document.readyState==='complete'&&location.href!=='about:blank'")
                for scenario in ('pendente', 'confirmada', 'alterada'):
                    with self.subTest(scenario=scenario):
                        sale = self.nota(self.c, 11, 50)
                        if scenario != 'pendente':
                            self.client.post(reverse('estoque:confirmar_whatsapp',args=[sale.pk]))
                        if scenario == 'alterada':
                            EventoVenda.objects.create(venda=sale,tipo_evento='cabecalho_nota_alterado',descricao='Vencimento alterado.')
                        before = list(Venda.objects.filter(pk=sale.pk).values())
                        financial = list(ContaReceber.objects.values())
                        history = list(EventoVenda.objects.filter(venda=sale).values())
                        navigate('estoque:preparar_whatsapp_venda',sale)
                        key = 'whatsapp_pending_confirm_venda_'+str(sale.pk)
                        tab.evaluate('localStorage.setItem('+json.dumps(key)+',"conversa_aberta")')
                        navigate('estoque:preparar_whatsapp_venda',sale)
                        for automatic in (True,False):
                            count = EventoVenda.objects.filter(venda=sale,tipo_evento='whatsapp_aberto').count()
                            if automatic:
                                tab.evaluate("document.getElementById('btnCopiarNotaWhatsapp').dispatchEvent(new Event('whatsapp-aberto'))")
                            else:
                                tab.evaluate("document.querySelector('[data-whatsapp-lembrete]').click()")
                            tab.wait("document.getElementById('btnConfirmarWhatsapp').classList.contains('visivel')==="+('false' if scenario=='confirmada' else 'true'))
                            import time
                            deadline = time.monotonic()+10
                            while EventoVenda.objects.filter(venda=sale,tipo_evento='whatsapp_aberto').count()==count:
                                if time.monotonic()>deadline: self.fail('Abertura nao registrada')
                                time.sleep(.05)
                        navigate('estoque:venda_detalhe',sale)
                        pulse = tab.evaluate("!!document.querySelector('[data-whatsapp-confirmar-envio].whatsapp-confirmacao-pendente')")
                        self.assertEqual(pulse,scenario!='confirmada')
                        if scenario!='confirmada':
                            self.assertTrue(tab.evaluate("[...document.querySelectorAll('[data-whatsapp-confirmar-envio]')].some(b=>!b.hidden&&getComputedStyle(b).animationName==='lembrete-whatsapp')"))
                        if scenario=='confirmada':
                            self.assertTrue(tab.evaluate("[...document.querySelectorAll('a')].some(a=>a.textContent==='Reenviar nota pelo WhatsApp'&&!a.classList.contains('whatsapp-confirmacao-pendente'))"))
                            self.assertFalse(tab.evaluate("!!document.getElementById('whatsappBlocoPrincipal')"))
                            self.assertEqual(tab.evaluate("[...document.querySelectorAll('a')].filter(a=>a.textContent==='Reenviar nota pelo WhatsApp').map(a=>({header:!!a.closest('header'),animation:getComputedStyle(a).animationName,background:getComputedStyle(a).backgroundImage}))"),[dict(header=True,animation='none',background='none')])
                            self.assertTrue(tab.evaluate("document.getElementById('whatsappStatusNota').classList.contains('enviado-confirmado')"))
                            self.assertEqual(before,list(Venda.objects.filter(pk=sale.pk).values()))
                            self.assertIsNone(tab.evaluate('localStorage.getItem('+json.dumps(key)+')'))
                        self.assertEqual(financial,list(ContaReceber.objects.values()))
                        self.assertEqual(history,list(EventoVenda.objects.filter(pk__in=[e['id'] for e in history]).values()))
                        self.assertEqual(EventoVenda.objects.filter(venda=sale,tipo_evento='whatsapp_confirmado').count(),0 if scenario=='pendente' else 1)
            finally:
                chrome.stop()


class CopiaNotaJavascriptTests(SimpleTestCase):
    def evaluate(self, scenario):
        return copia_fixtures.CopiaCobrancaLocalidadesTests().evaluate(scenario, note=True)

    def test_nota_copia_png_completo_e_abre_cliente_sem_post_ou_confirmacao(self):
        self.assertTrue(self.evaluate(r'''
mode='slow';const b=document.getElementById('btnCopiarNotaWhatsapp');b.click();b.click();
if(events.join(',')!=='fetch,write-request'||opened.length)throw Error('Early open or duplicate copy');
release();await settle();
if(!written||written.size!==png.size||written.type!=='image/png'||opened[0]!==customer.whatsapp_cobranca.url)throw Error('Incorrect image or customer');
if(events.join(',')!=='fetch,write-request,written,popup')throw Error('Unexpected recording or ordering');
if(!document.getElementById(statusId).textContent.includes('Ctrl+V'))throw Error('Missing instructions');return true;
'''))

    def test_falha_permissao_html_ou_png_incompleto_nao_abre_whatsapp(self):
        for failure in ('permission', 'html', 'truncated'):
            with self.subTest(failure=failure):
                self.assertTrue(self.evaluate('mode='+json.dumps(failure)+r''';
document.getElementById('btnCopiarNotaWhatsapp').click();await settle();
if(opened.length||!document.getElementById(statusId).textContent.includes('manualmente'))throw Error('Failure opened conversation');return true;
'''))

    def test_cliente_sem_whatsapp_e_numero_invalido_nao_abrem_conversa(self):
        # The existing backend produces an empty URL for invalid/missing numbers.
        self.assertTrue(self.evaluate(r'''
const button=document.getElementById('btnCopiarNotaWhatsapp');
// Rebind the same controller with the missing-number input used by the template.
const other=button.cloneNode();button.replaceWith(other);
const action=window.CopiaImagemWhatsapp.vincular({botao:other,aviso:document.getElementById(statusId),manual:()=>'',botaoWhatsapp:'Abrir conversa no WhatsApp'});
action.preparar({imagem:customer.whatsapp_cobranca.visual_url,whatsapp:''});
if(other.textContent!=='Copiar imagem')throw Error('Misleading missing-phone action');
other.click();await settle();if(!written||opened.length||!document.getElementById(statusId).textContent.includes('sem WhatsApp'))throw Error('Missing-phone copy failed');return true;
'''))

    def test_cancelamento_ao_sair_da_pagina_nao_abre_conversa(self):
        self.assertTrue(self.evaluate(r'''
mode='slow';document.getElementById('btnCopiarNotaWhatsapp').click();
window.dispatchEvent(new Event('pagehide'));release();await settle();
if(opened.length)throw Error('Opened after leaving note');return true;
'''))

    def test_popup_bloqueado_oferece_botao_manual_da_nota(self):
        self.assertTrue(self.evaluate(r'''
blockPopup=true;document.getElementById('btnCopiarNotaWhatsapp').click();await settle();
if(!written||!document.getElementById(statusId).textContent.includes('Abrir conversa no WhatsApp'))throw Error('Missing note fallback');return true;
'''))


class ReenvioNotaTests(PostgreSQLIsoladoTests, TestCase):
    setUp = localidades_fixtures.LocalidadesComerciaisTests.setUp
    nota = localidades_fixtures.LocalidadesComerciaisTests.nota

    def test_reenvio_preserva_confirmacoes_e_financeiro(self):
        from django.urls import reverse
        from estoque.models import Venda, ContaReceber, EventoVenda
        self.client.force_login(self.admin)
        sale = self.nota(self.c, 11, 50)
        confirm = reverse('estoque:confirmar_whatsapp', args=[sale.pk])
        opened = reverse('estoque:registrar_whatsapp_aberto', args=[sale.pk])
        financial = list(ContaReceber.objects.values())
        self.assertEqual(self.client.post(confirm).status_code, 200)
        self.assertTrue(self.client.post(confirm).json()['already_exists'])
        self.assertContains(self.client.get(reverse('estoque:venda_detalhe', args=[sale.pk])), 'Reenviar nota pelo WhatsApp')
        self.assertEqual(self.client.post(opened).status_code, 200)
        sale.refresh_from_db()
        self.assertEqual(sale.whatsapp_status, Venda.WHATSAPP_ENVIADO_CONFIRMADO)
        self.assertEqual(EventoVenda.objects.filter(venda=sale, tipo_evento='whatsapp_confirmado').count(), 1)
        self.assertEqual(self.client.post(confirm).status_code, 200)
        self.assertTrue(self.client.post(confirm).json()['already_exists'])
        self.assertEqual(EventoVenda.objects.filter(venda=sale, tipo_evento='whatsapp_confirmado').count(), 2)
        self.assertEqual(financial, list(ContaReceber.objects.values()))

    def test_nota_pequena_modificada_gera_png_atual_e_exibe_evidencia(self):
        from django.urls import reverse
        from estoque.models import Venda, EventoVenda
        self.client.force_login(self.admin)
        sale = self.nota(self.c, 11, 50)
        image_url = reverse('estoque:venda_whatsapp_imagem', args=[sale.pk])
        original = self.client.get(image_url)
        self.assertEqual(original['Content-Type'], 'image/png')
        self.client.post(reverse('estoque:confirmar_whatsapp', args=[sale.pk]))
        Venda.objects.filter(pk=sale.pk).update(total=75)
        EventoVenda.objects.create(venda=sale, tipo_evento='cabecalho_nota_alterado', descricao='Total alterado de R$ 50,00 para R$ 75,00.')
        updated = self.client.get(image_url)
        self.assertNotEqual(original.content, updated.content)
        detail = self.client.get(reverse('estoque:venda_detalhe', args=[sale.pk]))
        self.assertContains(detail, 'Reenviar nota pelo WhatsApp')
        self.assertIsNotNone(detail.context['whatsapp_atualizacao'])
        preparation = self.client.get(reverse('estoque:preparar_whatsapp_venda', args=[sale.pk]))
        self.assertContains(preparation, 'Voltar para Vendas')
        self.assertIsNotNone(preparation.context['whatsapp_atualizacao'])


def verificar_destinatario_avulso(tab, base_url, sale_id, other_id, output=None):
    """Browser-only checks; intercept all writes and external opens, including on real notes."""
    def navigate(pk):
        tab.call('Page.navigate', {'url':'about:blank'})
        tab.wait("location.href==='about:blank'")
        from django.urls import reverse
        tab.call('Page.navigate', {'url':base_url+reverse('estoque:preparar_whatsapp_venda',args=[pk])})
        tab.wait("document.readyState==='complete'&&!!document.getElementById('destinatarioWhatsappNota')")
    tab.call('Page.addScriptToEvaluateOnNewDocument', {'source':r"""
window.avulsoOpens=[];window.avulsoPosts=[];
window.open=(url)=>{if(url)avulsoOpens.push(url);return {location:{set href(url){avulsoOpens.push(url)}}}};
const originalFetch=window.fetch.bind(window);
window.fetch=async(url,options)=>{
 if(options?.method&&options.method!=='GET'){
   avulsoPosts.push({url:String(url),body:JSON.parse(options.body||'{}')});
   return new Response(JSON.stringify({sucesso:true}),{headers:{'Content-Type':'application/json'}});
 }
 const response=await originalFetch(url,options);
 if(response.headers.get('Content-Type')?.startsWith('image/png'))window.avulsoPNG=response.clone().blob();
 return response;
};
"""})
    def fill(value):
        tab.evaluate("(()=>{const f=document.getElementById('destinatarioWhatsappNota');f.value="+json.dumps(value)+";f.dispatchEvent(new Event('input',{bubbles:true}))})()")
    def copy():
        tab.call('Page.bringToFront')
        pt=tab.evaluate("(()=>{const b=document.getElementById('btnCopiarNotaWhatsapp');b.scrollIntoView({block:'center',behavior:'instant'});const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
        for kind in ('mousePressed','mouseReleased'):
            tab.call('Input.dispatchMouseEvent',dict(type=kind,button='left',buttons=1 if kind=='mousePressed' else 0,clickCount=1,**pt))
        tab.wait("document.getElementById('copiaNotaWhatsappStatus').textContent.startsWith('Imagem copiada.')",timeout=40)
    navigate(sale_id)
    assert tab.evaluate("document.getElementById('btnCopiarNotaWhatsapp').textContent")== 'Copiar imagem'
    copy()
    assert tab.evaluate('avulsoOpens.length')==0
    assert tab.evaluate("document.getElementById('copiaNotaWhatsappStatus').textContent")=='Imagem copiada. Informe o WhatsApp para abrir a conversa.'
    assert tab.evaluate("document.activeElement.id==='destinatarioWhatsappNota'&&document.activeElement.classList.contains('whatsapp-telefone-destaque')")
    assert tab.evaluate("(()=>{const r=document.activeElement.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&getComputedStyle(document.activeElement).outlineStyle==='solid'})()")
    if output:
        import base64
        (output/'foco-apos-copia.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
    # Even if the phone was hidden, successful copying must reveal and focus it.
    tab.evaluate("document.getElementById('destinatarioWhatsappNota').parentElement.hidden=true")
    copy()
    assert tab.evaluate("!document.getElementById('destinatarioWhatsappNota').parentElement.hidden&&document.activeElement.id==='destinatarioWhatsappNota'")
    fill('123')
    assert tab.evaluate("!document.getElementById('destinatarioWhatsappNota').checkValidity()")
    assert tab.evaluate("document.getElementById('btnCopiarNotaWhatsapp').textContent")== 'Copiar imagem'
    fill('+55 91 98888-7777')
    assert tab.evaluate("document.getElementById('destinatarioWhatsappNota').value")=='(91) 98888-7777'
    assert tab.evaluate("document.getElementById('btnCopiarNotaWhatsapp').textContent")== 'Copiar imagem e abrir WhatsApp'
    copy()
    assert 'phone=5591988887777' in tab.evaluate('avulsoOpens[0]')
    assert tab.evaluate("avulsoPosts.length===1&&avulsoPosts[0].body.numero_usado==='91988887777'")
    assert tab.evaluate("document.getElementById('btnConfirmarWhatsapp').classList.contains('visivel') === !reenvioOpcionalWhatsapp")
    pixels=tab.evaluate(r"""(async()=>{
 async function digest(blob){const bitmap=await createImageBitmap(blob);const c=document.createElement('canvas');c.width=bitmap.width;c.height=bitmap.height;const ctx=c.getContext('2d');ctx.drawImage(bitmap,0,0);const hash=await crypto.subtle.digest('SHA-256',ctx.getImageData(0,0,c.width,c.height).data);return {width:c.width,height:c.height,hash:Array.from(new Uint8Array(hash)).join(',')}}
 const item=(await navigator.clipboard.read()).find(i=>i.types.includes('image/png'));
 return {source:await digest(await avulsoPNG),copied:await digest(await item.getType('image/png'))};
})()""")
    assert pixels['source']==pixels['copied']
    tab.evaluate("document.getElementById('btnAbrirModalWhatsapp').click()")
    assert tab.evaluate("document.getElementById('numeroWhatsappManual').value")=='(91) 98888-7777'
    tab.evaluate("document.getElementById('numeroWhatsappManual').value='91977776666';document.getElementById('numeroWhatsappManual').dispatchEvent(new Event('input'));document.getElementById('btnAbrirWhatsappManual').click()")
    assert 'phone=5591977776666' in tab.evaluate('avulsoOpens[1]')
    assert tab.evaluate("avulsoPosts[1].body.numero_usado==='91977776666'")
    fill('')
    assert tab.evaluate("document.getElementById('btnCopiarNotaWhatsapp').textContent")== 'Copiar imagem'
    navigate(other_id)
    assert tab.evaluate("document.getElementById('destinatarioWhatsappNota').value")==''
    navigate(sale_id)
    assert tab.evaluate("document.getElementById('destinatarioWhatsappNota').value")==''
    return pixels


class DestinatarioAvulsoBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    host='127.0.0.1'
    setUp=localidades_fixtures.LocalidadesComerciaisTests.setUp
    nota=localidades_fixtures.LocalidadesComerciaisTests.nota

    def test_numero_avulso_copia_real_manual_e_isolamento_entre_vendas(self):
        from tempfile import TemporaryDirectory
        from django.conf import settings
        from estoque.models import Cliente, Venda, EventoVenda
        from offline.browser_support import Chrome
        self.c.pk=1126
        self.c.nome='Venda de Balcao'
        self.c.whatsapp=''
        self.c.save()
        sale=self.nota(self.c,11,50)
        other=self.nota(self.c,11,25)
        self.client.force_login(self.admin)
        before=(list(Cliente.objects.values()),list(Venda.objects.values()),list(EventoVenda.objects.values()))
        with TemporaryDirectory(prefix='nota-avulsa-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                chrome.browser.call('Browser.grantPermissions',{'origin':self.live_server_url,'permissions':['clipboardReadWrite','clipboardSanitizedWrite']})
                verificar_destinatario_avulso(tab,self.live_server_url,sale.pk,other.pk)
            finally:
                chrome.stop()
        self.assertEqual(before,(list(Cliente.objects.values()),list(Venda.objects.values()),list(EventoVenda.objects.values())))

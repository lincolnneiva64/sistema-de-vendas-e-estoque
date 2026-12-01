"""Only disposable data is saved; the existing client form handles contact edits."""
import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from django.test import TestCase, SimpleTestCase, Client
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from estoque import tests_localidades_comerciais as localidades_tests
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque.models import Cliente, ContaReceber, RecebimentoContaReceber


class CadastroWhatsappCobrancaTests(PostgreSQLIsoladoTests, TestCase):
    setUp = localidades_tests.LocalidadesComerciaisTests.setUp

    def url_cadastro(self, **extra):
        self.retorno = reverse('estoque:relatorios_vendas') + '?periodo=personalizado&data_inicial=2026-11-01&data_final=2026-11-28#desempenho-localidades?cliente='+str(self.c.pk)+'&filtro=todos&ordem=nome&cidade=localidades-cidade-1&bairro=localidade-1&dividas=1&rolagem=2345&rolagem_dividas=120&cobranca=1'
        return reverse('estoque:clientes')+'?'+urlencode({'origem':'cobranca','cliente':self.c.pk,'next':self.retorno,**extra})

    def test_salva_apenas_telefone_no_cliente_correto_e_retorna_sem_criar(self):
        self.client.force_login(self.admin)
        url=self.url_cadastro()
        before=Cliente.objects.filter(pk=self.c.pk).values().get()
        total=Cliente.objects.count()
        page=self.client.get(url)
        self.assertEqual(page.status_code,200)
        self.assertEqual(page.context['cliente_selecionado'].pk,self.c.pk)
        self.assertContains(page,'Voltar à cobrança')
        self.assertFalse(page.context['form'].fields['whatsapp'].disabled)
        self.assertTrue(all(f.disabled for k,f in page.context['form'].fields.items() if k!='whatsapp'))
        response=self.client.post(url,{'cliente_id':self.c.pk,'whatsapp':'(91) 98888-7777',
            'nome':'Nome adulterado','cidade':'Cidade diferente','limite_credito':'999999','ativo':''})
        self.assertEqual(response.status_code,302)
        self.assertEqual(response['Location'],self.retorno)
        after=Cliente.objects.filter(pk=self.c.pk).values().get()
        for field in before:
            if field not in ('whatsapp','whatsapp_normalizado','atualizado_em'):
                self.assertEqual(after[field],before[field],field)
        self.assertEqual(after['whatsapp_normalizado'],'91988887777')
        self.assertEqual(Cliente.objects.count(),total)
        self.assertFalse(ContaReceber.objects.exists())
        self.assertFalse(RecebimentoContaReceber.objects.exists())

    def test_voltar_e_erro_preservam_contexto_e_validacoes_do_formulario(self):
        self.client.force_login(self.admin);url=self.url_cadastro()
        before=Cliente.objects.filter(pk=self.c.pk).values().get()
        response=self.client.post(url,{'cliente_id':self.c.pk,'whatsapp':'9'*40})
        self.assertEqual(response.status_code,200)
        self.assertIn('whatsapp',response.context['form'].errors)
        self.assertEqual(response.context['retorno_cobranca'],self.retorno)
        self.assertContains(response,'Voltar sem salvar')
        self.assertEqual(Cliente.objects.filter(pk=self.c.pk).values().get(),before)

    def test_nao_cria_nem_troca_id_nem_muda_status_e_recusa_retorno_externo(self):
        self.client.force_login(self.admin);url=self.url_cadastro()
        before=list(Cliente.objects.values())
        for payload in ({'whatsapp':'91988887777'}, {'cliente_id':self.c.pk+1,'whatsapp':'91988887777'},
                        {'cliente_id':self.c.pk,'acao':'alternar_status','ativo':'0'}):
            self.assertEqual(self.client.post(url,payload).status_code,400)
        self.assertEqual(list(Cliente.objects.values()),before)
        external=self.url_cadastro(next='https://example.invalid/')
        response=self.client.post(external,{'cliente_id':self.c.pk,'whatsapp':'91988887777'})
        self.assertEqual(response.status_code,302)
        self.assertNotIn('example.invalid',response['Location'])
        csrf_client=Client(enforce_csrf_checks=True);csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(url,{'cliente_id':self.c.pk,'whatsapp':'91988887777'}).status_code,403)


class WhatsappCobrancaJavaScriptTests(SimpleTestCase):
    def test_sem_numero_invalido_e_valido_imagem_preservada_envio_manual(self):
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        root=Path(__file__).resolve().parents[1]
        markup=(root/'estoque/templates/estoque/includes/cobranca_cliente.html').read_text(encoding='utf-8')
        markup=markup[markup.index('<div id="cobrancaPreviewOverlay"'):markup.index('<script src=')]
        script=(root/'static/estoque/cobranca-cliente.js').read_text(encoding='utf-8')
        setup='document.body.innerHTML='+json.dumps('<button id="origin">Cobrar</button>'+markup)+';'
        setup+="document.getElementById('cobrancaPreviewOverlay').dataset.clientesUrl='http://127.0.0.1:8000/estoque/clientes/';"
        scenario=r'''
let opened=[];window.open=(...args)=>opened.push(args);
const noPhone={id:1146,nome:'Cliente sem telefone',financeiro:{},whatsapp_cobranca:{visual_url:'/imagem/'}};
for(const data of [noPhone,{...noPhone,whatsapp:'123',whatsapp_cobranca:{numero:'123',url:'https://web.whatsapp.com/send?phone=123',visual_url:'/imagem/'}}]){
 document.getElementById('origin').focus();window.CobrancaCliente.abrir(data);
 if(document.getElementById('cobrancaPreviewWhatsapp').textContent!=='Cliente sem WhatsApp cadastrado'||document.getElementById('cobrancaSemWhatsapp').hidden||!document.getElementById('btnAbrirWhatsappCobranca').disabled)throw Error('Missing or invalid contact not explained');
 if(document.getElementById('btnAbrirCobrancaVisual').disabled)throw Error('Image unavailable');
 const register=new URL(document.getElementById('cobrancaCadastrarWhatsapp').href);
 if(register.searchParams.get('cliente')!=='1146'||register.searchParams.get('origem')!=='cobranca')throw Error('Wrong client registration');
}
if(opened.length!==0)throw Error('Automatic external open');
document.getElementById('btnAbrirCobrancaVisual').click();if(opened.length!==1||opened[0][0]!=='/imagem/')throw Error('Image action');
window.CobrancaCliente.abrir({...noPhone,whatsapp:'91988887777',whatsapp_cobranca:{numero:'5591988887777',url:'https://web.whatsapp.com/send?phone=5591988887777',visual_url:'/imagem/'}});
if(!document.getElementById('cobrancaSemWhatsapp').hidden||document.getElementById('btnAbrirWhatsappCobranca').disabled)throw Error('Valid contact not enabled');
if(opened.length!==1)throw Error('Automatic open after refresh');
document.getElementById('btnAbrirWhatsappCobranca').click();if(opened.length!==2)throw Error('Explicit send');
return true;
'''
        self.assertTrue(SuspensionJavaScriptTests().evaluate(setup+script+scenario))


class CadastroWhatsappBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    host = '127.0.0.1'
    setUp = localidades_tests.LocalidadesComerciaisTests.setUp
    nota = localidades_tests.LocalidadesComerciaisTests.nota
    conta = localidades_tests.LocalidadesComerciaisTests.conta

    def test_cadastro_e_retorno_com_cobranca_atualizada_desktop_e_mobile(self):
        from tempfile import TemporaryDirectory
        from django.conf import settings
        from offline.browser_support import Chrome
        self.nota(self.c,10,100);self.nota(self.c,11,50)
        self.conta(self.c,dias=21,saldo=51)
        self.client.force_login(self.admin)
        before=Cliente.objects.filter(pk=self.c.pk).values().get()
        accounts=list(ContaReceber.objects.values())
        with TemporaryDirectory(prefix='whatsapp-cadastro-browser-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',profile).start()
            try:
                tab=chrome.tab();tab.socket.settimeout(40)
                tab.call('Network.enable');tab.call('Network.setCacheDisabled',{'cacheDisabled':True})
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.opened=[];window.open=(...args)=>{opened.push(args);return null};"})
                def navigate(url):
                    tab.call('Page.navigate',{'url':'about:blank'});tab.wait("location.href==='about:blank'")
                    tab.call('Page.navigate',{'url':url})
                    tab.wait("document.readyState==='complete'&&location.href!=='about:blank'",timeout=30)
                url=self.live_server_url+reverse('estoque:relatorios_vendas')+'?'+urlencode(localidades_tests.FILTROS)
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=1000,deviceScaleFactor=1,mobile=width<760))
                    navigate(url)
                    tab.evaluate("document.getElementById('desempenho-localidades').open=true")
                    tab.wait("!!document.querySelector('[data-localidades-cidade]')")
                    tab.evaluate("document.querySelector('[data-localidade-abrir]').click();document.querySelector('[data-clientes-ordem]').value='nome';document.querySelector('[data-clientes-ordem]').dispatchEvent(new Event('change',{bubbles:true}));document.querySelector('[data-localidades-dividas-url]').open=true")
                    tab.wait("!!document.querySelector('[data-localidades-dividas-conteudo]')")
                    tab.evaluate("document.querySelector('[data-localidades-cobranca-url]').focus();document.querySelector('[data-localidades-cobranca-url]').click()")
                    tab.wait("document.getElementById('cobrancaPreviewOverlay').classList.contains('visivel')")
                    self.assertTrue(tab.evaluate("!document.getElementById('cobrancaSemWhatsapp').hidden&&document.getElementById('btnAbrirWhatsappCobranca').disabled&&!document.getElementById('btnAbrirCobrancaVisual').disabled&&opened.length===0"))
                    self.assertTrue(tab.evaluate("document.querySelector('.cobranca-preview-card').scrollWidth<=document.querySelector('.cobranca-preview-card').clientWidth"))
                    original_scroll=tab.evaluate('scrollY')
                    tab.evaluate("document.getElementById('cobrancaCadastrarWhatsapp').click()")
                    tab.wait("document.readyState==='complete'&&!!document.getElementById('formCliente')",timeout=20)
                    self.assertEqual(tab.evaluate("document.querySelector('[name=cliente_id]').value"),str(self.c.pk))
                    tab.wait("document.activeElement.id==='id_whatsapp'")
                    self.assertEqual(tab.evaluate("[...document.querySelectorAll('#formCliente input:not([type=hidden]),#formCliente select,#formCliente textarea')].filter(e=>e.id!=='id_whatsapp'&&!e.disabled).map(e=>e.id||e.name)"), [])
                    if width==320:
                        tab.evaluate("const p=document.getElementById('id_whatsapp');p.value='91988887777';p.dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('btnSalvarCliente').click()")
                    else:
                        tab.evaluate("document.querySelector('[data-voltar-cobranca]').click()")
                    tab.wait("!!document.querySelector('[data-localidades-dividas-conteudo]')&&document.getElementById('cobrancaPreviewOverlay').classList.contains('visivel')",timeout=30)
                    self.assertTrue(tab.evaluate("document.querySelector('[data-localidades-cidade]').open&&!document.querySelector('.localidades-detalhe').hidden&&document.querySelector('[data-clientes-ordem]').value==='nome'&&document.querySelector('[data-localidades-dividas-url]').open&&opened.length===0"))
                    tab.wait('Math.abs(scrollY-'+str(original_scroll)+')<=2')
                    self.assertEqual(tab.evaluate('document.getElementById("btnAbrirWhatsappCobranca").disabled'),width!=320)
                self.assertIn('919',tab.evaluate('document.getElementById("cobrancaPreviewWhatsapp").textContent'))
            finally:
                chrome.stop()
        after=Cliente.objects.filter(pk=self.c.pk).values().get()
        for field in before:
            if field not in ('whatsapp','whatsapp_normalizado','atualizado_em'):
                self.assertEqual(after[field],before[field],field)
        self.assertEqual(after['whatsapp_normalizado'],'91988887777')
        self.assertEqual(list(ContaReceber.objects.values()),accounts)

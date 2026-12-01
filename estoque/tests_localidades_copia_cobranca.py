"""Shared billing copy orchestration; actual OS clipboard is checked separately on Chrome."""
import json
from pathlib import Path
from django.test import SimpleTestCase

ROOT=Path(__file__).resolve().parents[1]


class CopiaCobrancaLocalidadesTests(SimpleTestCase):
    def evaluate(self, scenario, *, report=True, note=False):
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        markup=(ROOT/'estoque/templates/estoque/includes/cobranca_cliente.html').read_text(encoding='utf-8')
        markup=markup[markup.index('<div id="cobrancaPreviewOverlay"'):markup.index('<script src=')]
        shared=(ROOT/'static/estoque/cobranca-cliente.js').read_text(encoding='utf-8')
        copy=(ROOT/'static/estoque/localidades-copia-cobranca.js').read_text(encoding='utf-8')
        core=(ROOT/'static/estoque/copia-imagem-whatsapp.js').read_text(encoding='utf-8')
        if note:
            markup='<button id="btnCopiarNotaWhatsapp"></button><p id="copiaNotaWhatsappStatus"></p>'
            shared=''
            copy=(ROOT/'static/estoque/nota-copia-whatsapp.js').read_text(encoding='utf-8')
        prefix='<details id="desempenho-localidades"></details>' if report else ''
        setup='document.body.innerHTML='+json.dumps(prefix+markup)+';'
        if not note:
            setup+="document.getElementById('cobrancaPreviewOverlay').dataset.clientesUrl='http://127.0.0.1:8000/clientes/';"
        setup+='const statusId='+json.dumps('copiaNotaWhatsappStatus' if note else 'copiaCobrancaLocalidadesStatus')+';'
        setup+=r'''
Object.defineProperty(window,'isSecureContext',{configurable:true,value:true});
const png=new Blob([Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/a9sAAAAASUVORK5CYII='),c=>c.charCodeAt(0))],{type:'image/png'});
let events=[],written=null,opened=[],release=null,mode='success',blockPopup=false;
Object.defineProperty(window,'ClipboardItem',{configurable:true,value:class {
 constructor(data){this.data=data;this.types=Object.keys(data)}
 static supports(type){return type==='image/png'}
 async getType(type){return this.data[type]}
}});
Object.defineProperty(navigator,'clipboard',{configurable:true,value:{write(items){
 events.push('write-request');
 if(mode==='permission')return Promise.reject(new DOMException('blocked','NotAllowedError'));
 return items[0].getType('image/png').then(blob=>{written=blob;events.push('written')});
}}});
window.fetch=(url,options)=>{
 events.push('fetch');
 const response=()=>({ok:true,redirected:false,headers:{get:()=>mode==='html'?'text/html':'image/png'},blob:async()=>mode==='truncated'?png.slice(0,30,'image/png'):png});
 return mode==='slow'?new Promise(resolve=>{release=()=>resolve(response())}):Promise.resolve(response());
};
window.open=(url)=>{events.push('popup');if(blockPopup)return null;return {opener:window,location:{set href(value){opened.push(value)}}}};
async function settle(){for(let i=0;i<100;i++){if(events.includes('written')||document.getElementById(statusId).textContent.startsWith('Não foi possível copiar'))return;await new Promise(resolve=>setTimeout(resolve,10))}throw Error('Clipboard operation did not settle')}
const customer={id:1146,nome:'Cliente de teste',whatsapp:'91988887777',financeiro:{},whatsapp_cobranca:{numero:'5591988887777',url:'https://web.whatsapp.com/send?phone=5591988887777&text=Mensagem%20existente',visual_url:'about:blank'}};
'''
        if note:
            setup+="document.getElementById('btnCopiarNotaWhatsapp').dataset.imagemUrl=customer.whatsapp_cobranca.visual_url;document.getElementById('btnCopiarNotaWhatsapp').dataset.whatsappUrl=customer.whatsapp_cobranca.url;"
        return SuspensionJavaScriptTests().evaluate(setup+core+shared+copy+scenario)

    def test_write_solicitado_no_clique_png_aguardado_antes_do_whatsapp(self):
        self.assertTrue(self.evaluate(r'''
mode='slow';window.CobrancaCliente.abrir(customer);window.CopiaCobrancaLocalidades.preparar(customer);
document.getElementById('btnCopiarCobrancaLocalidades').click();
if(events.join(',')!=='fetch,write-request'||opened.length!==0)throw Error('Activation lost or early WhatsApp');
release();await settle();
if(!written||written.type!=='image/png'||written.size!==png.size||opened[0]!==customer.whatsapp_cobranca.url)throw Error('PNG or existing message lost');
if(events.indexOf('popup')<events.indexOf('written'))throw Error('WhatsApp before confirmed copy');
if(!document.getElementById('copiaCobrancaLocalidadesStatus').textContent.includes('Imagem copiada. Cole no WhatsApp com Ctrl+V e envie.'))throw Error('Missing paste guidance');
return true;
'''))

    def test_falhas_nao_abrem_conversa_e_mantem_procedimento_manual(self):
        for mode in ('permission','html','truncated'):
            with self.subTest(mode=mode):
                self.assertTrue(self.evaluate("mode="+json.dumps(mode)+r''';
window.CobrancaCliente.abrir(customer);window.CopiaCobrancaLocalidades.preparar(customer);
document.getElementById('btnCopiarCobrancaLocalidades').click();await settle();
const text=document.getElementById('copiaCobrancaLocalidadesStatus').textContent;
if(opened.length||text.includes('Imagem copiada.')||!text.includes('Não foi possível copiar')||!text.includes('manualmente'))throw Error('False success/fallback');
if(document.getElementById('btnAbrirWhatsappCobranca').disabled||document.getElementById('btnAbrirCobrancaVisual').disabled)throw Error('Manual procedure unavailable');
return true;
'''))

    def test_sem_whatsapp_copia_sem_conversa_e_retorno_atualiza_acao(self):
        self.assertTrue(self.evaluate(r'''
const missing={...customer,whatsapp:'',whatsapp_cobranca:{visual_url:'about:blank'}};
window.CobrancaCliente.abrir(missing);window.CopiaCobrancaLocalidades.preparar(missing);
const button=document.getElementById('btnCopiarCobrancaLocalidades');
if(button.textContent!=='Copiar imagem'||document.getElementById('cobrancaSemWhatsapp').hidden||!document.getElementById('cobrancaCadastrarWhatsapp').href.includes('cliente=1146'))throw Error('Missing registration flow');
button.click();await settle();
if(!written||opened.length)throw Error('Missing phone result: '+JSON.stringify({written:!!written,opened,events,status:document.getElementById('copiaCobrancaLocalidadesStatus').textContent}));
window.CobrancaCliente.abrir(customer);window.CopiaCobrancaLocalidades.preparar(customer);
if(button.disabled||button.textContent!=='Copiar imagem e abrir WhatsApp'||!document.getElementById('cobrancaSemWhatsapp').hidden)throw Error('Updated phone not reflected');
if(opened.length)throw Error('Automatic open on return');return true;
'''))

    def test_fechamento_ou_troca_de_cliente_nao_abre_conversa_antiga(self):
        self.assertTrue(self.evaluate(r'''
mode='slow';window.CobrancaCliente.abrir(customer);window.CopiaCobrancaLocalidades.preparar(customer);
document.getElementById('btnCopiarCobrancaLocalidades').click();
window.CobrancaCliente.fechar();await new Promise(resolve=>setTimeout(resolve,0));release();await settle();
if(opened.length)throw Error('Closed dialog opened WhatsApp');return true;
'''))

    def test_popup_bloqueado_apos_copia_oferece_abertura_manual(self):
        self.assertTrue(self.evaluate(r'''
blockPopup=true;window.CobrancaCliente.abrir(customer);window.CopiaCobrancaLocalidades.preparar(customer);
document.getElementById('btnCopiarCobrancaLocalidades').click();await settle();
const text=document.getElementById('copiaCobrancaLocalidadesStatus').textContent;
if(!written||!text.includes('Imagem copiada.')||!text.includes('bloqueou')||!text.includes('Abrir WhatsApp'))throw Error('Popup fallback');return true;
'''))

    def test_sem_suporte_explica_manual_e_vendas_reutiliza_a_mesma_acao(self):
        self.assertTrue(self.evaluate(r'''
Object.defineProperty(window,'isSecureContext',{configurable:true,value:false});
window.CobrancaCliente.abrir(customer);window.CopiaCobrancaLocalidades.preparar(customer);
if(!document.getElementById('btnCopiarCobrancaLocalidades').disabled||!document.getElementById('copiaCobrancaLocalidadesStatus').textContent.includes('manualmente'))throw Error('Unsupported browser');return true;
'''))
        self.assertTrue(self.evaluate(r'''
window.CobrancaCliente.abrir(customer);
const button=document.getElementById('btnCopiarCobrancaLocalidades');
if(!button||button.textContent!=='Copiar imagem e abrir WhatsApp'||button.parentElement.lastElementChild!==button||button.style.flexBasis!=='100%')throw Error('Vendas missing full-width final action');
button.click();await settle();if(!written||opened[0]!==customer.whatsapp_cobranca.url)throw Error('Vendas did not reuse PNG copy');return true;
''',report=False))

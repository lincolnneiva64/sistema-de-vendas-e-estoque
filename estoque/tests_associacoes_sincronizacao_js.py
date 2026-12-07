"""JavaScript real em memória: sem servidor adicional e sem banco operacional."""
import json
from pathlib import Path
from django.test import SimpleTestCase
from offline import tests_suspension_js as suspension_js


class SincronizacaoVinculosJavaScriptTests(SimpleTestCase):
    def executar(self,cenario):
        script=(Path(__file__).parent/'static/estoque/js/associacoes_grupos.js').read_text(encoding='utf8')
        setup=r'''
const source=SOURCE;
const store=new Map(), key='associacoes-grupos-u1-9-vinculos';
let saved=Array(6).fill(true), revision='v1', specific=false;
let posts=0,lastPayload=null,lastReceipt='',navigation='';
document.addEventListener('submit',e=>e.preventDefault(),true);
const assert=(v,msg)=>{if(!v)throw Error(msg)};
function fragment(){
 const rows=saved.map((value,i)=>`<div class="produto-familia"><input class="vinculo-produto" type="checkbox" value="${i+1}" data-salvo="${value?1:0}" data-herda="1" data-excecao="${value?(specific&&i===0?'incluir':''):'excluir'}" data-categoria="28" data-familia="potes" ${value?'checked':''}><span class="estado-vinculo"></span></div>`).join('');
 return `<form class="busca-grupo" method="get" action="http://fixture.local/admin/"><input name="q" value="Pote"></form><form class="grupo-produtos-form" method="post" action="http://fixture.local/admin/?q=Pote" data-versao="${revision}" data-categoria="28" data-familia="potes"><input name="vinculos" type="hidden"><input name="versao" type="hidden"><input name="recibo_vinculos" type="hidden"><button type="button" data-marcar="1">Marcar todos</button><button type="button" data-marcar="0">Desmarcar todos</button><button type="submit" data-salvar-vinculos disabled>Salvar</button><button type="button" data-cancelar-vinculos disabled>Cancelar</button><p class="grupo-selecionados"></p>${rows}</form>`;
}
async function boot(options={}){
 if(options.memory!==undefined)store.set(key,JSON.stringify(options.memory));
 const n=saved.filter(Boolean).length;
 document.body.innerHTML=`<section id="gruposComerciais" data-usuario="1" data-segmento="9" data-versao="${revision}" data-recibo="${options.recibo||''}" data-versao-salva="${options.versaoSalva||''}"><details data-chave="familia-28-potes" data-url="http://fixture.local/admin/?q=Pote" open><summary>Potes <span class="contagem-vinculos" data-categoria="28" data-familia="potes" data-salvos="${n}" data-total="6"></span></summary><div class="conteudo-grupo"></div></details></section>`;
 const events={};
 const window={addEventListener:(name,fn)=>events[name]=fn,dispatchEvent:()=>true,scrollTo(){},scrollY:0};
 const sessionStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
 const location={origin:'http://fixture.local',pathname:'/admin/',href:'http://fixture.local/admin/?q=Pote',search:'?q=Pote',assign:url=>navigation=url};
 const fetch=async(url,options={})=>{
  if(options.method==='POST'){
   posts++;lastPayload=JSON.parse(options.body.get('vinculos'));lastReceipt=options.body.get('recibo_vinculos');
   if(options.body.get('versao')!==revision)return {ok:false,status:409,json:async()=>({ok:false,erro:'Versao antiga',recarregar:true})};
   for(const [id,value] of Object.entries(lastPayload))saved[Number(id)-1]=value;
   revision+='x';
   return {ok:true,status:200,json:async()=>({ok:true,versao:revision,salvos:Object.keys(lastPayload).map(Number),redirect:'http://fixture.local/admin/?q=Pote',mensagem:'Alteracoes salvas'})};
  }
  return {ok:true,text:async()=>fragment()};
 };
 const confirm=()=>true, requestAnimationFrame=f=>f();
 eval(source);
 for(let i=0;i<8;i++)await Promise.resolve();
 await new Promise(resolve=>setTimeout(resolve,0));
 const group=document.querySelector('details'), form=group.querySelector('.grupo-produtos-form');
 assert(form,'Grupo nao carregou');
 return {group,form,events};
}
const drafts=()=>JSON.parse(store.get(key)).itens;
const checked=()=>document.querySelectorAll('.vinculo-produto:checked').length;
function coherent(env,n){
 assert(checked()===n,'Checkboxes divergentes');
 assert(Object.keys(drafts()).length===0,'Pendencias nao foram limpas');
 assert(!env.group.querySelector('summary').textContent.includes('-'),'Contador negativo');
 assert(env.group.querySelector('summary').textContent.includes(n+' de 6 vinculados'),'Contador salvo divergente');
 assert(env.form.querySelector('[data-salvar-vinculos]').disabled,'Salvar deveria estar desabilitado sem pendencias');
 const e=new Event('beforeunload',{cancelable:true});env.events.beforeunload(e);
 assert(!e.defaultPrevented,'Aviso de pendencia indevido');
}
'''.replace('SOURCE',json.dumps(script))
        return suspension_js.SuspensionJavaScriptTests().evaluate(setup+cenario)

    def test_rascunho_legado_sobre_seis_ja_excluidos_nao_gera_contador_negativo(self):
        self.assertTrue(self.executar(r'''
saved=Array(6).fill(false);revision='nova';
const itens=Object.fromEntries(saved.map((_,i)=>[String(i+1),{salvo:true,herda:true,excecao:'',categoria:'28',familia:'potes',grupo:'familia-28-potes',escolha:false}]));
const env=await boot({memory:{versao:'antiga',itens,enviado:'a'.repeat(32)}});
coherent(env,0);
assert(document.getElementById('confirmacaoAssociacoes')?.hidden===false,'Confirmacao verde ausente');
return true;
'''))

    def test_zero_parcial_todos_consecutivos_sem_mensagem_transitoria(self):
        self.assertTrue(self.executar(r'''
let env=await boot({memory:{}});
for(const n of [0,3,6,0]){
 [...env.form.querySelectorAll('.vinculo-produto')].forEach((c,i)=>{if(c.checked!==(i<n))c.click()});
 assert(checked()===n,'Marcacao antes de salvar divergente');
 assert(!env.form.querySelector('[data-salvar-vinculos]').disabled,'Zero marcados nao pode impedir salvar');
 const beforePosts=posts;
 env.form.requestSubmit(env.form.querySelector('[data-salvar-vinculos]'));
 assert(env.form.querySelector('[data-salvar-vinculos]').disabled,'Processamento permite duplicacao');
 assert(env.form.querySelector('[data-salvar-vinculos]').textContent==='Salvando alterações...','Feedback de processamento ausente');
 for(let i=0;i<12;i++)await Promise.resolve();
 assert(posts===beforePosts+1,'Numero de POSTs incorreto');
 assert(Object.keys(lastPayload).length>0,'Solicitacao vazia');
 assert(saved.filter(Boolean).length===n,'Valores false nao foram enviados');
 assert(navigation,'Sucesso nao retornou ao estado atualizado');
 env=await boot({recibo:lastReceipt,versaoSalva:revision});coherent(env,n);
 assert(document.getElementById('confirmacaoAssociacoes')?.hidden===false,'Confirmacao ausente apos salvar');
 env=await boot();coherent(env,n);
}
return true;
'''))

    def test_pesquisar_nao_descarta_marcacao_que_ainda_nao_foi_gravada(self):
        self.assertTrue(self.executar(r'''
const env=await boot({memory:{}});
env.form.querySelector('.vinculo-produto').click();
env.group.querySelector('.busca-grupo').requestSubmit();
for(let i=0;i<8;i++)await Promise.resolve();
assert(checked()===5,'Pesquisa perdeu marcacao pendente');
assert(Object.keys(drafts()).length===1,'Pesquisa descartou alteracao nao salva');
assert(env.group.querySelector('summary').textContent.includes('5 de 6 marcados'),'Contador pendente incorreto');
return true;
'''))

    def test_restaurar_excecao_redundante_nao_e_confundido_com_pendencia_atendida(self):
        self.assertTrue(self.executar(r'''
specific=true;
const env=await boot({memory:{versao:'v1',itens:{'1':{salvo:true,herda:true,excecao:'incluir',categoria:'28',familia:'potes',grupo:'familia-28-potes',escolha:'categoria'}}}});
assert(checked()===6,'Vinculo herdado incorreto');
assert(Object.keys(drafts()).length===1,'Restauracao ainda nao salva foi descartada');
assert(!env.form.querySelector('[data-salvar-vinculos]').disabled,'Restauracao deve poder ser salva');
return true;
'''))

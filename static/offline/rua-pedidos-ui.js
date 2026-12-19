import {repository,ACTIVE,isPending,operationTime} from './rua-store.js';
import {orders} from './rua-pedidos.js';
// Somente os templates da carga incluem este módulo.
const repo=await repository(),a=await repo.get('metadata',ACTIVE);
if(a){
 if(location.pathname==='/pedidos/criar/'&&a.relogio){
  const today=new Date(operationTime(a)).toLocaleDateString('en-CA',{timeZone:'America/Belem'});
  for(const id of ['data_pedido','data_prevista_entrega']){
   const input=document.getElementById(id);
   if(input&&input.value===input.defaultValue)input.value=today;
  }
 }
 const pending=async()=>{
  const ops=await repo.all('operations');
  const n=ops.filter(o=>isPending(o)&&o.actor_id===a.actor_id&&o.environment_id===a.environment_id).length;
  const active=await repo.get('metadata',ACTIVE),mesmaCarga=active?.carga_id===a.carga_id;
  const text=mesmaCarga?(n?'Modo Rua · '+n+' '+(n===1?'movimentação aguardando descarga':'movimentações aguardando descarga'):'Modo Rua · Base local · Nenhuma movimentação operacional pendente.'):'Modo Rua encerrado · Reabra esta tela para continuar.';
  const badge=document.getElementById('modo-rua-indicador'),faixa=document.getElementById('rua-referencia');
  if(badge){badge.hidden=!mesmaCarga;badge.textContent=text;}
  if(faixa){faixa.hidden=!mesmaCarga&&!!document.getElementById('btnModoRuaPainel');faixa.textContent=text;}
 };
 await pending();
 if(typeof BroadcastChannel!=='undefined')new BroadcastChannel('modo-rua-pedidos').onmessage=pending;
 if(document.getElementById('rua-pedido')&&new URLSearchParams(location.search).has('salvo')){
  const box=document.createElement('div');box.id='rua-pedido-confirmado';box.className='mensagem-tela sucesso';box.setAttribute('role','status');box.textContent='Pedido salvo localmente, aguardando descarga.';
  document.querySelector('h1')?.after(box);
 }
 if(location.pathname.replace(/^\/estoque/,'')==='/pedidos/'){
  const locais=await orders(repo,a),params=new URLSearchParams(location.search);
  let table=document.querySelector('.tabela');
  if(!table&&locais.length){
   // Mesmas colunas e classes da consulta habitual, inclusive quando não havia pedidos centrais.
   const container=document.createElement('div');container.className='tabela-container';table=document.createElement('table');table.className='tabela';
   const head=table.createTHead().insertRow();for(const title of ['ID','Criado em','Cliente','Rota/Bairro','Status','Entrega Prevista','Total','Operador','Ações'])head.insertCell().textContent=title;
   table.createTBody();container.append(table);document.querySelector('.sem-pedidos')?.replaceWith(container);
  }
  for(const order of locais.sort((x,y)=>x.updated_at.localeCompare(y.updated_at))){
   const p=order.payload,display=order.display;
   const row=table.tBodies[0].insertRow(0);row.dataset.ruaLocal=order.id;
   const values=['Local '+order.id.slice(0,8),new Date(order.updated_at).toLocaleString('pt-BR',{timeZone:'America/Belem'}),display?.cliente||'',display?.localidade||'',order.nao_descarregar?'Teste preservado — não descarregar':order.confirmacao_servidor?'Pedido #'+order.confirmacao_servidor.record_id+' confirmado':'Aguardando descarga',p.data_prevista_entrega||'—','R$ '+Number(p.total).toLocaleString('pt-BR',{minimumFractionDigits:2}),display?.operador||'',''];
   values.forEach((value,i)=>{const cell=row.insertCell();cell.dataset.label=['Pedido','Atualização','Cliente','Rota/Bairro','Status','Entrega prevista','Total','Operador','Ação'][i];cell.textContent=value;});
   const link=document.createElement('a');link.href='/pedidos/local/'+order.id+'/editar/';link.textContent='Ver / Editar';link.className='link-pedido';row.lastChild.append(link);
   const filter=()=>{
    const get=k=>{const field=document.querySelector('[name="'+k+'"]');return field?field.value:params.get(k)||'';};
    const start=get('data_inicio'),end=get('data_fim'),client=get('cliente_id'),status=get('status'),location=get('localidade').toLocaleLowerCase();
    row.hidden=!!((client&&client!==p.cliente_id)||(status&&status!=='aberto')||(start&&p.data_pedido<start)||(end&&p.data_pedido>end)||(location&&!values[3].toLocaleLowerCase().includes(location)));
    row.style.display=row.hidden?'none':'';
   };
   document.getElementById('form-filtros-pedidos')?.addEventListener('input',filter);filter();
  }
 }
 // O piloto antigo foi retirado das cópias offline; manter seu indicador informado.
 async function connection(){
  let online=false;
  if(navigator.onLine)try{const r=await fetch('/api/offline/health/',{cache:'no-store',signal:AbortSignal.timeout(4000)});online=r.ok&&(await r.json()).ok;}catch{}
  for(const id of ['offline-tab-label','offline-status']){const e=document.getElementById(id);if(e)e.textContent=online?'Online':'Offline';}
  const widget=document.getElementById('offline-global');if(widget)widget.dataset.connection=widget.dataset.state=online?'online':'offline';
 }
 void connection();addEventListener('online',connection);addEventListener('offline',connection);setInterval(connection,30000);
}

/* Hidrata a tela original; nunca grava nem consulta a rede. */
(function(){
 const money=c=>(c/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
 const json=(id,value)=>{const e=document.getElementById(id);if(e)e.textContent=JSON.stringify(value);};
 function historicoLocal(locais){
  const painel=document.querySelector('.rc-historico');
  if(!painel||!locais.length)return;
  let lista=painel.querySelector('#historicoRecenteCliente');
  if(!lista){
   painel.querySelector('.rc-historico-vazio')?.remove();
   lista=document.createElement('div');lista.className='rc-historico-lista';
   lista.id='historicoRecenteCliente';painel.append(lista);
  }
  // A procura por possíveis duplicatas usa os mesmos índices do JSON.
  lista.querySelectorAll('[data-pagamento-recente-cliente-index]').forEach((row,i)=>{
   row.dataset.pagamentoRecenteClienteIndex=i+locais.length;
  });
  const fragment=document.createDocumentFragment();
  locais.forEach((r,i)=>{
   const row=document.createElement('div'),meta=document.createElement('div');
   row.className='rc-historico-item';row.dataset.pagamentoRecenteClienteIndex=i;
   meta.className='rc-historico-meta';
   const when=new Date(r.created_at).toLocaleString('pt-BR',{timeZone:'America/Belem'});
   meta.textContent=when+' · '+r.forma_pagamento+' · '+money(Math.round(r.valor_numero*100))+' · Modo Rua';
   const btn=document.createElement('button');btn.type='button';btn.className='rc-btn';
   btn.textContent='Ver recibo';btn.dataset.reciboLocal=r.operation_id;
   meta.append(btn);row.append(meta);fragment.append(row);
  });
  lista.prepend(fragment);
 }
 window.prepararRecebimentoRua=function(){
  const config=JSON.parse(document.getElementById('rua-recebimento')?.textContent||'null');
  if(!config||!window.ModoRua?.ativo)return null;
  const anchor=config.relogio;
  const instant=anchor?anchor.server+Math.max(0,performance.timeOrigin+performance.now()-anchor.local):Date.now();
  const diaAtual=new Date(instant).toLocaleDateString('en-CA',{timeZone:'America/Belem'});
  const diaBase=config.dia_base||diaAtual;
  const date=document.getElementById('dataRecebimentoCliente');
  if(date&&date.value===diaBase&&date.defaultValue===diaBase)date.value=diaAtual;
  const abertas=config.dividas.filter(d=>d.centavos>0);
  json('contasPreviewCliente',abertas.map(d=>({...d,valor_em_aberto:(d.centavos/100).toFixed(2)})));
  const previousHoje=JSON.parse(document.getElementById('pagamentosHojeCliente')?.textContent||'[]');
  const previousRecentes=JSON.parse(document.getElementById('pagamentosRecentesCliente')?.textContent||'[]');
  const locais=config.recebimentos.map(r=>({...r,id:r.operation_id,tipo:'local',valor_numero:Number(r.valor),criado_em:r.created_at,criado_em_data:new Date(r.created_at).toLocaleDateString('en-CA',{timeZone:'America/Belem'})}));
  json('pagamentosHojeCliente',[...(diaAtual===diaBase&&Array.isArray(previousHoje)?previousHoje:[]),...locais.filter(r=>r.criado_em_data===diaAtual).map(r=>r.valor)]);
  locais.reverse();
  json('pagamentosRecentesCliente',[...locais,...(Array.isArray(previousRecentes)?previousRecentes:[])]);
  historicoLocal(locais);
  for(const d of config.dividas){
   for(const node of document.querySelectorAll('[data-rua-saldo]'))if(node.dataset.ruaSaldo===d.token)node.textContent=money(d.centavos);
   const check=document.querySelector('input[name=dividas][value="'+d.token+'"]');
   if(check&&d.centavos===0){check.checked=false;check.disabled=true;check.closest('label').hidden=true;}
   if(d.centavos===0){
    const prefix=d.tipo==='conta'?'contaPreview':'locacaoPreview';
    for(const id of [prefix+d.id,prefix+'Mobile'+d.id]){const e=document.getElementById(id);if(e)e.hidden=true;}
   }
   if(d.tipo==='conta'){
    const detail=document.querySelector('[data-rua-detalhe-conta="'+d.id+'"]');
    if(detail){detail.hidden=d.centavos===0;const values=detail.querySelectorAll('dd');[Math.round(Number(d.original)*100),Math.round(Number(d.original)*100)-d.centavos,d.centavos].forEach((v,i)=>{if(values[i])values[i].textContent=money(v);});}
   }
   for(const e of document.querySelectorAll('[data-rua-status]'))if(e.dataset.ruaStatus===d.token)e.textContent=d.centavos===0?'Quitada localmente':d.centavos<Number(d.saldo)*100?'Parcial (local)':'Em aberto';
  }
  for(const e of document.querySelectorAll('[data-rua-total-aberto]'))e.textContent=money(config.total);
  const count=document.querySelector('[data-rua-contas-abertas]');if(count)count.textContent=abertas.length;
  const vencidas=abertas.filter(d=>d.tipo==='conta'&&d.vencimento&&d.vencimento<diaAtual);
  const label=document.querySelector('.rc-cliente-faixa .cliente .rc-label');
  label?.querySelector('.rc-maior-atraso')?.remove();
  if(vencidas.length){
   const primeiro=vencidas.reduce((dia,d)=>d.vencimento<dia?d.vencimento:dia,diaAtual);
   const dias=(Date.parse(diaAtual)-Date.parse(primeiro))/86400000;
   const atraso=document.createElement('small');
   atraso.className='rc-dividas-vencidas rc-maior-atraso';
   atraso.textContent=' · Maior atraso: '+dias+(dias===1?' dia':' dias');
   label?.append(atraso);
   const total=document.createElement('small');total.className='rc-dividas-vencidas';
   total.textContent=' · '+vencidas.length+(vencidas.length===1?' vencida':' vencidas');
   count?.append(total);
  }
  const credit=document.querySelector('[data-rua-credito]');if(credit)credit.textContent=money(config.credito);
  const abertasContas=abertas.filter(d=>d.tipo==='conta'),totals=document.querySelectorAll('.rc-consulta-totais dd');
  const lista=document.querySelector('.rc-dividas-lista');
  if(lista){
   lista.parentElement.hidden=!abertasContas.length;
   lista.style.setProperty('--rc-dividas-linhas',Math.max(1,Math.ceil(abertasContas.length/2)));
  }
  const original=abertasContas.reduce((n,d)=>n+Math.round(Number(d.original)*100),0),saldo=abertasContas.reduce((n,d)=>n+d.centavos,0);
  [money(original),money(original-saldo),money(saldo),vencidas.length].forEach((v,i)=>{if(totals[i])totals[i].textContent=v;});
  const valor=document.getElementById('valorRecebidoCliente');
  if(valor)valor.value=config.total>0&&!new URLSearchParams(location.search).has('rua_recebido')
    ? (config.total/100).toFixed(2).replace('.',',') : '';
  const confirm=document.getElementById('btnConfirmarRecebimentoCliente');if(confirm)confirm.disabled=true;
  const previous=config.recebimentos.find(r=>r.operation_id===new URLSearchParams(location.search).get('rua_recebido'));
  if(new URLSearchParams(location.search).has('rua_recebido')&&confirm&&!document.getElementById('rua-recebimento-feedback')){
   const form=confirm.form;
   form.dataset.recebimentoEncerrado='1';
   confirm.hidden=true;
   for(const campo of form.elements)campo.disabled=true;
   const box=document.createElement('div');box.id='rua-recebimento-feedback';box.className='rc-alert success';box.setAttribute('role','status');
   confirm.after(box);
   if(!previous){
    box.textContent='Não foi possível localizar este recibo. Confira o histórico antes de receber novamente.';
    return config;
   }
   box.textContent='Recebimento de '+money(Math.round(Number(previous.valor)*100))+' salvo localmente, aguardando descarga. Saldo local: '+money(config.total)+'.'+(config.credito?' Crédito local disponível: '+money(config.credito)+'.':'');
   box.dataset.operacao=previous.operation_id;
   box.dataset.cliente=String(config.cliente_id);
   if(config.total>0&&config.pode_salvar){
    const novo=document.createElement('a'),url=new URL(location.href);
    url.searchParams.delete('rua_recebido');
    novo.href=url.href;
    novo.id='novoRecebimentoCliente';
    novo.textContent='Novo recebimento';
    box.after(novo);
   }
   document.dispatchEvent(new Event('rua:recibo-salvo'));
  }
  return config;
 };
 document.addEventListener('DOMContentLoaded',()=>{
  const contas=JSON.parse(document.getElementById('rua-financas')?.textContent||'null');if(!contas)return;
  for(const c of contas){const row=document.querySelector('.contas-row[data-rua-id="'+c.id+'"]');if(!row)continue;
   const value=row.querySelectorAll('.contas-valor')[1];if(value)value.textContent=money(Math.round(Number(c.saldo)*100));
   const status=row.querySelector('.contas-status');if(status&&c.status==='parcial'){status.textContent='Parcial (local)';status.className='contas-status parcial';}
   if(Number(c.saldo)===0)row.style.display='none';
  }
 });
})();

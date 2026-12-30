import {repository,current,ACTIVE,isPending,announce,unloadedKey} from './rua-store.js';
import {commandOf,hash} from './core.js';
import {key as orderKey} from './rua-pedidos.js';
const types=new Set(['modo_rua.atendimento','modo_rua.lista','modo_rua.pedido','modo_rua.recebimento','modo_rua.checklist_entrega','modo_rua.envio_recibo','modo_rua.envio_checklist']);
const same=(o,a)=>o.actor_id===a.actor_id&&o.device_id===a.device_id&&o.environment_id===a.environment_id;
async function freeze(repo,op,a){
 if(op.type==='modo_rua.lista'&&await hash(op.payload)!==op.fingerprint)throw Error('Lista local divergente. Confira os dados salvos.');
 const command=op.comando_descarga||commandOf(op),digest=await hash(command);let failure;
 await repo.transaction(['operations','snapshots'],true,(tx,done)=>{
  const s=tx.objectStore('operations');s.get(op.operation_id).onsuccess=e=>{
   const row=e.target.result;
   if(row?.rascunho||!row||row.fingerprint!==op.fingerprint||row.nao_descarregar||!isPending(row)){failure=Error('A fila mudou. Nenhum envio foi realizado; confira novamente.');tx.abort();return;}
   s.put({...row,comando_descarga:command,hash_descarga:digest});
   if(op.type==='modo_rua.pedido'){
    const key=orderKey(a,op.aggregate_id);tx.objectStore('snapshots').get(key).onsuccess=e=>{if(e.target.result)tx.objectStore('snapshots').put({...e.target.result,comando_descarga:command});};
   }done();
  };
 }).catch(e=>{throw failure||e;});
 return {...command,payload_hash:digest};
}
async function acknowledge(repo,op,result,a){
 await repo.transaction(['operations','history','snapshots'],true,(tx,done)=>{
  const s=tx.objectStore('operations');s.get(op.operation_id).onsuccess=e=>{
   const row=e.target.result;
   if(row?.hash_descarga!==result.hash||row.nao_descarregar){tx.abort();return;}
   s.put({...row,status:'confirmada',confirmacao_servidor:result});
   tx.objectStore('history').put({operation_id:'descarga:'+op.operation_id,modo_rua:true,confirmacao_servidor:result,registrado_em:new Date().toISOString()});
   if(op.type==='modo_rua.pedido'){
    const key=orderKey(a,op.aggregate_id);tx.objectStore('snapshots').get(key).onsuccess=e=>{if(e.target.result)tx.objectStore('snapshots').put({...e.target.result,confirmacao_servidor:result});};
   }done();
  };
 });
}
export async function unload(progress=()=>{},expectedActor=''){
 if(!navigator.locks)throw Error('Este navegador não permite uma descarga segura. A fila foi preservada.');
 return navigator.locks.request('modo-rua-descarga',{ifAvailable:true},async lock=>{
  if(!lock)throw Error('Já existe uma descarga em andamento em outra aba.');
  const repo=await repository(),storedActive=await repo.get('metadata',ACTIVE);
  if(storedActive&&!await current(repo))throw Error('Não foi possível validar a carga ativa. A fila foi preservada.');
  let session,identity;
  try{session=await fetch('/api/offline/session/?csrf=1',{cache:'no-store'});identity=await session.json();}
  catch{throw Error('Conexão com o servidor ou sessão indisponível. Tente novamente quando estiver conectado.');}
  if(!session.ok||!identity.authenticated||!identity.csrf_token||expectedActor&&identity.actor_id!==expectedActor)throw Error('Entre novamente com o usuário da carga para descarregar. A fila foi preservada.');
  // Sair bloqueia a carga, mas não pode impedir a descarga após novo login.
  // Recuperar somente a fila do usuário autenticado, sem reativar a base.
  const device=await repo.get('metadata','device');
  if(!device?.id)throw Error('Dispositivo local não identificado. A fila foi preservada.');
  const a=storedActive||{actor_id:identity.actor_id,environment_id:identity.environment_id,device_id:device.id,carga_id:null};
  if(identity.actor_id!==a.actor_id||identity.environment_id!==a.environment_id||device.id!==a.device_id)throw Error('Usuário, dispositivo ou ambiente diferente da carga.');
  const queue=(await repo.all('operations')).filter(o=>same(o,a)&&isPending(o)&&!o.nao_descarregar).sort((x,y)=>x.sequence-y.sequence);
  const summary={confirmadas:0,pendentes:0,encerrado:false,conflitos:[],listas:[],por_tipo:{pedidos:0,recebimentos:0,checklists:0}};
  for(const [index,op] of queue.entries()){
   progress({...summary,atual:index+1,total:queue.length,texto:'Descarregando '+(index+1)+' de '+queue.length+'…'});
   if(op.conflito_lista){summary.conflitos.push(op.ultimo_erro_descarga+' Abra a lista para resolver.');continue;}
   if(op.rascunho){summary.conflitos.push('Há uma lista em rascunho. Abra Consultar Listas por Fornecedor e salve ou descarte o rascunho.');continue;}
   if(!types.has(op.type)){summary.conflitos.push('Movimentação antiga ou não reconhecida preservada: '+op.operation_id);continue;}
   const all=await repo.all('operations');
   if((op.payload.depende_de||[]).some(id=>!all.some(o=>o.operation_id===id&&o.status==='confirmada'))){summary.conflitos.push('Aguardando confirmação da movimentação anterior: '+op.operation_id);continue;}
   try{
    const command=await freeze(repo,op,a);
    const response=await fetch('/api/modo-rua/descarga/',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':identity.csrf_token,'X-Modo-Rua-Descarregar':'1'},body:JSON.stringify(command),signal:AbortSignal.timeout(60000)});
    const result=await response.json();
    if(response.ok&&result.status==='confirmada'&&result.operation_id===op.operation_id&&result.hash===command.payload_hash&&Number.isInteger(result.record_id)&&result.record_id>0){await acknowledge(repo,op,result,a);summary.confirmadas++;if(op.type==='modo_rua.lista'){
      summary.listas.push(result.record_id);
      summary.por_tipo.listas=summary.listas.length;
    }else if(op.type==='modo_rua.atendimento')summary.por_tipo.atendimentos=(summary.por_tipo.atendimentos||0)+1;
    else if(op.type.startsWith('modo_rua.envio_'))summary.por_tipo.envios=(summary.por_tipo.envios||0)+1;
    else summary.por_tipo[{'modo_rua.pedido':'pedidos','modo_rua.recebimento':'recebimentos','modo_rua.checklist_entrega':'checklists'}[op.type]]++;}
    else{
     const text=result.erro||result.mensagem||'Resposta sem confirmação inequívoca. Registro preservado.';
     summary.conflitos.push(op.type.replace('modo_rua.','')+' '+op.operation_id.slice(0,8)+': '+text);
     await repo.transaction(['operations'],true,(tx,done)=>{const s=tx.objectStore('operations');s.get(op.operation_id).onsuccess=e=>{if(e.target.result?.status!=='confirmada')s.put({...e.target.result,conflito_lista:op.type==='modo_rua.lista'&&response.status===409&&result.operation_id===op.operation_id&&result.hash===command.payload_hash,ultimo_erro_descarga:text});done();};});
     if(response.status>=500||[401,403].includes(response.status))break;
    }
   }catch(e){summary.conflitos.push('Confirmação não recebida: '+e.message+'. Tente Descarregar novamente; os identificadores serão preservados.');break;}
  }
  await repo.transaction(['metadata','operations','snapshots'],true,(tx,done)=>{
   tx.objectStore('operations').getAll().onsuccess=e=>{
    summary.pendentes=e.target.result.filter(o=>same(o,a)&&isPending(o)).length;
    tx.objectStore('metadata').get(ACTIVE).onsuccess=e=>{
     if(!summary.pendentes&&(!e.target.result||e.target.result.carga_id===a.carga_id)){
      // A próxima carga já terá esses efeitos centrais: arquivar os overlays,
      // preservando o histórico, para não aplicar abatimentos duas vezes.
      const store=tx.objectStore('snapshots');
      for(const kind of ['recebimentos','checklist']){
       const prefix='modo-rua:'+kind+':'+JSON.stringify([a.environment_id,a.actor_id,a.device_id])+':';
       store.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff')).onsuccess=e=>{
        for(const row of e.target.result)if(!row.arquivado_descarga&&!row.nao_descarregar){store.put({...row,key:row.key+':descarga:'+(row.carga_id||a.carga_id||'recuperada'),arquivado_descarga:true,encerrado_em:new Date().toISOString()});store.delete(row.key);}
       };
      }
      tx.objectStore('metadata').put({key:unloadedKey(a),actor_id:a.actor_id,device_id:a.device_id,environment_id:a.environment_id,origin:location.origin,carga_id:a.carga_id,finalizado_em:new Date().toISOString()});
      tx.objectStore('metadata').delete(ACTIVE);summary.encerrado=true;
     }done();
    };
   };
  });
  if(summary.encerrado)announce();
  try{const c=new BroadcastChannel('modo-rua-pedidos');c.postMessage('descarga');c.close();}catch{}
  progress({...summary,atual:queue.length,total:queue.length,texto:summary.confirmadas+' confirmada(s), '+summary.pendentes+' pendente(s).'});
  return summary;
 });
}

import {ACTIVE} from './rua-store.js';
import {prefix} from './rua-checklists.js';
export async function identify(repo,spec,actor){
 const a=await repo.get('metadata',ACTIVE);if(!a||a.actor_id!==actor)throw Error('Carga/usuário indisponível para conferir testes.');
 const record=await repo.get('snapshots','modo-rua:carga:'+a.carga_id);
 const blocos=record?.data.checklists_operacionais?.[String(spec.rota_id)]?.blocos||[];
 const allowed=new Set(blocos.filter(b=>b.venda_id===spec.venda_id&&b.cliente===spec.cliente).map(b=>String(b.id)));
 const ops=(await repo.all('operations')).filter(o=>o.type==='modo_rua.checklist_entrega'&&o.actor_id===actor&&o.device_id===a.device_id&&o.environment_id===a.environment_id&&o.payload.rota_id===spec.rota_id&&o.payload.venda_id===spec.venda_id&&allowed.has(o.aggregate_id));
 if(!ops.length)throw Error('Nenhuma movimentação corresponde exatamente ao checklist, venda, cliente e operador autorizados.');
 return ops;
}
export async function mark(repo,spec,actor){
 const ops=await identify(repo,spec,actor),ids=ops.map(o=>o.operation_id).sort();
 if(ids.join()!==[...(spec.ids_confirmados||[])].sort().join())throw Error('Identificadores precisam ser conferidos antes da proteção.');
 const a=await repo.get('metadata',ACTIVE),audit={responsavel:actor,registrado_em:new Date().toISOString(),origem:'Confirmação expressa: testes do checklist 219, venda 1674'};
 await repo.transaction(['metadata','operations','snapshots','history'],true,(tx,done)=>{
  tx.objectStore('metadata').get(ACTIVE).onsuccess=e=>{
   if(e.target.result?.carga_id!==a.carga_id){tx.abort();return;}
   let left=ops.length;
   for(const op of ops)tx.objectStore('operations').get(op.operation_id).onsuccess=e=>{
    if(e.target.result?.fingerprint!==op.fingerprint){tx.abort();return;}
    tx.objectStore('operations').put({...e.target.result,nao_descarregar:true,status:'teste_preservado',teste_usuario:audit});
    tx.objectStore('history').put({operation_id:'teste:'+op.operation_id,modo_rua:true,...audit,operation_preservada:op.operation_id});
    if(--left)return;
    for(const id of new Set(ops.map(o=>o.aggregate_id))){
     const key=prefix(a)+id;
     tx.objectStore('snapshots').get(key).onsuccess=e=>{if(e.target.result){tx.objectStore('snapshots').put({...e.target.result,key:key+':teste-preservado',nao_descarregar:true,teste_usuario:audit});tx.objectStore('snapshots').delete(key);}};
    }
    done(ids);
   };
  };
 });return ids;
}

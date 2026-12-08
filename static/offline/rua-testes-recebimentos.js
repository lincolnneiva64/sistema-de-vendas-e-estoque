// Regularização expressamente autorizada de recebimentos locais de teste.
import {ACTIVE} from './rua-store.js';
import {prefix} from './rua-recebimentos.js';
const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase();
export async function identify(repo,criteria,actor){
 const ops=await repo.all('operations');
 return criteria.valores.map(valor=>{
  const rows=ops.filter(o=>o.type==='modo_rua.recebimento'&&o.actor_id===actor&&norm(o.payload.cliente)===norm(criteria.cliente)&&o.payload.valor===valor&&o.payload.data_recebimento===criteria.data&&norm(o.payload.responsavel_snapshot)===norm(criteria.responsavel));
  if(rows.length!==1){
   const candidates=ops.filter(o=>o.type==='modo_rua.recebimento'&&String(o.actor_id)===String(actor)&&criteria.valores.includes(o.payload.valor));
   throw Error('Não foi possível identificar unicamente o recebimento de teste de R$ '+valor+'. Nenhum registro foi alterado. Candidatos para conferência: '+candidates.map(o=>o.operation_id+' — '+o.payload.cliente+' — R$ '+o.payload.valor+' — '+o.payload.data_recebimento+' — '+o.payload.responsavel_snapshot).join(' · '));
  }
  return rows[0];
 });
}
export async function mark(repo,criteria,actor){
 const targets=await identify(repo,criteria,actor),ids=targets.map(o=>o.operation_id);
 if(!criteria.ids_confirmados||[...ids].sort().join()!==[...criteria.ids_confirmados].sort().join())throw Error('Os identificadores dos recebimentos precisam ser conferidos antes da marcação.');
 if(targets.every(o=>o.nao_descarregar===true&&o.status==='teste_preservado'))return ids;
 const scope=targets[0];if(targets.some(o=>o.environment_id!==scope.environment_id||o.device_id!==scope.device_id||o.aggregate_id!==scope.aggregate_id))throw Error('Recebimentos em contextos diferentes.');
 const all=await repo.all('operations');
 if(all.some(o=>!ids.includes(o.operation_id)&&!o.nao_descarregar&&(o.payload?.depende_de||[]).some(id=>ids.includes(id))))throw Error('Há recebimento posterior dependente destes testes. É necessária conferência antes da regularização.');
 const initial=await repo.get('metadata',ACTIVE),key=prefix(scope)+scope.aggregate_id;let failure;
 await repo.transaction(['metadata','operations','snapshots','history'],true,(tx,done)=>{
  const fail=text=>{failure=Error(text);tx.abort();},meta=tx.objectStore('metadata'),ops=tx.objectStore('operations'),snap=tx.objectStore('snapshots');
  meta.get(ACTIVE).onsuccess=e=>{
   if((e.target.result?.carga_id||null)!==(initial?.carga_id||null))return fail('O contexto mudou; nada foi alterado.');
   ops.getAll().onsuccess=e=>{
    if(e.target.result.some(o=>!ids.includes(o.operation_id)&&!o.nao_descarregar&&(o.payload?.depende_de||[]).some(id=>ids.includes(id))))return fail('Há recebimento posterior dependente; nada foi alterado.');
    snap.get(key).onsuccess=e=>{
     const ledger=e.target.result;if(!ledger)return fail('Saldos locais não localizados.');
     let left=targets.length,updated=[];
     for(const target of targets)ops.get(target.operation_id).onsuccess=e=>{
      const op=e.target.result;if(!op||op.fingerprint!==target.fingerprint||op.payload.valor!==target.payload.valor)return fail('O recebimento mudou; nada foi alterado.');
      updated.push(op);if(--left)return;
      const pending=updated.filter(o=>!o.nao_descarregar);if(!pending.length){done(ids);return;}
      const aplicado={...ledger.aplicado},archived=[...(ledger.recebimentos_teste_preservados||[])];let credito=ledger.credito||0;
      const audit={responsavel:actor,registrado_em:new Date().toISOString(),origem:'Confirmação expressa do usuário: recebimentos locais de teste'};
      for(const op of pending){
       const r=ledger.recebimentos.find(r=>r.operation_id===op.operation_id);if(!r)return fail('Histórico local incompleto; nada foi alterado.');
       for(const d of op.payload.distribuicao){if(!Number.isSafeInteger(d.valor)||(aplicado[d.token]||0)<d.valor)return fail('Abatimentos divergentes; nada foi alterado.');aplicado[d.token]-=d.valor;}
       const c=Math.round(Number(op.payload.credito_gerado)*100);if(credito<c)return fail('Crédito divergente; nada foi alterado.');credito-=c;
       archived.push({...r,nao_descarregar:true,teste_usuario:audit});
       ops.put({...op,nao_descarregar:true,status:'teste_preservado',teste_usuario:audit});
       tx.objectStore('history').put({operation_id:crypto.randomUUID(),type:'recebimento_teste_preservado',modo_rua:true,aggregate_id:op.operation_id,actor_id:actor,environment_id:scope.environment_id,device_id:scope.device_id,...audit});
      }
      snap.put({...ledger,version:ledger.version+1,aplicado,credito,recebimentos:ledger.recebimentos.filter(r=>!ids.includes(r.operation_id)),recebimentos_teste_preservados:archived});done(ids);
     };
    };
   };
  };
 }).catch(e=>{throw failure||e;});return ids;
}

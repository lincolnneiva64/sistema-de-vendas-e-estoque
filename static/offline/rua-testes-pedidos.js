// Regularização local explicitamente autorizada. Não elimina pedidos nem altera a carga.
import {orders} from './rua-pedidos.js';
import {ACTIVE} from './rua-store.js';
export async function mark(repo,criteria,actor=''){
 const initial=await repo.get('metadata',ACTIVE);let a=initial;
 if(!a){
  // Sair da sessão bloqueia a carga, mas não elimina a fila. Regularizar os
  // testes do mesmo usuário sem reativar nem substituir sua base operacional.
  const ops=(await repo.all('operations')).filter(o=>o.type==='modo_rua.pedido'&&o.actor_id===actor&&criteria.some(c=>o.aggregate_id?.startsWith(c.prefix)));
  if(ops.length!==criteria.length)throw Error('Os pedidos de teste não foram localizados para este usuário. Nenhum pedido foi alterado.');
  a=ops[0];if(ops.some(o=>o.environment_id!==a.environment_id||o.device_id!==a.device_id))throw Error('Os pedidos de teste pertencem a contextos diferentes.');
 }
 const locais=await orders(repo,a),norm=s=>String(s||'').trim().toLocaleLowerCase();
 const targets=criteria.map(c=>{
  const matches=locais.filter(p=>p.id.startsWith(c.prefix));
  if(matches.length!==1)throw Error('Não foi possível identificar unicamente o pedido de teste '+c.prefix+'. Nenhum pedido foi alterado.');
  const p=matches[0];
  if(norm(p.display.cliente)!==norm(c.cliente)||p.payload.total!==c.total||p.payload.data_prevista_entrega!==c.entrega||!p.created_at.startsWith(c.criado_em)||!norm(p.display.operador).includes(norm(c.operador)))throw Error('Os dados do pedido '+c.prefix+' diferem da confirmação. Nenhum pedido foi alterado.');
  return p;
 });
 if(new Set(targets.map(p=>p.id)).size!==criteria.length)throw Error('Seleção de teste duplicada.');
 let failure;
 await repo.transaction(['metadata','snapshots','operations','history'],true,(tx,done)=>{
  const meta=tx.objectStore('metadata'),snap=tx.objectStore('snapshots'),ops=tx.objectStore('operations');
  const abort=()=>{failure=Error('O contexto ou pedido mudou. Nenhuma marcação foi aplicada.');tx.abort();};
  meta.get(ACTIVE).onsuccess=e=>{
   if((e.target.result?.carga_id||null)!==(initial?.carga_id||null))return abort();
   for(const target of targets)snap.get(target.key).onsuccess=e=>{
    const p=e.target.result;if(p?.version!==target.version)return abort();
    ops.get(p.operation_id).onsuccess=e=>{
     const op=e.target.result;if(!op||op.type!=='modo_rua.pedido'||op.version!==p.version)return abort();
     if(p.nao_descarregar&&op.nao_descarregar)return;
     const at=new Date().toISOString(),audit={responsavel:a.actor_id,registrado_em:at,origem:'Confirmacao expressa do usuario: dois pedidos de teste em 08/12/2026'};
     snap.put({...p,nao_descarregar:true,teste_usuario:audit});ops.put({...op,nao_descarregar:true,status:'teste_preservado',teste_usuario:audit});
     tx.objectStore('history').put({operation_id:crypto.randomUUID(),modo_rua:true,type:'pedido_teste_preservado',aggregate_id:p.id,...audit,actor_id:a.actor_id,environment_id:a.environment_id,device_id:a.device_id});
    };
   };
   done(targets.map(p=>p.id));
  };
 }).catch(e=>{throw failure||e;});
 return targets.map(p=>p.id);
}

import './rua-checklists-core.js';
import {repository,current,ACTIVE,operationTime} from './rua-store.js';
import {hash,reserveSequence} from './core.js';
export const prefix=a=>'modo-rua:checklist:'+JSON.stringify([a.environment_id,a.actor_id,a.device_id])+':';
export async function save(form,config,blocoId,fase){
 const repo=await repository(),record=await current(repo),a=await repo.get('metadata',ACTIVE);
 if(!a||!record||a.carga_id!==config.carga_id)throw Error('A carga mudou. Preserve as marcações e reabra o checklist.');
 if(!['estoque.view_entregarota','estoque.change_entregachecklistitem'].every(p=>record.data.permissions.includes(p)))throw Error('Sem permissão para salvar o checklist.');
 if(!['carregamento','entrega'].includes(fase))throw Error('Fase de conferência inválida.');
 const rota=record.data.checklists_operacionais?.[String(config.rota_id)],base=rota?.blocos.find(b=>String(b.id)===String(blocoId));
 const context=config.blocos?.find(b=>String(b.id)===String(blocoId));
 if(!base||!context||base.status==='cancelada')throw Error('Bloco indisponível nesta carga.');
 const command=context.commands[fase],key=prefix(a)+blocoId;
 const checked=base.itens.map(i=>({campo:i.campo,id:i.id,item_venda_id:i.item_venda_id,valor:form.has((fase==='entrega'?'entregue_':'carregado_')+i.campo)}));
 if(fase==='entrega')for(const i of checked){
  const q=form.get('quantidade_entregue_'+i.campo);
  if(!i.valor&&q!==null&&String(q).trim()!==''){
   const item=base.itens.find(b=>b.item_venda_id===i.item_venda_id),widget=document.querySelector('[name="quantidade_entregue_'+i.campo+'"]').closest('[data-quantidade-entrega]');
   i.quantidade_entregue=String(window.ChecklistQuantidades.validar(q,item.quantidade,widget.dataset));
   i.valor=Number(i.quantidade_entregue)===Number(item.quantidade);
  }
 }
 const payload={rota_id:rota.id,bloco_id:base.id,venda_id:base.venda_id,fase,itens:checked,
  ...(fase==='entrega'?{conferido_cliente:form.has('conferido_'+blocoId),entrega_concluida:form.has('concluida_'+blocoId)}:{}),
  observacao:String(form.get('observacao_'+blocoId+'_'+fase)||'')};
 const fingerprint=await hash(payload),baseHash=await hash(base),now=operationTime(a);let failure;
 const result=await repo.transaction(['metadata','snapshots','operations','history'],true,(tx,done)=>{
  const meta=tx.objectStore('metadata'),store=tx.objectStore('snapshots'),history=tx.objectStore('history');
  const fail=text=>{failure=Error(text);tx.abort();};
  meta.get(ACTIVE).onsuccess=e=>{
   if(e.target.result?.carga_id!==a.carga_id)return fail('A carga mudou. Nenhuma alteração foi gravada.');
   history.get(command).onsuccess=e=>{
    const oldReceipt=e.target.result;if(oldReceipt){if(oldReceipt.fingerprint!==fingerprint||oldReceipt.checklist_key!==key)return fail('Reenvio divergente. Confira a versão salva.');done(oldReceipt.result);return;}
    store.get(key).onsuccess=e=>{
     const old=e.target.result||{key,version:0,itens:{},observacoes:{}};
     if(old.version!==context.version)return fail('O checklist foi alterado em outra aba. Reabra a versão atual; suas marcações foram preservadas nesta tela.');
     meta.get('device').onsuccess=e=>{
      if(e.target.result?.id!==a.device_id)return fail('Dispositivo diferente da carga.');
      const device=reserveSequence(meta,e.target.result),itens={...old.itens};
      for(const i of checked){
       const original=base.itens.find(b=>b.item_venda_id===i.item_venda_id).quantidade,entregue=i.quantidade_entregue??(i.valor?original:'0');
       itens[i.campo]={...itens[i.campo],[fase==='entrega'?'entregue':'carregado']:i.valor,
        ...(fase==='entrega'?{quantidade_entregue:entregue,quantidade_original:original,
         quantidade_faltante:String((Math.round(Number(original)*1000)-Math.round(Number(entregue)*1000))/1000)}:{})};
      }
      const scope={actor_id:a.actor_id,environment_id:a.environment_id,device_id:a.device_id,carga_id:a.carga_id};
      const next={...old,...scope,bloco_id:base.id,rota_id:rota.id,version:old.version+1,itens,
       [fase==='entrega'?'entrega_salva':'carregamento_salvo']:true,
       ...(fase==='entrega'?{conferido_cliente:payload.conferido_cliente,entrega_concluida:payload.entrega_concluida}:{}),
       observacoes:{...old.observacoes,[fase]:payload.observacao},last_operation:command,last_phase:fase,updated_at:now};
      const operation={operation_id:command,type:'modo_rua.checklist_entrega',schema_version:1,modo_rua:true,status:'pendente',...scope,
       comprovante:{data:rota.data,...rota.documentos?.[blocoId]},
       aggregate_id:String(base.id),sequence:device.sequence,created_at:now,fingerprint,
       payload:{...payload,version_local:next.version,referencia_carga:baseHash,base_carga:base,
        depende_de:old.last_operation?[old.last_operation]:[],exigir_conferencia_versao:true}};
      const result={sucesso:true,mensagem:'Checklist salvo localmente, aguardando descarga.',redirect_url:'/entregas/'+rota.id+'/checklist/?rua_checklist_salvo='+command+'#bloco-'+base.id+'-'+fase};
      store.put(next);tx.objectStore('operations').put(operation);history.put({operation_id:command,...scope,modo_rua:true,checklist_key:key,fingerprint,result,created_at:now});done(result);
     };
    };
   };
  };
 }).catch(e=>{throw failure||Error('Gravação local interrompida. Suas marcações foram preservadas; tente novamente.');});
 try{const c=new BroadcastChannel('modo-rua-pedidos');c.postMessage('checklist');c.close();}catch{}
 return result;
}

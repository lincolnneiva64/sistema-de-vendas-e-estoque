import './rua-recebimentos-core.js';
import {repository,current,ACTIVE,operationTime} from './rua-store.js';
import {hash,reserveSequence} from './core.js';
const core=globalThis.RuaRecebimentos;
export const prefix=a=>'modo-rua:recebimentos:'+JSON.stringify([a.environment_id,a.actor_id,a.device_id])+':';
export async function save(form,config){
 const repo=await repository(),record=await current(repo),a=await repo.get('metadata',ACTIVE);
 if(!record||!a||a.carga_id!==config.carga_id)throw Error('A carga mudou. Reabra o recebimento; seus dados foram preservados.');
 if(!['estoque.add_recebimentocontareceber','estoque.change_contareceber','estoque.view_cliente','estoque.view_contareceber'].every(p=>record.data.permissions.includes(p)))throw Error('Sem permissão para registrar recebimentos.');
 const base=record.data.recebimentos_clientes?.[String(config.cliente_id)];
 if(!base)throw Error('Atualize a carga para preparar os recebimentos locais.');
 if(!/^[0-9a-f-]{36}$/i.test(config.command))throw Error('Identificação do recebimento inválida.');
 const data=String(form.get('data_recebimento')||'');
 if(!/^\d{4}-\d{2}-\d{2}$/.test(data)||!Number.isFinite(Date.parse(data+'T12:00:00Z'))||new Date(data+'T12:00:00Z').toISOString().slice(0,10)!==data)throw Error('Informe uma data de recebimento válida.');
 const forma=String(form.get('forma_pagamento')||'');
 if(!['Dinheiro','PIX','Cartao de debito','Cartao de credito','Transferencia','Outro'].includes(forma))throw Error('Selecione uma forma de pagamento válida.');
 if(form.get('pix_recebido'))throw Error('Baixa de Pix do servidor não está disponível no Modo Rua.');
 const payload={cliente_id:base.cliente_id,cliente:base.cliente,data_recebimento:data,valor:core.decimal(core.cents(form.get('valor'))),rota_snapshot:String(config.rota||''),responsavel_snapshot:record.data.actor.name,
  forma_pagamento:forma,observacao:String(form.get('observacao')||''),destino_diferenca:String(form.get('destino_diferenca')||'troco'),
  confirmar_credito:form.get('confirmar_credito')==='1',selecionadas:form.get('selecao_dividas_ativa')==='1'?form.getAll('dividas').map(String):[]};
 if(!['troco','credito'].includes(payload.destino_diferenca))throw Error('Confira o tratamento da diferença.');
 const fingerprint=await hash(payload),key=prefix(a)+base.cliente_id,now=operationTime(a);let failure;
 const result=await repo.transaction(['metadata','snapshots','operations','history'],true,(tx,done)=>{
  const meta=tx.objectStore('metadata'),store=tx.objectStore('snapshots'),history=tx.objectStore('history');
  const fail=text=>{failure=Error(text);tx.abort();};
  meta.get(ACTIVE).onsuccess=e=>{
   if(e.target.result?.carga_id!==a.carga_id){fail('A carga foi alterada. Nenhum recebimento foi gravado.');return;}
   history.get(config.command).onsuccess=e=>{
    const receipt=e.target.result;
    if(receipt){if(receipt.recebimento_key!==key||receipt.fingerprint!==fingerprint){fail('Reenvio divergente. Confira o recebimento já salvo antes de repetir.');return;}done(receipt.result);return;}
    store.get(key).onsuccess=e=>{
     const old=e.target.result||{key,version:0,aplicado:{},credito:0,recebimentos:[]};
     if(old.version!==config.version){fail('O saldo local mudou em outra aba. Reabra o cliente antes de confirmar; o formulário foi preservado.');return;}
     let plan;try{plan=core.distribute(base,old,core.cents(payload.valor),payload.selecionadas,payload.confirmar_credito);}catch(e){fail(e.message);return;}
     meta.get('device').onsuccess=e=>{
      if(e.target.result?.id!==a.device_id){fail('Dispositivo diferente da carga.');return;}
      const device=reserveSequence(meta,e.target.result),aplicado={...old.aplicado};
      for(const item of plan.allocations)aplicado[item.token]=(aplicado[item.token]||0)+item.valor;
      const scope={actor_id:a.actor_id,environment_id:a.environment_id,device_id:a.device_id,carga_id:a.carga_id};
      const operation={operation_id:config.command,modo_rua:true,type:'modo_rua.recebimento',status:'pendente',schema_version:1,...scope,
       comprovante:{telefone:base.whatsapp,abertas:base.dividas.map(d=>({titulo:d.titulo,
        saldo:core.cents(d.saldo)-(aplicado[d.tipo+':'+d.id]||0)})).filter(d=>d.saldo>0)},
       aggregate_id:String(base.cliente_id),sequence:device.sequence,created_at:now,fingerprint,
       payload:{...payload,destino_diferenca:plan.credito?'credito':payload.destino_diferenca,distribuicao:plan.allocations,valor_aplicado:core.decimal(plan.aplicado),credito_gerado:core.decimal(plan.credito),
        saldo_anterior:core.decimal(plan.total_anterior),saldo_apos:core.decimal(plan.total_apos),
        depende_de:old.recebimentos.map(r=>r.operation_id),exigir_conferencia_saldos:true}};
      const query=new URLSearchParams({rua_recebido:config.command});if(config.rota)query.set('rota',config.rota);if(config.retorno)query.set('next',config.retorno);
      const result={sucesso:true,operation_id:config.command,mensagem:'Recebimento salvo localmente, aguardando descarga.',
       redirect_url:'/contas-a-receber/cliente/'+base.cliente_id+'/receber/?'+query};
      store.put({...old,...scope,cliente_id:base.cliente_id,version:old.version+1,aplicado,credito:old.credito+plan.credito,
       recebimentos:[...old.recebimentos,{operation_id:config.command,...payload,valor_aplicado:plan.aplicado,saldo_apos:plan.total_apos,created_at:now}],updated_at:now});
      tx.objectStore('operations').put(operation);history.put({operation_id:config.command,modo_rua:true,...scope,recebimento_key:key,fingerprint,result,created_at:now});done(result);
     };
    };
   };
  };
 }).catch(()=>{throw failure||Error('Gravação local interrompida. Os saldos e campos anteriores foram preservados; tente novamente.');});
 // A confirmação depende do commit, nunca do canal opcional entre abas.
 if(typeof BroadcastChannel!=='undefined')try{const c=new BroadcastChannel('modo-rua-pedidos');c.postMessage('recebimento');c.close();}catch{}
 return result;
}

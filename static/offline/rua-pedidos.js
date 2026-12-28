// Pedidos locais: nenhum envio ou sincronização. Transação única para pedido e fila.
import {repository,current,ACTIVE,operationTime} from './rua-store.js';
import {hash,reserveSequence} from './core.js';
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export const key=(a,id)=>'modo-rua:pedido:'+JSON.stringify([a.environment_id,a.actor_id,a.device_id,id]);
const same=(o,a)=>o?.modo_rua&&o.actor_id===a.actor_id&&o.environment_id===a.environment_id&&o.device_id===a.device_id;
export async function orders(repo,a){
 const prefix=key(a,'').slice(0,-3);
 return repo.transaction(['snapshots'],false,(tx,done)=>{
  tx.objectStore('snapshots').getAll(IDBKeyRange.bound(prefix,prefix+'\uffff')).onsuccess=e=>done(e.target.result.filter(o=>same(o,a)&&o.kind==='pedido'&&(!o.confirmacao_servidor||o.carga_id===a.carga_id)));
 });
}
export async function visita(payload){
 const repo=await repository(),record=await current(repo),a=await repo.get('metadata',ACTIVE);
 if(!record||!a||String(a.actor_id)!==payload.usuario||!record.data.permissions.includes('estoque.add_pedido'))throw Error('Confira a carga e a permissão.');
 const fingerprint=await hash(payload),created_at=operationTime(a);
 // Acumula o prefixo da visita em uma operação até a primeira tentativa.
 // Uma operação congelada, com falha ou já recebida permanece imutável.
 const key='visita:'+JSON.stringify([a.environment_id,a.device_id,a.actor_id,payload.id]);
 await repo.transaction(['metadata','operations'],true,(tx,done)=>{
  const meta=tx.objectStore('metadata'),ops=tx.objectStore('operations');
  meta.get(ACTIVE).onsuccess=e=>{
   if(e.target.result?.carga_id!==a.carga_id)return tx.abort();
   meta.get(key).onsuccess=e=>{
    const ultima=e.target.result?.operation_id;
    ops.get(ultima||payload.acoes.at(-1).id).onsuccess=e=>{
     const old=e.target.result;
     if(old){
      if(!same(old,a)||old.aggregate_id!==payload.id||old.type!=='modo_rua.atendimento')return tx.abort();
      if(old.fingerprint===fingerprint)return done();
      const antes=old.payload.acoes;
      if(antes.length>payload.acoes.length||JSON.stringify(antes)!==JSON.stringify(payload.acoes.slice(0,antes.length)))return tx.abort();
      if(old.status==='pendente'&&!old.comando_descarga&&!old.hash_descarga&&!old.ultimo_erro_descarga){
       ops.put({...old,payload,fingerprint,updated_at:created_at});done();return;
      }
     }
     meta.get('device').onsuccess=e=>{
      if(e.target.result?.id!==a.device_id)return tx.abort();
      const device=reserveSequence(meta,e.target.result),operation_id=payload.acoes.at(-1).id;
      meta.put({key,operation_id});
      ops.add({operation_id,modo_rua:true,status:'pendente',device_id:a.device_id,
       actor_id:a.actor_id,environment_id:a.environment_id,type:'modo_rua.atendimento',schema_version:1,
       aggregate_id:payload.id,payload,created_at,sequence:device.sequence,fingerprint});
      done();
     };
    };
   };
  };
 });
}
export async function save(form,config){
 const repo=await repository(),record=await current(repo),a=await repo.get('metadata',ACTIVE);
 if(!record||!a||config.carga_id!==a.carga_id)throw Error('A carga mudou. Preserve os dados e reabra o pedido.');
 const d=record.data,permissions=new Set(d.permissions),id=config.id;
 if(!uuid.test(id)||!uuid.test(config.command))throw Error('Identificação local inválida.');
 if(!permissions.has(config.version?'estoque.change_pedido':'estoque.add_pedido'))throw Error('Sem permissão para salvar este pedido.');
 if(form.get('proxima_acao'))throw Error('Vendas definitivas não estão disponíveis no Modo Rua.');
 const payload=Object.fromEntries(['data_pedido','cliente_id','data_prevista_entrega','operador','observacao'].map(k=>[k,String(form.get(k)||'')]));
 if(!d.clientes.some(c=>String(c.id)===payload.cliente_id))throw Error('Selecione um cliente ativo da carga.');
 if(!d.operadores.some(o=>String(o.id)===payload.operador))throw Error('Selecione um operador autorizado.');
 const date=v=>/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T12:00:00Z'))&&new Date(v+'T12:00:00Z').toISOString().slice(0,10)===v;
 if(!date(payload.data_pedido)||(payload.data_prevista_entrega&&!date(payload.data_prevista_entrega)))throw Error('Confira as datas do pedido.');
 const itens=JSON.parse(form.get('itens_json')||'[]');
 if(!Array.isArray(itens)||!itens.length)throw Error('Inclua ao menos um produto.');
 // Preservar os preços negociados e totais produzidos pelo formulário habitual.
 const number=(v,precision)=>{const s=String(v);if(!new RegExp('^\\d+(?:\\.\\d{1,'+precision+'})?$').test(s)||!Number.isFinite(Number(s)))throw Error('Quantidade ou valor inválido.');return s;};
 let cents=0n;
 payload.itens=itens.map(i=>{
  const p=d.produtos.find(p=>String(p.id)===String(i.produto_id));
  // A elegibilidade do motor de oportunidades não é uma regra de gravação do
  // pedido manual. Reutilizar a unidade do formulário habitual (ItemPedido),
  // inclusive quando o cadastro ainda não permite recomendações/conversões.
  if(!p)throw Error('Produto indisponível na carga.');
  const unidade=String(i.unidade||'').trim();if(unidade.length>20)throw Error('Confira a unidade do item.');
  const quantidade=number(i.quantidade,3),preco_unitario=number(i.preco_unitario,2),valor_total=number(i.valor_total,2);
  if(Number(quantidade)<=0)throw Error('Informe uma quantidade maior que zero.');
  const [inteiro,decimal='']=valor_total.split('.');cents+=BigInt(inteiro)*100n+BigInt(decimal.padEnd(2,'0'));
  const a=p.apresentacoes,referencia_apresentacao=a?{base:a.base,secundaria:a.secundaria,fator:String(a.fator),unidades:Object.keys(a.precos).sort()}:null;
  return {...i,produto_id:p.id,produto_nome:p.nome,unidade,quantidade,preco_unitario,valor_total,referencia_apresentacao,observacao:String(i.observacao||'')};
 });
 payload.total=(cents/100n)+'.'+String(cents%100n).padStart(2,'0');
 // A revisão altera os itens, sem iniciar outra visita nem transferi-la a outro cliente.
 if(config.version){
  const original=config.payload?.piloto;
  if(original&&String(original.cliente)===payload.cliente_id)payload.piloto=original;
 }else if(form.get('piloto'))payload.piloto=JSON.parse(form.get('piloto'));
 const fingerprint=await hash(payload),now=operationTime(a);
 let failure;
 const result=await repo.transaction(['metadata','snapshots','operations','history'],true,(tx,done)=>{
  const meta=tx.objectStore('metadata'),snap=tx.objectStore('snapshots'),history=tx.objectStore('history');
  const fail=message=>{failure=Error(message);tx.abort();};
  meta.get(ACTIVE).onsuccess=e=>{
   if(e.target.result?.carga_id!==a.carga_id){fail('A carga mudou. Nenhuma alteração foi gravada.');return;}
   history.get(config.command).onsuccess=e=>{
    const receipt=e.target.result;
    if(receipt){if(receipt.fingerprint!==fingerprint||receipt.order_key!==key(a,id)){fail('Reenvio divergente. Reabra o pedido salvo.');return;}done(receipt.result);return;}
    snap.get(key(a,id)).onsuccess=e=>{
     const old=e.target.result;
     if(old?.comando_descarga||old?.confirmacao_servidor){fail('Este pedido já entrou na descarga. Confirme o resultado antes de editar; seus dados foram preservados.');return;}
     if((old?.version||0)!==config.version){fail('Este pedido foi alterado em outra aba. Seus dados foram preservados nesta tela; consulte a versão salva.');return;}
     meta.get('device').onsuccess=e=>{
      if(e.target.result?.id!==a.device_id){fail('Dispositivo diferente da carga.');return;}
      const device=reserveSequence(meta,e.target.result),version=config.version+1;
      const scope={actor_id:a.actor_id,environment_id:a.environment_id,device_id:a.device_id,carga_id:a.carga_id};
      const cliente=d.clientes.find(c=>String(c.id)===payload.cliente_id),operador=d.operadores.find(o=>String(o.id)===payload.operador);
      const pedido={key:key(a,id),kind:'pedido',modo_rua:true,...scope,id,version,payload,
       display:{cliente:cliente.nome,localidade:cliente.bairro||cliente.cidade||'',operador:operador.nome},created_at:old?.created_at||now,updated_at:now,
       ...(old?.nao_descarregar?{nao_descarregar:true,teste_usuario:old.teste_usuario}:{})};
      // Uma movimentação pendente por pedido; revisões auditadas separadamente.
      const op={operation_id:old?.operation_id||crypto.randomUUID(),modo_rua:true,status:'pendente',
       device_id:a.device_id,actor_id:a.actor_id,environment_id:a.environment_id,type:'modo_rua.pedido',schema_version:1,
       aggregate_id:id,payload,created_at:pedido.created_at,updated_at:now,sequence:device.sequence,version,fingerprint};
      pedido.operation_id=op.operation_id;
      if(pedido.nao_descarregar){op.nao_descarregar=true;op.teste_usuario=pedido.teste_usuario;op.status='teste_preservado';}
      const result={sucesso:true,mensagem:'Pedido salvo localmente, aguardando descarga.',redirect_url:'/pedidos/local/'+id+'/editar/?salvo=1',version};
      snap.put(pedido);tx.objectStore('operations').put(op);
      history.put({operation_id:config.command,modo_rua:true,...scope,order_key:pedido.key,version,fingerprint,result,created_at:now});done(result);
     };
    };
   };
  };
 }).catch(()=>{throw failure||Error('Gravação local interrompida. Seus dados continuam no formulário; tente novamente.');});
 if(typeof BroadcastChannel!=='undefined'){const c=new BroadcastChannel('modo-rua-pedidos');c.postMessage('salvo');c.close();}
 return result;
}

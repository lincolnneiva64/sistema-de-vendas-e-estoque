// Executado no escopo da visita, inclusive na página preparada para uso sem rede.
const pedido=!!$('btn-sugestoes-usar'), operador=$(pedido?'operador':'operadorVenda');
const lembrete=$('lembreteComercial');
let sondagem, verificando=false;
function contextoLembrete(){
 const op=operador?.selectedOptions[0];
 const cond=$(pedido?'sugestoes-condicao':'tipoVenda')?.value;
 if(!op?.value||!cliente.value||!cond||!/^\d+$/.test(op.dataset.operadorId||op.value))return;
 return {funcionario:op.dataset.operadorId||op.value,vendedor:op.textContent.trim(),
   ativo:op.dataset.lembrete==='1',cond,cliente:cliente.value};
}
function disponibilidade(c){
 const chave=JSON.stringify([c.cliente,c.cond,pacote()?.id]);
 if(sondagem?.chave===chave && Date.now()-sondagem.inicio<30000)return sondagem.resultado;
 async function consultar(outras){
  try{
   const url=new URL(pedido?"{% url 'estoque:pedido_criar' %}":"{% url 'estoque:vendas' %}",location.origin);
   url.search=new URLSearchParams(pedido?{sugestoes_cliente_id:c.cliente,condicao:c.cond}:
    {sugestoes_produtos:'1',cliente_id:c.cliente,tipo_pagamento:c.cond});
   if(outras){url.searchParams.set('oportunidades','1');url.searchParams.set('completo','1')}
   const r=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(3000),
    headers:{Accept:'application/json','X-Requested-With':'XMLHttpRequest'}});
   if(!r.ok||r.redirected)return null;
   const {sugestoes}=await r.json();
   // Guardar somente identificadores para o aviso. Ao abrir a ferramenta, consultar de novo.
   return sugestoes.filter(s=>s.pode_adicionar!==false && Number(decimal(s.estoque))>0 && Number(decimal(s.preco_valor??s.preco_unitario))>0)
    .map(s=>Number(s.produto_id)).filter(Boolean);
  }catch{return null}
 }
 const resultado=Promise.all([consultar(false),consultar(true)]);
 sondagem={chave,inicio:Date.now(),resultado};
 return resultado;
}
function antecipar(){
 const c=contextoLembrete();
 if(c?.ativo && pacote() && !pacote().acoes.some(e=>['Consulta','Adesão'].includes(e.tipo)))disponibilidade(c);
}
operador?.addEventListener('change',antecipar);
async function confirmar(){
 if(verificando||lembrete.open)return false;
 const c=contextoLembrete(), p=pacote(), itens=linhas();
 if(!c||!p||!itens.length||itens.some(i=>!i.produto||!i.qtd||!i.preco))return true;
 const anterior=p.acoes.find(e=>e.tipo==='Adesão');
 if(anterior)return true;
 const evento={tipo:'Adesão',funcionario:c.funcionario,vendedor:c.vendedor,ativo:c.ativo};
 if(p.acoes.some(e=>e.tipo==='Consulta')||!c.ativo){
  registrar({...evento,estado:p.acoes.some(e=>e.tipo==='Consulta')?'consulta':'desativado'});
  return true;
 }
 verificando=true;
 const igual=()=>JSON.stringify(contextoLembrete())===JSON.stringify(c)&&pacote()?.id===p.id&&
   JSON.stringify(linhas())===JSON.stringify(itens);
 try{
  aviso('Conferindo recomendações…');
  const pendente=disponibilidade(c);
  const listas=await Promise.race([pendente,new Promise(r=>setTimeout(()=>r([null,null]),650))]);
  if(!igual()||pacote().acoes.length!==p.acoes.length){aviso('Atendimento alterado. Confira antes de finalizar.');return false}
  const incluidos=new Set(itens.map(i=>i.produto));
  const [s,o]=listas.map(ids=>ids?.some(id=>!incluidos.has(id)));
  if(!s&&!o){
   registrar({...evento,estado:listas.includes(null)?'falha':'vazio'});
   return true;
  }
  const [bs,bo]=lembrete.querySelectorAll('button');
  bs.hidden=!s;bo.hidden=!o;
  lembrete.returnValue='';
  lembrete.showModal();
  registrar({...evento,estado:'exibido',sugestoes:!!s,oportunidades:!!o});
  const escolha=await new Promise(resolve=>{
   lembrete.onclose=()=>resolve(lembrete.returnValue);
   lembrete.onclick=e=>{if(e.target.matches('button')&&lembrete.open)lembrete.close(e.target.value)};
  });
  if(!igual())return false;
  if(escolha==='seguir'){registrar({tipo:'Finalizar direto'});return true}
  if(escolha){
   const b=escolha==='sugestoes'?referencia:$(pedido?'btn-oportunidades-cliente':'btnOportunidadesComerciaisVenda');
   b.click();
   if(pedido&&b===referencia)$('sugestoes-cliente-card').scrollIntoView({block:'start'});
  }
  return false;
 }finally{verificando=false}
}

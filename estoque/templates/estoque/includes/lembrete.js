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
function cancelarSondagem(){
 sondagem?.controles.forEach(controle=>controle.abort());
 sondagem=undefined;
}
function disponibilidade(c,finalizando=false){
 const chave=JSON.stringify([c.cliente,c.cond,pacote()?.id]);
 if(sondagem?.chave!==chave || Date.now()-sondagem.inicio>=30000)
 {
  cancelarSondagem();
  sondagem={chave,inicio:Date.now(),listas:[],consultas:[],controles:[]};
 }
 const atual=sondagem;
 async function consultar(outras){
  const controle=new AbortController();
  atual.controles[Number(outras)]=controle;
  const limite=setTimeout(()=>controle.abort(),outras?12000:3000);
  try{
   const url=new URL(pedido?"{% url 'estoque:pedido_criar' %}":"{% url 'estoque:vendas' %}",location.origin);
   url.search=new URLSearchParams(pedido?{sugestoes_cliente_id:c.cliente,condicao:c.cond}:
    {sugestoes_produtos:'1',cliente_id:c.cliente,tipo_pagamento:c.cond});
   if(outras){
    url.searchParams.set('oportunidades','1');
    url.searchParams.set('completo','1');
    url.searchParams.set('sondagem','1');
   }
   const r=await fetch(url,{cache:'no-store',signal:controle.signal,
    headers:{Accept:'application/json','X-Requested-With':'XMLHttpRequest'}});
   if(!r.ok||r.redirected)return null;
   const {sugestoes,disponiveis}=await r.json();
   if(outras && Array.isArray(disponiveis))return disponiveis;
   // O Modo Rua e as cargas anteriores retornam a lista completa.
   // Guardar somente identificadores para o aviso. Ao abrir a ferramenta, consultar de novo.
   return sugestoes.filter(s=>s.pode_adicionar!==false && Number(decimal(s.estoque))>0 && Number(decimal(s.preco_valor??s.preco_unitario))>0)
    .map(s=>Number(s.produto_id)).filter(Boolean);
  }catch{return null}finally{clearTimeout(limite)}
 }
 for(const i of [0,1]){
  if(atual.consultas[i] && !(finalizando && atual.listas[i]===null))continue;
  atual.listas[i]=undefined;
  atual.consultas[i]=consultar(i===1).then(ids=>atual.listas[i]=ids);
 }
 return atual;
}
function antecipar(){
 const c=contextoLembrete();
 if(c?.ativo && pacote() && !pacote().acoes.some(e=>['Consulta','Adesão'].includes(e.tipo)))disponibilidade(c);
}
operador?.addEventListener('change',antecipar);
async function confirmar(){
 if(verificando||lembrete.open)return false;
 const c=contextoLembrete(), itens=linhas();
 if(!c||!itens.length||itens.some(i=>!i.produto||!i.qtd||!i.preco))return true;
 // Um rascunho antigo pode ter itens sem um vínculo comercial verificável.
 if(!pacote()&&!registrar({tipo:'Início'}))return false;
 const p=pacote();
 if(!podeAtualizar(p))return false;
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
  const {listas,consultas}=disponibilidade(c,true);
  const incluidos=new Set(itens.map(i=>i.produto));
  const disponivel=ids=>ids?.some(id=>!incluidos.has(id));
  const completas=Promise.all(consultas);
  // Dar uma breve margem para exibir as duas opções juntas. Uma ferramenta
  // lenta pode terminar com o diálogo aberto, sem bloquear a finalização.
  const esperar=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  await Promise.race([completas,esperar(400)]);
  if(!listas.some(disponivel) && listas.includes(undefined)){
   const primeira=new Promise(resolve=>{
    for(const consulta of consultas)consulta.then(ids=>{if(disponivel(ids))resolve()});
   });
   await Promise.race([completas,primeira,esperar(2600)]);
  }
  if(!igual()||pacote().acoes.length!==p.acoes.length){aviso('Atendimento alterado. Confira antes de finalizar.');return false}
  const [s,o]=listas.map(disponivel);
  // Só duas respostas válidas podem confirmar que não há produtos.
  if(!s&&!o&&listas.every(Array.isArray)){
   registrar({...evento,estado:'vazio'});
   return true;
  }
  const botoes=lembrete.querySelectorAll('button');
  const mensagem=lembrete.querySelector('p');
  mensagem.dataset.normal ||= mensagem.textContent;
  function mostrar(){
   const confirmado=listas.some(disponivel);
   const pendente=listas.includes(undefined);
   const falha=listas.includes(null);
   mensagem.textContent=confirmado?mensagem.dataset.normal:
    pendente?'A conferência ainda está em andamento. Você pode consultar os produtos ou finalizar agora.':
    falha?'Não foi possível conferir tudo. Você pode tentar consultar os produtos ou finalizar agora.':
    'Nenhum outro produto disponível.';
   for(const i of [0,1]){
    const b=botoes[i],ids=listas[i];
    b.dataset.rotulo ||= b.textContent;
    b.disabled=confirmado && ids===undefined;
    b.hidden=Array.isArray(ids)&&!disponivel(ids);
    b.textContent=b.disabled?(i?'Conferindo oportunidades…':'Conferindo sugestões…'):
     ids===null?(i?'Tentar consultar oportunidades':'Tentar consultar sugestões'):b.dataset.rotulo;
   }
  }
  mostrar();
  lembrete.returnValue='';
  lembrete.showModal();
  registrar({...evento,estado:'exibido',sugestoes:!!s,oportunidades:!!o});
  for(const consulta of consultas)consulta.then(()=>{
   if(lembrete.open && sondagem?.listas===listas && igual())mostrar();
  });
  const escolha=await new Promise(resolve=>{
   lembrete.onclose=()=>resolve(lembrete.returnValue);
   lembrete.onclick=e=>{if(e.target.matches('button')&&lembrete.open)lembrete.close(e.target.value)};
  });
  if(sondagem?.listas===listas)cancelarSondagem();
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

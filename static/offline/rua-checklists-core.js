(function(root){
 function state(base,local){
  const itens=base.itens.map(i=>({...i,...local?.itens?.[i.campo]}));
  const carregamento_completo=!!itens.length&&itens.every(i=>i.carregado),entrega_completa=!!itens.length&&itens.every(i=>i.entregue);
  const carregamento_salvo=local?.carregamento_salvo??base.carregamento_salvo,entrega_salva=local?.entrega_salva??base.entrega_salva;
  const conferido_cliente=local?.conferido_cliente??base.conferido_cliente,entrega_concluida=local?.entrega_concluida??base.entrega_concluida;
  const carregamento_conferido=carregamento_salvo||carregamento_completo,entrega_conferida=entrega_salva||conferido_cliente||entrega_concluida||entrega_completa;
  return {...base,itens,carregamento_salvo,entrega_salva,conferido_cliente,entrega_concluida,carregamento_completo,entrega_completa,
   carregamento_conferido,entrega_conferida,carregamento_pendente_salva:carregamento_conferido&&!!itens.length&&!carregamento_completo,
   entrega_pendente_salva:entrega_conferida&&!!itens.length&&!entrega_completa,
   observacoes:local?.observacoes||{},version:local?.version||0,last_operation:local?.last_operation||null,last_phase:local?.last_phase||null};
 }
 root.RuaChecklists={state};
})(globalThis);

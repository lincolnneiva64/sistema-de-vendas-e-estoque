// Regras locais de distribuição em centavos; usadas pela gravação e pela consulta.
(function(root){
 const token=d=>d.tipo+':'+d.id;
 function cents(value){
  let s=String(value??'').trim().replace(/^R\$\s*/, '').replace(/\s/g,'');
  if(s.includes(','))s=s.replace(/\./g,'').replace(',','.');
  if(!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(s))throw Error('Informe um valor válido.');
  const [a,b='']=s.split('.');let v=Number(a||'0')*100+Number(b.padEnd(2,'0').slice(0,2));
  // Mesmo arredondamento Decimal.quantize do recebimento online (half even).
  if(b.length>2&&(b[2]>'5'||b[2]==='5'&&(/[1-9]/.test(b.slice(3))||v%2===1)))v++;
  if(!Number.isSafeInteger(v))throw Error('Valor fora do limite permitido.');return v;
 }
 const decimal=v=>(Math.trunc(v/100))+'.'+String(v%100).padStart(2,'0');
 function view(base,ledger){
  const dividas=base.dividas.map(d=>({...d,token:token(d),centavos:Math.max(0,cents(d.saldo)-(ledger?.aplicado?.[token(d)]||0))}));
  return {dividas,total:dividas.reduce((n,d)=>n+d.centavos,0),credito:cents(base.credito||'0')+(ledger?.credito||0)};
 }
 function distribute(base,ledger,amount,selected,confirmed){
  const current=view(base,ledger),byToken=new Map(current.dividas.map(d=>[d.token,d]));
  if(amount<=0)throw Error('Informe um valor recebido maior que zero.');
  let debts=current.dividas.filter(d=>d.centavos>0);
  if(selected?.length){
   if(new Set(selected).size!==selected.length)throw Error('A mesma dívida foi selecionada mais de uma vez.');
   debts=selected.map(t=>{const d=byToken.get(t);if(!d||d.centavos<=0)throw Error('Uma dívida selecionada não está mais aberta para este cliente.');return d;});
   if(debts.reduce((n,d)=>n+d.centavos,0)!==amount)throw Error('Para quitar dívidas selecionadas, informe exatamente o saldo selecionado. Para pagamento parcial, desmarque todas as dívidas.');
  }
  if(!debts.length)throw Error('Não há dívidas abertas para receber deste cliente.');
  if(amount>current.total&&!confirmed)throw Error('Confirme o crédito correspondente à diferença antes de continuar.');
  let restante=amount;
  const allocations=[];
  for(const d of debts){const aplicar=Math.min(restante,d.centavos);if(aplicar){allocations.push({tipo:d.tipo,id:d.id,token:d.token,titulo:d.titulo,valor:aplicar,saldo_anterior:d.centavos,saldo_apos:d.centavos-aplicar,referencia_carga:d.referencia,saldo_carga:cents(d.saldo)});restante-=aplicar;}}
  if(restante&&allocations.at(-1)?.tipo==='locacao')throw Error('O valor informado ultrapassa as dívidas. Informe o valor exato ou menor para esta operação.');
  // A view online trata recebimento superior ao saldo total como crédito confirmado.
  return {allocations,aplicado:amount-restante,credito:restante,total_anterior:current.total,total_apos:current.total-(amount-restante)};
 }
 root.RuaRecebimentos={cents,decimal,token,view,distribute};
})(globalThis);

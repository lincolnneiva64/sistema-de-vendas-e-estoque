/* Filtros das tabelas habituais, restritos às linhas preparadas na carga. */
(function(){
 const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const moeda=v=>(v/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
 document.addEventListener('DOMContentLoaded',()=>requestAnimationFrame(()=>{
  const meta=JSON.parse(document.getElementById('rua-context')?.textContent||'{}');
  const params=new URLSearchParams(location.search);
  const forms=[...document.querySelectorAll('form[method=get],form[method=GET]')];
  for(const form of forms)for(const field of form.querySelectorAll('input[name],select[name]')) {
   if(params.has(field.name))field.value=params.get(field.name);
   else if(meta.colecao==='notas'&&location.search)field.value='';
  }
  const ref=document.getElementById('rua-referencia');
  if(ref&&meta.gerado_em)ref.textContent='Modo Rua · Base local de '+new Date(meta.gerado_em).toLocaleString('pt-BR',{timeZone:'America/Belem'});
  if(meta.colecao==='notas'&&ref)ref.append(' Consulta limitada às notas em aberto e vinculadas às entregas carregadas.');
  const value=name=>document.querySelector('[name="'+name+'"]')?.value||'';
  function filter(){
   if(!meta.linhas)return;
   let visible=meta.linhas.filter(r=>{
    if(meta.colecao==='notas'&&value('numero'))return String(r.id)===value('numero');
    const cliente=value('cliente')||value('cliente_id');
    if(cliente && (value('cliente_id')?String(r.cliente_id)!==cliente:!norm(r.nome).includes(norm(cliente))))return false;
    if(value('localidade')&&!norm([r.bairro,r.cidade].join(' ')).includes(norm(value('localidade'))))return false;
    if(value('rota')&&!norm(r.bairro).includes(norm(value('rota'))))return false;
    const a=value('data_inicial')||value('data_inicio'),b=value('data_final')||value('data_fim');
    if(a&&r.data<a||b&&r.data>b)return false;
    const status=value('status');if(status&&status!=='em_aberto'&&r.status&&r.status!==status)return false;
    return true;
   });
   const ids=new Set(visible.map(r=>String(r.id)));
   for(const row of document.querySelectorAll('[data-rua-id]'))row.style.display=ids.has(row.dataset.ruaId)?'':'none';
   if(meta.colecao==='notas'){
    for(const el of document.querySelectorAll('.vendas-consulta-count'))el.textContent=visible.length+' venda(s)';
    const cards=[...document.querySelectorAll('section')].flatMap(s=>[...s.querySelectorAll('div[style*="font-size: 20px"]')]);
    const vista=visible.filter(r=>r.grupo==='vista').reduce((n,r)=>n+Math.round(Number(r.total)*100),0),prazo=visible.filter(r=>r.grupo==='prazo').reduce((n,r)=>n+Math.round(Number(r.total)*100),0);
    if(cards.length===4)[moeda(vista),moeda(prazo),moeda(vista+prazo),visible.length+' venda(s)'].forEach((v,i)=>cards[i].textContent=v);
   }
   if(meta.colecao==='contas'){
    const today=new Date(meta.gerado_em).toLocaleDateString('en-CA',{timeZone:'America/Belem'});const venc=visible.filter(r=>r.vencimento&&r.vencimento<today);
    const cards=document.querySelectorAll('.contas-resumo-valor');
    if(cards.length>=4)[new Set(visible.map(r=>r.cliente_id)).size,moeda(visible.reduce((n,r)=>n+Math.round(Number(r.total)*100),0)),venc.length,moeda(venc.reduce((n,r)=>n+Math.round(Number(r.total)*100),0))].forEach((v,i)=>cards[i].textContent=v);
    const count=document.querySelector('.contas-count');if(count)count.textContent=visible.length+' conta(s)';
   }
  }
  forms.forEach(f=>f.addEventListener('input',filter));filter();
  for(const field of document.querySelectorAll('#buscarProduto,#buscaClientes,#buscaLocalidadeClientes'))field.dispatchEvent(new Event('input',{bubbles:true}));
  const seg=document.getElementById('filtroSegmentoClientes');
  function segment(){
   if(!seg)return;
   const target=norm(seg.selectedOptions[0]?.text),q=norm(document.getElementById('buscaClientes')?.value),l=norm(document.getElementById('buscaLocalidadeClientes')?.value);let total=0;
   for(const row of document.querySelectorAll('[data-cliente-search]')){
    const tags=[...row.querySelectorAll('.cliente-segmento-etiqueta')].map(t=>norm(t.textContent));
    const show=(!seg.value||(seg.value==='sem'?!tags.length:tags.includes(target)))&&norm(row.dataset.clienteSearch).includes(q)&&norm(row.dataset.clienteSearch).includes(l);
    row.style.display=show?'':'none';if(show)total++;
   }
   const count=document.getElementById('contadorClientes');if(count)count.textContent=total;
  }
  seg?.addEventListener('change',segment);document.getElementById('buscaClientes')?.addEventListener('input',segment);document.getElementById('buscaLocalidadeClientes')?.addEventListener('input',segment);segment();
  if(params.has('cliente_id')&&document.getElementById('cliente_id')){
   const select=document.getElementById('cliente_id');select.value=params.get('cliente_id');select.dispatchEvent(new Event('change',{bubbles:true}));
  }
 }));
})();

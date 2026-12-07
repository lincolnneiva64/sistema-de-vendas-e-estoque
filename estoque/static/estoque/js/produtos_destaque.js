/* Configuração administrativa: nenhuma alteração de preço ou estoque. */
(() => {
  const root=document.getElementById('produtosDestaque');if(!root)return;
  const inicial=JSON.parse(document.getElementById('configuracaoDestaques').textContent);
  const busca=document.getElementById('buscaDestaque'),opcoes=document.getElementById('opcoesDestaque'),add=document.getElementById('adicionarDestaque');
  const lista=document.getElementById('listaDestaques'),salvar=document.getElementById('salvarDestaques'),cancelar=document.getElementById('cancelarDestaques');
  const estado=document.getElementById('estadoDestaques'),feedback=document.getElementById('feedbackDestaques'),avisoBusca=document.getElementById('buscaDestaqueStatus');
  const permitido=root.dataset.editar==='1'&&root.dataset.disponivel==='1';
  let itens=inicial.produtos.map(p=>({...p})),salvos=inicial.produtos.map(p=>({...p})),versao=inicial.versao,saving=false,seq=0,timer,controle,ativo=-1;
  function fecharBusca(){opcoes.hidden=true;ativo=-1;busca.setAttribute('aria-expanded','false');busca.removeAttribute('aria-activedescendant');}
  function realcarBusca(){[...opcoes.children].forEach((n,i)=>{n.classList.toggle('ativo',i===ativo);n.setAttribute('aria-selected',String(i===ativo));});const n=opcoes.children[ativo];if(n){busca.setAttribute('aria-activedescendant',n.id);n.scrollIntoView({block:'nearest'});}}
  function selecionar(chave){busca.value=chave;fecharBusca();avisoBusca.textContent='Produto selecionado. Clique em Adicionar produto.';atualizar();busca.focus({preventScroll:true});}
  document.addEventListener('click',e=>{if(!busca.parentElement.contains(e.target))fecharBusca();});
  const resultados=new Map(),foto=ls=>JSON.stringify(ls.map(p=>({id:p.id,ativo:p.ativo}))),pendente=()=>foto(itens)!==foto(salvos);
  const texto=(tag,valor,pai,classe)=>{const n=document.createElement(tag);n.textContent=valor;if(classe)n.className=classe;pai.append(n);return n;};
  const botao=(valor,pai,acao,classe)=>{const n=texto('button',valor,pai,classe);n.type='button';n.disabled=!permitido||saving;n.onclick=()=>{if(!saving&&permitido)acao();};return n;};
  function atualizar(){
    const mudou=pendente();salvar.disabled=!permitido||saving||!mudou;cancelar.disabled=salvar.disabled;
    estado.textContent=root.dataset.disponivel!=='1'?'Configuração aguardando a migration autorizada.':mudou?'Alterações não salvas.':'Configuração salva.';
    const ativos=itens.filter(p=>p.ativo).length;
    document.getElementById('contagemDestaques').textContent=`${itens.length} ${itens.length===1?'produto':'produtos'} · ${ativos} ${ativos===1?'ativo':'ativos'}`;
    add.disabled=!permitido||saving||!resultados.has(busca.value)||itens.some(p=>p.id===resultados.get(busca.value)?.id);
  }
  function alterar(){feedback.textContent='';feedback.className='status';atualizar();}
  function renderizar(){
    lista.replaceChildren();
    if(!itens.length)texto('p','Nenhum produto em destaque. Pesquise acima para começar.',lista);
    itens.forEach((p,i)=>{
      const linha=texto('div','',lista,'linha');linha.dataset.produtoId=p.id;
      const desc=texto('div','',linha,'descricao');texto('strong',`${i+1}. ${p.nome}`,desc);
      const precos=texto('div','',desc,'precos');texto('span',`Estoque: ${p.estoque} ${p.unidade}`,precos);
      texto('span',`À vista: ${p.preco_vista} / ${p.unidade}`,precos,'vista');texto('span',`A prazo: ${p.preco_prazo} / ${p.unidade}`,precos,'prazo');
      if(!p.elegivel)texto('small','Produto inativo ou excluído: não será oferecido.',desc);
      const ordem=texto('div','',linha,'ordem');
      for(const [nome,passo] of [['↑',-1],['↓',1]]){
        const b=botao(nome,ordem,()=>{[itens[i],itens[i+passo]]=[itens[i+passo],itens[i]];alterar();renderizar();lista.querySelector(`[data-produto-id="${p.id}"] button:not(:disabled)`)?.focus({preventScroll:true});});
        b.setAttribute('aria-label',`${passo<0?'Subir':'Descer'} ${p.nome}`);b.disabled=b.disabled||i+passo<0||i+passo>=itens.length;
      }
      const label=texto('label','',linha,'ativo'),check=document.createElement('input');check.type='checkbox';check.checked=p.ativo;check.disabled=!permitido||saving;
      check.setAttribute('aria-label',`Destaque ativo: ${p.nome}`);check.onchange=()=>{p.ativo=check.checked;alterar();};label.append(check,document.createTextNode('Ativo'));
      botao('Retirar',linha,()=>{itens=itens.filter(n=>n.id!==p.id);alterar();renderizar();},'retirar');
    });atualizar();
  }
  busca.oninput=()=>{
    clearTimeout(timer);controle?.abort();fecharBusca();const atual=++seq;atualizar();
    if(!permitido||busca.value.trim().length<2||resultados.has(busca.value)){avisoBusca.textContent='';return;}
    timer=setTimeout(async()=>{
      controle=new AbortController();const url=new URL(location.href);url.search='';url.searchParams.set('busca',busca.value.trim());avisoBusca.textContent='Pesquisando…';
      try{
        const r=await fetch(url,{signal:controle.signal,cache:'no-store',headers:{Accept:'application/json'}});if(!r.ok||r.redirected)throw Error('Não foi possível pesquisar. Confira a sessão e tente novamente.');
        const d=await r.json();if(atual!==seq||saving)return;resultados.clear();opcoes.replaceChildren();
        d.produtos.forEach(p=>{const chave=`#${p.id} — ${p.nome}`;resultados.set(chave,p);const o=document.createElement('button');o.type='button';o.className='produto-sugestao';o.value=chave;o.textContent=chave;o.id='destaque-opcao-'+p.id;o.setAttribute('role','option');o.onclick=()=>selecionar(chave);opcoes.append(o);});
        opcoes.hidden=!d.produtos.length;busca.setAttribute('aria-expanded',String(!opcoes.hidden));ativo=d.produtos.length?0:-1;realcarBusca();
        avisoBusca.textContent=d.produtos.length?'Selecione um produto da pesquisa e clique em Adicionar produto.':'Nenhum produto ativo encontrado.';atualizar();
      }catch(e){if(atual===seq&&e.name!=='AbortError')avisoBusca.textContent=e.message;}
    },250);
  };
  add.onclick=()=>{const p=resultados.get(busca.value);if(!p||!permitido||saving||itens.some(i=>i.id===p.id))return;
    itens.push({...p,ativo:true});fecharBusca();busca.value='';avisoBusca.textContent='Produto adicionado à seleção. Salve para confirmar.';seq++;controle?.abort();alterar();renderizar();busca.focus({preventScroll:true});};
  busca.onkeydown=e=>{
    if(e.key==='Escape'){e.preventDefault();fecharBusca();return;}
    if(['ArrowDown','ArrowUp'].includes(e.key)&&opcoes.children.length){e.preventDefault();opcoes.hidden=false;busca.setAttribute('aria-expanded','true');ativo=(ativo+(e.key==='ArrowDown'?1:-1)+opcoes.children.length)%opcoes.children.length;realcarBusca();return;}
    if(e.key==='Enter'){e.preventDefault();if(!opcoes.hidden&&opcoes.children[ativo])selecionar(opcoes.children[ativo].value);if(!add.disabled)add.click();}
  };
  cancelar.onclick=()=>{if(saving)return;itens=salvos.map(p=>({...p}));alterar();renderizar();};
  salvar.onclick=async()=>{
    if(!permitido||saving||!pendente())return;saving=true;seq++;controle?.abort();clearTimeout(timer);
    document.getElementById('editorDestaques').disabled=true;salvar.textContent='Salvando alterações...';salvar.classList.add('salvando');salvar.setAttribute('aria-busy','true');feedback.textContent='';atualizar();
    try{
      const r=await fetch(location.pathname,{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value,Accept:'application/json'},
        body:JSON.stringify({versao,produtos:itens.map(p=>({id:p.id,ativo:p.ativo}))})});
      if(r.redirected)throw Error('A sessão precisa ser conferida. Suas alterações foram preservadas.');
      let d;try{d=await r.json();}catch(_){throw Error('Não foi possível confirmar o salvamento. Suas alterações foram preservadas.');}
      if(!r.ok||!d.ok)throw Error(d.erro||'Não foi possível salvar. Tente novamente.');
      if(typeof d.versao!=='string'||!Array.isArray(d.produtos)||d.produtos.some(p=>!Number.isInteger(p.id)||typeof p.nome!=='string'||typeof p.ativo!=='boolean')||foto(d.produtos)!==foto(itens))throw Error('A resposta não confirmou toda a configuração. As alterações foram preservadas; confira antes de tentar novamente.');
      avisoBusca.textContent='';fecharBusca();
      versao=d.versao;itens=d.produtos;salvos=itens.map(p=>({...p}));feedback.textContent=d.mensagem;feedback.className='status sucesso';
    }catch(e){feedback.textContent=e instanceof TypeError?'Falha de conexão. As alterações foram preservadas; tente novamente.':e.message;feedback.className='status erro';}
    finally{saving=false;document.getElementById('editorDestaques').disabled=!permitido;salvar.textContent='Salvar alterações';salvar.classList.remove('salvando');salvar.setAttribute('aria-busy','false');renderizar();}
  };
  window.addEventListener('beforeunload',e=>{if(pendente()){e.preventDefault();e.returnValue='';}});renderizar();
})();

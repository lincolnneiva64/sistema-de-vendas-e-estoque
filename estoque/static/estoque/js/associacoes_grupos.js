/* Vínculos efetivos: rascunhos locais; somente o operador decide gravar. */
(() => {
  const root = document.getElementById('gruposComerciais');
  if (!root || root.dataset.inicializado==='1') return;
  root.dataset.inicializado='1';
  const user = root.dataset.usuario || 'sem-usuario';
  const key = 'associacoes-grupos-u' + user + '-' + root.dataset.segmento;
  const draftKey = key + '-vinculos';
  const resumeKey='associacoes-retomada-u'+user;
  let lastLocal={},shared={};
  try {lastLocal=JSON.parse(localStorage.getItem(resumeKey)||'{}');} catch (_) {}
  try {shared=JSON.parse(document.getElementById('contextoAssociacoes')?.textContent||'{}');} catch (_) {}
  const hasShared=root.dataset.contextoBanco==='1' && /^[1-9][0-9]{0,17}$/.test(shared.segmento||'');
  const params=new URLSearchParams(location.search);
  if (!params.has('segmento') && !hasShared && /^[1-9][0-9]{0,17}$/.test(lastLocal.segmento||'') && lastLocal.segmento!==root.dataset.segmento) {
    if ([...document.getElementById('segmento')?.options||[]].some(o=>o.value===lastLocal.segmento)) {
      const target=new URL(location.href);target.searchParams.set('segmento',lastLocal.segmento);location.assign(target.href);return;
    }
  }
  let manualEpoch=0;
  ['wheel','touchstart','pointerdown','keydown'].forEach(name=>window.addEventListener(name,()=>manualEpoch++,{passive:true}));
  let state = {}, memory = {}, restoreY = null, leaving = false, saving = false;
  let disabledControls=[];
  try { state = JSON.parse(sessionStorage.getItem(key) || '{}'); } catch (_) {}
  try { memory = JSON.parse(sessionStorage.getItem(draftKey) || '{}'); } catch (_) {}
  let confirmation = document.getElementById('confirmacaoAssociacoes');
  function confirmSaved(text) {
    if (!confirmation) {
      confirmation=document.createElement('div');confirmation.id='confirmacaoAssociacoes';
      confirmation.className='sucesso';confirmation.setAttribute('role','status');root.prepend(confirmation);
    }
    confirmation.textContent=text;confirmation.hidden=false;
  }
  if (typeof memory.confirmacao==='string') {confirmSaved(memory.confirmacao);delete memory.confirmacao;}
  const sentReceipt=typeof memory.enviado==='string' ? memory.enviado : memory.enviado?.recibo;
  if (root.dataset.recibo && root.dataset.recibo===sentReceipt && root.dataset.versao===root.dataset.versaoSalva) {
    let acknowledged=0;
    for (const [id,value] of Object.entries(memory.enviado.itens || {})) {
      if (memory.itens?.[id]?.escolha===value) {delete memory.itens[id];acknowledged++;}
    }
    if (acknowledged) confirmSaved('✓ Alterações de produtos salvas. Vínculos e contagens atualizados.');
    if (root.dataset.versao===root.dataset.versaoSalva) memory.versao=root.dataset.versao;
    delete memory.enviado;
  }
  let drafts = {};
  Object.entries(memory.itens || {}).forEach(([id,d]) => {
    if (/^[0-9]+$/.test(id) && d && (typeof d.escolha === 'boolean' || d.escolha === 'categoria')) drafts[id] = d;
  });
  let version = Object.keys(drafts).length ? memory.versao || root.dataset.versao : root.dataset.versao;
  const count = () => Object.keys(drafts).length;
  const chosen = d => d.escolha === 'categoria' ? d.herda : d.escolha;
  function inScope(form) {
    return Object.entries(drafts).filter(([,d]) => {
      return String(d.categoria)===form.dataset.categoria && (!form.dataset.familia || d.familia===form.dataset.familia);
    });
  }
  const save = () => { try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (_) {} };
  const persist = () => {
    memory.itens = drafts;memory.versao = version;
    try { sessionStorage.setItem(draftKey, JSON.stringify(memory)); } catch (_) {}
  };
  function reconcile(form) {
    // A resposta nova do servidor é a referência. Não reaplicar um rascunho
    // já atendido, mesmo se o aviso transitório ou o recibo anterior se perdeu.
    let fulfilledCount=0;
    form.querySelectorAll('.vinculo-produto').forEach(check=>{
      const d=drafts[check.value];if (!d) return;
      const saved=check.dataset.salvo==='1';
      const fulfilled=d.escolha==='categoria' ? !check.dataset.excecao : d.escolha===saved;
      if (fulfilled) {delete drafts[check.value];fulfilledCount++;}
      else drafts[check.value]={...d,salvo:saved,herda:check.dataset.herda==='1',excecao:check.dataset.excecao,
        categoria:check.dataset.categoria,familia:check.dataset.familia,baseVersion:form.dataset.versao};
    });
    if (!count()) {version=root.dataset.versao;delete memory.enviado;}
    persist();
    if (fulfilledCount) confirmSaved('✓ '+fulfilledCount+' vínculo(s) conferido(s): as alterações deste grupo já estão salvas.');
  }
  const notice = document.createElement('p');notice.className = 'aviso';notice.hidden = true;notice.setAttribute('role','status');root.prepend(notice);
  try {
    const legacy=JSON.parse(sessionStorage.getItem('associacoes-grupos-'+root.dataset.segmento+'-vinculos')||'{}');
    if (Object.keys(legacy.itens||{}).length) {
      const warning=document.createElement('p');warning.className='subtexto';warning.textContent='Há marcações antigas neste navegador sem identificação de usuário. Foram preservadas e não serão transferidas automaticamente para esta sessão.';root.prepend(warning);
    }
  } catch (_) {}
  function paint() {
    const n = count();
    notice.hidden = n === 0;
    notice.textContent = n+' alteração(ões) de produtos pendente(s) neste segmento. Salve ou cancele em cada grupo. Os vínculos salvos permanecem preservados.';
    root.querySelectorAll('.vinculo-produto').forEach(check => {
      const draft = drafts[check.value];check.checked = draft ? chosen(draft) : check.dataset.salvo === '1';
      const label = check.closest('.produto-familia').querySelector('.estado-vinculo');
      label.textContent = (check.checked?'Vinculado':'Desvinculado')+(draft?' — alteração pendente':'');
      label.classList.toggle('vinculado',check.checked);label.classList.toggle('pendente',!!draft);
      check.closest('.produto-familia').classList.toggle('vinculo-pendente',!!draft);
    });
    root.querySelectorAll('.grupo-produtos-form').forEach(form => {
      const checks = [...form.querySelectorAll('.vinculo-produto')];
      const local=inScope(form).length;
      const label = form.querySelector('.grupo-selecionados');
      if (label) label.textContent = checks.filter(c=>c.checked).length+' de '+checks.length+' marcados nesta página · '+checks.filter(c=>c.dataset.salvo==='1').length+' salvos · '+local+' alterações pendentes neste grupo'+(local>200?' (limite: 200 por salvamento)':'');
      const revisar = form.querySelector('[name=confirmar_revisao]') && form.querySelector('[name=revisao_salva]')?.value!=='1';
      const button = form.querySelector('[data-salvar-vinculos]');if (button) {
        button.disabled = (!local && !revisar) || local>200;
        if (!saving) button.textContent = !local && revisar ? 'Marcar como revisado' : 'Salvar alterações';
        if (form.dataset.revisaoCategoria==='1' && local) button.disabled=true;
      }
      const cancel = form.querySelector('[data-cancelar-vinculos]');if (cancel) cancel.disabled = !local;
    });
    if (saving) root.querySelectorAll('[data-salvar-vinculos]').forEach(b=>b.disabled=true);
    root.querySelectorAll('[data-revisar-grupo]').forEach(button=>{
      const details=button.closest('details[data-chave]');
      button.disabled=saving || details.dataset.revisado==='1' || pendingIn(details) || Number(details.dataset.familiasPendentes||0)>0 || button.dataset.conflito==='1';
      if (pendingIn(details)) button.title='Salve ou cancele as alterações pendentes antes de usar a revisão rápida.';
    });
    root.querySelectorAll('.contagem-vinculos').forEach(label => {
      const changes = Object.values(drafts).filter(d=>String(d.categoria)===label.dataset.categoria && (!label.dataset.familia || d.familia===label.dataset.familia));
      const saved = Number(label.dataset.salvos), total = Number(label.dataset.total);
      const delta = changes.reduce((sum,d)=>sum+Number(chosen(d))-Number(d.salvo),0);
      const comparable=changes.every(d=>(d.baseVersion || version)===root.dataset.versao);
      label.textContent = !changes.length ? saved+' de '+total+' vinculados' :
        comparable && saved+delta>=0 && saved+delta<=total ?
          (saved+delta)+' de '+total+' marcados · '+saved+' salvos · '+changes.length+' pendentes' :
          saved+' de '+total+' salvos · '+changes.length+' alterações aguardando conferência';
    });
  }
  function choose(check,value) {
    const old = drafts[check.value];
    const before = old || {salvo:check.dataset.salvo==='1',herda:check.dataset.herda==='1',excecao:check.dataset.excecao,
      categoria:check.dataset.categoria,familia:check.dataset.familia,grupo:check.closest('details[data-chave]').dataset.chave,
      baseVersion:check.closest('form').dataset.versao};
    if ((typeof value==='boolean' && value===before.salvo) || (value==='categoria' && !before.excecao)) delete drafts[check.value];
    else drafts[check.value] = {...before,escolha:value,grupo:check.closest('details[data-chave]').dataset.chave};
    if (confirmation) confirmation.hidden=true;
    delete memory.enviado;
  }
  let restoreAnchor=null;
  function restorePosition() {
    if (manualEpoch) {restoreY=null;restoreAnchor=null;return;}
    if (root.querySelector('[data-loading="1"]'))return;
    if (restoreAnchor) {
      const d=detailFor(restoreAnchor.grupo);
      const row=restoreAnchor.produto && d?.querySelector('.vinculo-produto[value="'+restoreAnchor.produto+'"]')?.closest('.produto-familia');
      const node=(d?.open && row) || d?.querySelector(':scope > summary');
      if(node){window.scrollBy({top:node.getBoundingClientRect().top-restoreAnchor.top,behavior:'instant'});restoreAnchor=null;restoreY=null;return;}
      restoreAnchor=null;
    }
    if (restoreY!==null){window.scrollTo({top:Math.max(0,restoreY||0),behavior:'instant'});restoreY=null;}
  }
  function currentAnchor() {
    const nodes=[...root.querySelectorAll('.produto-familia, details[data-tipo] > summary')];
    const node=nodes.filter(n=>{const r=n.getBoundingClientRect();return r.height>0&&r.bottom>85&&r.top<innerHeight;})
      .sort((a,b)=>Math.abs(a.getBoundingClientRect().top-85)-Math.abs(b.getBoundingClientRect().top-85))[0];
    const details=node?.closest('details[data-tipo]');
    return details?{grupo:details.dataset.chave,produto:node.querySelector('.vinculo-produto')?.value||'',top:node.getBoundingClientRect().top}:null;
  }
  async function load(details,url,{preservar=false}={}) {
    const content = details.querySelector(':scope > .conteudo-grupo');
    if (!content || details.dataset.loading==='1') return false;
    details.dataset.loading='1';content.setAttribute('aria-busy','true');if(!preservar)content.textContent='Carregando produtos…';
    try {
      const target = new URL(url,location.href);
      if (target.origin!==location.origin || target.pathname!==location.pathname) throw Error('Endereço inválido');
      const response = await fetch(url,{headers:{'X-Requested-With':'XMLHttpRequest'},credentials:'same-origin'});
      if (!response.ok) throw Error('Falha ao carregar');
      const html = await response.text();if (!html.includes('grupo-produtos-form')) throw Error('Sessão expirada');
      content.innerHTML=html;details.dataset.loaded='1';state[details.dataset.chave]={open:details.open,url};save();
      reconcile(content.querySelector('.grupo-produtos-form'));paint();return true;
    } catch (_) {
      if (preservar) return false;
      content.textContent='Não foi possível carregar. ';
      const retry=document.createElement('button');retry.type='button';retry.className='botao';retry.textContent='Tentar novamente';
      retry.addEventListener('click',()=>load(details,url));content.append(retry);return false;
    } finally {
      details.dataset.loading='0';content.removeAttribute('aria-busy');
      if (restoreY!==null || restoreAnchor)restorePosition();
    }
  }
  function pendingIn(details) {
    const cats = new Set([...details.querySelectorAll('.contagem-vinculos')].map(e=>e.dataset.categoria));
    const family = details.querySelector(':scope > summary .contagem-vinculos')?.dataset.familia;
    return Object.values(drafts).some(d => d.grupo===details.dataset.chave || d.grupo?.startsWith(details.dataset.chave+'-') ||
      (cats.has(String(d.categoria)) && (!family || family===d.familia)));
  }
  const detailFor=key=>[...root.querySelectorAll('details[data-tipo]')].find(d=>d.dataset.chave===key);
  const categories=()=>[...root.querySelectorAll('details[data-tipo="categoria"]')];
  const children=category=>[...category.querySelectorAll('details[data-tipo="familia"]')];
  const isPending=d=>d && d.dataset.revisado!=='1';
  function nextPending(from,after=false) {
    const cats=categories();
    const cat=from?.dataset.tipo==='categoria'?from:from?.closest('details[data-tipo="categoria"]');
    function inside(c,start=null) {
      if (!isPending(c)) return null;
      const families=children(c),index=families.indexOf(start);
      if (!families.length) return c;
      const ordered=index<0?families:[...families.slice(index+(after?1:0)),...families.slice(0,index+(after?1:0))];
      return ordered.find(isPending)||c;
    }
    if (cat) {const local=inside(cat,from?.dataset.tipo==='familia'?from:null);if(local)return local;}
    const index=cats.indexOf(cat),ordered=index<0?cats:[...cats.slice(index+1),...cats.slice(0,index+1)];
    for (const c of ordered) {const target=inside(c);if(target)return target;}
    return null;
  }
  let lastAcknowledged=JSON.stringify(shared),contextBusy=false,contextQueue=null,contextTimer=null;
  async function flushContext() {
    if (contextBusy || !contextQueue || root.dataset.contextoBanco!=='1') return;
    const value=contextQueue;contextQueue=null;
    if (JSON.stringify(value)===lastAcknowledged){root.dataset.contextoPendente='0';return;}
    contextBusy=true;
    try {
      const body=new FormData();body.set('operacao','contexto');body.set('segmento',value.segmento);body.set('grupo',value.grupo);
      body.set('csrfmiddlewaretoken',root.querySelector('[name=csrfmiddlewaretoken]')?.value||'');
      const response=await fetch(location.pathname,{method:'POST',body,credentials:'same-origin',keepalive:true,headers:{'X-Requested-With':'XMLHttpRequest'}});
      const result=await response.json();if(response.ok&&result.ok){lastAcknowledged=JSON.stringify(value);root.dataset.contextoSalvo=value.segmento+':'+value.grupo;}
    } catch (_) { /* A memória local continua disponível; não bloquear a operação. */ }
    finally {contextBusy=false;if(contextQueue)void flushContext();else root.dataset.contextoPendente='0';}
  }
  function remember(details) {
    const value={segmento:root.dataset.segmento,grupo:details?.dataset.chave||''};
    try {localStorage.setItem(resumeKey,JSON.stringify(value));} catch (_) {}
    if(root.dataset.contextoBanco==='1'){contextQueue=value;root.dataset.contextoPendente='1';clearTimeout(contextTimer);contextTimer=setTimeout(flushContext,300);}
  }
  window.addEventListener('pagehide',()=>{clearTimeout(contextTimer);void flushContext();});
  function pulse(details) {
    const badge=details?.querySelector(':scope > summary .estado-revisao');
    if (!badge || details.dataset.revisado!=='1')return;
    badge.classList.add('revisao-pulsando');setTimeout(()=>badge.classList.remove('revisao-pulsando'),3000);
  }
  function focusPending(details,epoch) {
    if (!details || manualEpoch!==epoch)return;
    const ancestors=[];let parent=details.parentElement?.closest('details');
    while(parent && root.contains(parent)){ancestors.unshift(parent);parent=parent.parentElement?.closest('details');}
    ancestors.forEach(d=>{d.open=true;state[d.dataset.chave]={...state[d.dataset.chave],open:true};});
    root.querySelectorAll('.revisao-proximo').forEach(n=>n.classList.remove('revisao-proximo'));
    const summary=details.querySelector(':scope > summary');summary.classList.add('revisao-proximo');
    summary.focus({preventScroll:true});summary.scrollIntoView({block:'nearest',behavior:'instant'});save();remember(details);
  }
  const transition=memory.avanco;
  delete memory.avanco;
  const confirmed=transition && transition.versao===root.dataset.versao && transition.recibo===root.dataset.recibo;
  if(confirmed && !transition.navegar)restoreAnchor=transition.anchor||null;
  // Parâmetros de um salvamento antigo podem voltar com uma aba restaurada.
  // Só o recibo desta navegação autoriza o avanço de uma gravação atual.
  const entry=!confirmed && !(params.has('salvo') && confirmation);
  if ((entry || (confirmed && transition.navegar)) && !count()) {
    // Retomar no cabeçalho pendente, sem carregar novamente folhas antigas.
    Object.values(state).forEach(s=>s.open=false);
  }
  if (confirmed) {
    const done=detailFor(transition.grupo);
    if (done?.dataset.revisado==='1') {
      state[done.dataset.chave]={...state[done.dataset.chave],open:false};
      const cat=done.dataset.tipo==='categoria'?done:done.closest('details[data-tipo="categoria"]');
      if(cat)state[cat.dataset.chave]={...state[cat.dataset.chave],open:isPending(cat)};
    }
  }
  root.querySelectorAll('details[data-chave]').forEach(details => {
    const previous=state[details.dataset.chave];if (previous?.open) details.open=true;
    details.addEventListener('toggle',()=>{
      const url=state[details.dataset.chave]?.url || details.dataset.url;
      state[details.dataset.chave]={open:details.open,url};save();
      if (details.open && url && details.dataset.loaded!=='1') load(details,url);
    });
    if (details.open && details.dataset.url) load(details,previous?.url || details.dataset.url);
  });
  root.addEventListener('change',event=>{
    if (saving) return;
    if (!event.target.matches('.vinculo-produto')) return;
    choose(event.target,event.target.checked);persist();paint();
  });
  root.addEventListener('click',event=>{
    if (saving) {event.preventDefault();return;}
    const quick=event.target.closest('[data-revisar-grupo]');
    if (quick) {
      event.preventDefault();event.stopPropagation();
      const details=quick.closest('details[data-tipo]');
      if (quick.disabled || pendingIn(details))return;
      const form=document.getElementById('revisaoRapidaForm');
      form.dataset.categoria=details.dataset.categoria;form.dataset.familia=details.dataset.familia||'';form.dataset.versao=root.dataset.versao;
      form.querySelector('[name=revisao_categoria]').value=details.dataset.categoria;
      form.querySelector('[name=revisao_familia]').value=details.dataset.familia||'';
      form.querySelector('[name=revisao_assinatura]').value=details.dataset.assinatura;
      form._quickButton=quick;void saveGroup(form,details);return;
    }
    const summary=event.target.closest('summary');
    if (summary) {
      const details=summary.parentElement;
      if (details.matches('details[data-chave]') && details.open && pendingIn(details) &&
        !confirm('Há alterações não salvas neste grupo. Recolher sem salvar? As marcações serão mantidas pendentes.')) {event.preventDefault();return;}
      if(details.dataset.tipo){remember(details);root.querySelectorAll('.revisao-proximo').forEach(n=>{if(n!==summary)n.classList.remove('revisao-proximo');});}
      return;
    }
    const mark=event.target.closest('[data-marcar]');
    if (mark) {mark.closest('form').querySelectorAll('.vinculo-produto:not(:disabled)').forEach(c=>choose(c,mark.dataset.marcar==='1'));persist();paint();return;}
    const cancel=event.target.closest('[data-cancelar-vinculos]');
    if (cancel) {
      inScope(cancel.closest('form')).forEach(([id])=>delete drafts[id]);delete memory.enviado;
      if (!count()) version=root.dataset.versao;
      persist();paint();return;
    }
    const restore=event.target.closest('[data-restaurar-produto]');
    if (restore) {choose(restore.closest('.produto-familia').querySelector('.vinculo-produto'),'categoria');persist();paint();return;}
    const link=event.target.closest('.paginacao-grupo a');
    if (link) {const details=link.closest('details[data-url]');if (details) {event.preventDefault();load(details,link.href);}}
  });
  function showError(details,text) {
    const summary=details.querySelector(':scope > summary');
    let node=details.querySelector(':scope > .erro-salvamento, :scope > summary .erro-salvamento');
    if (!node) {node=document.createElement(details.open?'div':'span');node.className='erro erro-salvamento';node.setAttribute('role','alert');if(details.open)summary.after(node);else{node.style.display='block';summary.append(node);}}
    node.textContent=text;node.hidden=false;
  }
  function processing(form,active) {
    saving=active;
    if (active) {
      const known=new Set(disabledControls.map(([node])=>node));
      root.querySelectorAll('button,input:not([type=hidden]),select').forEach(node=>{if(!known.has(node))disabledControls.push([node,node.disabled]);});
      disabledControls.forEach(([node])=>node.disabled=true);
    } else {
      disabledControls.forEach(([node,was])=>{if(node.isConnected)node.disabled=was;});disabledControls=[];
    }
    const button=form._quickButton || form.querySelector('[data-salvar-vinculos]');
    if (button) {button.textContent=active?'Salvando alterações...':form._quickButton?'Marcar como revisado':'Salvar alterações';button.classList.toggle('salvando',active);button.setAttribute('aria-busy',String(active));}
    if (!active) paint();
  }
  async function saveGroup(form,details) {
    if (saving) return;
    let changes=form._quickButton?[]:inScope(form);
    const submitEpoch=manualEpoch;
    const revisar=!!form.querySelector('[name=confirmar_revisao]');
    if ((!changes.length && !revisar) || changes.length>200) return;
    const guard=new Event('associacoes:antes-salvar',{cancelable:true});
    if (!window.dispatchEvent(guard)) return;
    let activeForm=form, controller=null, timer=null;
    processing(activeForm,true);
    if(confirmation)confirmation.hidden=true;
    const oldError=details.querySelector(':scope > .erro-salvamento, :scope > summary .erro-salvamento');if(oldError)oldError.hidden=true;
    try {
      if (details.dataset.recarregar==='1') {
        if(form._quickButton)throw Error('Recarregue a página para conferir o estado atual antes da revisão rápida. As marcações foram preservadas.');
        if (!await load(details,state[details.dataset.chave]?.url || details.dataset.url,{preservar:true})) throw Error('Não foi possível conferir os dados. Tente novamente; as marcações foram preservadas.');
        activeForm=details.querySelector('.grupo-produtos-form');
        processing(activeForm,true);
        changes=inScope(activeForm);
        if (!changes.length && !revisar) {
          memory.confirmacao='✓ Vínculos conferidos: as alterações deste grupo já estão salvas.';persist();leaving=true;
          location.assign(activeForm.action);return;
        }
      }
      const tokens=new Set(changes.length ? changes.map(([,d])=>d.baseVersion || version) : [activeForm.dataset.versao]);
      if (tokens.size!==1) throw Error('Há marcações de versões diferentes. Confira as páginas deste grupo antes de salvar. As marcações foram preservadas.');
      const token=[...tokens][0];
      const sent=Object.fromEntries(changes.map(([id,d])=>[id,d.escolha]));
      activeForm.querySelector('[name=vinculos]').value=JSON.stringify(sent);
      activeForm.querySelector('[name=versao]').value=token;
      const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);
      const receipt=[...bytes].map(b=>b.toString(16).padStart(2,'0')).join('');
      activeForm.querySelector('[name=recibo_vinculos]').value=receipt;
      const payload=new FormData(activeForm);
      // Somente os campos explícitos do protocolo; checkboxes desabilitados
      // durante o processamento não interferem na lista de alterações.
      const target=new URL(activeForm.action,location.href);
      if (target.origin!==location.origin || target.pathname!==location.pathname) throw Error('Endereço de salvamento inválido.');
      controller=new AbortController();timer=setTimeout(()=>controller.abort(),60000);
      const response=await fetch(target.href,{method:'POST',body:payload,credentials:'same-origin',signal:controller.signal,
        headers:{'X-Associacoes-Vinculos':'1','X-Requested-With':'XMLHttpRequest','Accept':'application/json'}});
      let result;
      try {result=await response.json();} catch (_) {
        throw Error(response.status===403?'Sua sessão ou permissão precisa ser conferida. As marcações foram preservadas.':'Não foi possível confirmar a resposta do servidor. As marcações foram preservadas; tente novamente.');
      }
      if (!response.ok || !result.ok) {details.dataset.recarregar=result.recarregar?'1':'0';if(form._quickButton && result.recarregar)form._quickButton.dataset.conflito='1';throw Error(result.erro || 'Não foi possível salvar. Tente novamente.');}
      const destination=new URL(result.redirect,location.href);
      if (destination.origin!==location.origin || destination.pathname!==location.pathname || typeof result.versao!=='string' || !Array.isArray(result.salvos)) throw Error('Resposta de salvamento incompleta. Confira os dados antes de tentar novamente.');
      for (const id of result.salvos) {
        if (Object.hasOwn(sent,id) && drafts[id]?.escolha===sent[id]) delete drafts[id];
      }
      Object.values(drafts).forEach(d=>{if((d.baseVersion || version)===token)d.baseVersion=result.versao;});
      version=result.versao;delete memory.enviado;
      if (revisar)memory.avanco={grupo:details.dataset.chave,versao:result.versao,recibo:receipt,navegar:manualEpoch===submitEpoch,anchor:manualEpoch!==submitEpoch?currentAnchor():null};
      memory.confirmacao=result.mensagem || '✓ Alterações salvas.';persist();
      try {sessionStorage.setItem(key+'-scroll',String(window.scrollY));} catch (_) {}
      confirmSaved(memory.confirmacao);leaving=true;
      location.assign(destination.href);
    } catch (error) {
      if(!form._quickButton)details.dataset.recarregar='1';leaving=false;
      showError(details,error.name==='AbortError'?'O servidor demorou a responder. Não foi possível confirmar o salvamento. As marcações foram preservadas; tente novamente.':
        error instanceof TypeError?'Não foi possível confirmar o salvamento. Confira a conexão e tente novamente; as marcações foram preservadas.':error.message);
      processing(activeForm,false);
    } finally {if(timer)clearTimeout(timer);}
  }
  root.addEventListener('submit',event=>{
    event.preventDefault();
    const form=event.target, details=form.closest('details[data-chave]');if (!details) return;
    if (saving) return;
    if (form.method.toLowerCase()==='get') {
      event.preventDefault();const url=new URL(form.action,location.href);url.search=new URLSearchParams(new FormData(form)).toString();load(details,url.href);return;
    }
    void saveGroup(form,details);
  });
  document.getElementById('segmentoForm')?.addEventListener('submit',event=>{
    if (saving) {event.preventDefault();event.stopImmediatePropagation();document.getElementById('segmento').value=root.dataset.segmento;return;}
    if (count() && !confirm('Há alterações de produtos ainda não salvas. Trocar de segmento? As marcações continuarão pendentes neste navegador.')) {
      event.preventDefault();event.stopImmediatePropagation();const select=document.getElementById('segmento');select.value=select.dataset.carregado;
    } else leaving=true;
  },true);
  window.addEventListener('beforeunload',event=>{if (count() && !leaving) {event.preventDefault();event.returnValue='';}});
  if (confirmation && params.get('retorno')==='produtos' && !entry && (!confirmed || !transition.navegar)) {
    root.prepend(confirmation);
    try {restoreY=Number(sessionStorage.getItem(key+'-scroll'));sessionStorage.removeItem(key+'-scroll');
      if (!root.querySelector('[data-loading="1"]')) requestAnimationFrame(restorePosition);} catch (_) {}
  }
  if(confirmed) {
    const done=detailFor(transition.grupo);
    if(done?.dataset.revisado==='1') {
      done.open=false;pulse(done);
      const cat=done.dataset.tipo==='categoria'?done:done.closest('details[data-tipo="categoria"]');
      if(cat?.dataset.revisado==='1'){cat.open=false;pulse(cat);}
      const target=nextPending(done,true);
      if(transition.navegar && !count())requestAnimationFrame(()=>focusPending(target,0));
      else remember(detailFor(transition.anchor?.grupo)||target||done);
    }
  } else if(entry && !count()) {
    const context=hasShared?shared:lastLocal;
    const previous=context.segmento===root.dataset.segmento?detailFor(context.grupo):null;
    const target=nextPending(previous);
    remember(target);
    requestAnimationFrame(()=>focusPending(target,0));
    if(!target)remember(null);
  } else if(entry && count()) {
    // Memorizar o segmento carregado não equivale a concluir seus rascunhos.
    remember(detailFor(Object.values(drafts)[0]?.grupo));
  }
  requestAnimationFrame(()=>root.dataset.navegacaoPronta='1');
  persist();paint();
})();

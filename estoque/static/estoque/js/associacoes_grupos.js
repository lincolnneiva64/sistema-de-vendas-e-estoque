/* Vínculos efetivos: rascunhos locais; somente o operador decide gravar. */
(() => {
  const root = document.getElementById('gruposComerciais');
  if (!root) return;
  const key = 'associacoes-grupos-' + root.dataset.segmento;
  const draftKey = key + '-vinculos';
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
    const group=form.closest('details[data-chave]').dataset.chave;
    return Object.entries(drafts).filter(([,d]) => {
      if (group.startsWith('especificos')) return d.grupo?.startsWith('especificos');
      if (group==='desvinculados') return d.grupo===group;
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
      const button = form.querySelector('[data-salvar-vinculos]');if (button) button.disabled = !local || local>200;
      const cancel = form.querySelector('[data-cancelar-vinculos]');if (cancel) cancel.disabled = !local;
    });
    if (saving) root.querySelectorAll('[data-salvar-vinculos]').forEach(b=>b.disabled=true);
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
      if (restoreY!==null && !root.querySelector('[data-loading="1"]')) {window.scrollTo({top:restoreY,behavior:'instant'});restoreY=null;}
    }
  }
  function pendingIn(details) {
    const cats = new Set([...details.querySelectorAll('.contagem-vinculos')].map(e=>e.dataset.categoria));
    const family = details.querySelector(':scope > summary .contagem-vinculos')?.dataset.familia;
    return Object.values(drafts).some(d => d.grupo===details.dataset.chave || d.grupo?.startsWith(details.dataset.chave+'-') ||
      (cats.has(String(d.categoria)) && (!family || family===d.familia)));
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
    const summary=event.target.closest('summary');
    if (summary) {
      const details=summary.parentElement;
      if (details.matches('details[data-chave]') && details.open && pendingIn(details) &&
        !confirm('Há alterações não salvas neste grupo. Recolher sem salvar? As marcações serão mantidas pendentes.')) event.preventDefault();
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
    let node=details.querySelector(':scope > .erro-salvamento');
    if (!node) {node=document.createElement('div');node.className='erro erro-salvamento';node.setAttribute('role','alert');details.querySelector(':scope > summary').after(node);}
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
    const button=form.querySelector('[data-salvar-vinculos]');
    if (button) {button.textContent=active?'Salvando alterações...':'Salvar alterações';button.classList.toggle('salvando',active);button.setAttribute('aria-busy',String(active));}
    if (!active) paint();
  }
  async function saveGroup(form,details) {
    if (saving) return;
    let changes=inScope(form);if (!changes.length || changes.length>200) return;
    const guard=new Event('associacoes:antes-salvar',{cancelable:true});
    if (!window.dispatchEvent(guard)) return;
    let activeForm=form, controller=null, timer=null;
    processing(activeForm,true);
    const oldError=details.querySelector(':scope > .erro-salvamento');if(oldError)oldError.hidden=true;
    try {
      if (details.dataset.recarregar==='1') {
        if (!await load(details,state[details.dataset.chave]?.url || details.dataset.url,{preservar:true})) throw Error('Não foi possível conferir os dados. Tente novamente; as marcações foram preservadas.');
        activeForm=details.querySelector('.grupo-produtos-form');
        processing(activeForm,true);
        changes=inScope(activeForm);
        if (!changes.length) {
          memory.confirmacao='✓ Vínculos conferidos: as alterações deste grupo já estão salvas.';persist();leaving=true;
          location.assign(activeForm.action);return;
        }
      }
      const tokens=new Set(changes.map(([,d])=>d.baseVersion || version));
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
      if (!response.ok || !result.ok) {details.dataset.recarregar=result.recarregar?'1':'0';throw Error(result.erro || 'Não foi possível salvar. Tente novamente.');}
      const destination=new URL(result.redirect,location.href);
      if (destination.origin!==location.origin || destination.pathname!==location.pathname || typeof result.versao!=='string' || !Array.isArray(result.salvos)) throw Error('Resposta de salvamento incompleta. Confira os dados antes de tentar novamente.');
      for (const id of result.salvos) {
        if (Object.hasOwn(sent,id) && drafts[id]?.escolha===sent[id]) delete drafts[id];
      }
      Object.values(drafts).forEach(d=>{if((d.baseVersion || version)===token)d.baseVersion=result.versao;});
      version=result.versao;delete memory.enviado;
      memory.confirmacao=result.mensagem || '✓ Alterações salvas.';persist();
      try {sessionStorage.setItem(key+'-scroll',String(window.scrollY));} catch (_) {}
      confirmSaved(memory.confirmacao);leaving=true;
      location.assign(destination.href);
    } catch (error) {
      details.dataset.recarregar='1';leaving=false;
      showError(details,error.name==='AbortError'?'O servidor demorou a responder. Não foi possível confirmar o salvamento. As marcações foram preservadas; tente novamente.':
        error instanceof TypeError?'Não foi possível confirmar o salvamento. Confira a conexão e tente novamente; as marcações foram preservadas.':error.message);
      processing(activeForm,false);
    } finally {if(timer)clearTimeout(timer);}
  }
  root.addEventListener('submit',event=>{
    event.preventDefault();
    const form=event.target, details=form.closest('details[data-url]');if (!details) return;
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
  if (confirmation && new URLSearchParams(location.search).get('retorno')==='produtos') {
    root.prepend(confirmation);
    try {restoreY=Number(sessionStorage.getItem(key+'-scroll'));sessionStorage.removeItem(key+'-scroll');
      if (!root.querySelector('[data-loading="1"]')) requestAnimationFrame(()=>window.scrollTo({top:Math.max(0,restoreY||0),behavior:'instant'}));} catch (_) {}
  }
  persist();paint();
})();

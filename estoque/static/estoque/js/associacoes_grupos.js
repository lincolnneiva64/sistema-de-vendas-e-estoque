/* Organização administrativa: consultas somente ao abrir/pesquisar um grupo. */
(() => {
  const root = document.getElementById('gruposComerciais');
  if (!root) return;
  const key = 'associacoes-grupos-' + root.dataset.segmento;
  let state = {};
  let restoreY = null;
  try { state = JSON.parse(sessionStorage.getItem(key) || '{}'); } catch (_) {}
  const save = () => { try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (_) {} };
  async function load(details, url) {
    const content = details.querySelector(':scope > .conteudo-grupo');
    if (!content || details.dataset.loading === '1') return;
    details.dataset.loading = '1';content.setAttribute('aria-busy', 'true');
    content.textContent = 'Carregando produtos…';
    try {
      const target = new URL(url,location.href);
      if (target.origin!==location.origin || target.pathname!==location.pathname) throw Error('Endereço inválido');
      const response = await fetch(url, {headers: {'X-Requested-With':'XMLHttpRequest'}, credentials:'same-origin'});
      if (!response.ok) throw Error('Falha ao carregar');
      const html = await response.text();
      if (!html.includes('grupo-produtos-form')) throw Error('Sessão expirada');
      content.innerHTML = html;details.dataset.loaded = '1';
      state[details.dataset.chave] = {open:details.open,url};save();
    } catch (_) {
      content.textContent = 'Não foi possível carregar. ';
      const retry = document.createElement('button');retry.type='button';retry.className='botao';retry.textContent='Tentar novamente';
      retry.addEventListener('click',()=>load(details,url));content.append(retry);
    } finally {
      details.dataset.loading='0';content.removeAttribute('aria-busy');
      if (restoreY!==null && !root.querySelector('[data-loading="1"]')) {
        window.scrollTo({top:restoreY,behavior:'instant'});restoreY=null;
      }
    }
  }
  root.querySelectorAll('details[data-chave]').forEach(details => {
    const previous = state[details.dataset.chave];
    if (previous?.open) details.open = true;
    details.addEventListener('toggle', () => {
      const url = state[details.dataset.chave]?.url || details.dataset.url;
      state[details.dataset.chave] = {open:details.open,url};save();
      if (details.open && url && details.dataset.loaded!=='1') load(details,url);
    });
    if (details.open && details.dataset.url) load(details,previous?.url || details.dataset.url);
  });
  root.addEventListener('change', event => {
    if (!event.target.matches('[name=produto_ids]')) return;
    const form = event.target.closest('form');
    const selected = [...form.querySelectorAll('[name=produto_ids]:checked')];
    form.querySelectorAll('button[name=acao]').forEach(button => {
      button.disabled = !selected.some(c=>c.dataset[button.value]==='1');
    });
    form.querySelector('.grupo-selecionados').textContent = selected.length+' selecionados';
  });
  root.addEventListener('submit', event => {
    const form = event.target;
    const details = form.closest('details[data-url]');
    if (!details) return;
    if (form.method.toLowerCase()==='get') {
      event.preventDefault();const url = new URL(form.action,location.href);
      url.search = new URLSearchParams(new FormData(form)).toString();load(details,url.href);return;
    }
    const guard = new Event('associacoes:antes-salvar',{cancelable:true});
    if (!window.dispatchEvent(guard)) {event.preventDefault();return;}
    try { sessionStorage.setItem(key+'-scroll',String(window.scrollY)); } catch (_) {}
  });
  root.addEventListener('click', event => {
    const link = event.target.closest('.paginacao-grupo a');
    if (!link) return;
    const details = link.closest('details[data-url]');
    if (details) {event.preventDefault();load(details,link.href);}
  });
  const confirmation = document.getElementById('confirmacaoAssociacoes');
  if (confirmation && new URLSearchParams(location.search).get('retorno')==='produtos') {
    root.prepend(confirmation);
    try {
      restoreY = Number(sessionStorage.getItem(key+'-scroll'));
      sessionStorage.removeItem(key+'-scroll');
      if (!root.querySelector('[data-loading="1"]')) requestAnimationFrame(()=>window.scrollTo({top:Math.max(0,restoreY || 0),behavior:'instant'}));
    } catch (_) {}
  }
})();

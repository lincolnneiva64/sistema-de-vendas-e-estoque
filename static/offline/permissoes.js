(() => {
  const el = id => document.getElementById(id);
  const form = el('plano'), pessoa = el('funcionario'), original = pessoa.value;
  let alterado = false, enviando = false;
  pessoa.addEventListener('change', () => {
    if (enviando || (alterado && !confirm('Trocar de funcionário e descartar as alterações?'))) {
      pessoa.value = original;
      return;
    }
    alterado = false;
    el('selecao').requestSubmit();
  });
  if (!form) return;
  const pronto = form.dataset.pronto === '1', salvar = el('salvar'), status = el('status');
  const pesquisa = el('pesquisa'), resultados = el('resultados'), carteira = el('carteira');
  const selecao = el('selecao-clientes');
  let timer, consulta;
  const estado = () => JSON.stringify([...new FormData(form)].sort());
  const inicial = estado();
  function atualizar() {
    const todos = el('todos').checked;
    if (todos && !selecao.hidden) {
      clearTimeout(timer);
      consulta?.abort();
      resultados.replaceChildren();
      pesquisa.value = '';
    }
    selecao.hidden = selecao.disabled = todos;
    const autorizado = el('ativo').checked;
    el('situacao').textContent = autorizado ? 'Acesso autorizado' : 'Acesso bloqueado';
    el('situacao').classList.toggle('text-success', autorizado);
    el('situacao').classList.toggle('text-danger', !autorizado);
    el('quantidade').textContent = carteira.children.length;
    alterado = estado() !== inicial;
    salvar.disabled = !pronto || !alterado || enviando;
  }
  atualizar();
  form.addEventListener('input', atualizar);
  form.addEventListener('change', atualizar);
  carteira.onclick = event => {
    if (event.target.matches('button')) {
      event.target.closest('li').remove();
      atualizar();
    }
  };
  function adicionar(c, texto) {
    const item = document.createElement('li'), input = document.createElement('input');
    item.className = 'list-group-item d-flex align-items-center justify-content-between gap-2';
    input.type = 'hidden';
    input.name = 'clientes';
    input.value = c.id;
    const remover = document.createElement('button');
    remover.className = 'btn btn-outline-danger btn-sm';
    remover.type = 'button';
    remover.textContent = 'Remover';
    item.append(input, document.createTextNode(texto), remover);
    carteira.append(item);
    resultados.replaceChildren();
    pesquisa.value = '';
    pesquisa.focus();
    atualizar();
  }
  pesquisa.onkeydown = e => { if (e.key === 'Enter') e.preventDefault(); };
  pesquisa.oninput = () => {
    clearTimeout(timer);
    consulta?.abort();
    resultados.replaceChildren();
    const q = pesquisa.value.trim();
    if (q.length < 2) return;
    const {signal} = consulta = new AbortController();
    timer = setTimeout(async () => {
      try {
        const r = await fetch(pesquisa.dataset.url + '?q=' + encodeURIComponent(q), {signal, cache:'no-store'});
        if (!r.ok) throw Error();
        const data = await r.json();
        if (signal.aborted || enviando) return;
        const ids = new Set(new FormData(form).getAll('clientes'));
        for (const c of data.clientes) {
          if (ids.has(String(c.id))) continue;
          const b = document.createElement('button');
          const texto = [c.nome, '#' + c.id, c.bairro, c.cidade].filter(Boolean).join(' · ');
          b.type = 'button';
          b.className = 'list-group-item list-group-item-action';
          b.textContent = texto;
          b.onclick = () => adicionar(c, texto);
          resultados.append(b);
        }
        if (!resultados.children.length) resultados.textContent = 'Nenhum novo cliente encontrado.';
      } catch {
        if (!signal.aborted) resultados.textContent = 'Não foi possível consultar. Verifique a conexão e a sessão.';
      }
    }, 300);
  };
  window.addEventListener('beforeunload', e => {
    if (alterado) { e.preventDefault(); e.returnValue = true; }
  });
  form.onsubmit = async e => {
    e.preventDefault();
    if (!pronto || !alterado || enviando) return;
    enviando = true;
    pessoa.disabled = salvar.disabled = true;
    form.inert = true;
    salvar.setAttribute('aria-busy','true');
    salvar.innerHTML = '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span> Salvando…';
    status.textContent = '';
    status.className = 'me-auto text-danger';
    const dados = new FormData(form);
    try {
      const r = await fetch(form.action, {method:'POST', body:dados, signal:AbortSignal.timeout(20000)});
      const data = await r.json();
      if (!r.ok || String(data.funcionario) !== original || !data.revisao) {
        status.textContent = data.erro || 'Gravação não confirmada. Confira a ficha antes de repetir.';
        return;
      }
      alterado = false;
      salvar.textContent = 'Salvo';
      status.className = 'me-auto text-success fw-bold';
      status.textContent = 'Alterações salvas. O acesso operacional continua desativado.';
      setTimeout(() => location.replace(location.href), 1200);
    } catch {
      status.textContent = 'Gravação não confirmada. Confira a ficha antes de repetir.';
    } finally {
      salvar.removeAttribute('aria-busy');
      if (alterado) {
        form.inert = false;
        enviando = pessoa.disabled = false;
        salvar.textContent = 'Salvar alterações';
        atualizar();
      }
    }
  };
})();

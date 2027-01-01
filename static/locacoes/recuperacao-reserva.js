(() => {
  'use strict';
  const id = name => document.getElementById(name);
  const {ambito, alvo, versao} = JSON.parse(id('protecao-reserva').textContent);
  const salvar = id('salvar-reserva'), form = salvar.form, rotulo = salvar.textContent.trim();
  const aviso = id('estado-reserva'), verificar = id('verificar-reserva');
  const repetir = id('repetir-reserva'), encerrar = id('encerrar-reserva'), cancelar = id('cancelar-reserva');
  const slot = ambito + ':' + alvo;
  const bytes = texto => new TextEncoder().encode(texto);
  let db, chave, revisao, tentativa, ocupado = false, alterado = false, pronto = false;
  let versaoOriginal = versao, fila = Promise.resolve(), escritas = 0, falhou = false;
  let concluido = false, timer, atraso = 3000;
  const csrfAtual = () => document.cookie.split('; ').find(c => c.startsWith('csrftoken='));
  const csrfInicial = csrfAtual();
  let verificacao = 0, bloqueado = false;
  const requisicoes = new Set();
  let exclusao;

  function bloquearConta() {
    if (bloqueado) return;
    bloqueado = true;
    pronto = false;
    chave = tentativa = null;
    clearTimeout(timer);
    for (const req of requisicoes) req.abort();
    if (exclusao) {
      try { exclusao.abort(); } catch { /* transação já concluída */ }
    }
    form.dataset.enviando = '1';
    form.inert = true;
    form.style.visibility = 'hidden';
    form.dispatchEvent(new Event('reserva:bloquear'));
    // reset() sozinho restauraria os dados originais de uma edição.
    for (const campo of form.querySelectorAll('input, textarea, select')) {
      if (campo.tagName === 'SELECT') campo.replaceChildren();
      else {
        campo.defaultValue = campo.value = '';
        if (campo.type === 'checkbox' || campo.type === 'radio')
          campo.defaultChecked = campo.checked = false;
      }
    }
    id('erros-reserva').replaceChildren();
    id('quadroDisponibilidadeInicial')?.remove();
    id('bloqueiosMaterialLista')?.replaceChildren();
    salvar.disabled = true;
    verificar.hidden = repetir.hidden = encerrar.hidden = true;
    aviso.className = '';
    informar('Sessão expirada ou conta alterada. Entre com a conta original e reabra a página. Rascunho preservado.');
  }

  function contaValida() {
    if (!bloqueado && csrfAtual() !== csrfInicial) bloquearConta();
    return !bloqueado;
  }
  window.cookieStore?.addEventListener('change', contaValida);
  window.addEventListener('focus', contaValida);
  form.addEventListener('reserva:sessao-invalida', bloquearConta);

  function informar(texto) {
    aviso.textContent = texto;
    if (texto) aviso.scrollIntoView({block:'nearest'});
  }

  function controles() {
    if (bloqueado) return;
    form.inert = !pronto || ocupado || !!tentativa || concluido;
    salvar.disabled = form.inert || !alterado;
    salvar.textContent = ocupado ? 'Salvando...' : concluido ? 'Reserva salva' : rotulo;
    salvar.setAttribute('aria-busy', String(ocupado));
    verificar.hidden = !tentativa || ocupado || concluido;
    encerrar.hidden = verificar.hidden || !!tentativa?.encerrar;
    repetir.hidden = true;
    if (tentativa || ocupado || concluido) form.dataset.enviando = '1';
    else delete form.dataset.enviando;
  }

  async function pedir(acao, dados = {}) {
    if (!contaValida()) throw Error();
    const controller = new AbortController();
    requisicoes.add(controller);
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const r = await fetch(location.pathname, {
        method:'POST', cache:'no-store', redirect:'error', signal:controller.signal,
        headers:{'X-Reserva':acao, 'X-CSRFToken':form.elements.csrfmiddlewaretoken.value},
        body:new URLSearchParams({ambito, ...dados})
      });
      if (r.status === 401 || r.status === 403) bloquearConta();
      if (!r.ok || !r.headers.get('content-type')?.includes('application/json')) throw Error();
      const d = await r.json();
      if (!contaValida() || !d?.ambito) throw Error();
      if (d.ambito !== ambito) { bloquearConta(); throw Error(); }
      if (!['chave','identidade'].includes(acao) && (d.alvo !== alvo ||
          ['hash','uuid','dispositivo'].some(k => dados[k] !== d[k]))) throw Error();
      return d;
    } finally { clearTimeout(timeout); requisicoes.delete(controller); }
  }

  async function importarChave() {
    const {chave:k} = await pedir('chave');
    const material = Uint8Array.from(atob(k), c => c.charCodeAt(0));
    try {
      const importada = await crypto.subtle.importKey('raw', material,
        'AES-GCM', false, ['encrypt','decrypt']);
      if (contaValida()) chave = importada;
    } finally { material.fill(0); }
  }

  async function abrir() {
    await importarChave();
    if (!contaValida()) return;
    db = await new Promise((resolve,reject) => {
      const req = indexedDB.open('locacoes-reservas-v1', 1);
      req.onupgradeneeded = () => req.result.createObjectStore('dados');
      req.onsuccess = () => resolve(req.result);
      req.onerror = req.onblocked = reject;
    });
    const registro = await new Promise((resolve,reject) => {
      const req = db.transaction('dados').objectStore('dados').get(slot);
      req.onsuccess = () => resolve(req.result);
      req.onerror = reject;
    });
    if (!contaValida() || !registro) return;
    revisao = registro.revisao;
    const bruto = await crypto.subtle.decrypt(parametros(registro.iv), chave, registro.cifra);
    if (!contaValida()) return;
    const dados = JSON.parse(new TextDecoder().decode(bruto));
    versaoOriginal = dados.versao;
    tentativa = dados.tentativa;
    alterado = true;
    for (const [nome,valor] of Object.entries(dados.campos)) {
      const campo = form.elements.namedItem(nome);
      if (!campo) throw Error();
      if (campo.tagName === 'SELECT' && valor && !Array.from(campo.options).some(o => o.value === valor)) {
        const anterior = new Option('Indisponível — selecione novamente', valor);
        campo.add(anterior);
        campo.setCustomValidity('Selecione uma opção disponível.');
        campo.addEventListener('change', () => {
          anterior.remove();
          campo.setCustomValidity('');
        }, {once:true});
      }
      if (campo.type === 'checkbox') campo.checked = valor !== null;
      else campo.value = valor;
      if (valor !== null && campo.value !== valor) throw Error();
    }
    form.dispatchEvent(new CustomEvent('reserva:restaurar',{detail:dados.auto}));
  }

  function parametros(iv) {
    return {name:'AES-GCM', iv, additionalData:bytes(slot)};
  }

  // Conferir a revisão dentro da mesma transação impede uma aba antiga de apagar outra.
  async function escrever(registro) {
    if (!registro && bloqueado) return false;
    await new Promise((resolve,reject) => {
      const tx = db.transaction('dados','readwrite',{durability:'strict'});
      if (!registro) exclusao = tx;
      const store = tx.objectStore('dados'), req = store.get(slot);
      req.onsuccess = () => {
        if (req.result?.revisao !== revisao) return tx.abort();
        if (registro) store.put(registro, slot);
        else store.delete(slot);
      };
      tx.oncomplete = resolve;
      tx.onabort = reject;
    }).finally(() => { exclusao = null; });
    revisao = registro?.revisao;
    return true;
  }

  function campos() {
    const valores = Object.fromEntries(new FormData(form));
    delete valores.csrfmiddlewaretoken;
    for (const campo of form.querySelectorAll('input[type=checkbox][name]:not(:checked)'))
      valores[campo.name] = null;
    return valores;
  }

  function cifrar() {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const conteudo = bytes(JSON.stringify({campos:campos(), versao:versaoOriginal,
      tentativa, auto:form.dadosAutomaticos()}));
    return crypto.subtle.encrypt(parametros(iv), chave, conteudo)
      .then(cifra => ({iv,cifra,revisao:crypto.randomUUID()}), () => null);
  }

  function persistir(remover = false) {
    if (!contaValida()) return Promise.resolve(false);
    // A fila só precisa da cifra. Pode terminar as escritas mesmo após liberar a chave.
    const captura = remover ? null : cifrar();
    escritas++;
    fila = fila.then(async () => {
      const registro = await captura;
      if (!remover && !registro) throw Error();
      return escrever(registro);
    }).then(ok => {
      falhou = false;
      return ok && !bloqueado;
    }, () => {
      falhou = true;
      if (!bloqueado) informar('Não foi possível proteger os dados. Confira outras abas e o armazenamento. Não feche esta página.');
      return false;
    }).finally(() => escritas--);
    return fila;
  }

  function alteracao(e) {
    if (!pronto || form.inert || (e.type === 'reserva:auto' && !alterado)) return;
    alterado = true;
    controles();
    persistir();
  }

  function consultarDepois() {
    clearTimeout(timer);
    timer = setTimeout(() => executar('consultar'), atraso);
    atraso = Math.min(60000, atraso * 2);
  }

  async function executar(acao) {
    if (bloqueado || ocupado || concluido || !pronto || (!tentativa && acao !== 'nova')) return;
    clearTimeout(timer);
    ocupado = true;
    controles();
    informar('');
    try {
      if (acao === 'nova') {
        const valores = campos();
        for (const k in valores) if (valores[k] === null) delete valores[k];
        if ('sinal_valor' in valores) valores.sinal_valor = form.normalizarSinal();
        const comando = JSON.stringify({campos:valores,versao:versaoOriginal,criado:Date.now()});
        const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes(comando))),
          v => v.toString(16).padStart(2,'0')).join('');
        if (!contaValida()) return;
        tentativa = {uuid:crypto.randomUUID(), dispositivo:crypto.randomUUID(), hash, comando};
        if (!await persistir()) { tentativa = null; return; }
      }
      if (acao === 'encerrar') {
        tentativa.encerrar = true;
        if (!await persistir()) return;
      }
      const {uuid, dispositivo, hash, comando} = tentativa;
      const dados = {uuid,dispositivo,hash};
      let r = acao === 'nova' ? await pedir('gravar',{...dados,comando}) :
        await pedir(tentativa.encerrar ? 'encerrar' : 'consultar',dados);
      if (r.estado === 'incerta' && acao === 'repetir' && !tentativa.encerrar && r.autorizacao)
        r = await pedir('gravar',{...dados,comando,autorizacao:r.autorizacao});
      if (!pronto || bloqueado) return;
      if (r.estado === 'confirmada' && r.reserva > 0 && (!alvo || alvo === r.reserva) && r.destino) {
        concluido = true;
        if (!await persistir(true)) {
          if (bloqueado) return;
          informar('Reserva confirmada. Não repita o envio. Reabra a página para conferir o rascunho.');
          return;
        }
        aviso.className = 'confirmada';
        informar('Reserva #' + r.reserva + ' salva com sucesso.');
        timer = setTimeout(() => { if (contaValida()) location.replace(r.destino); }, 1100);
      } else if (['recusada','encerrada'].includes(r.estado)) {
        tentativa = null;
        delete form.dataset.enviando;
        form.dispatchEvent(new Event('reserva:recalcular'));
        if (!await persistir()) return;
        informar(r.estado === 'encerrada' ? 'Envio interrompido. Revise os dados.' :
          'LOCAÇÃO NÃO GRAVADA — corrija os campos indicados.');
        const painel = id('erros-reserva'), lista = painel.querySelector('ul');
        if (r.erros && lista) {
          lista.replaceChildren();
          for (const [nome,erros] of Object.entries(r.erros)) {
            const item = document.createElement('li'), campo = form.elements.namedItem(nome);
            if (campo) {
              campo.setAttribute('aria-invalid','true');
              const link = document.createElement('a');
              link.href = '#' + campo.id;
              link.textContent = campo.labels?.[0]?.textContent || campo.parentElement?.querySelector('label')?.textContent || nome;
              item.append(link, ': ');
            }
            item.append(erros.join(' '));
            lista.append(item);
          }
          painel.hidden = false;
          requestAnimationFrame(() => {
            const primeiro = form.querySelector('[aria-invalid=true]:not([type=hidden])');
            (primeiro || painel).focus();
          });
        }
      } else if (r.estado === 'incerta') {
        informar('Gravação não confirmada. Confira datas, valores e cliente antes de confirmar nova tentativa.');
        consultarDepois();
        ocupado = false;
        controles();
        repetir.hidden = !!tentativa.encerrar;
        return;
      } else throw Error();
    } catch {
      if (bloqueado) return;
      informar('Gravação não confirmada. Confira a conexão e a sessão da conta original. Não abra outra reserva para repetir o envio.');
      if (tentativa) consultarDepois();
    } finally {
      if (ocupado && !bloqueado) { ocupado = false; controles(); }
    }
  }

  form.addEventListener('submit', e => {
    e.preventDefault();
    if (form.inert || !alterado) return;
    if (form.dataset.resumo !== 'ok') {
      informar('Verifique a conexão e aguarde o cálculo do total antes de salvar.');
      form.dispatchEvent(new Event('reserva:recalcular'));
      return;
    }
    id('erros-reserva').hidden = true;
    form.querySelectorAll('[aria-invalid]').forEach(c => c.removeAttribute('aria-invalid'));
    executar('nova');
  });
  for (const tipo of ['input','change','reserva:auto']) form.addEventListener(tipo,alteracao);
  verificar.onclick = () => executar('consultar');
  repetir.onclick = () => executar('repetir');
  encerrar.onclick = () => executar('encerrar');
  cancelar.addEventListener('click', async event => {
    event.preventDefault();
    if (bloqueado || !pronto || form.inert || ocupado || tentativa || concluido) return;
    if (alterado && !confirm('Deseja cancelar e descartar os dados preenchidos?')) return;
    // Só descarta o rascunho desta tela, respeitando a fila e a revisão da aba.
    form.inert = true;
    if (alterado && !await persistir(true)) {
      controles();
      return;
    }
    const anterior = document.referrer && new URL(document.referrer);
    if (history.length > 1 && anterior.origin === location.origin && anterior.pathname !== location.pathname)
      history.back();
    else location.replace(cancelar.href);
  });
  window.addEventListener('online', revalidarConta);
  window.addEventListener('beforeunload', e => {
    if (escritas || falhou) { e.preventDefault(); e.returnValue = ''; }
  });
  window.addEventListener('pagehide', bloquearConta);
  window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
  async function revalidarConta() {
    if (!contaValida() || !pronto || concluido || document.hidden) return;
    const atual = ++verificacao;
    try {
      await pedir('identidade');
      if (atual !== verificacao || document.hidden || !pronto || bloqueado) return;
      if (tentativa) executar('consultar');
    } catch {
      // Falha de rede não é logout. O envio continua exigindo sessão e CSRF.
      if (tentativa && !bloqueado && pronto) consultarDepois();
    }
  }
  document.addEventListener('visibilitychange', revalidarConta);
  abrir().then(() => {
    if (!contaValida()) return;
    pronto = true;
    controles();
    aviso.textContent = alterado ? 'Rascunho recuperado. Confira os dados antes de salvar.' : '';
    if (tentativa) executar('consultar');
    else if (!alterado) form.querySelector('[autofocus]')?.focus();
  }).catch(() => {
    if (!bloqueado) informar('Não foi possível abrir o formulário protegido. Confira a conexão, a conta e o armazenamento e recarregue a página.');
  });
})();

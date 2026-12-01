/* Load the report and each customer's open accounts on first expansion. */
(() => {
  'use strict';
  const secao = document.getElementById('desempenho-localidades');
  if (!secao) return;
  const corpo = secao.querySelector('[data-localidades-corpo]');
  const status = corpo.querySelector('[data-localidades-status]');
  const repetir = corpo.querySelector('[data-localidades-repetir]');
  const prefixoRetorno = '#desempenho-localidades?';
  let carregado = false, carregando = false;
  let localidadeSelecionada = null;
  function atualizarClientes(bloco) {
    const filtro = bloco.querySelector('[data-clientes-filtro]').value;
    const ordem = bloco.querySelector('[data-clientes-ordem]').value;
    const lista = bloco.querySelector('tbody');
    const clientes = [...lista.querySelectorAll('[data-cliente-localidade]')];
    const numero = (item, campo) => Number(item.getAttribute('data-' + campo)) || 0;
    const nome = (a, b) => a.dataset.nome.localeCompare(b.dataset.nome, 'pt-BR');
    clientes.sort((a, b) => {
      if (ordem === 'nome') return nome(a, b);
      if (ordem === 'queda') return numero(b, 'queda') - numero(a, 'queda') || nome(a, b);
      if (ordem === 'atraso') return numero(b, 'atraso') - numero(a, 'atraso') || nome(a, b);
      return numero(b, 'alerta') - numero(a, 'alerta') || numero(b, 'atraso') - numero(a, 'atraso') || numero(b, 'queda') - numero(a, 'queda') || nome(a, b);
    });
    let visiveis = 0;
    const fragmento = document.createDocumentFragment();
    clientes.forEach(cliente => {
      const mostrar = filtro === 'todos' ||
        (filtro === 'alertas' && numero(cliente, 'alerta') > 0) ||
        (filtro === 'vencidos' && numero(cliente, 'vencido') > 0) ||
        (filtro === '10_20' && numero(cliente, 'faixa-10-20') > 0) ||
        (filtro === 'mais_20' && numero(cliente, 'mais-20') > 0) ||
        (['apenas_anterior', 'reduziram'].includes(filtro) && cliente.dataset.comercial === filtro);
      cliente.hidden = !mostrar;
      visiveis += Number(mostrar);
      fragmento.append(cliente);
    });
    lista.append(fragmento);
    bloco.querySelector('[data-clientes-contagem]').textContent = `${visiveis} de ${clientes.length} clientes. O filtro não altera os totais da localidade.`;
    bloco.querySelector('[data-clientes-vazio]').hidden = visiveis > 0;
  }
  async function consultarTrecho(url, seletor) {
    const resposta = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
    if (!resposta.ok || resposta.redirected) throw Error('Consulta indisponível');
    const documento = new DOMParser().parseFromString(await resposta.text(), 'text/html');
    const conteudo = documento.querySelector(seletor);
    if (!conteudo) throw Error('Conteúdo indisponível');
    return conteudo;
  }
  async function carregarDividas(detalhe) {
    if (detalhe.dataset.carregado || detalhe.hasAttribute('aria-busy')) return;
    const painel = detalhe.querySelector('[data-localidades-dividas-corpo]');
    const aviso = painel.querySelector('[role="status"]');
    const tentar = painel.querySelector('[data-localidades-dividas-repetir]');
    aviso.textContent = 'Consultando dívidas…';
    tentar.hidden = true;
    detalhe.setAttribute('aria-busy', 'true');
    try {
      const conteudo = await consultarTrecho(detalhe.dataset.localidadesDividasUrl, '[data-localidades-dividas-conteudo]');
      painel.replaceChildren(conteudo);
      detalhe.dataset.carregado = 'true';
    } catch (_) {
      aviso.textContent = 'Não foi possível consultar as dívidas.';
      tentar.hidden = false;
    } finally {
      detalhe.removeAttribute('aria-busy');
    }
  }
  function prepararRecebimento(link, origem = link, reabrirCobranca = false) {
    const destino = new URL(link.href);
    const retorno = new URL(window.location.href);
    const consulta = new URL(secao.dataset.localidadesUrl, retorno);
    const camposPeriodo = ['periodo', 'data_inicial', 'data_final'];
    retorno.pathname = consulta.pathname;
    retorno.searchParams.delete('secao');
    consulta.searchParams.delete('secao');
    for (const nome of new Set(consulta.searchParams.keys())) {
      if (camposPeriodo.includes(nome) || !retorno.searchParams.has(nome)) {
        retorno.searchParams.delete(nome);
        for (const valor of consulta.searchParams.getAll(nome)) retorno.searchParams.append(nome, valor);
      }
    }

    const bloco = origem.closest('[data-localidade-clientes]');
    const bairro = bloco.closest('.localidades-detalhe').previousElementSibling;
    const estado = new URLSearchParams({
      cliente: origem.closest('[data-cliente-localidade]').dataset.clienteLocalidade,
      filtro: bloco.querySelector('[data-clientes-filtro]').value,
      ordem: bloco.querySelector('[data-clientes-ordem]').value,
      dividas: '1',
      cidade: bloco.closest('[data-localidades-cidade]')?.id || '',
      bairro: bairro.id,
      rolagem: String(Math.round(window.scrollY)),
      rolagem_dividas: String(Math.round(origem.closest('[data-localidades-dividas-url]').querySelector('[data-localidades-dividas-corpo]').scrollTop)),
    });
    if (reabrirCobranca) estado.set('cobranca', '1');
    retorno.hash = prefixoRetorno + estado;
    destino.searchParams.set('next', retorno.pathname + retorno.search + retorno.hash);
    link.href = destino.href;
  }
  function definirLocalidade(botao, linha, abrir) {
    if (abrir) abrirCidade(linha);
    botao.setAttribute('aria-expanded', String(abrir));
    botao.querySelector('[data-localidade-seta]').textContent = abrir ? '▾' : '▸';
    linha.hidden = !abrir;
  }
  function abrirCidade(elemento) {
    const cidade = elemento.closest('[data-localidades-cidade]');
    if (cidade) cidade.open = true;
  }
  function alternarDestaque(linha) {
    const novaSelecao = linha === localidadeSelecionada ? null : linha;
    localidadeSelecionada?.classList.remove('localidades-selecionada');
    localidadeSelecionada = novaSelecao;
    localidadeSelecionada?.classList.add('localidades-selecionada');
    corpo.querySelectorAll('[data-localidade-destaque]').forEach(cartao => {
      cartao.setAttribute('aria-pressed', String(cartao.getAttribute('aria-controls') === localidadeSelecionada?.id));
    });
    return localidadeSelecionada;
  }
  async function restaurarRetorno() {
    if (!window.location.hash.startsWith(prefixoRetorno)) return;
    const estado = new URLSearchParams(window.location.hash.slice(prefixoRetorno.length));
    const clienteId = estado.get('cliente');
    if (!/^[1-9]\d{0,18}$/.test(clienteId)) return;
    const cliente = document.getElementById('localidades-cliente-' + clienteId);
    if (!cliente || !corpo.contains(cliente)) {
      secao.scrollIntoView({block: 'start'});
      return;
    }
    const bloco = cliente.closest('[data-localidade-clientes]');
    const linha = bloco.closest('.localidades-detalhe');
    const resumo = linha.previousElementSibling;
    definirLocalidade(resumo.querySelector('[data-localidade-abrir]'), linha, true);
    alternarDestaque(resumo);

    const filtro = bloco.querySelector('[data-clientes-filtro]');
    const ordem = bloco.querySelector('[data-clientes-ordem]');
    for (const [controle, valor] of [[filtro, estado.get('filtro')], [ordem, estado.get('ordem')]]) {
      if ([...controle.options].some(opcao => opcao.value === valor)) controle.value = valor;
    }
    atualizarClientes(bloco);
    const semMovimento = cliente.closest('[data-clientes-sem-movimento]');
    if (semMovimento) semMovimento.open = true;
    if (!semMovimento && cliente.hidden) {
      filtro.value = 'todos';
      atualizarClientes(bloco);
    }

    const detalhe = cliente.querySelector('[data-localidades-dividas-url]');
    if (detalhe && estado.get('dividas') === '1') {
      detalhe.open = true;
      await carregarDividas(detalhe);
      const rolagemDividas = estado.get('rolagem_dividas');
      if (rolagemDividas !== null && /^\d{1,7}$/.test(rolagemDividas)) {
        detalhe.querySelector('[data-localidades-dividas-corpo]').scrollTop = Number(rolagemDividas);
      }
    }
    const foco = detalhe?.querySelector('summary') || cliente;
    foco.focus({preventScroll: true});
    const rolagem = estado.get('rolagem');
    if (rolagem !== null && /^\d{1,7}$/.test(rolagem)) {
      requestAnimationFrame(() => window.scrollTo({top: Number(rolagem), behavior: 'instant'}));
    } else {
      foco.scrollIntoView({block: 'center'});
    }
    if (estado.get('cobranca') === '1' && detalhe) {
      const cobrar = detalhe.querySelector('[data-localidades-cobranca-url]');
      if (cobrar) {
        cobrar.focus({preventScroll:true});
        await abrirCobranca(cobrar);
      }
    }
  }
  async function abrirCobranca(cobrar) {
    const aviso = cobrar.closest('[data-localidades-dividas-url]').querySelector('[data-localidades-cobranca-status]');
    if (cobrar.disabled) return;
    cobrar.disabled = true;
    aviso.textContent = 'Consultando contas atuais…';
    try {
      const resposta = await fetch(cobrar.dataset.localidadesCobrancaUrl, {credentials:'same-origin', cache:'no-store'});
      if (!resposta.ok || resposta.redirected) throw Error('Consulta indisponível');
      const cliente = await resposta.json();
      aviso.textContent = '';
      window.CobrancaCliente.abrir(cliente, {
        prepararCadastro: link => prepararRecebimento(link, cobrar, true),
      });
      window.CopiaCobrancaLocalidades?.preparar(cliente);
    } catch (_) {
      aviso.textContent = 'Não foi possível consultar a cobrança. Tente novamente.';
    } finally {
      cobrar.disabled = false;
    }
  }
  async function atualizarAposVencimento(retorno) {
    // Only geographical/financial data changes; keep the rest of the report.
    const estado = new URLSearchParams(new URL(retorno).hash.slice(prefixoRetorno.length));
    const clienteId = estado.get('cliente');
    const original = document.getElementById('localidades-cliente-' + clienteId)?.querySelector('[data-localidades-dividas-url]');
    const [conteudo, dividas] = await Promise.all([
      consultarTrecho(secao.dataset.localidadesUrl, '[data-localidades-conteudo]'),
      original ? consultarTrecho(original.dataset.localidadesDividasUrl, '[data-localidades-dividas-conteudo]') : null,
    ]);
    const atualizado = conteudo.querySelector('[data-cliente-localidade="' + clienteId + '"] [data-localidades-dividas-url]');
    if (atualizado && dividas) {
      atualizado.querySelector('[data-localidades-dividas-corpo]').replaceChildren(dividas);
      atualizado.dataset.carregado = 'true';
    }
    corpo.replaceChildren(conteudo);
    corpo.querySelectorAll('[data-localidade-clientes]').forEach(atualizarClientes);
    await restaurarRetorno();
  }
  async function carregar() {
    if (carregado || carregando) return;
    carregando = true;
    status.textContent = 'Consultando localidades…';
    repetir.hidden = true;
    corpo.setAttribute('aria-busy', 'true');
    try {
      const conteudo = await consultarTrecho(secao.dataset.localidadesUrl, '[data-localidades-conteudo]');
      corpo.replaceChildren(conteudo);
      corpo.querySelectorAll('[data-localidade-clientes]').forEach(atualizarClientes);
      await restaurarRetorno();
      carregado = true;
    } catch (_) {
      status.textContent = 'Não foi possível consultar as localidades. Confira sua conexão e sua sessão e tente novamente.';
      repetir.hidden = false;
    } finally {
      carregando = false;
      corpo.removeAttribute('aria-busy');
    }
  }
  secao.addEventListener('toggle', () => { if (secao.open) carregar(); });
  corpo.addEventListener('toggle', event => {
    const detalhe = event.target;
    if (!detalhe.matches('[data-localidades-dividas-url]')) return;
    const nome = detalhe.closest('[data-cliente-localidade]').querySelector('[data-localidades-cliente-abrir]');
    nome.setAttribute('aria-expanded', String(detalhe.open));
    if (detalhe.open) {
      prepararRecebimento(detalhe.querySelector('[data-localidades-receber]'));
      carregarDividas(detalhe);
    }
  }, true);
  repetir.addEventListener('click', carregar);
  corpo.addEventListener('change', event => {
    if (event.target.matches('[data-clientes-filtro], [data-clientes-ordem]')) {
      atualizarClientes(event.target.closest('[data-localidade-clientes]'));
    }
  });
  corpo.addEventListener('click', event => {
    const cobrar = event.target.closest('[data-localidades-cobranca-url]');
    if (cobrar) {
      abrirCobranca(cobrar);
      return;
    }
    const receber = event.target.closest('[data-localidades-receber], [data-localidades-origem], [data-localidades-vencimento]');
    if (receber) {
      prepararRecebimento(receber);
      if (receber.matches('[data-localidades-vencimento]') && event.button === 0 &&
          !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey &&
          window.LocalidadesVencimento?.abrir(receber, atualizarAposVencimento)) event.preventDefault();
      return;
    }
    const botaoNome = event.target.closest('[data-localidades-cliente-abrir]');
    if (botaoNome) {
      const detalhe = document.getElementById(botaoNome.getAttribute('aria-controls'));
      if (detalhe && corpo.contains(detalhe)) detalhe.open = !detalhe.open;
      return;
    }
    const cartao = event.target.closest('[data-localidade-destaque]');
    if (cartao) {
      const resumo = document.getElementById(cartao.getAttribute('aria-controls'));
      if (resumo && corpo.contains(resumo) && alternarDestaque(resumo)) {
        const botao = resumo.querySelector('[data-localidade-abrir]');
        definirLocalidade(botao, document.getElementById(botao.getAttribute('aria-controls')), true);
        resumo.focus({preventScroll: true});
        resumo.scrollIntoView({block: 'start'});
      }
      return;
    }
    if (event.target.closest('[data-localidades-dividas-repetir]')) {
      carregarDividas(event.target.closest('[data-localidades-dividas-url]'));
      return;
    }
    const acionador = event.target.closest('[data-localidade-abrir], [data-localidade-pendente]');
    if (!acionador) {
      const resumo = event.target.closest('[data-localidade-resumo]');
      if (resumo) alternarDestaque(resumo);
      return;
    }
    const linha = document.getElementById(acionador.getAttribute('aria-controls'));
    if (!linha || !corpo.contains(linha)) return;

    const pendente = acionador.hasAttribute('data-localidade-pendente');
    const resumo = linha.previousElementSibling;
    const botao = pendente ? resumo.querySelector('[data-localidade-abrir]') : acionador;
    if (!pendente && resumo === localidadeSelecionada) {
      alternarDestaque(resumo);
      return;
    }
    const abrir = pendente || localidadeSelecionada !== null || botao.getAttribute('aria-expanded') !== 'true';
    if (!pendente && abrir) alternarDestaque(resumo);
    definirLocalidade(botao, linha, abrir);
    if (pendente) {
      const bloco = linha.querySelector('[data-localidade-clientes]');
      const filtro = bloco.querySelector('[data-clientes-filtro]');
      filtro.value = 'todos';
      atualizarClientes(bloco);
      botao.focus();
    }
  });
  if (window.location.hash.startsWith(prefixoRetorno)) {
    secao.open = true;
    carregar();
  }
})();

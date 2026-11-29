/* One read-only request on first expansion; no customer/sale writes or global handlers. */
(() => {
  'use strict';
  const secao = document.getElementById('desempenho-localidades');
  if (!secao) return;
  const corpo = secao.querySelector('[data-localidades-corpo]');
  const status = corpo.querySelector('[data-localidades-status]');
  const repetir = corpo.querySelector('[data-localidades-repetir]');
  let carregado = false, carregando = false;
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
  async function carregar() {
    if (carregado || carregando) return;
    carregando = true;
    status.textContent = 'Consultando localidades…';
    repetir.hidden = true;
    corpo.setAttribute('aria-busy', 'true');
    try {
      const resposta = await fetch(secao.dataset.localidadesUrl, {credentials: 'same-origin', cache: 'no-store'});
      if (!resposta.ok || resposta.redirected) throw Error('Consulta indisponível');
      const documento = new DOMParser().parseFromString(await resposta.text(), 'text/html');
      const conteudo = documento.querySelector('[data-localidades-conteudo]');
      if (!conteudo) throw Error('Conteúdo indisponível');
      corpo.replaceChildren(conteudo);
      corpo.querySelectorAll('[data-localidade-clientes]').forEach(atualizarClientes);
      corpo.querySelectorAll('.localidades-atalhos a:last-child').forEach(link => {
        const destino = new URL(link.href);
        const retorno = new URL(window.location.href);
        retorno.hash = 'desempenho-localidades';
        destino.searchParams.set('next', retorno.pathname + retorno.search + retorno.hash);
        link.href = destino.href;
      });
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
  repetir.addEventListener('click', carregar);
  corpo.addEventListener('change', event => {
    if (event.target.matches('[data-clientes-filtro], [data-clientes-ordem]')) {
      atualizarClientes(event.target.closest('[data-localidade-clientes]'));
    }
  });
  corpo.addEventListener('click', event => {
    const botao = event.target.closest('[data-localidade-abrir]');
    if (!botao) return;
    const linha = document.getElementById(botao.getAttribute('aria-controls'));
    if (!linha || !corpo.contains(linha)) return;
    const abrir = botao.getAttribute('aria-expanded') !== 'true';
    botao.setAttribute('aria-expanded', String(abrir));
    botao.querySelector('[data-localidade-seta]').textContent = abrir ? '▾' : '▸';
    linha.hidden = !abrir;
  });
})();

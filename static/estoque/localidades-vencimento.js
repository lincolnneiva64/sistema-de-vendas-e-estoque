/* Keep the report in memory; reuse the same protected date form and POST. */
(() => {
  'use strict';
  if (!window.HTMLDialogElement) return;
  let atual = null;
  function mensagem(texto) {
    atual.aviso.textContent = texto;
  }
  function encerrar() {
    if (!atual) return;
    const anterior = atual;
    atual = null;
    anterior.abort.abort();
    anterior.dialog.close();
    anterior.dialog.remove();
    document.body.style.overflow = anterior.overflow;
    if (anterior.origem.isConnected) anterior.origem.focus({preventScroll: true});
    window.scrollTo({top: anterior.rolagem, behavior: 'instant'});
  }
  function voltar() {
    if (!atual || atual.ocupado) return;
    if (atual.salvo && !atual.atualizado) {location.assign(atual.retorno);return;}
    if (history.state?.localidadesVencimento === atual.id) history.back();
    else encerrar();
  }
  window.addEventListener('popstate', () => {
    if (atual && history.state?.localidadesVencimento !== atual.id) {
      if (atual.ocupado) {
        // Do not leave a confirmed save with a stale report after browser Back.
        history.pushState({...history.state, localidadesVencimento: atual.id}, '', atual.retorno);
      } else if (atual.salvo && !atual.atualizado) location.replace(atual.retorno);
      else encerrar();
    }
  });
  function formulario(html) {
    const documento = new DOMParser().parseFromString(html, 'text/html');
    const secao = documento.querySelector('.relatorio-vencimento');
    if (!secao || !secao.querySelector('[name=confirmacao]')) throw Error('Formulário indisponível');
    atual.conteudo.replaceChildren(secao);
    secao.querySelector('h1').id = 'localidades-vencimento-titulo';
    atual.dialog.setAttribute('aria-labelledby', 'localidades-vencimento-titulo');
    secao.querySelector('[name=data_vencimento]').focus({preventScroll: true});
  }
  async function atualizar() {
    try {
      mensagem('Vencimento salvo. Atualizando o relatório…');
      await atual.atualizar(atual.retorno);
      atual.atualizado = true;
      atual.ocupado = false;
      voltar();
    } catch (_) {
      atual.ocupado = false;
      mensagem('Vencimento salvo. Não foi possível atualizar o relatório. Tente atualizar novamente.');
      atual.conteudo.replaceChildren();
      const repetir = document.createElement('button');
      repetir.type = 'button';repetir.textContent = 'Atualizar relatório';
      repetir.setAttribute('data-vencimento-atualizar', '');
      repetir.addEventListener('click', () => { atual.ocupado = true; repetir.disabled = true; atualizar(); });
      atual.conteudo.append(repetir);
      const recarregar = document.createElement('a');
      recarregar.href = atual.retorno;recarregar.textContent = 'Reabrir relatório';
      atual.conteudo.append(recarregar);
    }
  }
  window.LocalidadesVencimento = {
    abrir(link, atualizarRelatorio) {
      if (atual) return true;
      const destino = new URL(link.href);
      if (destino.origin !== location.origin) return false;
      const retorno = new URL(destino.searchParams.get('next') || location.href, location.href);
      if (retorno.origin !== location.origin || retorno.pathname !== location.pathname) return false;
      const dialog = document.createElement('dialog');
      dialog.className = 'localidades-vencimento-dialog';
      dialog.setAttribute('aria-label', 'Corrigir vencimento');
      const aviso = document.createElement('p');aviso.setAttribute('role', 'status');
      aviso.setAttribute('aria-live', 'polite');
      const conteudo = document.createElement('div');
      dialog.append(aviso, conteudo);
      atual = {dialog, aviso, conteudo, origem: link, retorno: retorno.href, atualizar: atualizarRelatorio,
        id: String(Date.now()), abort: new AbortController(), ocupado: false,
        rolagem: window.scrollY, overflow: document.body.style.overflow};
      history.replaceState(history.state, '', retorno.href);
      history.pushState({...history.state, localidadesVencimento: atual.id}, '', retorno.href);
      document.body.append(dialog);document.body.style.overflow = 'hidden';dialog.showModal();
      dialog.addEventListener('cancel', event => {event.preventDefault();voltar();});
      dialog.addEventListener('click', event => {
        if (event.target.closest('[data-vencimento-cancelar]')) {event.preventDefault();voltar();}
      });
      dialog.addEventListener('submit', async event => {
        event.preventDefault();
        if (atual.ocupado) return;
        const form = event.target;
        const dados = new FormData(form);
        atual.ocupado = true;
        form.querySelector('button[type=submit]').disabled = true;
        mensagem('Salvando vencimento…');
        try {
          const resposta = await fetch(form.action, {method: 'POST', body: dados,
            credentials: 'same-origin', cache: 'no-store', headers: {'Accept': 'application/json'}});
          if (resposta.redirected) throw Error('Sessão indisponível');
          if (resposta.ok && resposta.headers.get('Content-Type')?.includes('application/json')) {
            const resultado = await resposta.json();
            if (resultado.ok !== true) throw Error('Resposta indisponível');
            atual.salvo = true;
            await atualizar();
          } else {
            formulario(await resposta.text());
            atual.ocupado = false;
            mensagem('Confira os dados antes de salvar.');
          }
        } catch (_) {
          if (!atual) return;
          atual.ocupado = false;
          form.querySelector('button[type=submit]').disabled = false;
          mensagem('Não foi possível confirmar o salvamento. Consulte a conta antes de tentar novamente.');
        }
      });
      const estado = atual;
      mensagem('Carregando a conta…');
      fetch(destino.href, {credentials: 'same-origin', cache: 'no-store', signal: estado.abort.signal})
        .then(async resposta => {
          if (!resposta.ok || resposta.redirected) throw Error('Consulta indisponível');
          const html = await resposta.text();
          if (atual !== estado) return;
          formulario(html);mensagem('');
        }).catch(() => {
          if (atual !== estado) return;
          mensagem('Não foi possível carregar a conta.');
          const abrir = document.createElement('a');abrir.href = destino.href;abrir.textContent = 'Abrir correção em página';
          const cancelar = document.createElement('button');cancelar.type = 'button';cancelar.textContent = 'Cancelar e voltar';
          cancelar.addEventListener('click', voltar);conteudo.replaceChildren(abrir, cancelar);
        });
      return true;
    },
  };
})();

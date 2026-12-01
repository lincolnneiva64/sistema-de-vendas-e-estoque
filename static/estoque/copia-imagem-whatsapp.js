/* Shared PNG clipboard operation, extracted from the approved locality billing flow. */
(() => {
  'use strict';
  function vincular(opcoes) {
    const {botao, aviso, ativo = () => true} = opcoes;
    let estado = null, geracao = 0, copiando = false, requisicao = null;
    function informar(texto) {
      aviso.textContent = texto;
      aviso.hidden = !texto;
    }

    function compativel() {
      return window.isSecureContext && typeof navigator.clipboard?.write === 'function'
        && typeof window.ClipboardItem === 'function'
        && (!ClipboardItem.supports || ClipboardItem.supports('image/png'));
    }
    function procedimentoManual() {
      return opcoes.manual(estado);
    }
    function cancelar() {
      geracao++;
      requisicao?.abort();
      requisicao = null;
      copiando = false;
      botao.disabled = !estado?.imagem || !compativel();
    }
    function preparar(dados) {
      cancelar();
      estado = dados;
      botao.textContent = estado.whatsapp ? 'Copiar imagem e abrir WhatsApp' : 'Copiar imagem';
      botao.disabled = !estado.imagem || !compativel();
      informar(compativel() ? ''
        : 'Este navegador não permite copiar a imagem automaticamente. ' + procedimentoManual());
    }
    async function obterPNG(url, signal) {
      const endereco = new URL(url, location.href);
      if (endereco.origin !== location.origin) throw Error('Imagem indisponível');
      const resposta = await fetch(endereco.href, {credentials:'same-origin', cache:'no-store', signal});
      if (!resposta.ok || resposta.redirected || resposta.headers.get('Content-Type')?.split(';')[0] !== 'image/png') {
        throw Error('Imagem indisponível');
      }
      const imagem = await resposta.blob();
      const assinatura = new Uint8Array(await imagem.slice(0, 8).arrayBuffer());
      const final = new Uint8Array(await imagem.slice(-12).arrayBuffer());
      const igual = (bytes, esperado) => bytes.length === esperado.length && bytes.every((b, i) => b === esperado[i]);
      if (imagem.type !== 'image/png' || imagem.size < 45
          || !igual(assinatura, [137,80,78,71,13,10,26,10])
          || !igual(final, [0,0,0,0,73,69,78,68,174,66,96,130])) {
        throw Error('PNG incompleto');
      }
      return imagem;
    }
    botao.addEventListener('click', async () => {
      if (copiando || !estado || botao.disabled) return;
      if (!compativel()) {
        informar('Este navegador não permite copiar a imagem automaticamente. ' + procedimentoManual());
        return;
      }
      const atual = geracao, destino = estado.whatsapp;
      copiando = true;
      botao.disabled = true;
      informar('Preparando e copiando a imagem…');
      requisicao = new AbortController();
      try {
        // Ask for clipboard access in this click, before any await/network response.
        const png = obterPNG(estado.imagem, requisicao.signal);
        png.catch(() => {}); // A synchronous permission rejection must not leak an unhandled fetch error.
        const escrita = navigator.clipboard.write([new ClipboardItem({'image/png': png})]);
        await escrita;
        if (atual !== geracao || !ativo()) return;
        if (!destino) {
          informar(opcoes.mensagemSemWhatsapp || 'Imagem copiada. O cliente está sem WhatsApp cadastrado. Cadastre o número ou utilize a imagem manualmente.');
          opcoes.aoCopiarSemWhatsapp?.();
          return;
        }
        informar('Imagem copiada. Cole no WhatsApp com Ctrl+V e envie.');
        // Never reserve a tab before copy succeeds. A slow copy may exhaust popup activation.
        const conversa = window.open('', '_blank');
        if (conversa) {
          conversa.opener = null;
          conversa.location.href = destino;
          botao.dispatchEvent(new Event('whatsapp-aberto'));
        } else {
          informar('Imagem copiada. O navegador bloqueou a nova janela. Clique em “' + opcoes.botaoWhatsapp + '”, cole com Ctrl+V e envie.');
        }
      } catch (_) {
        if (atual !== geracao || !ativo()) return;
        requisicao?.abort();
        informar('Não foi possível copiar a imagem. ' + procedimentoManual());
      } finally {
        if (atual === geracao) {
          copiando = false;
          requisicao = null;
          botao.disabled = !estado?.imagem || !compativel();
        }
      }
    });
    window.addEventListener('pagehide', cancelar);
    return {preparar, cancelar};
  }
  window.CopiaImagemWhatsapp = {vincular};
})();

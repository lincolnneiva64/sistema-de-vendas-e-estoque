/* Localities only: copy the existing real PNG, then open the existing chat URL. */
(() => {
  'use strict';
  if (!document.getElementById('desempenho-localidades')) return;
  const janela = document.getElementById('cobrancaPreviewOverlay');
  const acoes = janela?.querySelector('.venda-confirmacao-acoes');
  if (!acoes) return;
  const botao = document.createElement('button');
  botao.type = 'button';
  botao.id = 'btnCopiarCobrancaLocalidades';
  botao.className = 'venda-confirmar-btn';
  botao.style.flexBasis = '100%';
  const aviso = document.createElement('p');
  aviso.id = 'copiaCobrancaLocalidadesStatus';
  aviso.setAttribute('role', 'status');
  aviso.setAttribute('aria-live', 'polite');
  aviso.style.cssText = 'flex-basis:100%;margin:4px 0;font-size:13px;line-height:1.5';
  aviso.hidden = true;
  acoes.prepend(aviso);
  acoes.append(botao);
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
    return 'Use “Abrir imagem da cobrança” para copiar a imagem manualmente. '
      + (estado?.whatsapp ? 'Depois use “Abrir WhatsApp” para colar e enviar.'
        : 'Use “Cadastrar WhatsApp” para informar o número e abrir a conversa.');
  }
  function cancelar() {
    geracao++;
    requisicao?.abort();
    requisicao = null;
    copiando = false;
  }
  function preparar(cliente) {
    const posicao = window.scrollY;
    cancelar();
    estado = {
      imagem: cliente.whatsapp_cobranca?.visual_url || '',
      // Reuse the shared preview's existing number validation and prepared message.
      whatsapp: document.getElementById('btnAbrirWhatsappCobranca').disabled
        ? '' : cliente.whatsapp_cobranca?.url || '',
    };
    botao.textContent = estado.whatsapp ? 'Copiar imagem e abrir WhatsApp' : 'Copiar imagem';
    botao.disabled = !estado.imagem || !compativel();
    informar(compativel() ? ''
      : 'Este navegador não permite copiar a imagem automaticamente. ' + procedimentoManual());
    requestAnimationFrame(() => window.scrollTo({top:posicao, behavior:'instant'}));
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
      if (atual !== geracao || !janela.classList.contains('visivel')) return;
      if (!destino) {
        informar('Imagem copiada. O cliente está sem WhatsApp cadastrado. Cadastre o número ou utilize a imagem manualmente.');
        return;
      }
      informar('Imagem copiada. Cole no WhatsApp com Ctrl+V e envie.');
      // Never reserve a tab before copy succeeds. A slow copy may exhaust popup activation.
      const conversa = window.open('', '_blank');
      if (conversa) {
        conversa.opener = null;
        conversa.location.href = destino;
      } else {
        informar('Imagem copiada. O navegador bloqueou a nova janela. Clique em “Abrir WhatsApp”, cole com Ctrl+V e envie.');
      }
    } catch (_) {
      if (atual !== geracao || !janela.classList.contains('visivel')) return;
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
  new MutationObserver(() => {
    if (!janela.classList.contains('visivel')) cancelar();
  }).observe(janela, {attributes:true, attributeFilter:['class']});
  window.CopiaCobrancaLocalidades = {preparar};
})();

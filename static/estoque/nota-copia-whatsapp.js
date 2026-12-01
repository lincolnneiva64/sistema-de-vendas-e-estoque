/* Reuse the approved PNG copy flow; opening/copying never records a sent sale. */
(() => {
  'use strict';
  const botao = document.getElementById('btnCopiarNotaWhatsapp');
  if (!botao) return;
  const telefone = document.getElementById('destinatarioWhatsappNota');
  telefone?.addEventListener('input', () => telefone.classList.remove('whatsapp-telefone-destaque'));
  const copia = window.CopiaImagemWhatsapp.vincular({
    botao,
    aviso: document.getElementById('copiaNotaWhatsappStatus'),
    botaoWhatsapp: 'Abrir conversa no WhatsApp',
    mensagemSemWhatsapp: 'Imagem copiada. Informe o WhatsApp para abrir a conversa.',
    aoCopiarSemWhatsapp: () => {
      if (!telefone) return;
      for (let elemento = telefone; elemento; elemento = elemento.parentElement) {
        elemento.hidden = false;
        if (elemento.tagName === 'DETAILS') elemento.open = true;
      }
      telefone.classList.add('whatsapp-telefone-destaque');
      telefone.focus({preventScroll: true});
      const caixa = telefone.getBoundingClientRect();
      if (caixa.top < 0 || caixa.bottom > innerHeight) {
        telefone.scrollIntoView({block: 'center', behavior: 'instant'});
      }
    },
    manual: () => 'Use “Abrir imagem da nota” para copiar a imagem manualmente. '
      + 'Depois use “Abrir conversa no WhatsApp” para informar o número, colar e enviar.',
  });
  botao.addEventListener('whatsapp-destino', (evento) => {
    copia.preparar({imagem: botao.dataset.imagemUrl, whatsapp: evento.detail.url});
  });
  copia.preparar({imagem: botao.dataset.imagemUrl, whatsapp: botao.dataset.whatsappUrl});
})();

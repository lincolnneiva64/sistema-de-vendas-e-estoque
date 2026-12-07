/* Shared billing adapter for Vendas and localities; published IDs are preserved. */
(() => {
  'use strict';
  const janela = document.getElementById('cobrancaPreviewOverlay');
  const acoes = janela?.querySelector('.venda-confirmacao-acoes');
  if (!acoes || document.getElementById('btnCopiarCobrancaLocalidades')) return;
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
  const copia = window.CopiaImagemWhatsapp.vincular({
    botao, aviso, ativo: () => janela.classList.contains('visivel'),
    botaoWhatsapp: 'Abrir WhatsApp',
    manual: estado => 'Use “Abrir imagem da cobrança” para copiar a imagem manualmente. '
      + (estado?.whatsapp ? 'Depois use “Abrir WhatsApp” para colar e enviar.'
        : 'Use “Cadastrar WhatsApp” para informar o número e abrir a conversa.'),
  });
  function preparar(cliente) {
    const posicao = window.scrollY;
    const pix=janela.querySelector("[data-envio-chave-pix]");
    window.WhatsappChavePix?.preparar(pix,document.getElementById("btnAbrirWhatsappCobranca").disabled?"":cliente.whatsapp_cobranca?.url||"");
    copia.preparar({
      imagem: cliente.whatsapp_cobranca?.visual_url || '',
      whatsapp: document.getElementById('btnAbrirWhatsappCobranca').disabled
        ? '' : cliente.whatsapp_cobranca?.url || '',
    });
    requestAnimationFrame(() => window.scrollTo({top:posicao, behavior:'instant'}));
  }
  new MutationObserver(() => {
    if (!janela.classList.contains('visivel')) copia.cancelar();
  }).observe(janela, {attributes:true, attributeFilter:['class']});
  window.CopiaCobrancaLocalidades = {preparar, cancelar:copia.cancelar};
})();

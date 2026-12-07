/* Apenas clipboard e link preenchido. Nunca envia mensagens nem confirma cobranças. */
(() => {
  'use strict';
  if(window.WhatsappChavePix)return;
  const estilo=document.createElement('style');
  estilo.textContent='.envio-chave-pix{box-sizing:border-box;width:100%;padding:10px;margin:8px 0;border:1px solid #22c55e;border-radius:10px;background:#dcfce7;color:#172b43;font:14px system-ui;min-width:0}.envio-chave-pix>strong{color:#14532d}.envio-chave-pix p{margin:6px 0;line-height:1.4}.envio-chave-pix-acoes{display:flex;flex-wrap:wrap;gap:7px;align-items:center}.envio-chave-pix-acoes input{box-sizing:border-box;width:148px;max-width:100%;padding:8px;border:1px solid #86efac;border-radius:7px;background:#fff;color:#15803d;text-align:center;font:700 17px system-ui}.envio-chave-pix-acoes button{flex:1;width:100%;min-width:160px;padding:9px;border:1px solid #15803d;border-radius:7px;background:#15803d;color:white;font:600 14px system-ui;cursor:pointer}.envio-chave-pix-acoes button:disabled{background:#e5e7eb;color:#64748b;border-color:#cbd5e1}.envio-chave-pix [data-chave-pix-manual]{color:#166534;font-weight:700}.envio-chave-pix [hidden]{display:none!important}';
  estilo.textContent+='.envio-chave-pix-compacto{padding:0;border:0;background:transparent;border-radius:0}.envio-chave-pix-compacto .envio-chave-pix-acoes button:not(:disabled){background:#fff;color:#15803d;border-color:#15803d}.envio-chave-pix-compacto [data-chave-pix-status]{font-size:12px;color:#475569;margin:4px 0}';
  document.head.append(estilo);
  function destino(root){
    try{
      const url=new URL(root.dataset.whatsappUrl);
      if(!['https:'].includes(url.protocol)||!['web.whatsapp.com','api.whatsapp.com','wa.me'].includes(url.hostname))return '';
      url.searchParams.set('text',root.dataset.chave);return url.href;
    }catch(_){return '';}
  }
  function preparar(root,url){
    if(!root)return;
    root.dataset.whatsappUrl=url||'';
    const botao=root.querySelector('[data-copiar-chave-pix]'),link=root.querySelector('[data-chave-pix-manual]');
    botao.textContent=destino(root)?'Enviar chave Pix':'Copiar somente a chave Pix';
    link.hidden=true;root.querySelector('input').hidden=true;root.querySelector('[data-chave-pix-status]').hidden=true;
  }
  function vincular(root){
    if(root.dataset.pixVinculado)return;root.dataset.pixVinculado='1';preparar(root,root.dataset.whatsappUrl);
    const botao=root.querySelector('[data-copiar-chave-pix]'),input=root.querySelector('input'),status=root.querySelector('[data-chave-pix-status]'),link=root.querySelector('[data-chave-pix-manual]');
    // Copiar pelo teclado/menu também mantém a chave real, sem a máscara visual.
    input.addEventListener('copy',e=>{if(e.clipboardData){e.clipboardData.setData('text/plain',root.dataset.chave);e.preventDefault();}});
    root.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Enter'&&e.target===input)e.preventDefault();});
    botao.addEventListener('click',async()=>{
      if(botao.disabled)return;
      const chave=root.dataset.chave,origem=root.dataset.whatsappUrl,url=destino(root);if(!/^[0-9]+$/.test(chave))return;
      botao.disabled=true;input.hidden=true;status.hidden=false;status.textContent='Preparando a chave Pix…';
      // Solicitar a escrita no gesto do operador, antes de qualquer await.
      let escrita;
      try{escrita=Promise.resolve(navigator.clipboard.writeText(chave));}catch(_){escrita=Promise.reject(Error('manual'));}
      escrita.catch(()=>{});
      let abriu=false;
      if(url){try{const janela=window.open('','_blank');if(janela){janela.opener=null;janela.location.href=url;abriu=true;}}catch(_){} }
      let copiou=false;try{await escrita;copiou=true;}catch(_){}
      if(root.dataset.whatsappUrl!==origem){botao.disabled=false;return;}
      status.textContent=(copiou?'Chave copiada. ':'Cópia automática indisponível. ')+(abriu?'WhatsApp aberto com somente a chave: envie essa mensagem separadamente, sem colar novamente.':url?'Abra o WhatsApp pelo link abaixo e envie a chave separadamente.':'Abra a conversa desejada e cole a chave como uma nova mensagem.');
      if(root.dataset.compacto==='1'&&copiou&&abriu)status.textContent='Chave copiada. WhatsApp aberto.';
      if(!copiou){input.hidden=false;input.focus({preventScroll:true});input.select();status.textContent+=' Você também pode selecionar os números acima e copiar manualmente.';}
      link.href=url||'#';link.hidden=!url||abriu;botao.disabled=false;
    });
  }
  window.WhatsappChavePix={preparar,vincular};
  const iniciar=()=>document.querySelectorAll('[data-envio-chave-pix]').forEach(vincular);
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',iniciar,{once:true});else iniciar();
})();

/* Atualiza os componentes originais usando o estado local confirmado. */
(function(){
 window.prepararChecklistRua=function(){
  const cfg=JSON.parse(document.getElementById('rua-checklist')?.textContent||'null');if(!cfg)return;
  const selected=new URLSearchParams(location.search).get('rua_checklist_salvo');
  const carPending=document.querySelector('.check-section.carregamento:not(.carregamento-salvo)'),carSaved=document.querySelector('.carregamento-salvo');
  const entrega=document.querySelector('.check-section.entrega'),divider=entrega?.querySelector('.check-saved-divider');
  for(const b of cfg.blocos){
   for(const phase of ['carregamento','entrega']){
    const block=document.getElementById('bloco-'+b.id+'-'+phase);if(!block)continue;
    const locked=phase==='entrega'?b.entrega_conferida:b.carregamento_conferido;
    const pending=phase==='entrega'?b.entrega_pendente_salva:b.carregamento_pendente_salva;
    block.classList.toggle('is-conferido',locked);block.classList.toggle('is-pendente-salva',pending);
    block.classList.toggle('is-locked',locked);if(locked)block.dataset.lockedBlock='true';else delete block.dataset.lockedBlock;
    for(const i of b.itens){const field=block.querySelector('[name="'+(phase==='entrega'?'entregue_':'carregado_')+i.campo+'"]');if(field){field.checked=phase==='entrega'?i.entregue:i.carregado;field.disabled=locked;}
     if(phase==='entrega'){
      const widget=block.querySelector('[name="quantidade_entregue_'+i.campo+'"]')?.closest('[data-quantidade-entrega]');
      if(widget){const value=widget.querySelector('[data-quantidade-valor]');value.value=i.quantidade_entregue??'';value.disabled=locked;widget.querySelector('[data-quantidade-abrir]').disabled=locked;window.ChecklistQuantidades?.atualizar(widget);}
     }
    }
    for(const [name,value] of [['conferido',b.conferido_cliente],['concluida',b.entrega_concluida]]){const field=block.querySelector('[name="'+name+'_'+b.id+'"]');if(field){field.checked=value;field.disabled=locked;}}
    const area=block.querySelector('.check-stop-save');
    if(area){
     let notes=area.querySelector('textarea[data-rua-observacao]');
     if(!notes){const label=document.createElement('label');label.className='check-client-notes-label';label.textContent='Observação adicional';notes=document.createElement('textarea');notes.dataset.ruaObservacao='1';notes.name='observacao_'+b.id+'_'+phase;notes.rows=2;notes.style.cssText='display:block;width:100%;box-sizing:border-box';label.append(notes);area.prepend(label);}
     notes.value=b.observacoes[phase]||'';notes.disabled=locked;
     const edit=area.querySelector('[data-edit-block]');if(edit)edit.hidden=!locked;
     for(const button of area.querySelectorAll('[data-send-client-checklist],[data-confirm-client-checklist]')){button.disabled=true;button.title='Envio e confirmação do checklist dependem da descarga.';}
    }
    let badge=block.querySelector('.check-stop-badge:not(.pendencia)');
    if(locked){if(!badge){badge=document.createElement('span');badge.className='check-stop-badge';block.querySelector('h3')?.after(badge);}badge.textContent=pending?'Checklist salvo com pendência':'Conferido';badge.classList.toggle('warning',pending);}
    for(const note of block.querySelectorAll('.check-lock-note'))note.textContent=pending?'Checklist salvo com pendência. Existem itens não marcados.':'Checklist salvo. Clique em Editar conferencia para alterar.';
    if(b.last_operation===selected&&b.last_phase===phase){const note=block.querySelector('[data-save-feedback]');if(note){note.textContent='Checklist salvo localmente, aguardando descarga.'+(pending?' Existem produtos faltantes.':'');note.style.color=pending?'#92400e':'#166534';}}
    if(phase==='carregamento'){const target=locked?carSaved:carPending;if(target)target.append(block);}
    else if(entrega&&divider){if(locked)entrega.append(block);else entrega.insertBefore(block,divider);}
   }
  }
  // A última entrega entra primeiro no carro, como na tela online.
  for(const b of [...cfg.blocos].reverse()){const card=document.getElementById('bloco-'+b.id+'-carregamento'),target=b.carregamento_conferido?carSaved:carPending;if(card&&target)target.append(card);}
  for(const section of [carPending,carSaved])if(section)section.hidden=!section.querySelector('.check-stop');
  if(divider)divider.hidden=!cfg.blocos.some(b=>b.entrega_conferida);
  for(const section of [entrega,carPending,carSaved])if(section?.querySelector('.check-stop'))for(const empty of section.querySelectorAll('.check-empty'))empty.hidden=true;
  const next=cfg.blocos.find(b=>!b.entrega_conferida),nextName=document.querySelector('.route-next-name');if(nextName)nextName.textContent=next?next.cliente:'Todas as entregas conferidas';
  // Consulta individual continua sendo a mesma tela somente leitura.
  if(cfg.bloco_id){const b=cfg.blocos.find(b=>b.id===cfg.bloco_id);if(b){
   for(const row of document.querySelectorAll('[data-rua-item-venda]')){const i=b.itens.find(i=>String(i.item_venda_id)===row.dataset.ruaItemVenda);if(!i)continue;
    const parcial=Number(i.quantidade_entregue)>0&&Number(i.quantidade_entregue)<Number(i.quantidade_original||i.quantidade);
    const checked=i.entregue||i.carregado;row.classList.toggle('is-checked',checked&&!parcial);row.classList.toggle('is-pending',!checked||parcial);const input=row.querySelector('input');if(input)input.checked=checked&&!parcial;
    const quantity=row.querySelector('[data-quantidade-cliente]');if(quantity&&parcial)quantity.textContent=i.quantidade_entregue+'/'+(i.quantidade_original||i.quantidade)+' '+i.unidade+' · '+(Number(i.quantidade_original||i.quantidade)-Number(i.quantidade_entregue))+' '+i.unidade+' faltante';
   }
   const footer=document.querySelector('[data-parciais-cliente]'),partials=b.itens.filter(i=>Number(i.quantidade_entregue)>0&&Number(i.quantidade_entregue)<Number(i.quantidade_original||i.quantidade));
   if(footer){footer.hidden=!partials.length;const list=footer.querySelector('[data-parciais-lista]');list.replaceChildren();for(const i of partials){const li=document.createElement('li');li.textContent=i.produto+': solicitados '+(i.quantidade_original||i.quantidade)+' '+i.unidade+'; entregues '+i.quantidade_entregue+' '+i.unidade+'; faltantes '+(Number(i.quantidade_original||i.quantidade)-Number(i.quantidade_entregue))+' '+i.unidade+'.';list.append(li);}}
   for(const [name,value] of [['conferido',b.conferido_cliente],['concluida',b.entrega_concluida]]){const row=document.querySelector('[data-rua-final="'+name+'"]');if(row){row.hidden=!value;row.querySelector('input').checked=value;}}
  }}
  const block=selected&&cfg.blocos.find(b=>b.last_operation===selected);
  if(block)requestAnimationFrame(()=>document.getElementById('bloco-'+block.id+'-'+block.last_phase)?.scrollIntoView({block:'nearest'}));
 };
 document.addEventListener('DOMContentLoaded',()=>{
  const andamentos=JSON.parse(document.getElementById('rua-andamento-entregas')?.textContent||'null');
  for(const [id,a] of Object.entries(andamentos||{})){
   const status=document.querySelector('[data-rota-andamento="'+id+'"]'),area=document.querySelector('[data-rota-progresso="'+id+'"]');
   if(status){status.textContent=a.texto;status.classList.remove('aguardando','parcial','concluida');status.classList.add(a.codigo);}
   if(area){area.querySelector('[data-progresso-contador]').textContent=a.concluidas+' de '+a.total+' entregas concluídas';const bar=area.querySelector('progress');bar.max=a.total||1;bar.value=a.concluidas;bar.className=a.codigo;}
   const resumo=document.querySelector('[data-gestao-rota="'+id+'"] [data-pendencias-summary]');
   if(resumo)resumo.textContent=(a.pendentes??a.total-a.concluidas)+' entrega(s) pendente(s) · '+a.concluidas+' concluída(s)';
  }
  if(!document.getElementById('checklistForm'))window.prepararChecklistRua();
 });
})();

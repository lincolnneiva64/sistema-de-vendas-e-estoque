(function(){
  'use strict';
  const numero=v=>Number(String(v).trim().replace(',','.'));
  const formatar=v=>Number(v).toLocaleString('pt-BR',{maximumFractionDigits:3});
  function validar(valor,prevista,dados={}){
    const q=numero(valor),max=numero(prevista),mil=Math.round(q*1000);
    if(!Number.isFinite(q)||q<0||q>max||Math.abs(q*1000-mil)>0.00001)throw Error('Informe uma quantidade entre zero e a prevista, com até três casas decimais.');
    const un=String(dados.unidadeValidacao||dados.unidade||'').toUpperCase(),base=String(dados.base||'').toUpperCase(),avulsa=String(dados.avulsa||'').toUpperCase();
    const inteiro=n=>Math.abs(n-Math.round(n))<0.000001;
    const embalagem=['PCT','PACOTE','FARDO','FD','CX','CAIXA'].includes(un),fator=numero(dados.fator||0);
    let valida=inteiro(q)||['KG','MIL'].includes(un);
    if(!valida&&un==='DZ')valida=inteiro(Math.round(q*12*1000)/1000);
    else if(!valida&&dados.fracionado==='1'&&fator>0&&avulsa){
      if(un===avulsa)valida=!(base==='CT'&&avulsa==='UN');
      else if(un===base&&(embalagem||['SC','CT'].includes(un)))valida=inteiro(Math.round(q*fator*1000)/1000);
      else if(embalagem)valida=inteiro(q*2);
    }else if(!valida&&embalagem)valida=inteiro(q*2);
    if(!valida)throw Error('Esta quantidade não corresponde à unidade ou à conversão do produto.');
    return q;
  }
  function atualizar(widget){
    const field=widget.querySelector('[data-quantidade-valor]'),q=field.value===''?null:numero(field.value),max=numero(widget.dataset.prevista);
    const parcial=q!==null&&q>0&&q<max;
    widget.closest('.check-row')?.classList.toggle('is-parcial',parcial);
    widget.querySelector('[data-quantidade-resumo]').textContent=parcial?formatar(q)+'/'+formatar(max)+' '+widget.dataset.unidade+' · '+formatar(max-q)+' '+widget.dataset.unidade+' faltante':formatar(max)+' '+widget.dataset.unidade;
  }
  document.addEventListener('click',event=>{
    const button=event.target.closest('button'),widget=button?.closest('[data-quantidade-entrega]');if(!widget)return;
    event.preventDefault();event.stopPropagation();
    const panel=widget.querySelector('[data-quantidade-controle]'),input=widget.querySelector('[data-quantidade-digitada]'),field=widget.querySelector('[data-quantidade-valor]'),error=widget.querySelector('[data-quantidade-erro]');
    error.textContent='';
    if(button.hasAttribute('data-quantidade-abrir')){panel.hidden=false;input.value=field.value||widget.dataset.prevista;input.focus();input.select();}
    if(button.hasAttribute('data-quantidade-cancelar'))panel.hidden=true;
    if(button.hasAttribute('data-quantidade-menos')||button.hasAttribute('data-quantidade-mais'))input.value=String(Math.max(0,Math.min(numero(widget.dataset.prevista),Math.round((numero(input.value)+(button.hasAttribute('data-quantidade-mais')?1:-1)*numero(widget.dataset.passo||1))*1000)/1000)));
    if(button.hasAttribute('data-quantidade-confirmar')){
      try{const q=validar(input.value,widget.dataset.prevista,widget.dataset),check=widget.closest('.check-row').querySelector('input[type=checkbox]');field.value=String(q);check.checked=q===numero(widget.dataset.prevista);panel.hidden=true;atualizar(widget);check.dispatchEvent(new Event('change',{bubbles:true}));}
      catch(e){error.textContent=e.message;input.focus();}
    }
  });
  document.addEventListener('change',event=>{
    const row=event.target.closest('.check-row');if(event.target.type!=='checkbox'||!row)return;
    const widget=row.querySelector('[data-quantidade-entrega]');if(!widget)return;
    const field=widget.querySelector('[data-quantidade-valor]');
    if(event.target.checked)field.value='';
    atualizar(widget);
  });
  document.addEventListener('keydown',event=>{if(event.target.matches('[data-quantidade-digitada]')&&event.key==='Enter'){event.preventDefault();event.target.closest('[data-quantidade-entrega]').querySelector('[data-quantidade-confirmar]').click();}});
  document.addEventListener('DOMContentLoaded',()=>document.querySelectorAll('[data-quantidade-entrega]').forEach(atualizar));
  window.ChecklistQuantidades={validar,atualizar,formatar};
})();

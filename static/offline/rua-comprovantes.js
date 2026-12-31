// Apenas páginas da carga. A fonte é a operação salva, nunca os campos em edição.
import {repository,ACTIVE,operationTime} from './rua-store.js';
import {commandOf,hash,reserveSequence} from './core.js';

const $=id=>document.getElementById(id);
const repo=await repository(), carga=await repo.get('metadata',ACTIVE);
const recibo=o=>o.type==='modo_rua.recebimento';
const entrega=o=>o.type==='modo_rua.checklist_entrega' && o.payload.fase==='entrega';
const envio=o=>['modo_rua.envio_recibo','modo_rua.envio_checklist'].includes(o.type);
const pertence=o=>carga && o?.modo_rua && o.carga_id===carga.carga_id && o.device_id===carga.device_id &&
    o.actor_id===carga.actor_id && o.environment_id===carga.environment_id && !o.nao_descarregar && o.status!=='cancelada';
const cliente=o=>recibo(o)?o.payload.cliente:o.payload.base_carga.cliente;
const data=o=>o.payload.data_recebimento || o.comprovante?.data || dia(new Date(o.created_at));
const dia=d=>d.toLocaleDateString('en-CA',{timeZone:'America/Belem'});
const br=d=>d.split('-').reverse().join('/');
const moeda=v=>Number(v).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
const qtd=n=>Number(n).toLocaleString('pt-BR',{maximumFractionDigits:3});
const diretorio='/recebimentos/recibos-pendentes/';

function documentos(rows){
    const salvos=new Map(), enviados=new Set();
    for(const o of rows.filter(pertence)){
        if(envio(o))enviados.add(o.payload.depende_de[0]);
        if(!entrega(o)&&!recibo(o))continue;
        const key=recibo(o)?o.operation_id:o.aggregate_id;
        if(!salvos.has(key)||salvos.get(key).sequence<o.sequence)salvos.set(key,o);
    }
    return Array.from(salvos.values(),op=>({op,enviado:enviados.has(op.operation_id)}))
        .sort((a,b)=>b.op.sequence-a.op.sequence);
}

async function confirmar(op){
    const hash_original=await hash(commandOf(op)), id=crypto.randomUUID();
    const created_at=operationTime(carga);
    // Releitura e reserva da sequência na mesma transação, inclusive entre abas.
    await repo.transaction(['operations','metadata','history'],true,(tx,done)=>{
        const meta=tx.objectStore('metadata'), ops=tx.objectStore('operations');
        const active=meta.get(ACTIVE),device=meta.get('device');
        ops.getAll().onsuccess=e=>{
            const atual=documentos(e.target.result).find(d=>d.op.operation_id===op.operation_id);
            if(!atual||active.result?.carga_id!==carga.carga_id||device.result?.id!==carga.device_id||
                atual.op.fingerprint!==op.fingerprint){tx.abort();return;}
            if(atual.enviado){done();return;}
            const type=recibo(op)?'modo_rua.envio_recibo':'modo_rua.envio_checklist';
            const row={type,modo_rua:true,operation_id:id,schema_version:1,status:'pendente',
                device_id:carga.device_id,actor_id:carga.actor_id,environment_id:carga.environment_id,
                carga_id:carga.carga_id,aggregate_id:op.aggregate_id,created_at,
                sequence:reserveSequence(meta,device.result).sequence,fingerprint:hash_original,
                payload:{depende_de:[op.operation_id],hash_original}};
            ops.add(row);
            tx.objectStore('history').add({operation_id:id,original:op.operation_id,type,created_at,modo_rua:true});
            done();
        };
    });
}

// Mesmos campos dos documentos do cliente. PNG permite compartilhar sem link para o servidor.
function imagem(o){
    const p=o.payload, pagamento=recibo(o), w=pagamento?800:720, margin=pagamento?30:16;
    const canvas=document.createElement('canvas'), ctx=canvas.getContext('2d');
    const ink=pagamento?'#1f2933':'#172033',green=pagamento?'#14532d':'#166534';
    let y;
    function texto(value,size=22,bold=false,color=ink,x=margin+18,width=w-2*x){
        ctx.font=(bold?'bold ':'')+size+'px Arial, sans-serif';
        ctx.fillStyle=color;
        let line='';
        for(const word of String(value).split(/\s+/)){
            if(line && ctx.measureText(line+' '+word).width>width){
                ctx.fillText(line,x,y,width);y+=size+8;line='';
            }
            line+=(line?' ':'')+word;
        }
        ctx.fillText(line,x,y,width);y+=size+8;
    }
    function box(h,fill='#fff',border='#e0e7ef',x=margin,width=w-2*margin){
        ctx.beginPath();ctx.roundRect(x,y,width,h,12);ctx.fillStyle=fill;ctx.fill();
        ctx.strokeStyle=border;ctx.stroke();
    }
    function layout(){
        y=24;
        if(pagamento){
            texto('L A Neiva',27,true,green,margin);
            texto('Comprovante de Pagamento',36,true,ink,margin);
            const top=y;
            y+=14;texto('Cliente: '+cliente(o),23,true);texto('Data informada: '+br(data(o)));
            texto('Forma: '+p.forma_pagamento,18,false,'#64748b');
            const end=y+12;y=top;ctx.globalCompositeOperation='destination-over';
            box(end-top,'#fffdf8','#ead7b0');ctx.globalCompositeOperation='source-over';y=end+14;
            const valores=[['SALDO ANTERIOR',p.saldo_anterior],['VALOR PAGO',p.valor],['SALDO APÓS PAGAMENTO',p.saldo_apos],['CRÉDITO GERADO',p.credito_gerado]];
            valores.forEach(([label,v],i)=>{
                const x=margin+i%2*378, start=y;
                box(78,i===1?'#e8f5e9':'#f8fafc','#e0e7ef',x,362);y+=10;
                texto(label,18,true,'#64748b',x+14,334);texto(i===3&&!Number(v)?'-':moeda(v),23,true,i===1?green:ink,x+14,334);
                y=start+(i%2?90:0);
            });
            texto('Aplicação do pagamento',24,true);
            for(const d of p.distribuicao){
                const resto=d.saldo_anterior-d.valor;
                box(98,'#fffdf8','#ead7b0');y+=9;
                texto(d.titulo+' · '+(resto?'Parcial':'Quitada'),22,true);
                texto('Saldo anterior: '+moeda(d.saldo_anterior/100)+'   |   Abatido: '+moeda(d.valor/100),19);
                texto('Saldo restante: '+moeda(resto/100),19);y+=18;
            }
            if(o.comprovante?.abertas){
                texto('Contas em aberto após pagamento',24,true);
                if(!o.comprovante.abertas.length)texto('Nenhuma conta em aberto após este pagamento.',20);
                for(const d of o.comprovante.abertas)texto(d.titulo+' · '+moeda(d.saldo/100),20);
            }
            y+=10;box(82,'#e8f5e9');y+=10;
            texto('Total pago: '+moeda(p.valor),22,true,green);
            texto('Saldo total: '+moeda(p.saldo_apos),22,true);y+=24;
            texto('Obrigado. L A Neiva',21,true,green);
            if(o.status!=='confirmada')texto('Recebimento registrado no Modo Rua · aguarda sincronização',17,false,'#64748b');
        }else{
            const base=p.base_carga;
            texto('Checklist de entrega',30,true);
            texto((base.is_pendencia?'Pendência - ':'')+'Venda #'+p.venda_id+(Number(o.comprovante?.total)?' · '+moeda(o.comprovante.total):''),22,true);
            texto('Cliente: '+cliente(o));texto('Data da entrega: '+br(data(o)));
            texto('Registro do bloco: '+new Date(base.criado_em).toLocaleString('pt-BR',{timeZone:'America/Belem'}),18);
            y+=12;texto('Itens da venda',24,true);
            for(const item of base.itens){
                const marcado=p.itens.find(i=>i.item_venda_id===item.item_venda_id);
                const n=marcado.valor?Number(item.quantidade):Number(marcado.quantidade_entregue||0);
                const falta=Number(item.quantidade)-n;
                const start=y;y+=12;
                texto((marcado.valor?'✓ ':'☐ ')+item.produto,21,true,marcado.valor?green:'#92400e');
                texto((falta?qtd(n)+'/':'')+qtd(item.quantidade)+' '+item.unidade+
                    (falta?' · '+qtd(falta)+' '+item.unidade+' faltante':''),19);
                const end=y+10;y=start;ctx.globalCompositeOperation='destination-over';
                box(end-start,marcado.valor?'#ecfdf3':'#fffbeb',marcado.valor?'#bbf7d0':'#fde68a');
                ctx.globalCompositeOperation='source-over';y=end+10;
            }
            if(p.conferido_cliente||p.entrega_concluida)texto('Status final',23,true);
            if(p.conferido_cliente)texto('✓ Entrega conferida com cliente',20,true,green);
            if(p.entrega_concluida)texto('✓ Entrega concluída',20,true,green);
        }
    }
    canvas.width=w;layout();canvas.height=y+24;ctx.textBaseline='top';layout();
    ctx.globalCompositeOperation='destination-over';ctx.fillStyle=pagamento?'#f6f1e8':'#f4f6f9';
    ctx.fillRect(0,0,w,canvas.height);
    return new Promise((ok,no)=>canvas.toBlob(blob=>blob?ok(new File([blob],
        (pagamento?'recibo-':'checklist-')+(p.venda_id||o.operation_id)+'.png',{type:'image/png'})):no(Error('Não foi possível gerar a imagem.')),'image/png'));
}

function elemento(tag,text,css){
    const el=document.createElement(tag);
    if(text)el.textContent=text;
    if(css)el.className=css;
    return el;
}

async function atuais(){
    const active=await repo.get('metadata',ACTIVE);
    if(!active||active.carga_id!==carga?.carga_id||active.origin!==location.origin)throw Error('A carga mudou. Reabra a tela.');
    return documentos(await repo.all('operations'));
}

function botao(label,css,acao){
    const b=elemento('button',label,css);b.type='button';
    b.addEventListener('click',acao);return b;
}

async function abrir(id,origem){
    if(origem.disabled)return;
    origem.disabled=true;
    try{
        const doc=(await atuais()).find(d=>d.op.operation_id===id);
        if(!doc)throw Error('A versão salva mudou. Reabra a tela para conferir.');
        const {op,enviado}=doc, file=await imagem(op);
        const modal=elemento('dialog');modal.id='rua-documento';
        modal.style.cssText='width:min(94vw,540px);max-height:94dvh;padding:14px;border:0;border-radius:14px;color:#172033';
        const titulo=elemento('strong',cliente(op)+(recibo(op)?' · Recibo':' · Checklist #'+op.payload.venda_id));
        const url=URL.createObjectURL(file),img=elemento('img');
        img.src=url;img.alt=titulo.textContent;img.style.cssText='width:100%;max-height:54dvh;object-fit:contain;display:block;margin:8px 0';
        const aviso=elemento('p',enviado?'Envio já confirmado.':'Confira o documento. Confirme somente depois de enviar ao cliente.');
        aviso.setAttribute('role','status');
        const acoes=elemento('div');acoes.style.cssText='display:flex;gap:10px;flex-wrap:wrap;align-items:center';
        const salvar=elemento('a','Salvar imagem');salvar.href=url;salvar.download=file.name;
        const compartilhar=botao('Compartilhar no WhatsApp','btn btn-success',async()=>{
            compartilhar.disabled=true;
            try{
                if(navigator.canShare?.({files:[file]})){
                    await navigator.share({files:[file],title:titulo.textContent});
                    aviso.textContent='Se concluiu o envio no WhatsApp, confirme abaixo.';
                }else{
                    await navigator.clipboard.write([new ClipboardItem({'image/png':file})]);
                    let phone=String(op.comprovante?.telefone||'').replace(/\D/g,'');
                    if([10,11].includes(phone.length))phone='55'+phone;
                    aviso.textContent='Imagem copiada. Cole na conversa com o cliente e envie.';
                    const link=elemento('a','Abrir WhatsApp');
                    link.href=/^\d{12,13}$/.test(phone)?'https://wa.me/'+phone:'https://web.whatsapp.com/';
                    link.target='_blank';link.rel='noopener noreferrer';
                    aviso.append(' ',link);
                }
            }catch(e){
                aviso.textContent=e.name==='AbortError'?'Compartilhamento cancelado.':'Salve a imagem e anexe no WhatsApp. O envio não foi confirmado.';
            }finally{compartilhar.disabled=false;}
        });
        const baixa=botao('Confirmar que enviei','btn btn-primary',async()=>{
            baixa.disabled=true;baixa.textContent='Registrando…';
            try{
                await confirmar(op);
                modal.close();
                await atualizar();
            }catch{
                baixa.disabled=false;baixa.textContent='Confirmar que enviei';
                aviso.textContent='Não foi possível confirmar. Reabra a tela e confira a versão salva.';
            }
        });
        baixa.hidden=enviado;baixa.id='rua-confirmar-envio';
        acoes.append(compartilhar,salvar,baixa,botao('Fechar','btn btn-light',()=>modal.close()));
        modal.append(titulo,img,aviso,acoes);
        modal.addEventListener('close',()=>{URL.revokeObjectURL(url);modal.remove();},{once:true});
        document.body.append(modal);modal.showModal();
    }catch(e){alert(e.message);}
    finally{origem.disabled=false;}
}

function lista(pendentes){
    const form=$('recibosFiltros'),f=new FormData(form);
    const inicio=f.get('data_inicio'),fim=f.get('data_fim'),periodo=f.get('periodo');
    const hoje=dia(new Date(operationTime(carga)));
    const dias=new Set();
    if(!inicio&&!fim&&periodo!=='todos'){
        const n=periodo==='7dias'?7:1;
        for(let i=0;i<n;i++)dias.add(dia(new Date(Date.parse(hoje+'T12:00:00Z')-86400000*(i+(periodo==='ontem'?1:0)))));
    }
    const container=$('recibosPendentesLista');container.replaceChildren();
    let total=0;
    for(const {op} of pendentes){
        const d=data(op);
        if((inicio&&d<inicio)||(fim&&d>fim)||(dias.size&&!dias.has(d))||
           !cliente(op).toLowerCase().includes(String(f.get('cliente')||'').trim().toLowerCase()))continue;
        const card=elemento('article',null,'recibo-card');
        const detalhe=recibo(op)?'Recibo · '+moeda(op.payload.valor):'Checklist · Nota #'+op.payload.venda_id;
        if(recibo(op))total+=Math.round(Number(op.payload.valor)*100);
        const enviar=botao('Enviar WhatsApp','recibo-btn whatsapp',()=>abrir(op.operation_id,enviar));
        card.append(elemento('h2',cliente(op),'recibo-cliente'),elemento('p',detalhe+' · '+br(d)),enviar);
        container.append(card);
    }
    $('recibosPendentesQtd').textContent=container.childElementCount;
    $('recibosPendentesTotal').textContent=moeda(total/100);
    $('recibosPendentesVazio').hidden=!!container.childElementCount;
}

async function atualizar(){
    const docs=await atuais(), pendentes=docs.filter(d=>!d.enviado);
    const painel=$('btnRecibosPendentesPainel');
    if(painel)painel.textContent='Recibos e checklists pendentes ('+pendentes.length+')';
    if($('recibosPendentesLista'))lista(pendentes);
    for(const block of document.querySelectorAll('[data-rota-item-id][data-venda-id]')){
        const btn=block.querySelector('[data-send-client-checklist]');if(!btn)continue;
        const doc=docs.find(d=>entrega(d.op)&&d.op.aggregate_id===block.dataset.rotaItemId);
        const b=JSON.parse($('rua-checklist')?.textContent||'null')?.blocos.find(i=>String(i.id)===block.dataset.rotaItemId);
        const versao=doc?.op.payload.version_local;
        btn.onclick=()=>{
            if(!block.classList.contains('is-locked')||block.classList.contains('is-editing'))return;
            if(!doc||versao>b?.version){
                block.querySelector('[data-save-feedback]').textContent=doc?'Reabra a conferência salva nesta carga antes de enviar.':'O envio local está disponível para conferências salvas nesta carga.';
                return;
            }
            abrir(doc.op.operation_id,btn);
        };
        if(doc?.enviado){
            btn.dataset.ruaReenvio='1';
            btn.textContent='Reenviar checklist ao cliente';
            block.classList.add('is-enviado-cliente');
        }
    }
    const id=new URLSearchParams(location.search).get('rua_recebido');
    const box=$('rua-recebimento-feedback');
    const doc=docs.find(d=>recibo(d.op)&&d.op.operation_id===id&&d.op.aggregate_id===box?.dataset.cliente);
    if(doc && box?.dataset.operacao===id && $('rua-envio-recibo')){
        if(!$('btn-copiar-comprovante-whatsapp')){
            const link=elemento('a','Recibos e checklists pendentes','rc-pendentes-rua');link.href=diretorio;
            const btn=$('rua-envio-recibo').content.querySelector('button').cloneNode(true);
            btn.classList.add('rc-btn');
            btn.hidden=box.hidden;
            btn.dataset.operacao=id;
            btn.tabIndex=4;
            box.before(btn);
            box.after(link);
            if(!btn.hidden){
                btn.focus({preventScroll:true});
                btn.scrollIntoView({block:'nearest'});
            }
        }
        const btn=$('btn-copiar-comprovante-whatsapp');
        btn.textContent=doc.enviado?'Reenviar recibo':'Enviar recibo pelo WhatsApp';
        btn.onclick=()=>abrir(id,btn);
    }
}
if(carga){
    document.addEventListener('click',event=>{
        const btn=event.target.closest('.rc-historico button[data-recibo-local]');
        if(btn)abrir(btn.dataset.reciboLocal,btn);
    });
    document.addEventListener('rua:recibo-salvo',atualizar);
    $('recibosFiltros')?.addEventListener('submit',e=>{e.preventDefault();atualizar();});
    window.addEventListener('pageshow',e=>{if(e.persisted)atualizar();});
    window.addEventListener('focus',()=>{if(!$('rua-documento'))atualizar();});
    await atualizar();
}

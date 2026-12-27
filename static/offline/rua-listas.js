import {repository,current,ACTIVE,operationTime} from './rua-store.js';
import {hash,reserveSequence} from './core.js';

const $=s=>document.querySelector(s), type='modo_rua.lista', editor='/compras/sugestao-fornecedor/';
const money=n=>Number(n).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
const qty=n=>n==null?'—':Number(n).toLocaleString('pt-BR',{maximumFractionDigits:3,useGrouping:false});
const norm=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function node(tag,text,cls){
    const el=document.createElement(tag);
    if(text!=null)el.textContent=text;
    if(cls)el.className=cls;
    return el;
}
function button(text,action){
    const b=node('button',text);b.onclick=action;return b;
}
function decimal(value,digits){
    const s=String(value).replace(',','.');
    if(!/^\d{1,9}(\.\d+)?$/.test(s)||(s.split('.')[1]||'').length>digits)return NaN;
    return Number(s);
}
// Milésimos × centavos, com o mesmo desempate para o par de Decimal.quantize.
function cents(row){
    const q=decimal(row.qtd,3),p=decimal(row.preco,2);
    if(!Number.isFinite(q+p))return NaN;
    const n=BigInt(Math.round(q*1000))*BigInt(Math.round(p*100)),base=n/1000n,r=n%1000n;
    return Number(base)+(r>500n||r===500n&&base%2n===1n?1:0);
}
async function main(){
    const repo=await repository(), a=await repo.get('metadata',ACTIVE), d=(await current(repo))?.data;
    if(!d?.listas_rua||a.carga_id!==d.carga_id||a.environment_id!==d.environment_id)throw Error('Reabra a carga autorizada.');
    const {fornecedores,produtos,periodos,bases,hoje}=d.listas_rua;
    const scope={actor_id:a.actor_id,environment_id:a.environment_id,device_id:a.device_id,carga_id:a.carga_id};
    const same=o=>o.type===type&&Object.entries(scope).every(([k,v])=>o[k]===v);
    const ops=(await repo.all('operations')).filter(o=>same(o)&&o.status!=='cancelada');
    const key=o=>String(o.payload.id||o.aggregate_id);
    const label=o=>o.confirmacao_servidor?'Confirmada #'+o.confirmacao_servidor.record_id:o.ultimo_erro_descarga?'Revisar':o.rascunho?'Rascunho':'Salva no celular';
    const index=$('#listas-celular'), aviso=$('#lista-local-aviso');
    if(index||aviso){
        for(const op of ops){
            if(aviso&&key(op)!==aviso.dataset.id)continue;
            const link=node('a',label(op)+' · '+(op.payload.id?'#'+op.payload.id:'Nova')+' · '+fornecedores[op.payload.fornecedor]?.nome+' · '+money(op.payload.total),'listas-fornecedor-btn');
            link.href=editor+'#'+key(op);
            (index||aviso).append(link,node('br'));
        }
        if(ops.length&&index)index.prepend(node('strong','No celular · abaixo, listas originais da carga'),node('br'));
        return;
    }
    const id=location.hash.slice(1);
    let op=ops.find(o=>key(o)===id);
    if(op&&await hash(op.payload)!==op.fingerprint)throw Error('A lista salva está inconsistente. Dados preservados.');
    if(id&&!op&&!bases[id])throw Error('Lista não encontrada nesta carga.');
    let model=structuredClone(op?.payload||bases[id]||{id:null,fornecedor:null,itens:[],original:'0.00',dia:hoje});
    if(!op){model.carga=a.carga_id;model.selo=d.listas_rua.selo;}
    const template=$('#modeloCardListaFornecedor');
    let manual=op?.inclusao||null,failed=false;
    const list=$('#lr-itens'),supplier=$('#lr-fornecedor'),period=$('#lr-periodo'),save=$('#lr-salvar'),
          status=$('#lr-status'),discard=$('#lr-descartar'),field=$('#lista-rua fieldset'),search=$('#lr-busca input');
    const local=op?.aggregate_id||crypto.randomUUID(),operation=op?.operation_id||crypto.randomUUID();
    const frozen=!!op?.comando_descarga;
    let pending=Promise.resolve(),revision=0,view='todos',dirty=false;
    const active=()=>model.itens.filter(i=>i.estado!=='removido');
    function totals(){
        const rows=active(),sum=rows.reduce((s,i)=>s+cents(i),0);
        model.total=Number.isFinite(sum)?(sum/100).toFixed(2):null;
        $('#lr-total').textContent='Sugestão original '+money(model.original)+' · Total '+(model.total?money(model.total):'—');
        if(template){
            const picked=rows.filter(i=>i.estado==='pego');
            const part=picked.reduce((s,i)=>s+cents(i),0);
            $('#lr-progresso').textContent='Pendentes: '+(rows.length-picked.length)+' · Total previsto: '+(model.total?money(model.total):'—')+' · Confirmados: '+picked.length;
            $('#lr-confirmados').textContent='Produtos confirmados: '+picked.length+' · Total confirmado: '+(Number.isFinite(part)?money(part/100):'—');
        }
        save.disabled=!!manual||frozen||!dirty||!model.fornecedor||!rows.length||!model.total||sum>=1e11||
            rows.some(i=>!produtos[i.produto]||!(decimal(i.qtd,3)>0));
    }
    async function persist(snapshot,mode,inclusao){
        const fingerprint=await hash(snapshot),now=operationTime(a);
        const result=await navigator.locks.request('modo-rua-descarga',async()=>repo.transaction(['metadata','operations','history'],true,(tx,done)=>{
            const meta=tx.objectStore('metadata'),store=tx.objectStore('operations');
            meta.get(ACTIVE).onsuccess=e=>{
                if(e.target.result?.carga_id!==a.carga_id)return tx.abort();
                meta.get('device').onsuccess=e=>{
                    const device=e.target.result;
                    if(device?.id!==a.device_id)return tx.abort();
                    store.getAll().onsuccess=e=>{
                        const old=e.target.result.find(o=>same(o)&&o.status!=='cancelada'&&(o.aggregate_id===local||model.id&&o.payload.id===model.id));
                        if(old?.operation_id!==op?.operation_id||old?.version!==op?.version||old?.comando_descarga&&!old.conflito_lista)return tx.abort();
                        if(mode==='discard'||mode==='copy'||mode==='central'){
                            if(!old||mode==='discard'&&!old.rascunho||mode!=='discard'&&!old.conflito_lista)return tx.abort();
                            store.put({...old,status:'cancelada'});
                            if(mode!=='copy'){
                                if(mode==='discard'&&old.anterior)store.put(old.anterior);
                                done(null);return;
                            }
                        }
                        const copy=mode==='copy',draft=mode!=='save';
                        const row={...scope,modo_rua:true,type,status:'pendente',schema_version:1,
                            operation_id:copy?crypto.randomUUID():operation,aggregate_id:copy?crypto.randomUUID():local,
                            version:(old?.version||0)+1,sequence:reserveSequence(meta,device).sequence,
                            created_at:copy?now:old?.created_at||now,updated_at:now,payload:snapshot,fingerprint,rascunho:draft};
                        if(draft&&!copy&&old)row.anterior=old.rascunho?old.anterior:old;
                        if(draft&&inclusao&&!copy)row.inclusao=inclusao;
                        store.put(row);done(row);
                    };
                };
            };
        }));
        op=result;
        if(result&&!id)history.replaceState(null,'','#'+key(result));
        const c=new BroadcastChannel('modo-rua-pedidos');c.postMessage('listas');c.close();
    }
    function write(mode='draft',snapshot=structuredClone(model)){
        const n=++revision,inclusao=structuredClone(manual);
        status.textContent='Salvando no celular…';
        pending=pending.then(()=>persist(snapshot,mode,inclusao)).then(()=>{
            if(mode==='copy'||mode==='discard'||mode==='central'){if(mode==='copy'){history.replaceState(null,'','#'+key(op));location.reload();}else location.replace('/compras/listas-fornecedor/');return;}
            if(n!==revision)return;
            failed=false;dirty=mode==='draft';discard.hidden=!dirty;
            status.textContent=dirty?'Rascunho salvo no celular. Confirme para descarregar.':'Salva no celular para descarga.';
            field.disabled=false;totals();
        }).catch(()=>{
            failed=true;status.textContent='Não foi possível salvar. Confira o espaço e se a lista mudou em outra aba. Seus campos continuam nesta tela.';
            field.disabled=false;dirty=true;totals();
        });
    }
    function changed(redraw=false){
        dirty=true;if(redraw)render();totals();write();
    }
    function entry(pid){
        const p=produtos[pid],[vendido,sugestao]=p.analise[model.periodo];
        return {id:null,produto:Number(pid),nome:p.nome,unidade:p.unidade,assinatura:p.assinatura,
            estoque:p.estoque,minimo:p.minimo,pedidos:p.pedidos,vendido,sugestao,qtd:String(Number(sugestao)||1),
            preco:String(p.preco??''),estado:'pendente'};
    }
    // Cargas anteriores ainda podem conter a marcação antiga no dispositivo.
    function card(row){
        const p=produtos[row.produto],box=node('article',null,'lr-card');
        box.dataset.produto=row.produto;
        box.append(node('strong',row.nome+' · '+row.unidade));
        if(!p){box.append(node('p','Cadastro indisponível. Confira no depósito.'));return box;}
        row.assinatura=p.assinatura;
        box.append(node('div','Cadastro '+(p.preco==null?'—':money(p.preco))+(row.estoque_original!=null?' · Estoque inicial '+qty(row.estoque_original):''),'lr-meta'));
        const grid=node('div',null,'lr-grid');
        const cell=(title,value)=>{
            const el=node('label');el.append(node('small',title),value);grid.append(el);
        };
        for(const [label,n] of [['Na carga',p.estoque],['Mínimo',p.minimo],['Vendido',p.analise[model.periodo][0]],['Pedidos',p.pedidos],['Sugestão',row.sugestao]])cell(label,node('b',qty(n)));
        const subtotal=node('b'),update=()=>subtotal.textContent=Number.isFinite(cents(row))?money(cents(row)/100):'—';
        for(const [title,k] of [['Desejado','qtd'],['Preço R$','preco']]){
            const input=node('input');input.name=k;input.inputMode='decimal';input.setAttribute('aria-label',title+' '+row.nome);
            input.value=k==='qtd'&&Number.isFinite(decimal(row[k],3))?qty(row[k]):String(row[k]).replace('.',',');
            input.oninput=()=>{row[k]=input.value.replace(',','.');update();changed();};
            input.onblur=()=>{if(Number.isFinite(decimal(row[k],k==='qtd'?3:2)))input.value=k==='qtd'?qty(row[k]):Number(row[k]).toFixed(2).replace('.',',');};
            cell(title,input);
        }
        update();cell('Subtotal',subtotal);box.append(grid);
        const actions=node('div',null,'lr-actions'),details=node('div');details.hidden=true;
        for(const h of p.historico)details.append(node('div',h.data+' · '+h.fornecedor+' · '+qty(h.quantidade)+' '+h.unidade+' · '+money(h.preco)));
        if(!p.historico.length)details.textContent='Sem compras registradas.';
        const move=state=>{row.estado=state;changed(true);};
        const pego=row.estado==='pego';
        if(pego)box.classList.add('lr-pego');
        actions.append(button('Histórico',()=>details.hidden=!details.hidden));
        if(row.estado==='removido')actions.append(button('Restaurar',()=>move('pendente')));
        else actions.append(button(pego?'Desmarcar':'Peguei',()=>move(pego?'pendente':'pego')),
            button('Editar',()=>grid.querySelector('input').select()),button('Remover',()=>move('removido')));
        box.append(actions,details);return box;
    }
    const price=n=>Number.isFinite(n)?n.toFixed(2).replace('.',','):'';
    function historyFor(p,details){
        details.replaceChildren();
        if(!p.historico.length)details.textContent='Sem compras registradas.';
        for(const h of p.historico){
            const line=node('div',null,'sugestao-historico-item');
            for(const text of [h.data,h.fornecedor,qty(h.quantidade)+' '+h.unidade,money(h.preco)])line.append(node('div',text));
            details.append(line);
        }
    }
    function bindAmounts(row,p,inputs,notify){
        const [q,c,u,total]=inputs;
        const factor=Number(p.fator)>0?Number(p.fator):1;
        const update=()=>{
            if(document.activeElement!==u)u.value='fator' in p?price(decimal(row.preco,2)/factor):'';
            if(document.activeElement!==total)total.value=price(cents(row)/100);
        };
        q.value=Number.isFinite(decimal(row.qtd,3))?qty(row.qtd):row.qtd;
        c.value=String(row.preco).replace('.',',');
        u.readOnly=!('fator' in p);
        update();
        for(const el of inputs){
            el.oninput=()=>{
                row.qtd=q.value.replace(',','.');
                if(el===u||el===total){
                    const n=decimal(el.value,2);
                    c.value=price(el===u?n*factor:n/decimal(row.qtd,3));
                }
                row.preco=c.value.replace(',','.');
                update();notify();
            };
            el.onblur=()=>{
                if(Number.isFinite(decimal(row.preco,2)))c.value=price(Number(row.preco));
                update();
            };
        }
    }
    function productCard(row){
        const p=produtos[row.produto];
        if(!p)return card(row);
        const box=template.content.firstElementChild.cloneNode(true),get=s=>box.querySelector(s);
        box.classList.add('lr-card');box.dataset.produto=box.dataset.produtoId=row.produto;
        row.assinatura=p.assinatura;
        get('.sugestao-mobile-produto').textContent=row.nome;
        get('.lr-cadastro').textContent='Cadastro '+(p.preco==null?'—':money(p.preco))+(row.estoque_original!=null?' · Estoque inicial '+qty(row.estoque_original):'');
        const values=[qty(p.estoque),qty(p.minimo),qty(p.analise[model.periodo][0]),qty(p.pedidos),qty(row.sugestao),row.unidade];
        get('.sugestao-mobile-label').textContent='Estoque na carga';
        box.querySelectorAll('.sugestao-mobile-grid>div').forEach((cell,i)=>{
            (cell.querySelector('.sugestao-pedidos')||cell.lastElementChild).textContent=values[i];
        });
        const details=get('[data-historico-card]'),toggle=get('[data-historico-toggle]');
        historyFor(p,details);
        toggle.onclick=()=>{details.hidden=!details.hidden;toggle.setAttribute('aria-expanded',String(!details.hidden));};
        const fields=[...box.querySelectorAll('.sugestao-mobile-edit input')];
        const unit=fields.pop();unit.value=row.unidade;unit.readOnly=true;
        fields[0].name='qtd';fields[1].name='preco';
        for(const input of [...fields,unit])input.setAttribute('aria-label',input.getAttribute('aria-label')+' '+row.nome);
        bindAmounts(row,p,fields,()=>changed());
        const actions=get('.sugestao-mobile-edit-actions');
        actions.classList.add('lr-actions');
        const [edit,take,remove]=actions.children;
        const move=state=>{row.estado=state;changed(true);};
        if(row.estado==='pego'){
            box.className='sugestao-item-lista-mobile lr-card lr-pego';
            const head=node('div',null,'sugestao-item-lista-mobile-topo');
            unit.classList.add('sugestao-item-lista-unidade-input');
            head.append(node('span',row.nome),unit);
            const amounts=node('div',null,'sugestao-item-lista-mobile-grid');
            for(const [i,title] of ['Quantidade','Preço compra'].entries()){
                amounts.append(node('label',title,'sugestao-mobile-label'),fields[i]);
            }
            const total=node('div',null,'sugestao-item-lista-mobile-total');
            const extra=node('details',null,'sugestao-item-detalhes'),each=node('div');
            const show=()=>{
                total.textContent='Total: '+(Number.isFinite(cents(row))?money(cents(row)/100):'—');
                each.textContent='Preço unitário: '+(fields[2].value||'—');
            };
            extra.append(node('summary','Estoque e detalhes'),get('.lr-cadastro'),get('.sugestao-mobile-grid'),each);
            amounts.oninput=show;show();
            remove.textContent='Remover';
            take.textContent='Devolver à pré-lista';take.classList.add('sugestao-devolver-lista-mobile');
            actions.append(take);
            box.replaceChildren(head,amounts,total,extra,get('.sugestao-historico-mobile'),actions);
        }
        take.onclick=()=>move(row.estado==='pego'?'pendente':'pego');
        remove.onclick=()=>move('removido');
        if(row.estado==='removido'){
            edit.hidden=remove.hidden=true;take.textContent='Restaurar';take.onclick=()=>move('pendente');
            fields.forEach(el=>el.disabled=true);
        }else{
            let previous;
            const cancel=button('Cancelar edição',()=>{
                Object.assign(row,previous);changed(true);
            });
            cancel.hidden=true;cancel.className='sugestao-btn sugestao-btn-secondary';
            if(row.estado==='pego')edit.after(cancel);
            const editing=on=>{
                if(on)previous={qtd:row.qtd,preco:row.preco};
                cancel.hidden=!on;
                fields.forEach(el=>el.readOnly=!on);
                if(!('fator' in p))fields[2].readOnly=true;
                edit.textContent=on?'Confirmar':'Editar';
                if(on){fields[0].focus();fields[0].select();}
            };
            editing(false);
            edit.onclick=()=>{
                if(!fields[0].readOnly&&(!(decimal(row.qtd,3)>0)||!Number.isFinite(cents(row)))){
                    status.textContent='Confira a quantidade e o preço.';fields[0].focus();return;
                }
                editing(fields[0].readOnly);
            };
        }
        return box;
    }
    function render(){
        if(template){
            $('#fornecedorBuscaSugestao').value=fornecedores[model.fornecedor]?.nome||'';
            const picked=$('#itensListaMobileLista'),removed=$('#lr-removidos');
            list.replaceChildren();picked.replaceChildren();removed.lastElementChild.replaceChildren();
            for(const row of model.itens){
                const parent=row.estado==='pego'?picked:row.estado==='removido'?removed.lastElementChild:list;
                parent.append(productCard(row));
            }
            removed.hidden=!removed.lastElementChild.childElementCount;
            if(!list.childElementCount)list.textContent=model.fornecedor?'Nenhum produto pendente.':'Escolha o fornecedor para começar.';
            if(!picked.childElementCount)picked.textContent='Toque em Peguei nos produtos da pré-lista.';
            const dates=period.value.split('/').map(s=>s.split('-').reverse().join('/'));
            $('#lr-inicio').value=dates[0];$('#lr-fim').value=dates[1]||'';
            $('#btnToggleAdicionarProdutosMobile').disabled=!model.fornecedor;
            totals();return;
        }
        const rows=model.itens.filter(i=>view==='todos'?i.estado!=='removido':i.estado===view);
        list.replaceChildren(...rows.map(card));
        if(!rows.length)list.append(node('p',model.fornecedor?'Nenhum item nesta seleção.':'Escolha o fornecedor para começar.'));
        const filters=$('#lr-filtros');filters.replaceChildren();
        for(const [k,title] of [['todos','Todos'],['pendente','Pré-lista'],['pego','Peguei'],['removido','Removidos']]){
            const b=button(title+' '+model.itens.filter(i=>k==='todos'?i.estado!=='removido':i.estado===k).length,()=>{view=k;render();});
            b.setAttribute('aria-pressed',view===k);filters.append(b);
        }
        search.disabled=!model.fornecedor;totals();
    }
    function suggest(){
        if((manual||model.itens.length)&&!confirm('Substituir os itens atuais pelas sugestões do novo período ou fornecedor?')){
            supplier.value=model.fornecedor;period.value=model.periodo;return;
        }
        model.fornecedor=Number(supplier.value)||null;
        model.periodo=period.value;view='todos';
        model.itens=(fornecedores[model.fornecedor]?.produtos||[]).map(entry)
            .filter(i=>produtos[i.produto].auto&&Number(i.sugestao)>0);
        model.original=(model.itens.reduce((s,i)=>s+cents(i),0)/100).toFixed(2);
        search.value='';search.oninput();changed(true);
    }
    for(const [k,f] of Object.entries(fornecedores).sort((a,b)=>a[1].nome.localeCompare(b[1].nome)))supplier.add(new Option(f.nome,k));
    for(const [k,n] of Object.entries(periodos))period.add(new Option(n+' dias',k));
    if(model.periodo&&!periodos[model.periodo]){
        const [first,last]=model.periodo.split('/').map(Date.parse);
        const days=1+(last-first)/86400000;
        period.add(new Option(days===1?'1 dia':days+' dias',model.periodo));
    }
    supplier.value=model.fornecedor||'';period.value=model.periodo||Object.keys(periodos).find(k=>periodos[k]===30);
    supplier.disabled=period.disabled=!!model.id;
    supplier.onchange=()=>{
        const ciclo=fornecedores[supplier.value]?.ciclo;
        period.value=Object.keys(periodos).find(k=>periodos[k]===ciclo)||period.value;
        suggest();
    };
    period.onchange=()=>{if(supplier.value)suggest();};
    if(template){
        const back=$('#lr-voltar'),arrival=$('#lr-chegada');
        arrival.value=model.chegada||'';
        arrival.onchange=()=>{model.chegada=arrival.value||null;changed();};
        const query=$('#fornecedorBuscaSugestao'),choices=$('#fornecedorSugestoes');
        function resetQuery(){
            query.value=fornecedores[model.fornecedor]?.nome||'';
            choices.classList.remove('aberta');
        }
        query.readOnly=!!model.id;
        resetQuery();
        function findSupplier(){
            if(query.readOnly)return;
            const term=norm(query.value.trim());
            choices.replaceChildren();
            for(const option of supplier.options){
                if(!option.value||!norm(option.text).includes(term))continue;
                const b=button(option.text,()=>{
                    if(supplier.value!==option.value){
                        supplier.value=option.value;supplier.onchange();
                    }
                    resetQuery();
                });
                b.className='sugestao-autocomplete-opcao';
                b.onmousedown=e=>e.preventDefault();
                choices.append(b);
            }
            choices.classList.add('aberta');
        }
        query.oninput=findSupplier;
        query.onfocus=()=>{query.select();findSupplier();};
        query.onkeydown=e=>{
            if(e.key==='Enter'&&choices.childElementCount===1)choices.firstChild.click();
            if(e.key==='Escape')resetQuery();
        };
        document.addEventListener('pointerdown',event=>{
            if(!query.parentElement.contains(event.target))resetQuery();
        },true);
        query.parentElement.onfocusout=e=>{
            if(e.relatedTarget&&!query.parentElement.contains(e.relatedTarget))resetQuery();
        };
        if(model.id){
            back.href='/compras/listas-fornecedor/'+model.id+'/ver/';
            $('.sugestao-subtitle').textContent='Altere os itens da lista salva e grave novamente a mesma lista. Não gera compra, estoque nem financeiro.';
        }
        for(const link of document.querySelectorAll('#lista-rua .sugestao-actions a')){
            link.onclick=async event=>{
                event.preventDefault();
                let last;
                do{last=pending;await last;}while(pending!==last);
                if(failed){status.scrollIntoView();return;}
                if(link.pathname===editor){history.replaceState(null,'',editor);location.reload();}
                else location.assign(link.href);
            };
        }
        const toggle=$('#btnToggleAdicionarProdutosMobile'),area=$('#areaAdicionarProdutosManual'),
              add=$('#btnAdicionarProdutoSugestao'),matches=$('#produtoManualSugestoes'),
              msg=$('#msgAdicionarProdutoSugestao'),hist=$('#produtoManualHistoricoMobile');
        const inputs=['Qtd','PrecoCompra','PrecoUnitario','Total'].map(k=>$('#produtoManual'+k));
        function expand(open){
            area.classList.toggle('sugestao-manual-recolhida-mobile',!open);
            toggle.setAttribute('aria-expanded',String(open));
            if(open)search.focus();
        }
        toggle.onclick=()=>{
            if(manual&&toggle.getAttribute('aria-expanded')==='true'){
                if(!confirm('Cancelar a inclusão deste produto? Os demais itens serão mantidos.'))return;
                select(null);search.value='';changed();
            }
            expand(toggle.getAttribute('aria-expanded')!=='true');
        };
        function select(row){
            manual=row;matches.replaceChildren();msg.textContent='';
            toggle.textContent=row?'Cancelar inclusão':'+ Escolher produto';
            add.disabled=!row;hist.hidden=!row;
            inputs.forEach(el=>{el.disabled=!row;el.value='';});
            const p=produtos[row?.produto];
            for(const [k,v] of Object.entries({Estoque:p?.estoque,Minimo:p?.minimo,Vendido:p?.analise[model.periodo][0],Pedidos:p?.pedidos}))
                $('#produtoManual'+k).textContent=qty(v);
            $('#produtoManualUnidade').textContent=row?.unidade||'—';
            if(!row)return;
            search.value=row.nome;
            historyFor(p,hist);
            bindAmounts(row,p,inputs,()=>changed());
        }
        select(manual);
        if(manual)expand(true);
        search.oninput=()=>{
            if(manual){select(null);changed();}
            matches.replaceChildren();
            const q=norm(search.value.trim());
            if(!q||!model.fornecedor)return;
            for(const [pk,p] of Object.entries(produtos).filter(([k,p])=>norm(p.nome).includes(q)||k===q).slice(0,20)){
                const old=model.itens.find(i=>i.produto===Number(pk));
                const b=button((old?old.estado==='removido'?'Restaurar ':'Na lista · ':'')+p.nome+' · '+p.unidade,()=>{
                    select(old?structuredClone(old):entry(pk));
                    changed();inputs[0].focus();inputs[0].select();
                });
                b.className='sugestao-btn sugestao-btn-secondary';
                b.disabled=!!old&&old.estado!=='removido';matches.append(b);
            }
            if(!matches.children.length)matches.textContent='Nenhum produto encontrado.';
        };
        add.onclick=()=>{
            if(!manual||!(decimal(manual.qtd,3)>0)||!Number.isFinite(cents(manual))){
                msg.textContent='Confira a quantidade e o preço.';return;
            }
            const old=model.itens.find(i=>i.produto===manual.produto);
            if(old&&old.estado!=='removido'){msg.textContent='Produto já incluído.';return;}
            manual.estado='pendente';
            if(old)Object.assign(old,manual);else model.itens.unshift(manual);
            select(null);search.value='';expand(false);changed(true);
        };
    }else search.oninput=()=>{
        const matches=$('#lr-busca div'),q=norm(search.value.trim());matches.replaceChildren();
        if(!q)return;
        for(const [pk,p] of Object.entries(produtos).filter(([k,p])=>norm(p.nome).includes(q)||k===q).slice(0,20)){
            const old=model.itens.find(i=>i.produto===Number(pk));
            const b=button((old?old.estado==='removido'?'Restaurar ':'Na lista · ':'Adicionar ')+p.nome+' · '+p.unidade,()=>{
                if(old)old.estado='pendente';else model.itens.unshift(entry(pk));
                view='todos';search.value='';matches.replaceChildren();changed(true);
            });
            b.disabled=old&&old.estado!=='removido';matches.append(b);
        }
        if(!matches.children.length)matches.textContent='Nenhum produto encontrado.';
    };
    $('#lista-rua h1').textContent=model.id?'Editar Lista por Fornecedor #'+model.id:'Nova Lista por Fornecedor';
    field.disabled=frozen||!!model.legada;
    if(model.legada&&!frozen){
        const start=node('div');
        const begin=pego=>{
            model.legada=false;
            for(const i of model.itens)i.estado=pego?'pego':'pendente';
            start.remove();field.disabled=false;changed(true);
        };
        start.append(node('p','Lista antiga. Como iniciar a coleta?'),button('Começar na pré-lista',()=>begin(false)),button('Já peguei todos',()=>begin(true)));
        field.before(start);
    }
    dirty=!!op?.rascunho;
    discard.hidden=!dirty;
    status.textContent=op?.ultimo_erro_descarga||(op?label(op):'');
    if(frozen&&!op.confirmacao_servidor&&!op.conflito_lista)status.textContent='Envio iniciado. Descarregue novamente para conferir o resultado.';
    discard.onclick=()=>{if(confirm('Descartar apenas este rascunho e voltar à última versão salva?'))write('discard');};
    save.onclick=()=>{save.disabled=field.disabled=true;discard.hidden=true;write('save');};
    const copy=$('#lr-copia');
    copy.hidden=!op?.conflito_lista;
    if(op?.conflito_lista){
        const central=button('Manter versão do depósito',()=>{
            if(confirm('Arquivar as alterações do celular sem enviá-las? A lista do depósito será mantida.'))write('central');
        });
        copy.after(central);
    }
    copy.onclick=()=>{
        if(!confirm('Preservar a lista do depósito e revisar os itens locais em outra lista independente?'))return;
        if(active().some(i=>!produtos[i.produto])){status.textContent='Há produtos indisponíveis. Confira a versão do depósito.';return;}
        const nova=structuredClone(model);nova.id=null;nova.versao=null;nova.dia=hoje;
        nova.itens=active().map(i=>({...entry(i.produto),qtd:i.qtd,preco:i.preco,estado:i.estado}));
        write('copy',nova);
    };
    if(model.id&&!fornecedores[model.fornecedor]){field.disabled=true;status.textContent='Fornecedor indisponível. Confira no depósito.';}
    render();
}
main().catch(e=>{const el=$('#lr-status')||$('#listas-celular')||$('#lista-local-aviso');if(el)el.textContent=e.message;});
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload();});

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
        save.disabled=frozen||!dirty||!model.fornecedor||!rows.length||!model.total||sum>=1e11||
            rows.some(i=>!produtos[i.produto]||!(decimal(i.qtd,3)>0));
    }
    async function persist(snapshot,mode){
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
        const n=++revision;
        status.textContent='Salvando no celular…';
        pending=pending.then(()=>persist(snapshot,mode)).then(()=>{
            if(mode==='copy'||mode==='discard'||mode==='central'){if(mode==='copy'){history.replaceState(null,'','#'+key(op));location.reload();}else location.replace('/compras/listas-fornecedor/');return;}
            if(n!==revision)return;
            dirty=mode==='draft';discard.hidden=!dirty;
            status.textContent=dirty?'Rascunho salvo no celular. Confirme para descarregar.':'Salva no celular para descarga.';
            field.disabled=false;totals();
        }).catch(()=>{
            status.textContent='Não foi possível salvar. Confira o espaço e se a lista mudou em outra aba. Seus campos continuam nesta tela.';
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
    function render(){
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
        if(model.itens.length&&!confirm('Substituir os itens atuais pelas sugestões do novo período ou fornecedor?')){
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
    for(const [k,n] of Object.entries(periodos))period.add(new Option(n+' dias · até '+hoje.split('-').reverse().join('/'),k));
    if(model.periodo&&!periodos[model.periodo])period.add(new Option(model.periodo.split('/').map(s=>s.split('-').reverse().join('/')).join(' a '),model.periodo));
    supplier.value=model.fornecedor||'';period.value=model.periodo||Object.keys(periodos).find(k=>periodos[k]===30);
    supplier.disabled=period.disabled=!!model.id;
    supplier.onchange=()=>{
        const ciclo=fornecedores[supplier.value]?.ciclo;
        period.value=Object.keys(periodos).find(k=>periodos[k]===ciclo)||period.value;
        suggest();
    };
    period.onchange=()=>{if(supplier.value)suggest();};
    search.oninput=()=>{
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
    $('#lista-rua h1').textContent=model.id?'Editar Lista #'+model.id:'Nova Lista por Fornecedor';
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

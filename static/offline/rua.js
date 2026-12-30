import {repository,current,load,ACTIVE,announce,logout,workerReady,isPending} from './rua-store.js?v=incremental-2';
const $=id=>document.getElementById(id),actor=document.body.dataset.ruaActor||'';
const repo=await repository();let record=null,busy=false,controller=null;
function status(text,kind='success'){$('rua-status').textContent=text;$('rua-status').className='rua-status rua-'+kind;}
function resetMode(text='Modo Rua encerrado'){
    record=null;$('rua-mode').textContent=text;$('rua-mode').classList.remove('rua-mode-active');
    $('rua-info').textContent='';$('rua-count-clients').textContent='—';$('rua-count-products').textContent='—';
}
async function pending(){
    const cid=record?.data.actor.id||actor,env=record?.data.environment_id;
    const ops=await repo.all('operations');
    const count=ops.filter(o=>isPending(o)&&String(o.actor_id)===cid&&(!env||o.environment_id===env)).length;
    $('rua-count-pending').textContent=count;
    const active=await repo.get('metadata',ACTIVE);
    $('rua-load').disabled=busy||!!active||!actor||count>0||navigator.onLine===false;
    if(!busy){
        const label=active?.painel_pendente?'Carga salva • painel pendente':'Modo Rua carregado';
        $('rua-load').textContent=active?label:'Carregar Modo Rua';
        if(active && active.actor_id===actor){
            $('rua-mode').textContent=label;
            $('rua-return').hidden=false;
            $('rua-return').textContent=active.painel_pendente?'Tentar abrir o painel novamente':'Voltar ao painel central';
        }else $('rua-return').hidden=true;
        $('rua-load').classList.toggle('rua-primary',!record);
    }
    if($('rua-unload'))$('rua-unload').disabled=busy||!record&&(!actor||count===0)||navigator.onLine===false;
    $('rua-load').title=active||count?'Conclua a descarga antes de carregar novamente.':'';
    $('rua-pending').textContent=count?'Movimentações preservadas, aguardando a etapa de descarga.':'Nenhuma movimentação do Modo Rua pendente de descarga.';
}
function show(r){
    record=r;if(!r)return;
    $('rua-mode').classList.add('rua-mode-active');
    $('rua-load').classList.remove('rua-primary');
    $('rua-count-clients').textContent=r.data.clientes.length;$('rua-count-products').textContent=r.data.produtos.length;
    $('rua-info').textContent=r.data.actor.name+' · Carga de '+new Date(r.data.gerado_em).toLocaleString('pt-BR',{timeZone:'America/Belem'});
    $('rua-return').hidden=false;
    if(r.data.interface_version!==2)status('A carga foi preservada. Carregue novamente para preparar as telas habituais.','processing');
    void pending();
}
window.addEventListener('beforeunload',e=>{if(busy){e.preventDefault();e.returnValue='';}});
$('rua-unload')?.addEventListener('click',async()=>{
 if(busy||!record&&!actor)return;busy=true;const button=$('rua-unload');button.disabled=true;button.setAttribute('aria-busy','true');button.textContent='Descarregando…';await pending();
 try{
  const m=await import('./rua-descarga.js');
  const result=await m.unload(p=>status(p.texto,'processing'),actor);
  if(result.encerrado)resetMode();
  status(result.confirmadas+' movimentação(ões) confirmada(s): '+result.por_tipo.pedidos+' pedido(s), '+result.por_tipo.recebimentos+' recebimento(s), '+result.por_tipo.checklists+' checklist(s). '+(result.por_tipo.envios?result.por_tipo.envios+' envio(s) de comprovante confirmado(s). ':'')+(result.listas.length?'Listas confirmadas: #'+result.listas.join(', #')+'. ':'')+result.pendentes+' pendente(s).'+(result.encerrado?' Descarga concluída; Modo Rua encerrado.':' Modo Rua permanece ativo.')+(result.conflitos.length?'\n'+result.conflitos.join('\n'):''),result.pendentes?'error':'success');
 }catch(e){status('Não foi possível concluir a descarga: '+e.message+' A carga e a fila foram preservadas.','error');}
 finally{busy=false;button.textContent='Descarregar Modo Rua';button.setAttribute('aria-busy','false');await pending();}
});
document.addEventListener('submit',async e=>{
    if(!e.target.matches('form[data-auth-session]'))return;
    e.preventDefault();controller?.abort();
    try{await logout(e.target,repo);}
    catch{status('Não foi possível bloquear a carga local. Tente sair novamente.','error');}
},true);
$('rua-load').addEventListener('click',async()=>{
    if(busy&&controller&&!$('rua-load').disabled){controller.abort();return;}
    if(busy)return;busy=true;$('rua-load').disabled=true;$('rua-load').setAttribute('aria-busy','true');
    controller=new AbortController();const leave=()=>controller.abort();window.addEventListener('pagehide',leave,{once:true});
    try{
        if(!actor)throw new Error('Conecte-se e entre novamente para carregar. A carga existente permanece preservada.');
        show(await load(repo,actor,(text,waiting=false)=>{
            $('rua-load').disabled=!waiting;
            $('rua-load').textContent=waiting?'Cancelar espera':text;
            status(text,'processing');
        },controller.signal));
        status('Carga salva. Abrindo o painel local…','processing');
        await abrirPainel(record.data.carga_id);
    }catch(e){status(controller.signal.aborted?'Carga cancelada. A base e as movimentações foram preservadas.':e.message,'error');}
    finally{window.removeEventListener('pagehide',leave);busy=false;controller=null;try{show(await current(repo,actor));}catch{}$('rua-load').setAttribute('aria-busy','false');await pending();}
});
async function abrirPainel(id){
    const active=await repo.get('metadata',ACTIVE);
    if(!active || active.actor_id!==actor || active.carga_id!==id || active.origin!==location.origin)
        throw Error('A carga mudou. Reabra o Modo Rua.');
    const worker=navigator.serviceWorker.controller;
    const canal=new MessageChannel();
    try{
        const ok=worker && await new Promise(resolve=>{
            const timer=setTimeout(()=>resolve(false),10000);
            canal.port1.onmessage=e=>{clearTimeout(timer);resolve(e.data.active && e.data.carga===id);};
            worker.postMessage({type:'modo-rua-verificar-painel',carga:id},[canal.port2]);
        });
        if(!ok || worker!==navigator.serviceWorker.controller || (await repo.get('metadata',ACTIVE))?.carga_id!==id)throw Error();
    }catch{
        console.warn('modo_rua_painel','controle_indisponivel');
        throw Error('Não foi possível confirmar a navegação local. Tente abrir o painel novamente.');
    }finally{canal.port1.close();}
    busy=false;
    location.assign('/');
}
let abrindo=false;
document.addEventListener('click',async e=>{
    if(!e.target.closest('a[href="/"]'))return;
    e.preventDefault();
    if(busy || abrindo)return;
    abrindo=true;
    try{
        const active=await repo.get('metadata',ACTIVE);
        if(!active && !record){location.assign('/');return;}
        status('Conferindo o painel local…','processing');
        await abrirPainel(record?.data.carga_id || active.carga_id);
    }
    catch{status('Carga preservada. Tente abrir o painel novamente.','error');}
    finally{abrindo=false;}
});
async function connectivity(){
    let state=navigator.onLine===false?'offline':'unknown';
    if(state!=='offline')try{const r=await fetch('/api/offline/health/?conectividade=1',{cache:'no-store',signal:AbortSignal.timeout(5000)});if(r.ok&&(await r.json()).ok)state='online';}catch{}
    $('rua-connection').textContent=state==='online'?'Online':state==='offline'?'Offline':'Conexão não confirmada';
    $('rua-connection').className='rua-connection '+state;
    await pending();
}
await current(repo,actor).then(show).catch(e=>status(e.message,'error'));
const testes=JSON.parse(document.getElementById('rua-pedidos-teste-autorizados')?.textContent||'null');
// Atualização de recursos não pode bloquear a consulta da carga preservada.
if(record&&navigator.onLine)void workerReady().catch(()=>{});
if(testes&&actor)try{
    const ids=await (await import('./rua-testes-pedidos.js')).mark(repo,testes,actor);
    if(ids.length)status('Pedidos de teste preservados e bloqueados para descarga: '+ids.join(' · '));
}catch(e){status(e.message,'error');}
const recebimentosTeste=JSON.parse(document.getElementById('rua-recebimentos-teste-autorizados')?.textContent||'null');
if(recebimentosTeste&&actor)try{
 const util=await import('./rua-testes-recebimentos.js');
 if(recebimentosTeste.ids_confirmados){const ids=await util.mark(repo,recebimentosTeste,actor);status('Recebimentos de teste preservados e bloqueados para descarga: '+ids.join(' · '));}
 else {const rows=await util.identify(repo,recebimentosTeste,actor);status('Recebimentos de teste identificados, ainda não marcados: '+rows.map(o=>o.operation_id+' — '+o.payload.cliente+' — R$ '+o.payload.valor+' — '+o.payload.data_recebimento+' — '+o.payload.responsavel_snapshot).join(' · '));}
}catch(e){status(e.message,'error');}
if(!record)await pending().catch(()=>{$('rua-count-pending').textContent='—';});
const checklistTeste=JSON.parse(document.getElementById('rua-checklists-teste-autorizados')?.textContent||'null');
if(checklistTeste&&actor)try{
 const t=await import('./rua-testes-checklists.js');
 const rows=checklistTeste.ids_confirmados?await t.mark(repo,checklistTeste,actor):(await t.identify(repo,checklistTeste,actor)).map(o=>o.operation_id);
 status((checklistTeste.ids_confirmados?'Checklists de teste protegidos: ':'Checklists de teste identificados, ainda não marcados: ')+rows.join(' · '));
}catch(e){status(e.message,'error');}
async function contextCheck(event){
    if(busy){if(event?.type==='message')controller?.abort();return;}
    const active=await repo.get('metadata',ACTIVE);
    if(!active){if(record){resetMode();status('Modo Rua encerrado em outra aba. A carga e o histórico foram preservados.');}await pending();return;}
    if(active.actor_id!==actor){resetMode('Modo Rua indisponível para este usuário');await pending();return;}
    if(!record||active.carga_id!==record.data.carga_id)show(await current(repo,actor));
    await pending();
}
if(typeof BroadcastChannel!=='undefined')new BroadcastChannel('modo-rua-carga').onmessage=contextCheck;
window.addEventListener('focus',contextCheck);await pending();
window.addEventListener('pageshow',contextCheck);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)void contextCheck();});
if(typeof BroadcastChannel!=='undefined')new BroadcastChannel('modo-rua-pedidos').onmessage=pending;
void connectivity();window.addEventListener('online',connectivity);window.addEventListener('offline',connectivity);setInterval(connectivity,30000);

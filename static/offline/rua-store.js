import {openDB, Repository} from './core.js';
import './rua-conteudo.js';

export const ACTIVE = 'modo-rua:ativo';
export const unloadedKey=a=>'modo-rua:descarga-concluida:'+JSON.stringify([a.environment_id,a.actor_id,a.device_id]);
export async function lastUnloaded(repo,actor,environment=''){
    const device=await repo.get('metadata','device');
    if(!device)return null;
    const markers=(await repo.all('metadata')).filter(m=>m.key.startsWith('modo-rua:descarga-concluida:')&&m.actor_id===actor&&m.device_id===device.id&&m.origin===location.origin&&(!environment||m.environment_id===environment)).sort((a,b)=>b.finalizado_em.localeCompare(a.finalizado_em));
    const last=markers[0];if(!last)return null;
    const ops=await repo.all('operations');
    return ops.some(o=>isPending(o)&&o.actor_id===actor&&o.device_id===device.id&&o.environment_id===last.environment_id)?null:last;
}
export const isPending = o => o.modo_rua&&!['confirmada','cancelada'].includes(o.status)
    &&!(['modo_rua.pedido','modo_rua.recebimento','modo_rua.checklist_entrega'].includes(o.type)&&o.nao_descarregar===true&&o.status==='teste_preservado');
export const SNAPSHOT_PREFIX = 'modo-rua:carga:';
const PREPARATION_PREFIX = 'modo-rua:preparacao:';
const CHANNEL = 'modo-rua-carga';
export function announce() {
    if (typeof BroadcastChannel==='undefined') return;
    const channel=new BroadcastChannel(CHANNEL);channel.postMessage('contexto');channel.close();
}

export async function digest(bytes) {
    return [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))]
        .map(n => n.toString(16).padStart(2, '0')).join('');
}

export async function repository() { return new Repository(await openDB()); }

export async function logout(form,repo){
    await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(ACTIVE));announce();
    if(!form.querySelector('[name=csrfmiddlewaretoken]')?.value){
        const r=await fetch('/api/offline/session/?csrf=1',{cache:'no-store'}),s=await r.json();
        if(!r.ok||!s.authenticated||!s.csrf_token)throw new Error('A carga local foi bloqueada. Conecte-se para concluir a saída do sistema.');
        const input=document.createElement('input');input.type='hidden';input.name='csrfmiddlewaretoken';input.value=s.csrf_token;form.append(input);
    }
    form.submit();
}

export async function current(repo, actor = '') {
    const active = await repo.get('metadata', ACTIVE);
    if (active && actor && active.actor_id !== actor) {
        await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(ACTIVE));
        announce();
        return null;
    }
    if (!active || active.origin !== location.origin) return null;
    const record = await repo.get('snapshots', SNAPSHOT_PREFIX + active.carga_id);
    if (!record || record.sha256 !== active.sha256 || record.data.actor.id !== active.actor_id
        || record.data.device_id !== active.device_id) throw new Error('Carga incompleta. Conecte-se e carregue novamente.');
    return record;
}

export function validate(data, device, actor, environment) {
    const arrays = ['clientes','produtos','contas','pedidos','itens_pedido','entregas','itens_notas',
        'checklists','tarefas','itens_locacao','preferencias','recursos','comercial_itens'];
    if (data.schema_version !== 1 || data.somente_consulta !== true || !data.carga_id
        || data.actor?.id !== actor || data.device_id !== device || data.origin !== environment || !data.environment_id
        || !data.comerciais || arrays.some(k => !Array.isArray(data[k]))) throw new Error('Carga inválida ou de outro usuário/dispositivo.');
    for (const key of ['clientes','produtos','contas','pedidos','entregas','tarefas']) {
        const ids = data[key].map(r => r.id);
        if (new Set(ids).size !== ids.length) throw new Error('Carga contém registros duplicados.');
    }
    for (const c of data.clientes) for (const cond of ['vista','prazo']) {
        const r = data.comerciais[String(c.id)]?.[cond];
        if (!Array.isArray(r?.sugestoes) || !Array.isArray(r?.oportunidades?.sugestoes)
            || r.oportunidades.total !== r.oportunidades.sugestoes.length
            || [...r.sugestoes,...r.oportunidades.sugestoes].some(i=>!Number.isInteger(i)||!data.comercial_itens[i])) throw new Error('Dados comerciais incompletos.');
    }
}

async function deviceId(repo) {
    // Não avançar a sequência das operações antigas durante uma simples leitura/preparação.
    return repo.transaction(['metadata'], true, (tx, done) => {
        const store = tx.objectStore('metadata');
        store.get('device').onsuccess = e => {
            const device = e.target.result || {key:'device',id:crypto.randomUUID(),sequence:0};
            store.put(device); done(device.id);
        };
    });
}

export async function workerReady() {
    const reg = await navigator.serviceWorker.register('/service-worker.js', {scope:'/',updateViaCache:'none'});
    await reg.update();
    const worker = reg.installing || reg.waiting;
    if (worker && worker.state !== 'activated') await new Promise((resolve,reject) => {
        const timeout=setTimeout(() => reject(new Error('Não foi possível preparar a navegação offline.')),30000);
        function check() {
            if (worker.state === 'activated') {clearTimeout(timeout);resolve();}
            if (worker.state === 'redundant') {clearTimeout(timeout);reject(new Error('Atualização offline interrompida.'));}
        }
        worker.addEventListener('statechange',check);check();
    });
    await navigator.serviceWorker.ready;
}

const LAST_BASE='modo-rua:ultima-base';
const localDigest=data=>digest(new TextEncoder().encode(JSON.stringify(data)));

async function reusable(repo,identity,device){
    const last=await repo.get('metadata',LAST_BASE);
    if(!last||!identity.escopo_rua||last.scope!==identity.escopo_rua||last.device!==device||
        typeof CompressionStream==='undefined'||!globalThis.RuaConteudo.incorporar)return null;
    const record=await repo.get('snapshots',SNAPSHOT_PREFIX+last.id);
    const d=record?.data;
    if(!d?.incremental?.indice||d.carga_id!==last.id||d.incremental.escopo!==last.scope||
       d.actor?.id!==identity.actor_id||d.device_id!==device||d.origin!==location.origin||
       d.environment_id!==identity.environment_id||await localDigest(d)!==last.digest)return null;
    return d;
}

const belem=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Belem',year:'numeric',month:'2-digit',day:'2-digit'});
const monotonic=()=>performance.timeOrigin+performance.now();
export function operationTime(active){
    const anchor=active.relogio;
    return new Date(anchor?anchor.server+Math.max(0,monotonic()-anchor.local):Date.now()).toISOString();
}

class NewDay extends Error {}

// Somente o 429 identificado pelo servidor é uma recusa anterior à admissão.
export function busyDelay(headers,attempt,elapsed){
    const value=headers.get('Retry-After')||'';
    const minimum=/^\d+$/.test(value)?Number(value)*1000:Date.parse(value)-Date.parse(headers.get('Date'));
    const delay=Math.max(minimum,Math.min(30000,10000*1.5**attempt))+Math.floor(Math.random()*1000);
    if(!Number.isFinite(delay)||elapsed+delay>240000||attempt>=10)
        throw Error('O servidor continua ocupado. Tente novamente mais tarde. A carga anterior foi preservada.');
    return delay;
}

function pause(ms,signal){
    return new Promise((resolve,reject)=>{
        if(signal.aborted){reject(new DOMException('Interrompido','AbortError'));return;}
        const abort=()=>{clearTimeout(timer);reject(new DOMException('Interrompido','AbortError'));};
        const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve();},ms);
        signal.addEventListener('abort',abort,{once:true});
    });
}

export async function load(repo, actor, progress, signal) {
    if (!navigator.locks || !navigator.serviceWorker || !window.isSecureContext || typeof DecompressionStream==='undefined')
        throw new Error('Use uma origem HTTPS e um navegador compatível. No notebook, localhost é permitido.');
    return navigator.locks.request(CHANNEL, {ifAvailable:true}, async lock => {
        if (!lock) throw new Error('Já existe um carregamento em outra aba.');
        try{return await prepare();}
        catch(e){
            if(!(e instanceof NewDay)||signal?.aborted)throw e;
            progress('Mudou o dia. Atualizando a carga…');
            return prepare();
        }
    });
    async function prepare(){
        const pending = (await repo.all('operations')).some(isPending);
        if (pending) throw new Error('Há movimentações do Modo Rua para descarregar. A carga anterior foi preservada.');
        if (await repo.get('metadata',ACTIVE)) throw new Error('Modo Rua carregado. Conclua a descarga antes de carregar novamente.');
        // Atualizar o worker antes da requisição longa, não após sua conclusão.
        await workerReady();
        // Só uma carga solicitada explicitamente exige autenticação remota.
        // Navegação local não consulta nem renova a sessão do servidor.
        const sessionBefore=await fetch('/api/offline/session/?csrf=1&rua=1',{cache:'no-store',signal});
        const beforeIdentity=await sessionBefore.json();
        if(!sessionBefore.ok||!beforeIdentity.authenticated||beforeIdentity.actor_id!==actor||!beforeIdentity.csrf_token)
            throw new Error('Entre novamente com o usuário autorizado. A carga anterior foi preservada.');
        const device = await deviceId(repo), started=performance.now();
        progress('Preparando os dados…');
        const protocolo=globalThis.RuaConteudo.blocos?'blocos1':'';
        const incremental=Boolean(protocolo&&beforeIdentity.escopo_rua&&globalThis.RuaConteudo.incorporar);
        const base=incremental?await reusable(repo,beforeIdentity,device):null;
        const token=base?.incremental.indice||'';
        const preparationKey=PREPARATION_PREFIX+JSON.stringify([beforeIdentity.environment_id,actor,device,location.origin,protocolo,beforeIdentity.escopo_rua,beforeIdentity.dia_rua,base?.carga_id]);
        let attempt=await repo.get('metadata',preparationKey);
        const serverNow=Date.parse(beforeIdentity.relogio_rua)||Date.now();
        if(!attempt||serverNow-attempt.created_at<0||serverNow-attempt.created_at>=15*60*1000){
            attempt={key:preparationKey,tentativa:crypto.randomUUID(),created_at:serverNow};
            await repo.put('metadata',attempt);
        }
        const preparo=new AbortController(),cancelar=()=>preparo.abort();
        if(signal?.aborted)cancelar();
        signal?.addEventListener('abort',cancelar,{once:true});
        let prazo=setTimeout(cancelar,240000),retries=0;
        const startWait=performance.now();
        let response,bytes,headersAt;const tentativa=attempt.tentativa;
        try{
            do{
                const headers={'X-CSRFToken':beforeIdentity.csrf_token,'X-Modo-Rua-Tentativa':tentativa};
                if(incremental&&beforeIdentity.dia_rua)headers['X-Modo-Rua-Dia']=beforeIdentity.dia_rua;
                response=await fetch('/api/modo-rua/carga/?device_id='+encodeURIComponent(device)+(protocolo?'&paginas=blocos1':'')+(incremental?'&incremental=1':''), {method:'POST',body:token||null,credentials:'same-origin',redirect:'error',headers,cache:'no-store',signal:preparo.signal});
                if(response.status===429&&response.headers.get('X-Modo-Rua-Ocupado')==='1'){
                    const delay=busyDelay(response.headers,retries++,performance.now()-startWait);
                    progress('Outra carga está em andamento. Tentaremos novamente em '+Math.ceil(delay/1000)+' segundos.',true);
                    await pause(delay,preparo.signal);
                    progress('Preparando os dados…',false);
                    clearTimeout(prazo);
                    prazo=setTimeout(cancelar,240000);
                    continue;
                }
                if(response.status!==202)break;
                const state=await response.json();
                if(state.status!=='preparando'||state.tentativa!==tentativa)throw new Error('Acompanhamento da preparação não confirmado. A carga local foi preservada.');
                progress('Preparando os dados… Aguardando a mesma tentativa.');
                await pause(10000,preparo.signal);
            }while(true);
            if (!response.ok){
                let erro;try{erro=await response.json();}catch{}
                if(erro?.code==='virada_dia'){
                    await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(preparationKey));
                    throw new NewDay('O dia mudou. Carregue novamente.');
                }
                if(erro?.code==='preparacao_indisponivel')await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(preparationKey));
                throw new Error([401,403].includes(response.status)?'Entre novamente com o usuário autorizado. A carga anterior foi preservada.':erro?.erro||'Não foi possível preparar a carga (HTTP '+response.status+'). Tente novamente.');
            }
            headersAt=performance.now();
            bytes=await response.arrayBuffer();
        }catch(e){
            console.warn('modo_rua_carga_interrompida',{tentativa,ms:Math.round(performance.now()-started),http:response?.status||null,erro:e.name,abortada:preparo.signal.aborted});
            if(preparo.signal.aborted&&!signal?.aborted)throw new Error('O tempo de preparação terminou. A carga anterior foi preservada. Tente novamente.');
            if(e instanceof TypeError)throw new Error('A conexão foi interrompida. A tentativa foi preservada para recuperação. Tente Carregar novamente; a carga e as movimentações locais foram preservadas.');
            throw e;
        }finally{clearTimeout(prazo);signal?.removeEventListener('abort',cancelar);}
        const received=performance.now();
        const sha=await digest(bytes);
        if (sha !== response.headers.get('X-Carga-SHA256')) throw new Error('A carga não passou na verificação de integridade.');
        const data=JSON.parse(new TextDecoder().decode(bytes));
        validate(data,device,actor,location.origin);
        if(data.incremental){
            if(data.incremental.escopo!==beforeIdentity.escopo_rua)throw Error('Permissões alteradas. Carregue novamente.');
            if(data.incremental.reutilizadas)await globalThis.RuaConteudo.incorporar(data,base);
        }
        progress('Preparando as telas para uso sem internet…');
        const cacheName='modo-rua-'+data.carga_id, cache=await caches.open(cacheName);
        // Nunca reutilizar respostas HTML diretamente do Cache Storage.
        const previous=(await caches.keys()).filter(n=>n.startsWith('modo-rua-')&&n!==cacheName).reverse().slice(0,2);
        const essenciais=new Set(['/','/pedidos/criar/']);
        let resourceBytes=0, promoted=false;
        try {
            const urls=new Set();
            for (const r of data.recursos) {
                if(signal?.aborted)throw new Error('Carregamento interrompido.');
                const target=new URL(r.url,location.origin);
                const page=data.paginas?.[r.url];
                if (target.origin!==location.origin || (!page && !target.pathname.startsWith('/static/') && !target.pathname.startsWith('/offline/assets/') && r.url!=='/modo-rua/shell/') || urls.has(r.url)) throw new Error('Recurso inválido na carga.');
                urls.add(r.url);
                let res,content;
                if(page){
                    content=await globalThis.RuaConteudo.pagina(data,page);
                    // Toda página é validada agora. As demais já estão integralmente
                    // no snapshot e usam o reconstrutor existente do Service Worker.
                    if(!essenciais.has(r.url))res=null;
                    else if(typeof CompressionStream!=='undefined'){
                        const compressed=await new Response(new Blob([content]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();
                        res=new Response(compressed,{headers:{'Content-Type':'application/octet-stream','X-Modo-Rua-Gzip':'1'}});
                    }else res=new Response(content,{headers:{'Content-Type':'text/html; charset=utf-8'}});
                }else{
                    if(target.pathname.startsWith('/static/'))for(const name of previous){
                        const saved=await(await caches.open(name)).match(r.url);
                        if(!saved?.ok||saved.redirected)continue;
                        const candidate=await saved.clone().arrayBuffer();
                        if(candidate.byteLength===r.bytes&&await digest(candidate)===r.sha256){res=saved;content=candidate;break;}
                    }
                    if(!res){
                        res=await fetch(r.url,{cache:'no-store',signal,headers:{'X-Modo-Rua-Preparar':'1'}});
                        content=await res.clone().arrayBuffer();
                    }
                }
                if (res&&(!res.ok || res.redirected)) throw new Error('Uma das telas não pôde ser preparada.');
                if (content.byteLength !== r.bytes || await digest(content) !== r.sha256) throw new Error('As telas foram atualizadas durante a carga. Carregue novamente.');
                resourceBytes+=content.byteLength;
                if(res)await cache.put(r.url,res);
            }
            if(Object.keys(data.paginas||{}).some(u=>!urls.has(u)))throw Error('Página ausente do manifesto.');
            if (!urls.has('/modo-rua/shell/') || !urls.has('/static/offline/core.js') ||
                (data.interface_version===2 && !urls.has('/'))) throw new Error('Recursos incompletos.');
            if (signal?.aborted) throw new Error('Carregamento interrompido.');
            if (navigator.storage?.persist) await navigator.storage.persist().catch(() => false);
            // Reconfere a sessão somente nesta ação explícita, imediatamente antes da ativação.
            const fingerprint=await localDigest(data);
            const validated=performance.now();
            const requestedAt=monotonic();
            const session=await fetch('/api/offline/session/?rua=1',{cache:'no-store',signal});
            const identity=await session.json();
            const relogio={server:Date.parse(identity.relogio_rua),local:(requestedAt+monotonic())/2};
            if (!session.ok || !identity.authenticated || identity.actor_id!==actor || identity.environment_id!==data.environment_id||
                (data.incremental&&identity.escopo_rua!==data.incremental.escopo))
                throw new Error('Usuário ou sessão mudou durante a carga. A carga anterior foi preservada.');
            const mudouDia=()=>data.incremental&&(!Number.isFinite(relogio.server)||
                identity.dia_rua!==data.incremental.dia||identity.dia_rua!==data.entregas_dia_padrao||
                identity.dia_rua!==belem.format(new Date(data.gerado_em))||
                identity.dia_rua!==belem.format(new Date(operationTime({relogio}))));
            if(mudouDia())
                throw new NewDay('O dia mudou. Carregue novamente.');
            const record={key:SNAPSHOT_PREFIX+data.carga_id,data,sha256:sha,
                bytes:bytes.byteLength,resource_bytes:resourceBytes,carregamento_ms:performance.now()-started};
            const saving=performance.now();
            let crossed=false;
            await repo.transaction(['metadata','snapshots','operations'],true,(tx) => {
                tx.objectStore('operations').getAll().onsuccess=e => {
                    if (signal?.aborted || e.target.result.some(isPending)) {tx.abort();return;}
                    if(mudouDia()){crossed=true;tx.abort();return;}
                    tx.objectStore('snapshots').put(record);
                    tx.objectStore('metadata').put({key:LAST_BASE,id:data.carga_id,device,
                        scope:data.incremental?.escopo,digest:fingerprint});
                    tx.objectStore('metadata').delete(preparationKey);
                    tx.objectStore('metadata').delete(unloadedKey({environment_id:data.environment_id,actor_id:actor,device_id:device}));
                    tx.objectStore('metadata').put({key:ACTIVE,carga_id:data.carga_id,actor_id:actor,
                        relogio:Number.isFinite(relogio.server)?relogio:null,
                        environment_id:data.environment_id,origin:location.origin,device_id:device,sha256:sha,cache_name:cacheName,
                        interface_version:data.interface_version||1,painel_pendente:true,
                        tempos_painel:{ate_cabecalhos:Math.round(headersAt-started),
                            transferencia:Math.round(received-headersAt),validacao_e_cache:Math.round(validated-received)}});
                };
            }).catch(e=>{
                if(crossed)throw new NewDay('O dia mudou. Carregue novamente.');
                throw e;
            });
            promoted=true;
            announce();
            // Atualiza apenas o contexto do worker; não transmite movimentações.
            await navigator.serviceWorker.ready;
            const channel=new MessageChannel();
            await new Promise((resolve,reject)=>{
                const timeout=setTimeout(()=>{channel.port1.close();reject(new Error('A carga foi gravada, mas falta confirmar a ativação das telas. Reabra Modo Rua.'));},10000);
                channel.port1.onmessage=e=>{clearTimeout(timeout);channel.port1.close();
                    e.data.active && e.data.carga===data.carga_id ? resolve() :
                        reject(new Error('Carga salva. Tente abrir o painel novamente.'));};
                const worker=navigator.serviceWorker.controller;
                if(!worker){clearTimeout(timeout);channel.port1.close();reject(new Error('Carga salva. Reabra o Modo Rua para confirmar a navegação local.'));return;}
                worker.postMessage({type:'modo-rua-contexto'},[channel.port2]);
            });
            const stored=performance.now();
            try{localStorage.setItem('modo-rua:tempos-carga',JSON.stringify({
                quando:Date.now(),gravacao_e_ativacao:Math.round(stored-saving),
                total:Math.round(stored-started)
            }));}catch{/* Diagnóstico opcional, sem interferir na carga. */}
            // Fora da promoção. Se a coleta falhar, tentar de novo no próximo ciclo.
            try{
                await repo.transaction(['metadata','snapshots','operations'],true,tx=>{
                    tx.objectStore('operations').getAll().onsuccess=e=>{
                        if(e.target.result.some(isPending))return;
                        tx.objectStore('metadata').get(ACTIVE).onsuccess=e=>{
                            if(e.target.result?.carga_id!==data.carga_id)return;
                            const store=tx.objectStore('snapshots');
                            store.getAllKeys().onsuccess=e=>{
                                for(const k of e.target.result)if(String(k).startsWith(SNAPSHOT_PREFIX)&&k!==record.key)store.delete(k);
                            };
                        };
                    };
                });
                for(const name of await caches.keys())if(/^modo-rua-[0-9a-f-]{36}$/.test(name)&&name!==cacheName)await caches.delete(name);
            }catch(e){console.warn('Limpeza da carga anterior adiada.',e.name);}
            record.tempos={ate_cabecalhos:headersAt-started,transferencia:received-headersAt,
                validacao_e_cache:validated-received,gravacao_e_ativacao:stored-saving,total:performance.now()-started};
            return record;
        } catch (e) {
            // Somente cache incompleto desta tentativa; nenhum snapshot/operação é apagado.
            if(!promoted)await caches.delete(cacheName);throw e;
        }
    }
}

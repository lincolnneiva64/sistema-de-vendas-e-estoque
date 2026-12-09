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

export async function load(repo, actor, progress, signal) {
    if (!navigator.locks || !navigator.serviceWorker || !window.isSecureContext || typeof DecompressionStream==='undefined')
        throw new Error('Use uma origem HTTPS e um navegador compatível. No notebook, localhost é permitido.');
    return navigator.locks.request(CHANNEL, {ifAvailable:true}, async lock => {
        if (!lock) throw new Error('Já existe um carregamento em outra aba.');
        const pending = (await repo.all('operations')).some(isPending);
        if (pending) throw new Error('Há movimentações do Modo Rua para descarregar. A carga anterior foi preservada.');
        if (await repo.get('metadata',ACTIVE)) throw new Error('Modo Rua carregado. Conclua a descarga antes de carregar novamente.');
        // Atualizar o worker antes da requisição longa, não após sua conclusão.
        await workerReady();
        // Só uma carga solicitada explicitamente exige autenticação remota.
        // Navegação local não consulta nem renova a sessão do servidor.
        const sessionBefore=await fetch('/api/offline/session/?csrf=1',{cache:'no-store',signal});
        const beforeIdentity=await sessionBefore.json();
        if(!sessionBefore.ok||!beforeIdentity.authenticated||beforeIdentity.actor_id!==actor||!beforeIdentity.csrf_token)
            throw new Error('Entre novamente com o usuário autorizado. A carga anterior foi preservada.');
        const device = await deviceId(repo), started=performance.now();
        progress('Preparando os dados…');
        const protocolo=globalThis.RuaConteudo.blocos?'blocos1':'';
        const preparationKey=PREPARATION_PREFIX+JSON.stringify([beforeIdentity.environment_id,actor,device,location.origin,protocolo]);
        let attempt=await repo.get('metadata',preparationKey);
        if(!attempt||Date.now()-attempt.created_at<0||Date.now()-attempt.created_at>=15*60*1000){
            attempt={key:preparationKey,tentativa:crypto.randomUUID(),created_at:Date.now()};
            await repo.put('metadata',attempt);
        }
        const preparo=new AbortController(),cancelar=()=>preparo.abort();
        if(signal?.aborted)cancelar();
        signal?.addEventListener('abort',cancelar,{once:true});
        const prazo=setTimeout(cancelar,180000);
        let response,bytes;const tentativa=attempt.tentativa;
        try{
            do{
                response=await fetch('/api/modo-rua/carga/?device_id='+encodeURIComponent(device)+(protocolo?'&paginas=blocos1':''), {method:'POST',credentials:'same-origin',redirect:'error',headers:{'X-CSRFToken':beforeIdentity.csrf_token,'X-Modo-Rua-Tentativa':tentativa},cache:'no-store',signal:preparo.signal});
                if(response.status!==202)break;
                const state=await response.json();
                if(state.status!=='preparando'||state.tentativa!==tentativa)throw new Error('Acompanhamento da preparação não confirmado. A carga local foi preservada.');
                progress('Preparando os dados… Aguardando a mesma tentativa.');
                await new Promise((resolve,reject)=>{
                    if(preparo.signal.aborted){reject(new DOMException('Interrompido','AbortError'));return;}
                    const abort=()=>{clearTimeout(timer);reject(new DOMException('Interrompido','AbortError'));};
                    const timer=setTimeout(()=>{preparo.signal.removeEventListener('abort',abort);resolve();},10000);
                    preparo.signal.addEventListener('abort',abort,{once:true});
                });
            }while(true);
            if (!response.ok){
                let erro;try{erro=await response.json();}catch{}
                if(erro?.code==='preparacao_indisponivel')await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(preparationKey));
                throw new Error([401,403].includes(response.status)?'Entre novamente com o usuário autorizado. A carga anterior foi preservada.':erro?.erro||'Não foi possível preparar a carga (HTTP '+response.status+'). Tente novamente.');
            }
            bytes=await response.arrayBuffer();
        }catch(e){
            console.warn('modo_rua_carga_interrompida',{tentativa,ms:Math.round(performance.now()-started),http:response?.status||null,erro:e.name,abortada:preparo.signal.aborted});
            if(preparo.signal.aborted&&!signal?.aborted)throw new Error('A preparação excedeu três minutos. A carga anterior foi preservada. Tente novamente.');
            if(e instanceof TypeError)throw new Error('A conexão foi interrompida. A tentativa foi preservada para recuperação. Tente Carregar novamente; a carga e as movimentações locais foram preservadas.');
            throw e;
        }finally{clearTimeout(prazo);signal?.removeEventListener('abort',cancelar);}
        const sha=await digest(bytes);
        if (sha !== response.headers.get('X-Carga-SHA256')) throw new Error('A carga não passou na verificação de integridade.');
        const data=JSON.parse(new TextDecoder().decode(bytes));
        validate(data,device,actor,location.origin);
        progress('Preparando as telas para uso sem internet…');
        const cacheName='modo-rua-'+data.carga_id, cache=await caches.open(cacheName);
        // Apenas arquivos estáticos públicos são reaproveitados. Preços, saldos,
        // HTML e demais dados privados sempre pertencem à nova fotografia.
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
            if (!urls.has('/modo-rua/shell/') || !urls.has('/static/offline/core.js') ||
                (data.interface_version===2 && !urls.has('/'))) throw new Error('Recursos incompletos.');
            if (signal?.aborted) throw new Error('Carregamento interrompido.');
            if (navigator.storage?.persist) await navigator.storage.persist().catch(() => false);
            // Reconfere a sessão somente nesta ação explícita, imediatamente antes da ativação.
            const session=await fetch('/api/offline/session/',{cache:'no-store',signal});
            const identity=await session.json();
            if (!session.ok || !identity.authenticated || identity.actor_id!==actor || identity.environment_id!==data.environment_id)
                throw new Error('Usuário ou sessão mudou durante a carga. A carga anterior foi preservada.');
            const record={key:SNAPSHOT_PREFIX+data.carga_id,data,sha256:sha,
                bytes:bytes.byteLength,resource_bytes:resourceBytes,carregamento_ms:performance.now()-started};
            await repo.transaction(['metadata','snapshots','operations'],true,(tx) => {
                tx.objectStore('operations').getAll().onsuccess=e => {
                    if (signal?.aborted || e.target.result.some(isPending)) {tx.abort();return;}
                    tx.objectStore('snapshots').put(record);
                    tx.objectStore('metadata').delete(preparationKey);
                    tx.objectStore('metadata').delete(unloadedKey({environment_id:data.environment_id,actor_id:actor,device_id:device}));
                    tx.objectStore('metadata').put({key:ACTIVE,carga_id:data.carga_id,actor_id:actor,
                        environment_id:data.environment_id,origin:location.origin,device_id:device,sha256:sha,cache_name:cacheName,
                        interface_version:data.interface_version||1});
                };
            });
            promoted=true;
            announce();
            // Atualiza apenas o contexto do worker; não transmite movimentações.
            const registration=await navigator.serviceWorker.ready;
            const channel=new MessageChannel();
            await new Promise((resolve,reject)=>{
                const timeout=setTimeout(()=>{channel.port1.close();reject(new Error('A carga foi gravada, mas falta confirmar a ativação das telas. Reabra Modo Rua.'));},10000);
                channel.port1.onmessage=e=>{clearTimeout(timeout);channel.port1.close();e.data.active?resolve():reject(new Error('Ativação local não confirmada.'));};
                registration.active?.postMessage({type:'modo-rua-contexto'},[channel.port2]);
            });
            return record;
        } catch (e) {
            // Somente cache incompleto desta tentativa; nenhum snapshot/operação é apagado.
            if(!promoted)await caches.delete(cacheName);throw e;
        }
    });
}

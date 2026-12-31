// Refresh modules inherited from upstream, including independent sales drafts.
const CACHE = 'offline-pilot-shell-v57-checklist-observacoes';
if(typeof importScripts==='function')importScripts('/static/offline/rua-conteudo.js');
let ruaEnabled = false;
// A inicialização local pertence ao contexto real de Service Worker. Sem suas
// APIs, preservar o tratamento nativo do piloto suspenso, sem interceptação.
let ruaBooted = typeof importScripts !== 'function' || typeof indexedDB === 'undefined';
const ruaBoot = ruaBooted ? Promise.resolve() : ruaActive().then(active => {ruaEnabled=!!active;}).finally(()=>{ruaBooted=true;});
if(typeof importScripts==='function')importScripts('/static/offline/rua-dados.js?v=2');
if(typeof importScripts==='function')importScripts('/static/offline/rua-recebimentos-core.js');
if(typeof importScripts==='function')importScripts('/static/offline/rua-checklists-core.js');
self.addEventListener('message', event => {
    if(event.data?.type==='modo-rua-verificar-painel'){
        event.waitUntil((async()=>{
            let carga;
            try{
                const active=await ruaActive();
                ruaEnabled=!!active;
                if(!active?.carga_id || active.carga_id!==event.data.carga)return;
                const record=await ruaRecord(active);
                if(!record || record.data.interface_version!==2){
                    await ruaDiagnostico('snapshot_indisponivel');return;
                }
                const cache=await caches.open(active.cache_name);
                if(!await ruaPage(cache,'/',record.data))return;
                for(const url of ['/static/offline/rua-operacional.js','/static/offline/rua-operacional.css']){
                    const asset=await cache.match(url,{ignoreSearch:true});
                    const meta=record.data.recursos.find(r=>r.url===url);
                    if(!asset?.ok || !meta || !await ruaIntegro(new Uint8Array(await asset.arrayBuffer()),meta)){
                        await ruaDiagnostico('recurso_essencial');return;
                    }
                }
                carga=active.carga_id;
            }catch(error){await ruaDiagnostico('verificacao',error);}
            finally{event.ports[0]?.postMessage({active:!!carga,carga});}
        })());
        return;
    }
    if (event.data?.type !== 'modo-rua-contexto') return;
    event.waitUntil(ruaActive().then(active => {
        ruaEnabled=!!active;event.ports[0]?.postMessage({active:!!active?.carga_id,carga:active?.carga_id});
    }));
});
const ASSETS = ['/offline/', '/static/offline/core.js', '/static/offline/app.js', '/static/offline/pilot.css', '/static/offline/indicator.css', '/static/offline/presentation.js', '/static/offline/checklist.html', '/static/offline/checklist.js', '/static/offline/checklist-restore.js', '/static/offline/commercial.js', '/static/offline/commercial-ui.js'];
ASSETS.push('/offline/assets/2-8h-pickup/checklist.js');
ASSETS.push('/offline/revisao/', '/offline/vendas-shell/', '/static/offline/sales.js', '/static/offline/sales-drafts.js', '/static/offline/sales-draft-ui.js');
ASSETS.push(...['app.js', 'core.js', 'presentation.js', 'sales.js', 'sales-drafts.js',
    'sales-draft-ui.js', 'operation-details.js', 'sales-revisions.js', 'sales-revision-ui.js', 'commercial.js', 'commercial-ui.js',
    'checklist.js', 'checklist-restore.js'].map(file => '/offline/assets/2-8f/' + file));
ASSETS.push(...['app.js', 'operation-details.js', 'sales-draft-ui.js', 'sales-drafts.js', 'sales-revision-ui.js', 'sales-revisions.js', 'sales-stock.js', 'sales-closures.js'].map(file => '/offline/assets/2-8g-close/' + file));
ASSETS.push(...['sales.js','sales-drafts.js','sales-draft-ui.js','sales-stock.js','commercial.js','commercial-ui.js']
    .map(file => '/offline/assets/2-8f-fix/' + file));
ASSETS.push('/offline/assets/2-8g-sidebar/sales.js', '/offline/assets/2-8g-sidebar/sales-draft-ui.js');
ASSETS.push('/offline/assets/2-8g-rental-actions/sales.js', '/offline/assets/2-8g-rental-actions/sales-draft-ui.js');
ASSETS.push('/offline/assets/2-8g-auth-link/sales.js', '/offline/assets/2-8g-auth-link/sales-draft-ui.js');
ASSETS.push(...['app.js', 'sales.js', 'sales-draft-ui.js'].map(file => '/offline/assets/2-8i-local-auth/' + file));
ASSETS.push(...['app.js','core.js','sales.js','sales-draft-ui.js'].map(file => '/offline/assets/local-controlled-v1/' + file));
ASSETS.push('/offline/assets/2-8h-inventario/sales.js');
// New path bypasses workers that cached the previous sales module; no storage reset.
ASSETS.push('/offline/assets/connection-recovery-v1/sales.js', '/offline/assets/connection-recovery-v1/sales-draft-ui.js');
ASSETS.push(...['sales-draft-ui.js', 'sales-drafts.js', 'sales-stock.js'].map(file => '/offline/assets/sack-conversion-v1/' + file));
ASSETS.push(...['sales-draft-ui.js', 'local-sales.js'].map(file => '/offline/assets/sale-button-feedback-v1/' + file));
ASSETS.push(...['sales-costs.js', 'sales-drafts.js', 'sales-draft-ui.js', 'local-sales.js', 'sales-revisions.js', 'sales-revision-ui.js'].map(file => '/offline/assets/sale-cost-check-v1/' + file));
self.addEventListener('install', event => {
    // Chrome pode antecipar um GET ao reiniciar o worker (AutoPreload), mesmo
    // quando a resposta final vem do cache. A fonte precisa ser decidida pelo
    // nosso handler após consultar o Modo Rua, sem consulta comercial especulativa.
    if(typeof event.addRoutes==='function'&&typeof URLPattern==='function')
        event.waitUntil(event.addRoutes({condition:{urlPattern:new URLPattern({})},source:'fetch-event'}));
    if (self.OFFLINE_SUSPENDED) { event.waitUntil(self.skipWaiting()); return; }
    event.waitUntil((async () => {
        const cache = await caches.open(CACHE);
        for (const url of ASSETS) {
            const response = await fetch(url, {cache: 'reload'});
            if (!response.ok) throw new Error('Arquivo offline indisponível: ' + url);
            await cache.put(url, response);
        }
        // Activate the refreshed shell without forcing a reload during local work.
        await self.skipWaiting();
    })());
});
self.addEventListener('activate', event => {
    event.waitUntil((async () => {
        if (!self.OFFLINE_SUSPENDED) for (const key of await caches.keys()) if (key.startsWith('offline-pilot-shell-') && key !== CACHE) await caches.delete(key);
        await self.clients.claim();
    })());
});
self.addEventListener('fetch', event => {
    const url = new URL(event.request.url);
    // Preparação longa pertence à conexão da página, não ao ciclo de vida
    // do worker. Não repetir, buscar cache ou fabricar resposta para ela.
    if(url.origin===self.location.origin && url.pathname==='/api/modo-rua/carga/')return;
    // Uma aba pode ter fechado após gravar o marcador, antes de avisar o worker.
    const entradaLocal=event.request.mode==='navigate' && event.request.method==='GET' &&
        ['/', '/modo-rua/'].includes(url.pathname) && typeof indexedDB!=='undefined';
    if(url.origin===self.location.origin && (ruaEnabled || !ruaBooted || entradaLocal)) {
        event.respondWith((async()=>{
            await ruaBoot;
            const active=await ruaActive();
            if(!active){ruaEnabled=false;return fetch(event.request);}
            ruaEnabled=true;
            if(active.indisponivel)return ruaUnavailable(event.request,'Não foi possível ler a base local. Tente abrir o painel novamente.');
            try{return await ruaRequest(event.request,url,active);}
            catch(error){
                // Nunca repetir uma gravação ou transformar sua resposta em sucesso.
                if(event.request.mode!=='navigate'||event.request.method!=='GET')throw error;
                await ruaDiagnostico('leitura_local',error);
                return ruaUnavailable(event.request,'Falha ao ler a página local. Tente abrir o painel novamente.');
            }
        })());
        return;
    }
    // Modo Rua é independente do piloto suspenso. Somente consultas GET;
    // nunca interceptar POST, API, login ou gravações antigas.
    const ruaAssets = ['/static/offline/core.js','/static/offline/rua.js','/static/offline/rua-store.js','/static/offline/rua.css'];
    // A gestão da carga não substitui as telas operacionais. Cada uma terá
    // seu próprio template/adaptador local antes de ganhar navegação offline.
    const ruaNavigation = event.request.mode === 'navigate' && /^\/modo-rua\/$/.test(url.pathname);
    if (event.request.method === 'GET' && url.origin === self.location.origin && (ruaNavigation
        || ruaAssets.includes(url.pathname) && (ruaEnabled || url.pathname !== '/static/offline/core.js'))) {
        event.respondWith(fetch(event.request).catch(async () => {
            const active = await ruaActive();
            if (!active) return Response.error();
            const cache=await caches.open(active.cache_name);
            return await cache.match(ruaNavigation ? '/modo-rua/shell/' : url.pathname) || Response.error();
        }));
        return;
    }
    // Suspended means native networking: preserve redirects, tokens, HTTP errors
    // and the browser's reconnection behavior. Never synthesize a terminal page.
    if (self.OFFLINE_SUSPENDED) return;
    if (event.request.method === 'GET' && url.origin === self.location.origin && event.request.mode === 'navigate' && url.pathname === '/offline/revisao/') {
        event.respondWith(fetch(event.request, {cache:'no-store'}).catch(() => caches.match('/offline/revisao/', {cacheName:CACHE})));
        return;
    }
    if (event.request.method === 'GET' && url.origin === self.location.origin
        && event.request.mode === 'navigate' && url.pathname === '/vendas/') {
        event.respondWith((async () => {
            try { return await fetch(event.request, {cache: 'no-store'}); }
            catch { return (await caches.match('/offline/vendas-shell/', {cacheName: CACHE})) || Response.error(); }
        })());
        return;
    }
    if (event.request.method === 'GET' && url.origin === self.location.origin && event.request.mode === 'navigate'
        && (/^\/locacoes\/(checklist-operacional\/|tarefas-operacionais\/\d+\/conferencia-(entrega|recolhimento)\/)$/.test(url.pathname) || /^\/entregas\/\d+\/checklist\/$/.test(url.pathname))) {
        event.respondWith((async () => {
            // A slow online response is not evidence of offline operation.
            // Only a network failure may replace the requested page with the shell.
            try { return await fetch(event.request, {cache: 'no-store'}); }
            catch { return (await caches.match('/static/offline/checklist.html', {cacheName: CACHE})) || Response.error(); }
        })());
        return;
    }
    if (event.request.method !== 'GET' || url.origin !== self.location.origin || !ASSETS.includes(url.pathname)) return;
    event.respondWith((async () => {
        const cached = await caches.match(url.pathname, {cacheName: CACHE});
        return cached || fetch(event.request);
    })());
});

let ruaRecordCache=null;
async function ruaRecord(active){
    const pertence=r=>r?.sha256===active.sha256 && r?.data?.actor?.id===active.actor_id &&
        r.data.device_id===active.device_id && r.data.environment_id===active.environment_id &&
        r.data.origin===self.location.origin && r.data.carga_id===active.carga_id;
    if(pertence(ruaRecordCache))return ruaRecordCache;
    return new Promise(resolve=>{
        const req=indexedDB.open('vendas-offline-pilot',1);
        req.onerror=()=>resolve(null);
        req.onsuccess=()=>{
            const db=req.result,tx=db.transaction('snapshots','readonly');
            const get=tx.objectStore('snapshots').get('modo-rua:carga:'+active.carga_id);
            get.onsuccess=()=>{
                ruaRecordCache=pertence(get.result)?get.result:null;
                resolve(ruaRecordCache);
            };
            get.onerror=()=>resolve(null);tx.oncomplete=()=>db.close();
        };
    });
}
function ruaJSON(data,status=200){return new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json','Cache-Control':'no-store','X-Modo-Rua':'local'}});}
function ruaUnavailable(request,text){
    const seguro=String(text).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    if(request.mode==='navigate')return new Response(`<!doctype html><html lang="pt-br"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Modo Rua — Consulta indisponível</title>
    <style>body{margin:0;background:#f8fafc;color:#172033;font:16px system-ui,-apple-system,"Segoe UI",sans-serif}main{max-width:620px;margin:40px auto;padding:24px;background:white;border:1px solid #dbe3ee;border-radius:14px;box-shadow:0 3px 12px #e2e8f0}h1{font-size:1.5rem;margin:8px 0 18px}p{line-height:1.55}.modo{color:#64748b;font-weight:700;font-size:.85rem}.aviso{background:#fffbeb;border:1px solid #fcd34d;border-radius:8px;padding:14px}.acoes{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px}a{display:inline-block;padding:12px 16px;border:1px solid #94a3b8;border-radius:8px;text-decoration:none;color:#334155;font-weight:700}a.principal{background:#15803d;border-color:#15803d;color:white}a:focus-visible{outline:3px solid #60a5fa;outline-offset:3px}@media(max-width:660px){main{margin:16px 10px;padding:18px}.acoes{display:grid}.acoes a{text-align:center}}</style></head>
    <body><main aria-labelledby="rua-aviso-titulo"><span class="modo">MODO RUA · BASE LOCAL</span><h1 id="rua-aviso-titulo">Consulta indisponível nesta carga</h1><p class="aviso" role="status">${seguro}</p><p>Nenhuma movimentação foi enviada. A carga e os dados locais foram preservados.</p><nav class="acoes" aria-label="Retornar ao sistema"><a class="principal" href="/">Voltar ao painel central</a><a href="/entregas/">Voltar para Entregas do Dia</a><a href="/modo-rua/">Modo Rua</a></nav></main></body></html>`,{status:423,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
    return ruaJSON({sucesso:false,erro:text,mensagem:text,code:'modo_rua_somente_leitura'},423);
}
async function ruaDecoded(response){
    if(response.headers.get('X-Modo-Rua-Gzip')!=='1')return response;
    const raw=await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).text();
    return new Response(raw,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
}
async function ruaIntegro(bytes,meta){
    return bytes.byteLength===meta.bytes &&
        [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(n=>n.toString(16).padStart(2,'0')).join('')===meta.sha256;
}
async function ruaPage(cache,key,data,ignoreSearch=true){
    if(key!=='/'){
        const response=await cache.match(key,{ignoreSearch});
        if(response)return ruaDecoded(response);
    }
    // O HTML também integra o snapshot validado. Recuperar dele evita quebrar
    // retornos se uma entrada do Cache Storage for perdida, sem recorrer à rede.
    const page=data.paginas?.[key];
    if(!page){if(key==='/')await ruaDiagnostico('painel_ausente');return null;}
    let raw;
    if(key==='/'){
        try{
            const copy=await cache.match(key,{ignoreSearch});
            if(copy)raw=new Uint8Array(await (await ruaDecoded(copy)).arrayBuffer());
            else await ruaDiagnostico('cache_ausente');
        }catch(error){await ruaDiagnostico('cache_leitura',error);}
    }
    try{
        if(raw && !await ruaIntegro(raw,page)){await ruaDiagnostico('cache_integridade');raw=null;}
        if(!raw){
            raw=await globalThis.RuaConteudo.pagina(data,page);
            if(!await ruaIntegro(raw,page)){
                if(key==='/')await ruaDiagnostico('painel_integridade');
                return null;
            }
        }
        let body=raw;
        if(data.incremental){
            // Horário da geração ativa, aplicado somente ao contexto validado.
            const marker='<script type="application/json" id="rua-context">{"gerado_em": ';
            const html=new TextDecoder().decode(raw);
            body=html.replace(marker+'null,',()=>marker+JSON.stringify(data.gerado_em)+',');
        }
        return new Response(body,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
    }catch(error){if(key==='/')await ruaDiagnostico('painel_reconstrucao',error);return null;}
}
async function ruaRequest(request,url,active){
    if(request.method==='POST'&&url.pathname==='/api/modo-rua/descarga/'&&request.headers.get('X-Modo-Rua-Descarregar')==='1')return fetch(request,{cache:'no-store'});
    // Conferência de testes é uma ação explícita de manutenção no notebook;
    // a navegação habitual continua estritamente local.
    if(request.method==='GET'&&url.pathname==='/modo-rua/'&&url.searchParams.get('conferir_testes')==='1'&&['127.0.0.1','localhost'].includes(url.hostname))return fetch(request,{cache:'no-store'});
    if(!['GET','HEAD'].includes(request.method))return ruaUnavailable(request,'Gravação indisponível nesta etapa do Modo Rua. Nenhuma movimentação foi enviada.');
    const path=url.pathname,cache=await caches.open(active.cache_name);
    // A gestão da carga ativa também é local: consultar sessão/Django aqui
    // reintroduz a dependência do Neon (inclusive respostas HTTP 500/302).
    if((path==='/modo-rua/'||path==='/modo-rua/shell/')&&request.headers.get('X-Modo-Rua-Preparar')!=='1'){
        // O gerenciamento precisa continuar acessível mesmo se o snapshot não abrir.
        const shell=await cache.match('/modo-rua/shell/',{ignoreSearch:true});
        if(!shell)return ruaUnavailable(request,'A tela de gerenciamento não está disponível nesta carga. Os registros locais foram preservados.');
        const actor=String(active.actor_id).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
        const html=(await shell.text())
            // Cargas anteriores mantêm a tela original e seus dados, mas não
            // prendem o gerenciamento ao módulo antigo já guardado no navegador.
            .replace(/(\/static\/offline\/rua\.(?:js|css))(?:\?[^"'<>\s]*)?/g,'$1?v=incremental-2')
            .replace('data-rua-actor=""','data-rua-actor="'+actor+'"')
            .replace(/<button type="button" disabled title="A descarga[^"]*">Descarregar Modo Rua<\/button>/,'<button type="button" id="rua-unload" disabled>Descarregar Modo Rua</button>')
            .replace('Checklists de locações, vendas definitivas e descarga continuam bloqueados.','Vendas definitivas e checklists de locações continuam bloqueados. A descarga é somente manual.');
        return new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
    }
    const management=['/modo-rua/shell/','/api/offline/health/','/api/offline/session/','/api/modo-rua/carga/','/service-worker.js'];
    const managementAsset=/^\/static\/offline\/(core|rua|rua-conteudo|rua-store|rua-entry|rua-descarga|rua-testes-pedidos|rua-testes-recebimentos|rua-testes-checklists|rua-pedidos|rua-recebimentos|rua-recebimentos-core)\.(js|css)$/.test(path);
    if(management.includes(path)||managementAsset||(request.headers.get('X-Modo-Rua-Preparar')==='1'&&(path.startsWith('/static/')||path.startsWith('/offline/assets/')))) {
        try{const response=await fetch(request,{cache:'no-store'});if(!managementAsset||response.ok&&!response.redirected)return response;}catch{}
        return await cache.match(path,{ignoreSearch:true}) || Response.error();
    }
    const record=await ruaRecord(active);
    if(!record||record.data.interface_version!==2){
        await ruaDiagnostico(record?'interface_anterior':'snapshot_indisponivel');
        return ruaUnavailable(request,'Esta carga não pôde ser aberta. A carga anterior e as pendências foram preservadas.');
    }
    let data=record.data;
    const normalized=path==='/estoque'?'/':path.startsWith('/estoque/')?path.slice('/estoque'.length):path;
    let financas=null;
    if(normalized==='/clientes/autocomplete/'||normalized==='/contas-a-receber/'||normalized==='/receber-cliente/'||/^\/contas-a-receber\/cliente\/\d+\/receber\/$/.test(normalized)){
        financas=await ruaFinancas(active,data);
        data=financas.data;
    }
    const localPedido=normalized.match(/^\/pedidos\/local\/([0-9a-f-]{36})\/editar\/$/i);
    if((localPedido||normalized==='/pedidos/criar/')&&!url.searchParams.has('sugestoes_cliente_id')){
        const id=localPedido?.[1]||url.searchParams.get('rua_pedido');
        if(!id){const target=new URL(url);target.searchParams.set('rua_pedido',crypto.randomUUID());return Response.redirect(target,302);}
        if(!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id))return ruaUnavailable(request,'Identificador de pedido local inválido.');
        const db=await new Promise((resolve,reject)=>{const r=indexedDB.open('vendas-offline-pilot',1);r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});
        const orderKey='modo-rua:pedido:'+JSON.stringify([active.environment_id,active.actor_id,active.device_id,id]);
        const order=await new Promise((resolve,reject)=>{const tx=db.transaction('snapshots');const r=tx.objectStore('snapshots').get(orderKey);r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);tx.oncomplete=()=>db.close();});
        if(localPedido&&!order)return ruaUnavailable(request,'Este pedido local não pertence à carga deste usuário e dispositivo.');
        if(!localPedido&&order)return Response.redirect(new URL('/pedidos/local/'+id+'/editar/',url.origin),302);
        if(!(data.permissions||[]).includes(order?'estoque.change_pedido':'estoque.add_pedido'))return ruaUnavailable(request,'Sem permissão para gravar este pedido.');
        const page=await ruaPage(cache,'/pedidos/criar/',data);if(!page)return ruaUnavailable(request,'Atualize a carga para preparar Novo Pedido.');
        const config=JSON.stringify({id,version:order?.version||0,payload:order?.payload||null,carga_id:active.carga_id,command:crypto.randomUUID()}).replace(/</g,'\\u003c');
        const html=(await page.text()).replace('</head>','<script id="rua-pedido" type="application/json">'+config+'</script></head>');
        return new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
    }
    if(localPedido&&url.searchParams.has('sugestoes_cliente_id'))return ruaJSON(RuaDados.comercial(data,url.searchParams));
    if(normalized==='/clientes/autocomplete/')return ruaJSON(RuaDados.clientes(data,url.searchParams));
    if(/^\/pedidos\/(criar|\d+\/editar)\/$/.test(normalized)&&url.searchParams.has('sugestoes_cliente_id'))return ruaJSON(RuaDados.comercial(data,url.searchParams));
    const pref=normalized.match(/^\/clientes\/(\d+)\/preferencias-comerciais\/$/);
    if(pref)return ruaJSON(RuaDados.preferencias(data,pref[1],url.searchParams));
    if(normalized==='/receber-cliente/'&&url.searchParams.has('cliente_id'))return Response.redirect(new URL('/contas-a-receber/cliente/'+encodeURIComponent(url.searchParams.get('cliente_id'))+'/receber/',url.origin),302);
    const ck=normalized.match(/^\/entregas\/(\d+)\/checklist\/cliente\/(\d+)\/$/);
    if(ck){const item=(data.entregas_consulta||data.entregas).find(e=>String(e.rota_id)===ck[1]&&String(e.venda_id)===ck[2]);if(item)return Response.redirect(new URL('/entregas/'+item.rota_id+'/checklist/item/'+item.id+'/',url.origin),302);}
    if(normalized==='/entregas/'){
        if(!data.entregas_dia_datas)return ruaUnavailable(request,'Carregue novamente o Modo Rua para atualizar a consulta de Entregas do Dia. A carga e as operações existentes foram preservadas.');
        const informada=url.searchParams.get('data')||'',instante=Date.parse(informada+'T12:00:00Z');
        const valida=/^\d{4}-\d{2}-\d{2}$/.test(informada)&&Number.isFinite(instante)&&new Date(instante).toISOString().slice(0,10)===informada;
        const dia=valida?informada:data.entregas_dia_padrao;
        if(!data.entregas_dia_datas.includes(dia))return ruaUnavailable(request,'Esta data não está disponível na carga atual. Nenhuma consulta foi enviada ao servidor.');
        const pagina=await ruaPage(cache,'/entregas/?data='+dia,data,false);
        if(!pagina)return ruaUnavailable(request,'A consulta desta data está incompleta. Carregue novamente o Modo Rua.');
        const locais=await ruaChecklistsLocais(active);
        const byId=new Map(locais.filter(l=>!l.nao_descarregar&&!l.arquivado_descarga).map(l=>[l.bloco_id,l]));
        const andamentos={};
        const rotasDia=new Set(data.entregas.filter(e=>e.rota__data===dia).map(e=>String(e.rota_id)));
        for(const id of rotasDia){const rota=data.checklists_operacionais?.[id];if(rota)andamentos[id]=RuaChecklists.progress(rota.blocos.map(b=>RuaChecklists.state(b,byId.get(b.id))),rota.progresso_delegado);}
        let html=await pagina.text();
        const raw=JSON.stringify(andamentos).replace(/</g,'\\u003c');
        html=html.replace('</head>',()=>'<script id="rua-andamento-entregas" type="application/json">'+raw+'</script></head>');
        return new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
    }
    const response=await ruaPage(cache,normalized,data);
    if(normalized==='/' && request.mode==='navigate'){
        if(!response)return ruaUnavailable(request,'Não foi possível abrir o painel local. Tente abrir o painel novamente ou acesse Modo Rua.');
        const html=await response.text();
        const id=JSON.stringify(active.carga_id).replace(/</g,'\\u003c');
        const script='<script>('+ruaPainelAberto.toString()+')('+id+');</script>';
        return new Response(html.replace(/<head\b[^>]*>/i,tag=>tag+script),{headers:response.headers});
    }
    if(response){
        // Valide a identidade, inclusive quando a resposta vem de um cache antigo.
        let htmlDestino;
        if(normalized==='/receber-cliente/' || normalized==='/vendas/consultar/'){
            const html=await response.text();
            const pagina=html.match(/<script[^>]*id="rua-context"[^>]*>\s*\{[^<]*?"pagina"\s*:\s*"([^"]+)"/)?.[1];
            const receber=normalized==='/receber-cliente/';
            const marca=receber?'id="clienteBuscaReceberDireto"':'class="vendas-consulta-page"';
            if(!html.includes(marca) || (pagina && pagina!==normalized)){
                await ruaDiagnostico(receber?'destino_receber_divergente':'destino_vendas_divergente');
                return ruaUnavailable(request,'A página local não corresponde ao atalho. Volte ao painel e tente novamente.');
            }
            if(!receber)return new Response(html,{headers:response.headers});
            htmlDestino=html;
        }
        const ckpage=normalized.match(/^\/entregas\/(\d+)\/(?:checklist\/(?:item\/(\d+)\/)?)?$/);
        if(ckpage&&data.checklists_operacionais?.[ckpage[1]]){
            const config=await ruaChecklistConfig(active,data,ckpage[1],ckpage[2]);
            let html=await response.text();
            const raw=JSON.stringify(config).replace(/</g,'\\u003c');
            html=html.replace('</head>',()=>'<script id="rua-checklist" type="application/json">'+raw+'</script></head>');
            return new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
        }
        if(financas){
            let html=htmlDestino??await response.text();
            const match=normalized.match(/^\/contas-a-receber\/cliente\/(\d+)\/receber\/$/),base=match&&data.recebimentos_clientes?.[match[1]];
            const ledger=base&&financas.ledgers.find(l=>String(l.cliente_id)===match[1]);
            let rota=url.searchParams.get('rota')||'',retorno='';
            try{const next=new URL(url.searchParams.get('next')||'/',url.origin);if(next.origin===url.origin){retorno=next.pathname+next.search;rota=rota||next.searchParams.get('rota')||'';}}catch{}
            const config=base?{...RuaRecebimentos.view(base,ledger),dia_base:data.entregas_dia_padrao,relogio:active.relogio,cliente_id:base.cliente_id,carga_id:active.carga_id,command:crypto.randomUUID(),version:ledger?.version||0,rota,retorno,
                recebimentos:ledger?.recebimentos||[],pode_salvar:['estoque.add_recebimentocontareceber','estoque.change_contareceber'].every(p=>data.permissions.includes(p))}:null;
            const safe=v=>JSON.stringify(v).replace(/</g,'\\u003c');
            html=html.replace(/(<script[^>]*id="rua-recebimento"[^>]*>)[\s\S]*?(<\/script>)/,(_,start,end)=>start+safe(config)+end);
            const context=html.match(/<script[^>]*id="rua-context"[^>]*>([\s\S]*?)<\/script>/);
            if(context){const meta=JSON.parse(context[1]);if(meta.colecao==='contas'){
                const byId=new Map(data.contas.filter(c=>Number(c.valor_em_aberto)>0).map(c=>[c.id,c]));
                meta.linhas=meta.linhas.filter(l=>byId.has(l.id)).map(l=>({...l,total:byId.get(l.id).valor_em_aberto,status:byId.get(l.id).status}));
                html=html.replace(context[1],()=>safe(meta));
            }}
            html=html.replace('</head>',()=>'<script id="rua-financas" type="application/json">'+safe(data.contas.map(c=>({id:c.id,saldo:c.valor_em_aberto,status:c.status})))+'</script></head>');
            return new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Modo-Rua':'local'}});
        }
        return response;
    }
    // Nunca consultar dados comerciais no servidor como fallback silencioso.
    return ruaUnavailable(request,normalized==='/vendas/'?'No Modo Rua, utilize Novo Pedido. Vendas definitivas não estão habilitadas.':'Esta tela ou registro não está disponível na carga atual do Modo Rua.');
}

async function ruaFinancas(active,base){
    if(!base.recebimentos_clientes)return {data:base,ledgers:[]};
    const ledgers=await new Promise((resolve,reject)=>{
        const req=indexedDB.open('vendas-offline-pilot',1);req.onerror=()=>reject(req.error);
        req.onsuccess=()=>{const db=req.result,tx=db.transaction('snapshots'),prefix='modo-rua:recebimentos:'+JSON.stringify([active.environment_id,active.actor_id,active.device_id])+':';
            const r=tx.objectStore('snapshots').getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
            r.onsuccess=()=>resolve(r.result.filter(l=>!l.arquivado_descarga));r.onerror=()=>reject(r.error);tx.oncomplete=()=>db.close();};
    });
    const byClient=new Map(ledgers.map(l=>[String(l.cliente_id),l]));
    const contas=base.contas.map(c=>{
        const l=byClient.get(String(c.cliente_id)),paid=l?.aplicado?.['conta:'+c.id]||0;
        const saldo=Math.max(0,RuaRecebimentos.cents(c.valor_em_aberto)-paid);
        return {...c,valor_em_aberto:RuaRecebimentos.decimal(saldo),status:saldo===0?'quitada':paid?'parcial':c.status};
    });
    const clientes_interface=base.clientes_interface.map(c=>{
        const l=byClient.get(String(c.id)),financial=base.recebimentos_clientes[c.id];if(!l||!financial)return c;
        const view=RuaRecebimentos.view(financial,l);
        const vencidas=view.dividas.filter(d=>d.centavos>0&&d.vencimento&&d.vencimento<(base.entregas_dia_padrao||new Date(base.gerado_em).toLocaleDateString('en-CA',{timeZone:'America/Belem'})));
        return {...c,financeiro:{...c.financeiro,credito_disponivel:RuaRecebimentos.decimal(view.credito),contas_abertas_total:RuaRecebimentos.decimal(view.total),contas_abertas_qtd:view.dividas.filter(d=>d.centavos>0).length,
            contas_vencidas_qtd:vencidas.length,contas_vencidas_total:RuaRecebimentos.decimal(vencidas.reduce((n,d)=>n+d.centavos,0))}};
    });
    return {data:{...base,contas,clientes_interface},ledgers};
}

async function ruaChecklistsLocais(active){
 return new Promise((resolve,reject)=>{
  const r=indexedDB.open('vendas-offline-pilot',1);r.onerror=()=>reject(r.error);r.onsuccess=()=>{
   const db=r.result,tx=db.transaction('snapshots'),prefix='modo-rua:checklist:'+JSON.stringify([active.environment_id,active.actor_id,active.device_id])+':';
   const get=tx.objectStore('snapshots').getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
            get.onsuccess=()=>resolve(get.result.filter(l=>!l.arquivado_descarga));get.onerror=()=>reject(get.error);tx.oncomplete=()=>db.close();
  };
 });
}

async function ruaChecklistConfig(active,data,rota,bloco){
 const ledgers=await ruaChecklistsLocais(active);
 const byId=new Map(ledgers.filter(l=>!l.nao_descarregar&&!l.arquivado_descarga).map(l=>[l.bloco_id,l]));
 return {carga_id:active.carga_id,rota_id:Number(rota),bloco_id:bloco?Number(bloco):null,
  pode_salvar:['estoque.view_entregarota','estoque.change_entregachecklistitem'].every(p=>data.permissions.includes(p)),
  blocos:data.checklists_operacionais[rota].blocos.map(b=>({...RuaChecklists.state(b,byId.get(b.id)),commands:{carregamento:crypto.randomUUID(),entrega:crypto.randomUUID()}}))};
}

// Apenas códigos fixos e tempos. A última falha sobrevive à reinicialização do worker.
async function ruaDiagnostico(etapa,error){
    const tipo=['QuotaExceededError','AbortError','DataError','UnknownError','TypeError','NotFoundError']
        .includes(error?.name)?error.name:'';
    console.warn('modo_rua_painel',etapa,tipo);
    try{
        await new Promise(resolve=>{
            const req=indexedDB.open('vendas-offline-pilot',1);
            req.onerror=req.onblocked=resolve;
            req.onupgradeneeded=()=>req.transaction.abort();
            req.onsuccess=()=>{
                const db=req.result;
                try{
                    const tx=db.transaction('metadata','readwrite');
                    tx.oncomplete=tx.onabort=resolve;
                    tx.objectStore('metadata').put({key:'modo-rua:diagnostico-painel',etapa,tipo,quando:Date.now()});
                }catch{resolve();}finally{db.close();}
            };
        });
    }catch{/* Sem armazenamento, resta o código técnico no console. */}
}

// Executada no documento servido localmente, inclusive em snapshots anteriores.
function ruaPainelAberto(carga){
    let falhou=false;
    function falha(etapa){
        if(falhou)return;
        falhou=true;
        console.warn('modo_rua_painel',etapa);
        try{localStorage.setItem('modo-rua:falha-painel',JSON.stringify({etapa,quando:Date.now()}));}catch{}
        const aviso=document.createElement('main');
        aviso.setAttribute('role','alert');
        aviso.innerHTML='<p>Não foi possível confirmar o painel local. A carga foi preservada.</p>'+
            '<a href="/">Tentar abrir o painel novamente</a> · <a href="/modo-rua/">Modo Rua</a>';
        document.body.replaceChildren(aviso);
    }
    window.addEventListener('load',()=>{
        let pagina;
        try{pagina=JSON.parse(document.getElementById('rua-context')?.textContent).pagina;}catch{}
        if(!window.ModoRua?.ativo || pagina!=='/' || !navigator.serviceWorker.controller)
            return falha('inicializacao');
        const req=indexedDB.open('vendas-offline-pilot',1);
        req.onupgradeneeded=()=>req.transaction.abort();
        req.onerror=req.onblocked=()=>falha('abertura_base');
        req.onsuccess=()=>{
            const db=req.result;
            try{
                const tx=db.transaction('metadata','readwrite'),store=tx.objectStore('metadata');
                tx.onabort=()=>falha('confirmacao');
                store.get('modo-rua:ativo').onsuccess=e=>{
                    const active=e.target.result;
                    if(falhou || active?.carga_id!==carga || active.origin!==location.origin){
                        falha('carga_alterada');tx.abort();return;
                    }
                    if(!active.painel_pendente)return;
                    active.painel_pendente=false;
                    active.tempos_painel.abertura=Math.round(performance.now());
                    store.put(active);
                    tx.oncomplete=()=>{
                        document.documentElement.dataset.ruaPainel='confirmado';
                        const aviso=document.createElement('div');
                        aviso.className='alert alert-success';aviso.setAttribute('role','status');
                        aviso.textContent='Modo Rua pronto para usar';
                        document.body.prepend(aviso);setTimeout(()=>aviso.remove(),3500);
                        if(typeof BroadcastChannel!=='undefined'){
                            const c=new BroadcastChannel('modo-rua-carga');c.postMessage('painel');c.close();
                        }
                    };
                };
            }catch{falha('confirmacao');}finally{db.close();}
        };
    },{once:true});
}

async function ruaActive() {
    return new Promise(resolve => {
        const req=indexedDB.open('vendas-offline-pilot',1);
        let nova=false;
        req.onupgradeneeded=() => {nova=true;req.transaction.abort();};
        req.onerror=() => resolve(nova?null:{indisponivel:true});
        req.onsuccess=() => {
            const db=req.result;
            if (!db.objectStoreNames.contains('metadata')) {db.close();resolve(null);return;}
            const tx=db.transaction('metadata','readonly');
            const r=tx.objectStore('metadata').get('modo-rua:ativo');
            r.onsuccess=() => resolve(r.result?.origin===self.location.origin ? r.result : null);
            r.onerror=() => resolve({indisponivel:true});
            tx.onabort=()=>{db.close();resolve({indisponivel:true});};
            tx.oncomplete=() => db.close();
        };
    });
}

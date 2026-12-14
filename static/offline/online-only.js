// Temporary online-only UI. Reuses the existing command/hash/receipt endpoints.
// Never opens IndexedDB or reads, changes or sends the suspended offline queues.
import {canonical, hash, validReceipt} from '/offline/assets/local-controlled-v1/core.js';
import {ensureSaleCosts} from '/offline/assets/sale-cost-check-v1/sales-costs.js';

const indicator = document.getElementById('offline-global');
const environment = indicator?.dataset.environment;
let connected = false, probing = null;
function showConnection(ok) {
    connected = ok;
    const aviso = document.getElementById('checklist-online-only');
    if (aviso) aviso.hidden = ok;
    if (indicator) {
        const offline = !ok && navigator.onLine === false;
        indicator.dataset.connection = indicator.dataset.state = ok ? 'online' : 'offline';
        const label = document.getElementById('offline-status');
        if (label) label.textContent = ok ? 'Online' : offline ? 'Offline' : 'Servidor indisponível';
        const tab = document.getElementById('offline-tab-label');
        if (tab) tab.textContent = ok ? 'Online' : 'Offline';
        const toggle = document.getElementById('offline-toggle');
        if (toggle) toggle.setAttribute('aria-label', 'Conexão: ' + (ok ? 'Online' : offline ? 'Offline' : 'Offline, servidor indisponível'));
    }
}
async function request(url, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), options.method === 'POST' || url === '/api/offline/health/' ? 15000 : 5000);
    try {
        const response = await fetch(url, {...options, credentials:'same-origin', cache:'no-store', signal:controller.signal});
        // Include a stalled or truncated response body in the same deadline.
        return {ok:response.ok, status:response.status, data:await response.json()};
    } catch (error) {
        showConnection(false);
        throw error;
    } finally { clearTimeout(timer); }
}
async function probe() {
    if (probing) return probing;
    probing = (async () => {
        try {
            const response = await request('/api/offline/health/');
            const data = response.data;
            showConnection(response.ok && data.ok === true && data.environment === environment && data.protocol_version === 1);
        } catch (_) { showConnection(false); }
        return connected;
    })();
    try { return await probing; } finally { probing = null; }
}
window.addEventListener('offline', () => showConnection(false));
window.addEventListener('online', probe);
window.addEventListener('focus', probe);
document.addEventListener('offline-connectivity-suspect', probe);
setInterval(probe, 15000);
void probe();
// Keep the worker installed; the server supplies its reversible network-only policy.
if ('serviceWorker' in navigator) void navigator.serviceWorker.register('/service-worker.js', {updateViaCache:'none'}).catch(() => {});

if (document.getElementById('layout-vendas')) {
    if (!window.salesDraftBridge) await new Promise(resolve => document.addEventListener('sales-draft-bridge-ready', resolve, {once:true}));
    const bridge = window.salesDraftBridge, local = window.localSalesContext;
    const actor = local?.actor_id || indicator?.dataset.actor;
    // This key belongs only to an actual online submission, not an offline draft/queue.
    const key = 'online-only-submission-v1:' + JSON.stringify([environment, actor, location.pathname, location.search]);
    const prefix = 'online-sale-v2:' + JSON.stringify([environment, actor, local?.owner, location.pathname,
        bridge.eligible ? '' : location.search]) + ':';
    const handles = !!local || bridge.eligible;
    let pending = null, busy = false, storageFailed = false, savedKey = null;
    const delays = [1500, 3500, 8000, 16000, 30000, 60000];
    let retryTimer, attempt = 0;
    let originalBody = null, missing = 0;
    try {
        if (handles) {
            pending = JSON.parse(sessionStorage.getItem(key) || 'null');
            if (!pending) {
                savedKey = Object.keys(localStorage).find(k => k.startsWith(prefix));
                if (savedKey) {
                    pending = JSON.parse(localStorage.getItem(savedKey));
                    if (!pending?.command || savedKey !== prefix + pending.command.operation_id) throw Error();
                }
            }
        }
    }
    catch (_) {
        storageFailed = true; pending = null;
        bridge.error('Não foi possível conferir o envio desta aba. Reabra a página antes de gravar.');
    }
    let restoreAssembly = !!pending?.assembly;
    const box = document.createElement('div'); box.id = 'online-only-sale-status'; box.setAttribute('role','status');
    box.style.cssText = 'padding:6px 12px;font-size:14px;font-weight:600;position:sticky;top:0;background:white;z-index:5';
    const message = document.createElement('span');
    const query = document.createElement('button'); query.type = 'button'; query.textContent = 'Consultar resultado deste envio';
    box.append(message, query); document.getElementById('layout-vendas').prepend(box);
    function render() {
        query.hidden = !pending; query.disabled = busy;
        message.textContent = pending ? 'Este envio aguarda confirmação. Consulte o resultado antes de repetir a venda. ' : '';
        if (pending || storageFailed) document.getElementById('btnGravarVenda').disabled = true;
    }
    function clearSubmission() {
        clearTimeout(retryTimer);
        if (savedKey) localStorage.removeItem(savedKey);
        else sessionStorage.removeItem(key);
        savedKey = null; pending = null; originalBody = null; restoreAssembly = false;
        missing = attempt = 0; render();
    }
    function csrf() { return decodeURIComponent(document.cookie.split('; ').find(row => row.startsWith('csrftoken='))?.slice(10) || ''); }
    function transmit(body) {
        return request('/api/vendas/online/', {method:'POST', body,
            headers:{'Content-Type':'application/json', 'X-CSRFToken':csrf(), 'X-Online-Only':'1', ...(local ? {'X-Local-Sales':'1'} : {})}});
    }
    function checkedResult(response, command) {
        const result = response.data;
        if (!validReceipt(result.receipt, command, response.status) || result.sucesso !== (result.receipt.status === 'confirmada')
            || (result.sucesso && result.venda_id !== result.receipt.record_id)) throw Error('Resposta inválida.');
        return result;
    }
    async function identity() {
        const response = await request('/api/offline/session/');
        const data = response.data;
        if (!response.ok || !actor || !environment || data.environment_id !== environment
            || (local ? !local.owner || data.local_sales_owner !== local.owner : !data.authenticated || data.actor_id !== actor))
            throw Error('Sessão ou identidade mudou. Entre novamente e reabra Vendas.');
    }
    function scheduleRecovery() {
        if (attempt >= delays.length) {
            message.textContent = 'Venda preservada. Confira o resultado antes de repetir a venda. ';
            document.getElementById('btnGravarVenda').textContent = 'Aguardando conferência';
            return;
        }
        message.textContent = 'Conexão instável. Recuperando automaticamente... ';
        retryTimer = setTimeout(recover, delays[attempt++]);
    }
    async function recover() {
        if (!pending || busy) return;
        clearTimeout(retryTimer);
        busy = true; render();
        message.textContent = 'Verificando gravação da venda... ';
        try {
            if (!await probe()) throw Error();
            await identity();
            const command = pending.command;
            const {payload_hash, ...original} = command;
            if (!actor || !environment || command.actor_id !== actor || command.environment_id !== environment
                || command.type !== (local ? 'venda_local' : 'criar_venda')
                || command.operation_id !== command.aggregate_id || await hash(original) !== payload_hash) {
                message.textContent = 'Identificação divergente. Venda preservada para conferência. ';
                return;
            }
            if (restoreAssembly && await hash(pending.assembly) === pending.assemblyHash) {
                const current = bridge.capture();
                restoreAssembly = false;
                if (!current.itens.length && !current.lancamento && !current.cliente && bridge.eligible) {
                    bridge.restore(pending.assembly);
                }
            }
            const params = new URLSearchParams({hash:command.payload_hash, actor_id:command.actor_id,
                environment_id:command.environment_id, type:command.type, device_id:command.device_id});
            const response = await request('/api/vendas/online/' + command.operation_id + '/?' + params,
                {headers:local ? {'X-Local-Sales':'1'} : {}});
            const data = response.data;
            let receipt;
            if (response.ok && data.lookup === 'nao_encontrada' && originalBody
                && (local || (data.operation_id === command.operation_id && data.hash === payload_hash))
                && JSON.stringify(command) === originalBody && localStorage.getItem(savedKey)) {
                // process_operation serializes the unique UUID and compares owner, hash and full command.
                // Only this live submission can replay once. Never reconstruct a POST from browser storage.
                if (++missing < 2) return scheduleRecovery();
                const body = originalBody;
                originalBody = null;
                receipt = checkedResult(await transmit(body), command).receipt;
            } else {
                if (!response.ok || data.lookup !== 'encontrada' || !validReceipt(data.receipt, command)
                    || (!local && ['operation_id','actor_id','environment_id','device_id','type'].some(k => data[k] !== command[k]))
                    || (!local && data.hash !== payload_hash)) throw Error();
                receipt = data.receipt;
            }
            if (receipt.status === 'confirmada') {
                // Preserve the confirmation in this tab until explicitly opening a fresh page.
                pending.receipt = receipt;
                query.hidden = true;
                message.textContent = 'Venda nº ' + receipt.record_id + ' confirmada com sucesso! ';
                document.getElementById('btnGravarVenda').textContent = 'Venda gravada!';
                const link = document.createElement('a'); link.href = '/vendas/' + receipt.record_id + '/'; link.textContent = 'Ver venda';
                box.append(link);
                const next = document.createElement('button'); next.type = 'button'; next.textContent = 'Nova venda';
                next.onclick = () => { clearSubmission(); location.assign('/vendas/?nova_online=' + crypto.randomUUID()); };
                box.append(next);
            } else {
                clearSubmission(); bridge.error(receipt.erro || 'Venda rejeitada pelo servidor. Confira os dados.');
                const button = document.getElementById('btnGravarVenda');
                button.disabled = false; button.textContent = 'Gravar Venda';
            }
        } catch (error) {
            missing = 0;
            if (pending) scheduleRecovery(); else bridge.error(error.message);
        }
        finally { busy = false; query.disabled = false; }
    }
    query.onclick = recover;
    window.onlineOnlySales = {
        get pending() { return pending; },
        async submit(data) {
            if (storageFailed) throw Error('Não foi possível conferir o envio desta aba. Nenhum envio foi iniciado.');
            if (busy || pending) throw Error('Consulte o resultado do envio desta montagem antes de repetir.');
            busy = true;
            try {
                if (!await probe()) throw Error(navigator.onLine === false
                    ? 'Offline. Conecte-se ao servidor para gravar. Nenhuma venda foi salva localmente.'
                    : 'Servidor indisponível no momento. Tente novamente; nenhum envio desta venda foi iniciado.');
                await identity();
                await ensureSaleCosts(data.itens);
                const current = bridge.getData();
                // The closing dialog may add only the receiving origin to the submitted sale.
                if (canonical({...current, origem_recebimento:data.origem_recebimento}) !== canonical({...data, origem_recebimento:data.origem_recebimento}))
                    throw Error('A montagem mudou. Confira a venda antes de gravar.');
                if (!local && !bridge.eligible) throw Error('Use o fluxo normal de edição ou pedido.');
                const id = crypto.randomUUID();
                const payload = local ? {schema_version:1, dados:structuredClone(data), expected_revision:local.revision} : {
                    schema_version:1, ...(data.cliente_id ? {cliente_id:String(data.cliente_id)} : {}), data_venda:data.data_venda,
                    tipo_pagamento:data.tipo_pagamento, operador:data.operador,
                    itens:data.itens.map(item => Object.fromEntries(['produto_id','quantidade','unidade','preco_unitario'].map(k => [k,String(item[k])]))),
                    ...(data.data_vencimento ? {data_vencimento:data.data_vencimento} : {}),
                    ...(data.origem_recebimento ? {origem_recebimento:data.origem_recebimento} : {})};
                const command = {operation_id:id, aggregate_id:id, device_id:crypto.randomUUID(), actor_id:actor,
                    environment_id:environment, type:local ? 'venda_local' : 'criar_venda', schema_version:1,
                    sequence:1, created_at:new Date().toISOString(), payload};
                command.payload_hash = await hash(command);
                const assembly = bridge.capture?.();
                if (assembly) for (const item of assembly.itens) item.subtotal_referencia = item.subtotal;
                pending = {command, assembly, assemblyHash:assembly && await hash(assembly)};
                savedKey = prefix + id;
                try { localStorage.setItem(savedKey, JSON.stringify(pending)); }
                catch (error) { pending = null; throw Error('Não foi possível proteger este envio contra repetição. Nenhum envio foi iniciado.'); }
                render();
                originalBody = JSON.stringify(command);
                const result = checkedResult(await transmit(originalBody), command);
                if (!result.sucesso) { clearSubmission(); throw Error(result.mensagem || result.receipt.erro); }
                pending.receipt = result.receipt;
                return result;
            } catch (error) {
                if (pending && !pending.receipt) return null;
                throw error;
            } finally {
                busy = false; render();
                if (pending && !pending.receipt) {
                    document.getElementById('btnGravarVenda').textContent = 'Verificando gravação da venda...';
                    scheduleRecovery();
                }
            }
        },
        afterSuccess() { clearSubmission(); },
    };
    window.salesOffline.active = false;
    window.salesOffline.ready = Promise.resolve();
    window.salesOffline.suspect = probe;
    // Unauthenticated editing/import still uses its existing server endpoint, never an offline queue.
    window.onlineOnlySales.handles = handles;
    window.salesDraftResolve?.();
    render();
    if (pending) retryTimer = setTimeout(recover, 0);
}

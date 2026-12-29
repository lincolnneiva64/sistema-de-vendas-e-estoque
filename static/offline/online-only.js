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
async function request(url, options = {}, controller = new AbortController()) {
    const timer = setTimeout(() => controller.abort(), options.method === 'POST' || url === '/api/offline/health/' ? 15000 : 5000);
    try {
        const response = await fetch(url, {...options, credentials:'same-origin', cache:'no-store', signal:controller.signal});
        // Include a stalled or truncated response body in the same deadline.
        let data;
        try { data = await response.json(); }
        catch (error) {
            if (response.ok) throw error;
            data = {erro:response.status === 403 ? 'Confira a sessão e as permissões.' : 'Servidor indisponível.'};
        }
        return {ok:response.ok, status:response.status, data};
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
    const slots = new Map();
    const delays = [1500, 3500, 8000, 16000, 30000, 60000];
    const windowMs = 15000;
    const selected = new URLSearchParams(location.search).get('conferir_online');
    const button = document.getElementById('btnGravarVenda');
    let active = null, submitting = false, storageFailed = false;
    document.getElementById('layout-vendas').addEventListener?.('input', event => {
        if (active && event.isTrusted) active.edited = true;
    });

    function csrf() { return decodeURIComponent(document.cookie.split('; ').find(row => row.startsWith('csrftoken='))?.slice(10) || ''); }
    function transmit(body, controller, decision, confirmation) {
        return request('/api/vendas/online/', {method:'POST', body,
            headers:{'Content-Type':'application/json', 'X-CSRFToken':csrf(), 'X-Online-Only':'1',
                ...(decision ? {'X-Sale-Decision':decision, 'X-Sale-Confirmation':confirmation} : {}),
                ...(local ? {'X-Local-Sales':'1'} : {})}}, controller);
    }
    function checkedResult(response, command) {
        const result = response.data;
        if (result.receipt?.code === 'uuid_comando_divergente') throw Error('Identificação divergente. Solicite conferência.');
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

    function clearSubmission(slot) {
        clearTimeout(slot.timer);
        clearTimeout(slot.deadline);
        const stored = localStorage.getItem(slot.key);
        if (stored && canonical(JSON.parse(stored).command) === canonical(slot.command)) {
            localStorage.removeItem(slot.key);
            localStorage.removeItem(slot.closeKey);
        }
        slots.delete(slot.key);
        slot.box.remove?.();
        if (active === slot) active = null;
    }
    function action(box, label, handler) {
        const node = document.createElement('button');
        node.type = 'button';
        node.textContent = label;
        node.style.cssText = 'margin:3px;padding:5px 9px;cursor:pointer';
        node.onclick = handler;
        box.append(node);
        return node;
    }
    function link(box, label, href) {
        const node = document.createElement('a');
        node.href = href;
        node.target = '_blank';
        node.rel = 'noopener';
        node.textContent = label;
        box.append(node);
    }
    function update(slot, fields) {
        const current = JSON.parse(localStorage.getItem(slot.key) || 'null');
        if (!current || canonical(current.command) !== canonical(slot.command)) throw Error('Envio alterado em outra aba.');
        const updated = {...current, ...fields};
        localStorage.setItem(slot.key, JSON.stringify(updated));
        return updated;
    }
    function track(record, foreground) {
        const {command, assembly} = record;
        const id = command.operation_id;
        const box = document.createElement('div');
        box.setAttribute('role','status');
        box.style.cssText = 'padding:6px 12px;font-size:14px;font-weight:600;background:white;overflow-wrap:anywhere';
        const title = document.createElement('span'), message = document.createElement('span');
        const total = assembly?.itens.reduce((sum, item) => sum + Number(item.subtotal_referencia || item.subtotal), 0);
        title.textContent = [assembly?.cliente?.nome || 'Venda', Number.isFinite(total) ?
            total.toLocaleString('pt-BR',{style:'currency',currency:'BRL'}) : '',
            new Date(command.created_at).toLocaleString('pt-BR',{timeZone:'America/Belem'})].join(' · ') + ' — ';
        box.append(title, message);
        const slot = {key:prefix + id, command, box, message, attempt:0, misses:0, failure:record.failure};
        slot.closeKey = 'online-close:' + slot.key;
        const created = Date.parse(command.created_at);
        const offset = Date.now() - created;
        const start = performance.now();
        const elapsed = () => Math.max(Date.now() - created, offset + performance.now() - start);
        const closingRequested = () => !local && !!localStorage.getItem(slot.closeKey);
        const protectedSale = !!local;
        slots.set(slot.key, slot);
        if (foreground) {
            active = slot;
            box.id = 'online-only-sale-status';
            button.disabled = true;
        }
        const query = action(box, 'Consultar resultado deste envio', () => recover());
        const next = action(box, 'Atender próximo cliente', () => {
            try {
                update(slot, {detached:true});
                // Libera somente a montagem deste envio, mesmo sem conexão.
                if (!slot.edited && slot.snapshot === canonical(bridge.capture())) bridge.nextCustomer();
                active = null;
                next.hidden = true;
                box.id = '';
                slot.release?.();
            } catch (_) { message.textContent = 'Não foi possível proteger a montagem. Mantenha esta aba aberta.'; }
        });
        next.hidden = !foreground || !!local;
        function decide(intent) {
            // Abortar a espera local não desfaz o POST. Consultar antes de decidir no servidor.
            if (slot.initial) {
                slot.intent = intent;
                slot.initial.abort();
            } else void recover(intent);
        }
        function summary() {
            const p = command.payload;
            const items = p.itens.map(i => '#' + i.produto_id + ' · ' + i.quantidade + ' ' + i.unidade +
                ' × R$ ' + i.preco_unitario).join('\n');
            return title.textContent + '\nCliente #' + (p.cliente_id || 'avulso') + '\n' + items +
                '\nVenda ' + p.data_venda + ' · ' + p.tipo_pagamento +
                (p.data_vencimento ? ' · Vencimento ' + p.data_vencimento : '') + '\nEnvio ' + id;
        }
        const retry = action(box, 'Tentar gravar novamente', () => {
            if ((slot.busy && !slot.initial) || closingRequested() || protectedSale || slot.receipt) return;
            if (window.confirm(summary() + '\nConferiu que não existe outra nota? Confirmar a venda original sem marcar como entregue?')) decide('retry');
        });
        const delivered = action(box, 'Confirmar venda já entregue', () => {
            if (slot.busy || closingRequested() || protectedSale || slot.receipt || slot.held) return;
            if (window.confirm(summary() + '\nConfirma que não existe outra nota e que os produtos já foram entregues? ' +
                'O estoque será baixado sem nova separação ou entrega.')) decide('delivered');
        });
        delivered.hidden = true;
        const stop = action(box, 'Encerrar sem gravar', () => {
            if (!window.confirm('Encerrar definitivamente esta tentativa se ainda não foi gravada?')) return;
            try {
                if (protectedSale || slot.receipt) return;
                localStorage.setItem(slot.closeKey, '1');
                stop.hidden = retry.hidden = delivered.hidden = true;
                decisionNotice.textContent = '';
                message.textContent = 'Encerramento solicitado. Aguardando confirmação do servidor. ';
                decide('close');
            } catch (error) { message.textContent = error.message; }
        });
        const decisionNotice = document.createElement('span');
        box.append(decisionNotice);
        function showDecision() {
            if (protectedSale || slot.receipt || closingRequested() || slot.held) return;
            decisionNotice.textContent = 'Resultado ainda desconhecido. Só tentaremos gravar novamente se você confirmar. ';
        }
        if (!protectedSale) slot.deadline = setTimeout(showDecision, Math.max(0, windowMs - elapsed()));
        retry.hidden = stop.hidden = protectedSale || closingRequested();
        document.getElementById('layout-vendas').prepend(box);
        function schedule(reason) {
            clearTimeout(slot.timer);
            message.textContent = closingRequested()
                ? 'Encerramento solicitado. Aguardando comunicação e confirmação do servidor. '
                : reason || 'Conferindo a venda automaticamente… ';
            const age = elapsed();
            const target = !local && [2000, 5000, 10000, 13000, windowMs].find(ms => ms > age + 100);
            const delay = target ? target - age : delays[Math.min(slot.attempt++, delays.length - 1)];
            slot.timer = setTimeout(recover, Math.max(250, delay));
        }
        function finish(data) {
            const receipt = data.receipt;
            if (data.venda_id !== undefined && data.venda_id !== receipt.record_id) throw Error('Nota divergente.');
            clearTimeout(slot.deadline);
            decisionNotice.textContent = '';
            if (data.retida) {
                // Mesmo um recibo posterior não autoriza remover o registro preservado.
                message.textContent = receipt.status === 'confirmada'
                    ? 'Venda nº ' + receipt.record_id + ' confirmada. Registro preservado. '
                    : receipt.erro + ' Registro preservado. ';
                if (receipt.status === 'confirmada' && !slot.linked) {
                    link(box, 'Ver venda', '/vendas/' + receipt.record_id + '/');
                    slot.linked = true;
                }
                return;
            }
            slot.receipt = receipt;
            query.hidden = retry.hidden = delivered.hidden = stop.hidden = true;
            if (!local && active === slot && (slot.edited || slot.snapshot !== canonical(bridge.capture?.() || null))) {
                // A montagem visível mudou enquanto o servidor respondia.
                active = null;
                next.hidden = true;
                button.disabled = false;
                button.textContent = 'Gravar Venda';
                box.id = '';
                if (localStorage.getItem(slot.key)) update(slot, {detached:true});
            }
            const own = active === slot;
            if (receipt.status === 'confirmada') {
                message.textContent = 'Venda nº ' + receipt.record_id + ' confirmada! ';
                if (own && bridge.recovered && !local && data.venda_id === receipt.record_id) {
                    bridge.recovered(data);
                    clearSubmission(slot);
                    return;
                }
                if (own) button.textContent = 'Venda gravada!';
                link(box, 'Ver venda ', '/vendas/' + receipt.record_id + '/');
                if (!local) link(box, receipt.ja_entregue ? 'Imprimir ou enviar ' : 'Imprimir, separar ou enviar ', '/vendas/?conferir_online=' + id);
                if (own) {
                    next.hidden = false;
                    next.textContent = 'Nova venda';
                    next.onclick = () => { clearSubmission(slot); location.assign('/vendas/?nova_online=' + crypto.randomUUID()); };
                }
            } else {
                message.textContent = receipt.erro + ' ';
                if (own) {
                    clearSubmission(slot);
                    button.disabled = false;
                    button.textContent = 'Gravar Venda';
                    bridge.error(receipt.erro);
                    return;
                }
                if (receipt.code !== 'encerrada_sem_venda') link(box, 'Revisar dados ', '/vendas/?conferir_online=' + id);
            }
            if (!own) action(box, 'Dispensar aviso', () => clearSubmission(slot));
        }
        async function recover(intent) {
            if (slot.busy || slot.receipt) return;
            clearTimeout(slot.timer);
            slot.busy = query.disabled = retry.disabled = true;
            message.textContent = 'Verificando gravação da venda… ';
            try {
                if (!await probe()) throw Error();
                await identity();
                const {payload_hash, ...original} = command;
                if (!actor || !environment || command.actor_id !== actor || command.environment_id !== environment
                    || command.type !== (local ? 'venda_local' : 'criar_venda')
                    || command.operation_id !== command.aggregate_id || await hash(original) !== payload_hash) {
                    message.textContent = 'Identificação divergente. Venda preservada para conferência.';
                    return;
                }
                if (active === slot && slot.snapshot === undefined) {
                    const current = bridge.capture?.();
                    if (assembly && current && !current.itens.length && !current.lancamento && !current.cliente
                            && bridge.eligible && await hash(assembly) === record.assemblyHash
                            && active === slot && !slot.edited && canonical(current) === canonical(bridge.capture())) {
                        bridge.restore(assembly,command.payload.piloto);
                        slot.snapshot = canonical(bridge.capture());
                    } else if (!assembly) slot.snapshot = canonical(current || null);
                }
                const params = new URLSearchParams({hash:payload_hash, actor_id:actor, environment_id:environment,
                    type:command.type, device_id:command.device_id, recuperar:'1', falha:slot.failure || 'retomada'});
                const manual = intent === 'retry' || intent === 'delivered';
                const decision = closingRequested() || record.closing ? 'close' : manual ? intent : '';
                if (decision) params.set('decisao', decision);
                const response = await request('/api/vendas/online/' + id + '/?' + params,
                    {headers:local ? {'X-Local-Sales':'1'} : {}});
                const data = response.data;
                if (response.ok && data.lookup === 'encontrada' && validReceipt(data.receipt, command)
                        && (local || (data.hash === payload_hash &&
                        ['operation_id','actor_id','environment_id','device_id','type'].every(k => data[k] === command[k])))) {
                    return finish(data);
                }
                if (data.lookup === 'incompativel') {
                    message.textContent = data.erro || 'Identificação divergente. Solicite conferência.';
                    return;
                }
                if (!response.ok || data.lookup !== 'nao_encontrada' ||
                        (!local && (data.operation_id !== id || data.hash !== payload_hash))) {
                    throw Error(data.erro || 'Resultado ainda indisponível.');
                }
                if (data.retida) {
                    slot.held = retry.hidden = delivered.hidden = stop.hidden = true;
                    clearTimeout(slot.deadline);
                    decisionNotice.textContent = '';
                    message.textContent = 'Venda preservada. Aguarde autorização do responsável.';
                    return;
                }
                const send = async () => {
                    const stored = JSON.parse(localStorage.getItem(slot.key) || 'null');
                    if (!stored || canonical(stored.command) !== canonical(command)) {
                        if (!stored && !slot.rechecked) {
                            slot.rechecked = true;
                            return schedule('Conferindo resultado da outra aba… ');
                        }
                        message.textContent = 'Envio tratado em outra aba. Confira o resultado.';
                        return;
                    }
                    const closing = closingRequested() || (!local && stored.closing);
                    if (closing && decision !== 'close') return schedule();
                    if (decision && !data.confirmacao) return schedule('Confirmação indisponível. Reabra Vendas. ');
                    stop.hidden = !!local || !!closing;
                    const age = Date.parse(data.server_time) - Date.parse(command.created_at);
                    const belem = value => new Date(value).toLocaleDateString('pt-BR', {timeZone:'America/Belem'});
                    const recent = age >= 0 && age < windowMs && offset >= 0 && elapsed() < windowMs &&
                        belem(data.server_time) === belem(command.created_at) && !!navigator.locks;
                    const attempts = stored.retries || 0;
                    delivered.hidden = !!local || !!closing || recent;
                    if (!closing && (local ? !slot.body : (!manual &&
                            (!recent || attempts >= 2 || stored.manual)))) {
                        if (!local) schedule(stored.reason || 'Confira se já existe outra nota antes de confirmar a gravação. ');
                        else message.textContent = 'Confira o resultado antes de repetir.';
                        retry.hidden = !!local;
                        return;
                    }
                    if (!closing && !manual && ++slot.misses < 2) return schedule();
                    slot.misses = 0;
                    const body = closing ? JSON.stringify({encerrar_sem_gravar:command}) : JSON.stringify(command);
                    if (!closing && !local) update(slot, {retries:attempts + 1, manual});
                    slot.body = null;
                    retry.hidden = true;
                    if (!closing && (closingRequested() || (!local && !manual && elapsed() >= windowMs))) return schedule();
                    const result = await transmit(body, undefined, decision, data.confirmacao);
                    if (!local && [400,401,403,413].includes(result.status)) {
                        update(slot, {manual:true, reason:result.data.erro});
                        retry.hidden = !!closing;
                        schedule(result.data.erro || 'Confira sua sessão e os dados.');
                        return;
                    }
                    finish(checkedResult(result, command));
                };
                if (navigator.locks && !local) await navigator.locks.request(slot.key, send);
                else await send();
            } catch (error) {
                slot.misses = 0;
                if (!slot.receipt) schedule(error.message?.startsWith('Sessão') ? error.message : 'Sem confirmação. Vamos consultar novamente… ');
                else message.textContent = slot.receipt.erro || 'Venda nº ' + slot.receipt.record_id + ' gravada. Reabra Vendas.';
            } finally {
                slot.busy = query.disabled = retry.disabled = false;
                if (!protectedSale && !slot.held && !slot.receipt && !closingRequested()) retry.hidden = false;
            }
        }
        return Object.assign(slot, {recover, schedule, query, retry});
    }
    try {
        if (handles) {
            const legacy = JSON.parse(sessionStorage.getItem(key) || 'null');
            if (legacy?.command) {
                const target = prefix + legacy.command.operation_id;
                if (!localStorage.getItem(target)) localStorage.setItem(target, JSON.stringify(legacy));
                if (canonical(JSON.parse(localStorage.getItem(target)).command) !== canonical(legacy.command)) throw Error();
                sessionStorage.removeItem(key);
            }
            for (const k of Object.keys(localStorage).filter(k => k.startsWith(prefix))) {
                const record = JSON.parse(localStorage.getItem(k));
                if (!record?.command || k !== prefix + record.command.operation_id) throw Error();
                const foreground = selected ? selected === record.command.operation_id : !active && !record.detached;
                const slot = track(record, foreground);
                slot.timer = setTimeout(slot.recover, 0);
                if (local) break;
            }
        }
    } catch (_) {
        storageFailed = true;
        bridge.error('Não foi possível conferir os envios. Preserve os dados deste navegador.');
    }
    window.addEventListener('online', () => {
        for (const slot of slots.values()) if (!slot.receipt) void slot.recover();
    });
    window.onlineOnlySales = {
        get pending() { return active; },
        async submit(data) {
            if (storageFailed) throw Error('Não foi possível conferir o envio desta aba. Nenhum envio foi iniciado.');
            if (submitting || active) throw Error('Consulte o resultado do envio desta montagem antes de repetir.');
            submitting = true;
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
                    schema_version:1, ...(data.piloto ? {piloto:data.piloto}:{}), ...(data.cliente_id ? {cliente_id:String(data.cliente_id)} : {}), data_venda:data.data_venda,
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
                const record = {command, assembly, assemblyHash:assembly && await hash(assembly)};
                const body = JSON.stringify(command);
                if (new TextEncoder().encode(body).length > 20000) throw Error('Venda muito grande. Revise os itens antes de gravar.');
                try { localStorage.setItem(prefix + id, JSON.stringify(record)); }
                catch (_) { throw Error('Não foi possível proteger este envio. Nenhuma venda foi enviada.'); }
                const slot = track(record, true);
                slot.body = body;
                slot.snapshot = canonical(bridge.capture?.() || null);
                slot.busy = slot.query.disabled = true;
                slot.initial = new AbortController();
                slot.message.textContent = 'Gravando venda… ';
                try {
                    const sending = transmit(body, slot.initial);
                    const released = new Promise(resolve => { slot.release = () => resolve(null); });
                    const response = await Promise.race([sending, released]);
                    if (response === null) {
                        // O envio original continua até receber resposta ou atingir o timeout.
                        sending.then(() => slot.recover(), () => slot.recover());
                        return null;
                    }
                    slot.failure = 'http_' + response.status;
                    if (!local && [400,401,403,413].includes(response.status)) {
                        update(slot, {manual:true, reason:response.data.erro, failure:slot.failure});
                    }
                    const result = checkedResult(response, command);
                    if (slot.edited || slot.snapshot !== canonical(bridge.capture?.() || null)) return null;
                    if (!result.sucesso) {
                        clearSubmission(slot);
                        throw Error(result.mensagem || result.receipt.erro);
                    }
                    slot.receipt = result.receipt;
                    return result;
                } catch (error) {
                    if (active !== slot) throw error;
                    slot.failure ||= error.name === 'AbortError' ? 'timeout' : 'sem_resposta';
                    try { update(slot, {failure:slot.failure}); } catch (_) { /* O original continua protegido. */ }
                    return null;
                } finally {
                    slot.busy = slot.query.disabled = slot.retry.disabled = false;
                    slot.release = slot.initial = null;
                    if (active === slot && !slot.receipt) {
                        button.textContent = 'Verificando gravação da venda…';
                        if (slot.intent) void slot.recover(slot.intent);
                        else slot.schedule();
                    }
                }
            } finally { submitting = false; }
        },
        afterSuccess() { if (active?.receipt) clearSubmission(active); },
    };
    window.salesOffline.active = false;
    window.salesOffline.ready = Promise.resolve();
    window.salesOffline.suspect = probe;
    // Unauthenticated editing/import still uses its existing server endpoint, never an offline queue.
    window.onlineOnlySales.handles = handles;
    window.salesDraftResolve?.();
}

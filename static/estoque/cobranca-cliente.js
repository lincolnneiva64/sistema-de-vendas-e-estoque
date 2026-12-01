/* Shared existing Vendas billing preview. Opening it never records or sends a charge. */
(() => {
  'use strict';
const cobrancaPreviewOverlay = document.getElementById("cobrancaPreviewOverlay");
const cobrancaPreviewCliente = document.getElementById("cobrancaPreviewCliente");
const cobrancaPreviewWhatsapp = document.getElementById("cobrancaPreviewWhatsapp");
const cobrancaPreviewAbertas = document.getElementById("cobrancaPreviewAbertas");
const cobrancaPreviewVencidasItem = document.getElementById("cobrancaPreviewVencidasItem");
const cobrancaPreviewVencidasQtd = document.getElementById("cobrancaPreviewVencidasQtd");
const cobrancaPreviewVencidasTotal = document.getElementById("cobrancaPreviewVencidasTotal");
const cobrancaPreviewContas = document.getElementById("cobrancaPreviewContas");
const btnCancelarCobrancaPreview = document.getElementById("btnCancelarCobrancaPreview");
const btnAbrirWhatsappCobranca = document.getElementById("btnAbrirWhatsappCobranca");
const btnAbrirCobrancaVisual = document.getElementById("btnAbrirCobrancaVisual");
const semWhatsapp = document.getElementById('cobrancaSemWhatsapp');
const cadastrarWhatsapp = document.getElementById('cobrancaCadastrarWhatsapp');

if (!cobrancaPreviewOverlay) return;
let cobrancaPreviewUrl = '', cobrancaVisualUrl = '', focoAnterior = null;
let prepararCadastro = null;
const numeroCliente = value => Number(String(value || '0').replace(',', '.')) || 0;
const formatarMoedaCliente = value => new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(numeroCliente(value));
function montarItemContaPreviewCobranca(conta) {
    const item = document.createElement("div");
    item.className = "cobranca-preview-conta" + (conta.vencida ? " vencida" : "");
    const topo = document.createElement("div");
    topo.className = "cobranca-preview-conta-topo";
    const titulo = document.createElement("span");
    titulo.textContent = conta.titulo || "Conta";
    const status = document.createElement("span");
    status.className = "cobranca-preview-conta-status";
    status.textContent = conta.status || (conta.vencimento ? "Em dia" : "Vencimento não informado");
    topo.appendChild(titulo);
    topo.appendChild(status);

    const meta = document.createElement("div");
    meta.className = "cobranca-preview-conta-meta";
    meta.textContent = "Data: " + (conta.data || "Data não informada")
        + " | " + (conta.vencimento ? "Vencimento: " + conta.vencimento : "Vencimento não informado")
        + " | Valor: " + (conta.valor || "R$ 0,00");

    item.appendChild(topo);
    item.appendChild(meta);
    return item;
}

function abrirPreviewCobranca(cliente, opcoes = {}) {
    focoAnterior = document.activeElement;
    const financeiro = cliente.financeiro || {};
    const whatsappCobranca = cliente.whatsapp_cobranca || {};
    const abertasQtd = parseInt(financeiro.contas_abertas_qtd || "0", 10) || 0;
    const abertasTotal = numeroCliente(financeiro.contas_abertas_total);
    const vencidasQtd = parseInt(financeiro.contas_vencidas_qtd || "0", 10) || 0;
    const vencidasTotal = numeroCliente(financeiro.contas_vencidas_total);
    const maiorAtrasoDias = parseInt(whatsappCobranca.maior_atraso_dias || "0", 10) || 0;

    let numero = String(whatsappCobranca.numero || cliente.whatsapp || '').replace(/\D/g, '');
    if (!numero && whatsappCobranca.url) numero = new URL(whatsappCobranca.url, location.href).searchParams.get('phone') || '';
    if (/^\d{10,11}$/.test(numero)) numero = '55' + numero;
    const numeroValido = /^55\d{10,11}$/.test(numero);
    cobrancaPreviewUrl = numeroValido ? whatsappCobranca.url || "" : '';
    cobrancaVisualUrl = whatsappCobranca.visual_url || "";
    cobrancaPreviewCliente.textContent = cliente.nome || "-";
    btnAbrirWhatsappCobranca.disabled = !cobrancaPreviewUrl;
    if (numeroValido) btnAbrirWhatsappCobranca.removeAttribute('aria-describedby');
    else btnAbrirWhatsappCobranca.setAttribute('aria-describedby', 'cobrancaSemWhatsappMotivo');
    btnAbrirCobrancaVisual.disabled = !cobrancaVisualUrl;
    cobrancaPreviewWhatsapp.textContent = numeroValido ? cliente.whatsapp || whatsappCobranca.numero || numero : 'Cliente sem WhatsApp cadastrado';
    semWhatsapp.hidden = numeroValido;
    prepararCadastro = opcoes.prepararCadastro || null;
    const cadastro = new URL(cobrancaPreviewOverlay.dataset.clientesUrl || '/estoque/clientes/', location.href);
    cadastro.searchParams.set('cliente', cliente.id);
    cadastro.searchParams.set('origem', 'cobranca');
    const retorno = new URL(location.href);
    if (!document.getElementById('desempenho-localidades')) retorno.searchParams.set('cliente_id', cliente.id);
    cadastro.searchParams.set('next', retorno.pathname + retorno.search + retorno.hash);
    cadastrarWhatsapp.href = cadastro.href;
    cobrancaPreviewAbertas.textContent = abertasQtd + " / " + formatarMoedaCliente(abertasTotal);
    cobrancaPreviewVencidasQtd.textContent = vencidasQtd + (vencidasQtd === 1 ? " conta" : " contas");
    cobrancaPreviewVencidasTotal.textContent = formatarMoedaCliente(vencidasTotal);
    cobrancaPreviewVencidasItem.classList.toggle("alerta", vencidasQtd > 0);
    cobrancaPreviewContas.innerHTML = "";
    (whatsappCobranca.contas || []).forEach(function (conta) {
        cobrancaPreviewContas.appendChild(montarItemContaPreviewCobranca(conta));
    });
    cobrancaPreviewOverlay.classList.add("visivel");
    cobrancaPreviewOverlay.setAttribute("aria-hidden", "false");
    window.CopiaCobrancaLocalidades?.preparar(cliente);
    requestAnimationFrame(() => btnAbrirCobrancaVisual.focus());
}

function fecharPreviewCobranca() {
    window.CopiaCobrancaLocalidades?.cancelar();
    cobrancaPreviewOverlay.classList.remove("visivel");
    cobrancaPreviewOverlay.setAttribute("aria-hidden", "true");
    cobrancaPreviewUrl = "";
    cobrancaVisualUrl = "";
    focoAnterior?.focus({preventScroll:true});
}

btnCancelarCobrancaPreview.addEventListener("click", fecharPreviewCobranca);
cadastrarWhatsapp.addEventListener('click', () => { if (prepararCadastro) prepararCadastro(cadastrarWhatsapp); });
btnAbrirWhatsappCobranca.addEventListener("click", () => {
    if (cobrancaPreviewUrl) {
        window.open(cobrancaPreviewUrl, "_blank", "noopener");
    }
    fecharPreviewCobranca();
});
btnAbrirCobrancaVisual.addEventListener("click", () => {
    if (cobrancaVisualUrl) {
        window.open(cobrancaVisualUrl, "_blank", "noopener");
    }
});
cobrancaPreviewOverlay.addEventListener("mousedown", (e) => {
    if (e.target === cobrancaPreviewOverlay) {
        fecharPreviewCobranca();
    }
});

document.addEventListener("keydown", (e) => {
    if (!cobrancaPreviewOverlay.classList.contains("visivel")) return;

    if (e.key === "Escape") {
        e.preventDefault();
        fecharPreviewCobranca();
        return;
    }

    if (e.key === "Tab") {
        const focusable = [...cobrancaPreviewOverlay.querySelectorAll('button:not(:disabled), a[href]')].filter(e => e.getClientRects().length);
        const first = focusable[0], last = focusable[focusable.length-1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        const botoes = [...cobrancaPreviewOverlay.querySelectorAll('.venda-confirmacao-acoes button')].filter(b => !b.disabled);
        const indiceAtual = botoes.indexOf(document.activeElement);
        const proximoIndice = indiceAtual >= 0 ? (indiceAtual + 1) % botoes.length : 0;
        botoes[proximoIndice].focus();
    }
});
window.CobrancaCliente = {abrir:abrirPreviewCobranca,fechar:fecharPreviewCobranca};
})();

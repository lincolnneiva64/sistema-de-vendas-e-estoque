/* Secondary panels never hold up the sale or replace its working fields. */
(function () {
    'use strict';
    const destino = document.getElementById('vendasAvisosSecundarios');
    if (!destino || destino.dataset.adiados !== 'true') return;
    let carregando = false;

    async function carregar() {
        if (carregando) return;
        carregando = true;
        destino.setAttribute('aria-busy', 'true');
        try {
            const url = new URL(destino.dataset.url, location.href);
            new URLSearchParams(location.search).forEach((valor, chave) => {
                if (chave !== 'paineis_vendas') url.searchParams.set(chave, valor);
            });
            const resposta = await fetch(url, {cache: 'no-store', credentials: 'same-origin'});
            if (!resposta.ok || resposta.redirected) throw new Error('paineis-indisponiveis');
            const dados = await resposta.json();
            if (dados.actor !== (document.getElementById('offline-global')?.dataset.actor || '')) throw new Error('sessao-alterada');
            if (typeof dados.avisos !== 'string' || typeof dados.locacoes !== 'string') throw new Error('resposta-invalida');
            const fragmento = document.createElement('template');
            fragmento.innerHTML = dados.avisos;
            const scripts = Array.from(fragmento.content.querySelectorAll('script'));
            scripts.forEach(script => script.remove());
            destino.replaceChildren(fragmento.content);
            // Reuse the shared includes' existing initialization, exactly once.
            scripts.forEach(original => {
                const script = document.createElement('script');
                script.textContent = original.textContent;
                destino.appendChild(script);
            });
            const locacoes = document.createElement('template');
            locacoes.innerHTML = dados.locacoes;
            const painelNovo = locacoes.content.querySelector('#locacoesOperacionaisVendaPainel');
            const painel = document.getElementById('locacoesOperacionaisVendaPainel');
            if (painelNovo && painel) painel.replaceChildren(...painelNovo.childNodes);
            const lateral = document.getElementById('locacoesOperacionaisVenda');
            lateral?.classList.toggle('alerta', Boolean(dados.alerta));
            lateral?.classList.toggle('advertencia', !dados.alerta && Boolean(dados.advertencia));
            const badge = lateral?.querySelector('.locacoes-operacionais-badge');
            if (badge) badge.textContent = dados.pendencias;
            document.dispatchEvent(new Event('vendas-paineis-carregados'));
        } catch (_) {
            // An explicit retry; no polling and no interference with the current sale.
            destino.replaceChildren();
            const aviso = document.createElement('div');
            aviso.setAttribute('role', 'status');
            aviso.textContent = 'Painéis indisponíveis. A venda pode continuar. ';
            const tentar = document.createElement('button');
            tentar.type = 'button';
            tentar.className = 'acao-venda-btn secundaria';
            tentar.textContent = 'Carregar painéis';
            tentar.addEventListener('click', carregar);
            aviso.appendChild(tentar);
            destino.appendChild(aviso);
            const painel = document.getElementById('locacoesOperacionaisVendaPainel');
            if (painel) painel.textContent = 'Painel indisponível. Use Carregar painéis para tentar novamente.';
        } finally {
            carregando = false;
            destino.setAttribute('aria-busy', 'false');
        }
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', carregar, {once: true});
    else carregar();
})();

(function () {
    'use strict';
    const form = document.getElementById('formDespesaDiaria');
    const faixa = document.getElementById('confirmacaoLancamentoDespesa');
    if (!form || !faixa) return;
    const chave = `despesa-gravada:v1:${location.origin}:${faixa.dataset.actor}`;
    let dados = null;
    try { dados = JSON.parse(document.getElementById('dadosConfirmacaoDespesa').textContent); } catch (_) {}
    if (dados) {
        try { sessionStorage.setItem(chave, JSON.stringify(dados)); } catch (_) {}
    } else if (!document.querySelector('.despesa-alert.error')) {
        try { dados = JSON.parse(sessionStorage.getItem(chave)); } catch (_) {}
    }
    if (dados && dados.id && typeof dados.valor === 'string' && typeof dados.classificacao === 'string') {
        faixa.querySelector('[data-sucesso-valor]').textContent = `Valor: ${dados.valor}`;
        faixa.querySelector('[data-sucesso-classificacao]').textContent = dados.classificacao;
        faixa.querySelector('[data-sucesso-data]').textContent = `Data: ${dados.data}`;
        faixa.querySelector('[data-sucesso-origem]').textContent = `Origem: ${dados.origem}`;
        faixa.querySelector('[data-sucesso-retroativo]').hidden = !dados.retroativo;
        faixa.hidden = false;
        document.dispatchEvent(new Event('despesa-layout-change'));
    }
    function limpar() {
        faixa.hidden = true;
        try { sessionStorage.removeItem(chave); } catch (_) {}
        document.dispatchEvent(new Event('despesa-layout-change'));
    }
    form.addEventListener('input', limpar);
    form.addEventListener('change', limpar);
    form.addEventListener('submit', limpar);
    form.addEventListener('click', event => {
        if (event.target.closest('#btnLimparDespesaDiaria, [data-tipo-despesa], [data-modalidade]')) limpar();
    });
    document.addEventListener('click', event => {
        if (event.target.closest('.despesa-editar')) limpar();
    });
})();

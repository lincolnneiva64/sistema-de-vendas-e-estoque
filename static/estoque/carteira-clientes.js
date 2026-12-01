/* Atualiza apenas as opções locais. A consulta depende de Consultar. */
(() => {
    const cidade = document.getElementById('id_cidade');
    const bairro = document.getElementById('id_bairro');
    const fonte = document.getElementById('carteira-bairros');
    if (!cidade || !bairro || !fonte) return;
    const porCidade = JSON.parse(fonte.textContent);
    const todos = Array.from(bairro.options).filter(o => o.value).map(o => o.value);
    function atualizar() {
        const anterior = bairro.value;
        const valores = cidade.value ? (porCidade[cidade.value] || []) : todos;
        bairro.replaceChildren(new Option('Todos os bairros', ''));
        valores.forEach(valor => bairro.add(new Option(valor, valor)));
        if (valores.includes(anterior)) bairro.value = anterior;
    }
    cidade.addEventListener('change', atualizar);
    atualizar();
})();

/* Mesmo painel visual de localidades, aplicado somente ? carteira geral. */
(() => {
    const controles = document.querySelector('.carteira-ordem');
    if (!controles) return;
    controles.querySelector('button[type=submit]').hidden = true;
    controles.addEventListener('change', evento => {
        if (evento.target.matches('select')) controles.requestSubmit();
    });
})();

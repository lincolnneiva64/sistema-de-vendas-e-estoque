'use strict';
document.querySelectorAll('form[data-edicao-admin]').forEach(form => {
    form.noValidate = true;
    const modal = form.closest('dialog');
    const abrir = document.querySelector('[data-abrir-edicao-admin="' + modal.id + '"]');
    abrir.addEventListener('click', () => {
        if (form.hasAttribute('data-ok-anterior') && form.elements.tipo.value==='nova') alterarTipo(false);
        modal.showModal();
        form.elements.embalagens.focus();
    });
    modal.addEventListener('cancel', event => { if (enviando) event.preventDefault(); });
    const principal = form.elements.embalagens;
    const avulsos = form.elements.avulsos;
    const mensagem = form.querySelector('[data-mensagem-admin]');
    const botao = form.querySelector('button[type=submit]');
    const valoresOriginais=[principal.value,avulsos?.value||'0'];
    let enviando = false;
    const atualizarTotal = () => {
        const valido = principal.value !== '' && principal.validity.valid
            && (!avulsos || (avulsos.value !== '' && avulsos.validity.valid));
        // Work in thousandths and round ties to even, like Decimal.quantize on the server.
        const milesimos = valor => BigInt(Number(valor).toFixed(3).replace('.', ''));
        let total = NaN;
        if (valido) {
            const fator = avulsos ? milesimos(form.dataset.fator) : 1000n;
            if (fator > 0n) {
                const numerador = milesimos(principal.value) * fator + (avulsos ? milesimos(avulsos.value) * 1000n : 0n);
                let arredondado = numerador / fator;
                const resto = numerador % fator;
                if (resto * 2n > fator || (resto * 2n === fator && arredondado % 2n !== 0n)) arredondado++;
                total = Number(arredondado) / 1000;
            }
        }
        form.querySelector('[data-total-admin]').textContent = Number.isFinite(total)
            ? total.toLocaleString('pt-BR', {maximumFractionDigits: 3}) + ' ' + form.dataset.base : '—';
        const mudou=principal.value==='' || Number(principal.value)!==Number(valoresOriginais[0])
            || (avulsos && (avulsos.value==='' || Number(avulsos.value)!==Number(valoresOriginais[1])));
        botao.disabled=enviando || (form.hasAttribute('data-ok-anterior') && form.elements.tipo.value==='corrigir' && !mudou);
    };
    let anteriores = [principal.value, avulsos?.value || ''];
    const novaOpcao=form.querySelector('[data-nova-contagem]');
    const voltar=form.querySelector('[data-voltar-correcao]');
    const alterarTipo = nova => {
        if(enviando)return;
        if(nova)anteriores=[principal.value,avulsos?.value||''];
        form.elements.tipo.value=nova?'nova':'corrigir';
        principal.value = nova ? '' : anteriores[0];
        if (avulsos) avulsos.value = nova ? '' : anteriores[1];
        botao.textContent = nova ? 'Registrar nova contagem feita agora' : 'Salvar correção anterior';
        form.querySelector('[data-referencia-contagem]').textContent = nova
            ? 'Conte fisicamente agora e digite os valores. Será aberta outra rodada com um novo horário de OK.'
            : 'Correção dos números da contagem anterior; horário e referência do OK serão mantidos.';
        form.querySelector('[data-titulo-contagem]').textContent=nova?'Nova contagem física':'Corrigir contagem anterior';
        form.querySelector('.nova-contagem-admin').hidden=nova;
        if(!nova)form.querySelector('.nova-contagem-admin').open=false;
        voltar.hidden=!nova;
        atualizarTotal();
        principal.focus();
    };
    novaOpcao?.addEventListener('click',()=>alterarTipo(true));
    voltar?.addEventListener('click',()=>alterarTipo(false));
    form.addEventListener('input', atualizarTotal);
    principal.addEventListener('input', () => {
        principal.removeAttribute('aria-invalid');
        if (mensagem.dataset.erroPrincipal) { mensagem.textContent=''; delete mensagem.dataset.erroPrincipal; }
    });
    atualizarTotal();
    form.querySelector('[data-fechar-edicao-admin]').addEventListener('click', () => {
        if (!enviando) modal.close();
    });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (enviando) return;
        if (principal.value.trim() === '' || !principal.validity.valid) {
            principal.setAttribute('aria-invalid','true');
            mensagem.dataset.erroPrincipal='true';
            mensagem.textContent=principal.value.trim()==='' ? 'Informe a quantidade em '+form.dataset.base+'. Use 0 quando não houver pacotes completos.' : 'Confira a quantidade em '+form.dataset.base+'.';
            principal.focus();return;
        }
        if (form.hasAttribute('data-relacao-pendente') && avulsos && avulsos.value !== '' && Number(avulsos.value)>0) {
            mensagem.textContent='Confirme primeiro a relação física da embalagem em Unidades avulsas.';
            modal.querySelector('.unidades-avulsas').open=true;return;
        }
        if (!form.reportValidity()) return;
        const corpo=new FormData(form);
        const controles=[...modal.querySelectorAll('button,input')].map(c=>[c,c.disabled]);
        enviando = true;
        controles.forEach(([c])=>{c.disabled=true;});
        botao.disabled = true;
        form.setAttribute('aria-busy', 'true');
        mensagem.classList.remove('erro-contagem');
        mensagem.textContent = form.elements.tipo.value==='corrigir'?'Salvando correção...':'Registrando nova contagem...';
        try {
            const resposta = await fetch(form.action, {method: 'POST', body: corpo,
                credentials: 'same-origin', headers: {'Accept': 'application/json'}});
            if (!resposta.headers.get('content-type')?.includes('application/json')) {
                throw new Error('Não foi possível confirmar. Preserve os valores e tente novamente para verificar o salvamento.');
            }
            const dados = await resposta.json();
            if (!resposta.ok) throw new Error(dados.erro || 'Não foi possível confirmar a contagem.');
            modal.close();
            const destino = new URL(dados.destino, window.location.origin);
            if (destino.pathname === window.location.pathname && destino.search === window.location.search) {
                window.location.hash = destino.hash;
                window.location.reload();
            } else {
                window.location.assign(destino.href);
            }
        } catch (erro) {
            mensagem.textContent = erro.message || 'Falha de conexão. Tente novamente com os mesmos valores para verificar o salvamento.';
            mensagem.classList.add('erro-contagem');
            enviando = false;
            botao.disabled = false;
            controles.forEach(([c,disabled])=>{c.disabled=disabled;});
            form.removeAttribute('aria-busy');
        }
    });
});
window.inventarioContagemAdminPronta = true;

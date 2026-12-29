/* Carregado somente pelo botão da venda. Não grava vendas nem cria pedidos. */
window.criarSugestoesVenda = function (venda) {
    const estilo = document.createElement('style');
    estilo.textContent = `
      .sugestoes-venda { position:fixed; inset:auto 16px 16px auto; margin:0; z-index:10010;
        box-sizing:border-box; width:min(560px,46vw); height:86dvh; max-height:86dvh; overflow-anchor:none;
        padding:0; border:1px solid #93b7ee; border-radius:12px; background:#f1f6ff; color:#172b43;
        box-shadow:0 10px 30px #0f172a26; font:inherit; overflow:auto; overflow-x:hidden; overflow-wrap:anywhere; }
      .sugestoes-venda:not([open]) { display:none; }
      .sugestoes-venda header { display:flex; align-items:center; justify-content:space-between; gap:8px;
        position:sticky; top:0; z-index:1; padding:12px; background:#e2edff; border-bottom:1px solid #bfdbfe; }
      .sugestoes-venda h2 { margin:0 0 5px; font-size:17px; color:#153b80; }
      .sugestoes-venda-contagem { display:block; color:#334d73; font-size:13px; }
      .sugestoes-venda header .sugestoes-venda-controles { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:6px; }
      .sugestoes-venda-status { margin:10px 12px; font-size:13px; line-height:1.5; }
      .sugestoes-venda-lista { display:grid; grid-template-columns:minmax(0,1fr); gap:10px; padding:0 12px 12px; }
      .sugestoes-venda article { min-width:0; padding:12px; border:1px solid #cbd5e1; border-radius:8px; background:#fff; }
      .sugestoes-venda article.em-foco { border-color:#1558df; box-shadow:inset 0 0 0 1px #1558df; }
      .sugestoes-venda article.na-nota { border-color:#65a67b; background:#e5f5e9; }
      .sugestoes-venda article.na-nota.em-foco { box-shadow:none; }
      .sugestoes-venda h3 { margin:0 0 6px; font-size:15px; color:#153b80; overflow-wrap:anywhere; }
      .sugestoes-venda p { margin:5px 0; font-size:13px; line-height:1.5; }
      .sugestoes-venda label { display:block; margin:10px 0 4px; font-size:13px; }
      .sugestoes-venda input { box-sizing:border-box; max-width:100%; width:96px; min-height:40px; padding:6px; font:inherit;
        border:1px solid #8297b6; border-radius:6px; background:#fff; color:#172b43; }
      .sugestoes-venda button { min-height:40px; padding:7px 12px; border:1px solid #94a3b8; border-radius:6px;
        background:linear-gradient(#fff,#e4eeff); color:#153b80; font:inherit; cursor:pointer; }
      .sugestoes-venda button:disabled { opacity:.55; cursor:default; }
      .sugestoes-venda .sugestoes-venda-adicionar { border-color:#2563eb; font-weight:700; }
      .sugestoes-venda .sugestao-operacao,.sugestoes-venda .sugestoes-venda-acoes { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
      .sugestoes-venda .sugestao-operacao { margin-top:6px; }
      .sugestoes-venda .sugestao-controle-quantidade { display:inline-flex; align-items:center; gap:4px; flex-shrink:0; }
      .sugestoes-venda .sugestao-controle-quantidade input { width:72px; text-align:center; }
      .sugestoes-venda [data-ajustar] { width:36px; min-width:36px; padding:0; font-size:20px; }
      .sugestoes-venda .sugestao-subtotal { margin:8px 0 0; min-height:20px; font-weight:700; color:#153b80; }
      .sugestoes-venda .adicionado { display:inline-flex; padding:7px 10px; border-radius:6px; background:#dcfce7; color:#166534; font-size:13px; font-weight:700; }
      .sugestoes-venda [data-retirar] { color:#b91c1c; background:#fff; border-color:#fecaca; font-size:13px; }
      .sugestoes-venda .sugestao-preco-atual { margin:8px 0; color:#153b80; font-size:16px; font-weight:750; }
      .sugestoes-venda .sugestao-precos { padding:7px 9px; border:1px solid transparent; border-radius:6px; }
      .sugestoes-venda .preco-vista { color:#126333; }
      .sugestoes-venda .preco-prazo { color:#164cba; }
      .sugestoes-venda .sugestao-precos.condicao-atual { border-color:currentColor; font-weight:700; }
      .sugestoes-venda .sugestao-precos span { display:block; }
      .sugestoes-venda .sugestao-estoque.sugestao-estoque-alerta { padding:9px; background:#fee2e2; border:1px solid #dc2626;
        border-radius:6px; color:#a10f16; font-weight:750; }
      .sugestoes-venda .sugestao-estoque { color:#415a76; }
      .sugestoes-venda details { margin-top:8px; font-size:12px; color:#51647d; }
      .sugestoes-venda summary { cursor:pointer; padding:4px 0; }
      .sugestoes-venda .sugestao-aviso { color:#9c2c25; }
      .sugestoes-venda footer { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:0 12px 12px; }
      .sugestoes-venda footer [data-atualizar] { margin-left:auto; background:#fff; border-color:#cbd5e1; color:#52647a; font-size:13px; }
      .sugestoes-venda-modos,.sugestoes-venda-filtros { display:flex;gap:6px;flex-wrap:wrap;padding:8px 12px; }
      .sugestoes-venda-filtros[hidden] { display:none; }
      .sugestoes-venda-filtros select { max-width:100%;min-height:36px;font:inherit; }
      .sugestoes-venda-modos [aria-pressed=true] { background:#153b80;color:#fff; }
      .sugestoes-venda :focus-visible { outline:2px solid #235b98; outline-offset:2px; }
      @media(max-width:760px) { .sugestoes-venda { inset:auto 8px 8px; width:calc(100vw - 16px); max-height:70dvh; }
        .sugestoes-venda-lista { grid-template-columns:1fr; }
        .sugestoes-venda button,.sugestoes-venda input { min-height:44px; font-size:16px; } }
    `;
    document.head.appendChild(estilo);
    const janela = document.createElement('dialog');
    janela.className = 'sugestoes-venda';
    janela.id = 'sugestoesProdutosVenda';
    janela.setAttribute('aria-labelledby', 'sugestoesProdutosVendaTitulo');
    janela.innerHTML = `<header><div><h2 id="sugestoesProdutosVendaTitulo">Sugestões de produtos</h2>
        <span class="sugestoes-venda-contagem" aria-live="polite"></span></div>
        <div class="sugestoes-venda-controles"><button type="button" data-mais hidden>Ver mais</button>
        <button type="button" data-fechar>Fechar</button></div></header>
        <div class="sugestoes-venda-filtros" hidden><label>Categoria <select data-categoria><option value="">Todas</option></select></label><label>Família <select data-familia><option value="">Todas</option></select></label></div>
        <div class="sugestoes-venda-status" role="status" aria-live="polite"></div>
        <div class="sugestoes-venda-lista"></div>
        <footer><button type="button" data-mais hidden>Ver mais sugestões</button>
        <button type="button" data-atualizar>Atualizar preços e estoque</button></footer>`;
    document.body.appendChild(janela);
    const status = janela.querySelector('[role=status]');
    const lista = janela.querySelector('.sugestoes-venda-lista');
    const mais = Array.from(janela.querySelectorAll('[data-mais]'));
    const contagem = janela.querySelector('.sugestoes-venda-contagem');
    let resposta = [], chave = '', controle = null, revisao = 0, limite = 6;
    let modo='habituais',totalOportunidades=0,janelaOportunidades='';
    const categoria=janela.querySelector('[data-categoria]'),familia=janela.querySelector('[data-familia]');
    const quantidades = new Map(), unidades = new Map();
    const linhasAdicionadas = new Map();
    let produtoEmFoco = null;
    let renderAgendado = false, focoAposRender = null, focarAposInclusao = false;
    const identidade = ctx => JSON.stringify([ctx.cliente, ctx.pagamento]);
    const numero = valor => Number(String(valor ?? '').trim().replace(',', '.'));

    function destacarProduto(chaveProduto) {
        const sugestao = resposta.find(s => String(s.produto_id) === chaveProduto);
        produtoEmFoco = sugestao && numero(sugestao.estoque) > 0 ? chaveProduto : null;
        for (const card of lista.children) {
            card.classList.toggle('em-foco', card.dataset.sugestaoProdutoId === produtoEmFoco);
        }
    }

    function cancelar() {
        revisao++;
        controle?.abort();
        controle = null;
    }
    function fechar() {
        if(janela.hasAttribute('data-recuperar'))janela.querySelector('[data-aba=tratados]').click();
        cancelar();
        janela.close();
        document.body.classList.remove('sugestoes-venda-abertas');
        venda.botao.focus({preventScroll:true});
    }
    function conferirContexto() {
        if (!janela.open || chave === identidade(venda.contexto())) return true;
        const ctx = venda.contexto();
        const anterior = JSON.parse(chave || '[]');
        if (anterior[0] === ctx.cliente && ctx.cliente && ctx.pagamento) {
            carregar();
            return false;
        }
        cancelar();
        resposta = [];
        lista.replaceChildren();
        mais.forEach(b => b.hidden = true);
        contagem.textContent = '';
        status.hidden=false;
        status.textContent = 'Cliente ou pagamento alterado. Atualize as sugestões quando desejar.';
        return false;
    }
    function texto(tag, conteudo, pai) {
        const e = document.createElement(tag);
        e.textContent = conteudo;
        pai.appendChild(e);
        return e;
    }
    janela.addEventListener('recuperar-produtos',()=>renderizar());
    function renderizar() {
        if (!janela.open || !conferirContexto()) return;
        const linhas = Array.from(venda.tabela.children);
        lista.replaceChildren();
        const tratados=window.piloto?.estado();
        const presentes=new Set(linhas.map(r=>+r.dataset.produtoId));
        const recuperar=janela.hasAttribute('data-recuperar');
        const trabalho=tratados?resposta.filter(s=>!presentes.has(+s.produto_id) && (recuperar
            ? window.piloto.removido(tratados.get(+s.produto_id),'Sugestões')
            : !tratados.has(+s.produto_id))):resposta;
        contagem.hidden=recuperar;
        status.hidden=recuperar;
        if(recuperar&&!trabalho.length)texto('p',window.piloto.vazio,lista);
        const exibidas = Math.min(limite, trabalho.length);
        const total=modo==='oportunidades'?totalOportunidades:trabalho.length;
        contagem.textContent = `Exibindo ${exibidas} de ${total} ${modo==='oportunidades'?'oportunidades':'sugestões'}`;
        mais.forEach(b => { b.hidden = total <= exibidas; b.textContent = modo==='oportunidades'?`Ver mais oportunidades (${total-exibidas})`:`Ver mais (${total - exibidas})`; });
        if (!resposta.length) status.textContent = modo==='oportunidades'?'Nenhuma oportunidade disponível nesta seleção. Produtos recentes não são oportunidades.':'Nenhuma sugestão disponível para este cliente.';
        if(tratados){
            const naNota=resposta.filter(s=>presentes.has(+s.produto_id)&&!tratados.has(+s.produto_id)).length;
            contagem.textContent=total+' para oferecer · '+naNota+' já na nota';
        }
        for (const original of trabalho.slice(0, limite)) {
            const selecionada=unidades.get(String(original.produto_id)) ?? (recuperar?tratados.get(+original.produto_id).unidade:null);
            const s={...original,...original.apresentacoes?.find(op=>op.unidade===selecionada)};
            const chaveProduto = String(s.produto_id);
            const linha = linhas.find(r => String(r.dataset.produtoId) === chaveProduto);
            const propria = Boolean(linha && linhasAdicionadas.get(chaveProduto) === linha);
            if (linhasAdicionadas.has(chaveProduto) && linhasAdicionadas.get(chaveProduto) !== linha) {
                linhasAdicionadas.delete(chaveProduto);
                status.textContent = linha ? `${s.produto} atualizado pela tabela da venda.` : `${s.produto} retirado pela tabela da venda.`;
            }
            if (propria && linha.dataset.unidade === s.unidade) quantidades.set(chaveProduto, linha.dataset.quantidade);
            const card = document.createElement('article');
            card.dataset.sugestaoProdutoId = s.produto_id;
            card.classList.toggle('em-foco', produtoEmFoco === chaveProduto && numero(s.estoque) > 0);
            card.classList.toggle('na-nota', Boolean(linha));
            texto('h3', s.produto, card);
            if (s.tipo_oportunidade) {
                texto('p', `${s.categoria}${s.familia_nome?' › '+s.familia_nome:''}`,card);
                texto('p',s.motivo,card);
            }
            const detalhes = document.createElement('details');
            if (s.relacao_embalagem) texto('p', s.relacao_embalagem, detalhes);
            else if (['PCT','CX','FD','DZ'].includes(s.catalogo_atual?.unidade1)) {
                texto('p', 'Equivalente unitário indisponível: conversão não cadastrada.', detalhes);
            }
            const condicaoClasse = s.condicao === 'prazo' ? 'preco-prazo' : 'preco-vista';
            texto('p', `${s.preco} / ${s.unidade} · ${s.condicao === 'prazo' ? 'A prazo' : 'À vista'} · Condição da venda`, card).className = `sugestao-preco-atual ${condicaoClasse}`;
            (s.precos_exibicao || []).forEach((precos, indice) => {
                const bloco = texto('p', '', detalhes);
                bloco.className = `sugestao-precos ${indice ? 'preco-prazo' : 'preco-vista'}`;
                bloco.classList.toggle('condicao-atual', indice === (s.condicao === 'prazo' ? 1 : 0));
                // Mesmas informações comerciais de Criar Pedido, sem inferir conversões.
                for (const parte of precos.split(' · ')) texto('span', parte, bloco);
            });
            const estoqueInfo = texto('p', '', card);
            estoqueInfo.className = 'sugestao-estoque';
            function atualizarEstoque(qtd) {
                const disponivel = s.estoque === null ? NaN : numero(s.estoque);
                const falta = Number.isFinite(disponivel) && (disponivel <= 0 || qtd > disponivel);
                estoqueInfo.classList.toggle('sugestao-estoque-alerta', falta);
                estoqueInfo.textContent = !Number.isFinite(disponivel) ? 'Estoque não confirmado para venda imediata.'
                    : `${falta ? (disponivel <= 0 ? '⚠ SEM ESTOQUE — ' : '⚠ ESTOQUE INSUFICIENTE — ') : ''}Disponível agora: ${s.estoque} ${s.estoque_unidade}`;
            }
            estoqueInfo.setAttribute('aria-live', 'polite');

            texto('summary', s.tipo_oportunidade?'Evidências':'Preços, unidades e última compra', detalhes);
            detalhes.prepend(detalhes.querySelector('summary'));
            texto('p', s.tipo_oportunidade ? (s.tipo_oportunidade==='recuperacao'?`Compra anterior: ${s.data}. ${s.motivo}`:'Sem compra localizada no histórico comercial disponível.') : `Última compra: ${original.quantidade} ${original.unidade}, em ${s.data}. Histórico: ${s.preco_historico} / ${s.unidade_historica}.`, detalhes);
            card.appendChild(detalhes);
            const id = `sugestao-venda-qtd-${s.produto_id}`;
            const label = texto('label', `Quantidade em ${s.unidade}`, card);
            label.htmlFor = id;
            window.piloto?.unidadeSugestao(card,s,op=>{
                unidades.set(chaveProduto,op.unidade);
                Object.assign(s,op);
                label.textContent='Quantidade em '+s.unidade;
                card.querySelector('.sugestao-preco-atual').textContent=op.preco+' / '+op.unidade+' · '+(s.condicao==='prazo'?'A prazo':'À vista');
                validar();
            });
            const input = document.createElement('input');
            input.id = id;
            input.type = 'text';
            input.inputMode = 'decimal';
            input.autocomplete = 'off';
            input.value = linha ? linha.dataset.quantidade : quantidades.get(chaveProduto) ?? s.quantidade;
            input.disabled = Boolean(linha);
            atualizarEstoque(numero(input.value));
            const operacao = document.createElement('div');
            operacao.className = 'sugestao-operacao';
            const controleQuantidade = document.createElement('div');
            controleQuantidade.className = 'sugestao-controle-quantidade';
            const diminuir = texto('button', '−', controleQuantidade);
            diminuir.type = 'button';
            diminuir.dataset.ajustar = '-1';
            diminuir.setAttribute('aria-label', `Diminuir quantidade de ${s.produto}`);
            controleQuantidade.appendChild(input);
            const aumentar = texto('button', '+', controleQuantidade);
            aumentar.type = 'button';
            aumentar.dataset.ajustar = '1';
            aumentar.setAttribute('aria-label', `Aumentar quantidade de ${s.produto}`);
            operacao.appendChild(controleQuantidade);
            card.appendChild(operacao);
            const acoes = document.createElement('div');
            acoes.className = 'sugestoes-venda-acoes';
            operacao.appendChild(acoes);
            const subtotal = texto('p', '', card);
            subtotal.className = 'sugestao-subtotal';
            function atualizarSubtotal(valorPreco) {
                const qtd = numero(input.value);
                subtotal.textContent = input.value.trim() && Number.isFinite(qtd) && qtd >= 0 && valorPreco > 0
                    ? `Subtotal: R$ ${(qtd * valorPreco).toFixed(2).replace('.', ',')}` : 'Subtotal: —';
            }
            controleQuantidade.addEventListener('focusin', () => destacarProduto(chaveProduto));
            input.addEventListener('click', () => destacarProduto(chaveProduto));
            if (linha) {
                diminuir.disabled = aumentar.disabled = true;
                atualizarSubtotal(numero(linha.dataset.precoUnitario));
                label.textContent = `Na nota: ${linha.dataset.quantidade} ${linha.dataset.unidade} · R$ ${String(linha.dataset.precoUnitario || '').replace('.', ',')}`;
                texto('span', propria ? 'Adicionado' : 'Já na nota', acoes).className = 'adicionado';
                if (propria) {
                    const retirar = texto('button', 'Retirar item', acoes);
                    retirar.type = 'button';
                    retirar.dataset.retirar = chaveProduto;
                    retirar.addEventListener('click', () => {
                        if (!conferirContexto() || !linha.isConnected || linhasAdicionadas.get(chaveProduto) !== linha) return;
                        const erro = venda.retirar(linha);
                        if (erro) { status.textContent = erro; return; }
                        linhasAdicionadas.delete(chaveProduto);
                        status.textContent = `${s.produto} retirado da nota.`;
                        agendarRender(chaveProduto);
                    });
                } else {
                    texto('p', 'Item lançado manualmente. Altere ou retire pela tabela da venda.', card);
                }
                lista.appendChild(card);
                continue;
            }
            const adicionar = texto('button', 'Adicionar à venda', acoes);
            adicionar.type = 'button';
            adicionar.className = 'sugestoes-venda-adicionar';
            if(window.piloto){
                adicionar.textContent='Adicionar';
                const remover=texto('button','Remover',acoes);
                if(recuperar)remover.remove();
                remover.type='button';remover.className='recusarSugestao';
                remover.onclick=()=>{
                    if(!conferirContexto()||venda.contexto().incluidos.map(String).includes(chaveProduto))return;
                    lembrarPosicao(card);
                    window.piloto.recusar(s,input.value,'Sugestões');
                    agendarRender();
                };
            }
            const aviso = texto('p', '', card);
            aviso.className = 'sugestao-aviso';
            function validar() {
                const qtd = numero(input.value), estoque = s.estoque === null ? NaN : numero(s.estoque);
                const valida = /^\d+(?:[.,]\d{1,3})?$/.test(input.value.trim()) && qtd > 0 && qtd < 1e9;
                adicionar.disabled = !valida || !Number.isFinite(estoque) || qtd > estoque || numero(s.preco_valor) <= 0;
                atualizarEstoque(qtd);
                aviso.textContent = !valida ? 'Informe uma quantidade válida.' : !Number.isFinite(estoque) || qtd > estoque ? ''
                    : numero(s.preco_valor) <= 0 ? 'Preço atual não informado para esta apresentação.' : '';
                const base = Number.isFinite(qtd) && qtd >= 0 ? qtd : 0;
                diminuir.disabled = !(base - 1 > 0 && base - 1 <= estoque);
                aumentar.disabled = !Number.isFinite(estoque) || Number((base + 1).toFixed(3)) > estoque || base + 1 >= 1e9;
                atualizarSubtotal(numero(s.preco_valor));
            }
            input.addEventListener('input', () => { quantidades.set(String(s.produto_id), input.value); validar(); });
            for (const botao of [diminuir, aumentar]) {
                let rolagem = null;
                botao.addEventListener('pointerdown', () => {
                    rolagem = {janela:janela.scrollTop, x:window.scrollX, y:window.scrollY};
                    destacarProduto(chaveProduto);
                });
                botao.addEventListener('click', () => {
                    if (botao.disabled || !conferirContexto()) return;
                    const antes = rolagem || {janela:janela.scrollTop, x:window.scrollX, y:window.scrollY};
                    rolagem = null;
                    const atual = numero(input.value);
                    input.value = String(Number(((Number.isFinite(atual) && atual >= 0 ? atual : 0) + Number(botao.dataset.ajustar)).toFixed(3))).replace('.', ',');
                    quantidades.set(chaveProduto, input.value);
                    destacarProduto(chaveProduto);
                    validar();
                    (botao.disabled ? input : botao).focus({preventScroll:true});
                    janela.scrollTop = antes.janela;
                    if (window.scrollX !== antes.x || window.scrollY !== antes.y) window.scrollTo(antes.x, antes.y);
                });
            }
            adicionar.addEventListener('click', () => {
                if (!conferirContexto() || adicionar.disabled) return;
                if (venda.contexto().incluidos.map(String).includes(String(s.produto_id))) return renderizar();
                const resultado = venda.adicionar(s, input.value.replace(',', '.'));
                if (typeof resultado === 'string') { aviso.textContent = resultado; input.focus({preventScroll:true}); return; }
                if (!resultado || resultado.parentElement !== venda.tabela) return;
                if(window.piloto)lembrarPosicao(card);
                linhasAdicionadas.set(chaveProduto, resultado);
                window.piloto?.incluir(s,input.value,'Sugestões');
                status.textContent = `Adicionado à nota · ${s.produto}`;
                focarAposInclusao = true;
                agendarRender();
            });
            validar();
            lista.appendChild(card);
        }
        window.piloto?.atualizar();
    }
    let posicao=null;
    function lembrarPosicao(card){
        posicao={indice:Array.from(lista.children).indexOf(card),topo:card.getBoundingClientRect().top};
    }
    document.addEventListener('piloto-corrigido',()=>agendarRender());
    function agendarRender(produtoFoco = null) {
        if (produtoFoco) focoAposRender = produtoFoco;
        if (renderAgendado) return;
        renderAgendado = true;
        queueMicrotask(() => {
            renderAgendado = false;
            if (!janela.open) return;
            renderizar();
            if(posicao){
                const prox=lista.children[posicao.indice];
                if(prox)janela.scrollTop+=prox.getBoundingClientRect().top-posicao.topo;
                if(prox)prox.tabIndex=-1;
                (prox||janela.querySelector('[data-fechar]')).focus({preventScroll:true});
                posicao=null;focarAposInclusao=false;
            }else if (focoAposRender) {
                lista.querySelector(`[data-sugestao-produto-id="${focoAposRender}"] input:not(:disabled)`)?.focus({preventScroll:true});
                focoAposRender = null;
            } else if (focarAposInclusao) {
                focarAposInclusao = false;
                const disponivel = Array.from(lista.querySelectorAll('.sugestoes-venda-adicionar:not(:disabled)'))[0];
                (disponivel?.closest('article').querySelector('input') || janela.querySelector('[data-fechar]')).focus({preventScroll:true});
            }
        });
    }
    async function carregar(expandir=false) {
        status.hidden=false;
        cancelar();
        const ctx = venda.contexto();
        chave = identidade(ctx);
        const primeiraNova=expandir?resposta.length:0;
        if (!expandir) {
            limite = 6;resposta = [];quantidades.clear();unidades.clear();lista.replaceChildren();janelaOportunidades='';
        }
        mais.forEach(b => b.hidden = true);
        contagem.textContent = '';
        if (!ctx.cliente || !ctx.pagamento) {
            status.textContent = 'Selecione o cliente e o pagamento na venda.';
            return;
        }
        const versao = revisao;
        const atual = new AbortController();
        controle = atual;
        const prazo = window.piloto ? null : setTimeout(() => atual.abort(), 4000);
        status.textContent = `Carregando ${modo==='oportunidades'?'oportunidades':'sugestões'} de ${ctx.nome || 'cliente selecionado'}… Você pode continuar o lançamento normal.`;
        const url = new URL(venda.url, location.origin);
        url.searchParams.set('sugestoes_produtos', '1');
        url.searchParams.set('cliente_id', ctx.cliente);
        url.searchParams.set('tipo_pagamento', ctx.pagamento);
        if (modo==='oportunidades') {
            url.searchParams.set('oportunidades','1');url.searchParams.set('inicio',String(primeiraNova));
            url.searchParams.set('janela',janelaOportunidades);url.searchParams.set('categoria',categoria.value);
            url.searchParams.set('familia',familia.value);
        }
        try {
            let dados;
            if(window.piloto){
                dados=await window.piloto.consultarSugestoes(url,atual.signal,()=>{
                    status.textContent='A consulta demorou ou falhou. Tentando novamente…';
                });
            }else{
                const r = await fetch(url, {signal:atual.signal, cache:'no-store', headers:{'Accept':'application/json'}});
                if (!r.ok) throw new Error('Sugestões indisponíveis');
                dados = await r.json();
            }
            if (versao !== revisao || !janela.open || !conferirContexto()) return;
            const novas=Array.isArray(dados.sugestoes)?dados.sugestoes:[];
            resposta = expandir && !dados.reiniciado ? [...resposta,...novas.filter(s=>!resposta.some(a=>a.produto_id===s.produto_id))] : novas;
            window.piloto?.lista(modo==='oportunidades'?'Oportunidades':'Sugestões',resposta);
            if (modo==='oportunidades') {
                totalOportunidades=dados.total||0;janelaOportunidades=dados.janela||'';limite=resposta.length;
                const preencher=(select,opcoes)=>{const valor=select.value,rotulo=select.selectedOptions[0]?.text||valor;if(valor&&!opcoes.some(o=>o.id===valor))opcoes.push({id:valor,nome:rotulo});select.replaceChildren(new Option('Todas',''),...opcoes.map(o=>new Option(o.nome,o.id)));select.value=valor;};
                preencher(categoria,(dados.categorias||[]).map(c=>({id:c,nome:c})));preencher(familia,dados.familias||[]);
            }
            status.textContent = modo==='oportunidades'?'Produtos fora das dez últimas compras. Sugestões de ampliação do mix ou recuperação com evidências.':`Sugestões para ${ctx.nome || 'o cliente selecionado'}.`;
            renderizar();
            if (expandir) posicionarNovas(dados.reiniciado?0:primeiraNova);
        } catch (_) {
            if (versao === revisao && janela.open && conferirContexto()) {
                status.textContent = 'Sugestões indisponíveis agora. Continue o lançamento normal ou tente atualizar.';
            }
        } finally {
            clearTimeout(prazo);
            if (controle === atual) controle = null;
        }
    }
    janela.querySelector('[data-fechar]').addEventListener('click', fechar);
    janela.addEventListener('keydown', e => {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fechar(); }
    });
    janela.querySelector('[data-atualizar]').addEventListener('click',()=>carregar());
    janela.querySelectorAll('[data-modo]').forEach(botao=>botao.addEventListener('click',()=>{
        if (modo===botao.dataset.modo) return;
        modo=botao.dataset.modo;categoria.value='';familia.value='';
        janela.querySelector('.sugestoes-venda-filtros').hidden=modo!=='oportunidades';
        janela.querySelectorAll('[data-modo]').forEach(b=>b.setAttribute('aria-pressed',String(b===botao)));
        janela.querySelector('h2').textContent=modo==='oportunidades'?'Oportunidades comerciais':'Sugestões de produtos';
        carregar();
    }));
    categoria.addEventListener('change',()=>{familia.value='';carregar();});
    familia.addEventListener('change',()=>carregar());
    function posicionarNovas(indice) {
        const novoCard=Array.from(lista.children).slice(indice).find(c=>!c.hasAttribute('data-tratado'));if(!novoCard)return;
        const titulo=novoCard.querySelector('h3');titulo.tabIndex=-1;titulo.focus({preventScroll:true});
        janela.scrollTop+=novoCard.getBoundingClientRect().top-janela.querySelector('header').getBoundingClientRect().bottom-10;
    }
    mais.forEach(b => b.addEventListener('click', () => {
        if (!conferirContexto()) return;
        if (modo==='oportunidades') return carregar(true);
        const primeiraNova = lista.children.length;
        limite += 6;
        renderizar();
        posicionarNovas(primeiraNova);
    }));
    for (const campo of venda.camposContexto) {
        for (const evento of ['input', 'change', 'click']) {
            campo.addEventListener(evento, () => queueMicrotask(conferirContexto));
        }
    }
    new MutationObserver(() => { if (janela.open && resposta.length) agendarRender(); })
        .observe(venda.tabela, {childList:true, subtree:true, characterData:true, attributes:true,
            attributeFilter:['data-produto-id','data-quantidade','data-unidade','data-preco-unitario','data-valor-total']});
    return {fechar() {if(janela.open)fechar();},abrir() { if (!janela.open){window.piloto?.abrir('Sugestões');janela.show();} document.body.classList.add('sugestoes-venda-abertas'); carregar(); }};
};

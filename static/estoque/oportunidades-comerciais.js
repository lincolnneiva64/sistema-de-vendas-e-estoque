/* Carregado somente pelo atalho. Estado da abordagem local; nenhuma gravação comercial. */
window.criarOportunidadesComerciais = function (operacao) {
    const estilo = document.createElement('style');
    estilo.textContent = `
      .oportunidades-painel{position:fixed;inset:auto 16px 16px auto;z-index:10011;width:min(620px,46vw);max-height:80dvh;box-sizing:border-box;overflow:auto;margin:0;padding:0;border:1px solid #783EB0;border-radius:12px;background:#fff;color:#172b43;box-shadow:0 10px 30px #0f172a26;font:inherit;scroll-padding-top:calc(var(--oc-cabecalho,70px) + 6px);scroll-padding-bottom:12px}
      .oportunidades-painel:not([open]){display:none}
      .oportunidades-painel header{position:sticky;top:0;z-index:2;background:#783EB0;color:#fff;padding:9px 10px;display:flex;justify-content:space-between;gap:8px;align-items:center}
      .oportunidades-painel h2{font-size:17px;margin:0 0 4px;color:inherit}
      .oportunidades-painel header small{display:block;font-size:12px}
      .oportunidades-painel button{font:inherit;border:1px solid #94a3b8;border-radius:7px;padding:5px 8px;min-height:34px;cursor:pointer;background:#fff;color:#334155}
      .oportunidades-painel button:disabled{background:#e5e7eb;color:#9ca3af;border-color:#d1d5db;cursor:default}
      .oportunidades-painel .oc-status{padding:6px 10px;font-size:13px;margin:0}
      .oportunidades-painel .oc-resumo{background:#faf5ff;padding:7px 10px;border-bottom:1px solid #e9d5ff;font-size:13px;color:#593080}
      .oportunidades-painel .oc-grupos{padding:0 10px 10px}
      .oportunidades-painel .oc-categoria{border:1px solid #d8cde4;border-radius:8px;padding:0 6px 4px;margin-top:8px;scroll-margin-top:4px}
      .oportunidades-painel .oc-categoria>summary{display:flex;justify-content:space-between;gap:8px;cursor:pointer;font-weight:750;padding:7px 0;list-style:none;scroll-margin-top:4px}
      .oportunidades-painel .oc-categoria>summary:after{content:'⌄'}
      .oportunidades-painel .oc-categoria[open]>summary:after{content:'⌃'}
      .oportunidades-painel article{border:2px solid #94a3b8;border-radius:8px;margin:0 0 6px;padding:8px;background:#fff;min-width:0;scroll-margin-top:4px}
      .oportunidades-painel article.oc-foco{border-color:#783EB0;box-shadow:inset 0 0 0 1px #783EB0}
      .oportunidades-painel h3{font-size:16px;font-weight:800;line-height:1.35;margin:0 0 4px;overflow-wrap:anywhere}
      .oportunidades-painel h3 span{font-size:13px;font-weight:500;color:#475569}
      .oportunidades-painel .oc-preco{color:#15803d;font-weight:750;margin:4px 0;font-size:16px}
      .oportunidades-painel .oc-operacao{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}
      .oportunidades-painel .oc-quantidade,.oportunidades-painel .oc-acoes{display:flex;gap:4px;align-items:center}
      .oportunidades-painel .oc-acoes{margin-left:auto}
      .oportunidades-painel input{box-sizing:border-box;width:48px;min-height:34px;border:1px solid #94a3b8;border-radius:6px;text-align:center;font:inherit;padding:4px}
      .oportunidades-painel [data-incluir]{background:#15803d;color:#fff;border-color:#15803d;font-weight:700}
      .oportunidades-painel [data-dispensar]{color:#b91c1c;border-color:#b91c1c}
      .oportunidades-painel .oc-detalhes{font-size:12px;color:#475569;margin-top:4px}
      .oportunidades-painel .oc-detalhes summary{cursor:pointer;padding:3px 0}
      .oportunidades-painel .oc-detalhes p{margin:5px 0}
      .oportunidades-painel .oc-aviso{font-size:12px;color:#b91c1c;margin:4px 0}.oportunidades-painel .oc-aviso:empty{display:none}
      .oportunidades-painel footer{padding:0 12px 12px;display:flex;justify-content:flex-end}
      .oportunidades-painel :focus-visible{outline:2px solid #783EB0;outline-offset:2px}
      @media(max-width:760px){.oportunidades-painel{inset:auto 8px 8px;width:calc(100vw - 16px);max-height:74dvh}.oportunidades-painel button,.oportunidades-painel input{min-height:44px;font-size:16px}.oportunidades-painel .oc-resumo{font-size:12px}}
    `;
    document.head.appendChild(estilo);
    const painel = document.createElement('dialog');
    painel.className = 'oportunidades-painel';
    painel.id = 'oportunidadesComerciais';
    painel.setAttribute('aria-labelledby','oc-titulo');
    painel.innerHTML = `<header><div><h2 id="oc-titulo">Oportunidades comerciais</h2><small>Produtos fora das dez últimas compras válidas</small></div><button type="button" data-fechar>Fechar</button></header><p class="oc-status" role="status" aria-live="polite"></p><div class="oc-resumo" aria-live="polite"></div><div class="oc-grupos"></div><footer><button type="button" data-atualizar>Atualizar preços e estoque</button></footer>`;
    document.body.appendChild(painel);
    const grupos = painel.querySelector('.oc-grupos'), status = painel.querySelector('.oc-status'), resumo = painel.querySelector('.oc-resumo');
    const cabecalho=painel.querySelector('header');
    new ResizeObserver(()=>painel.style.setProperty('--oc-cabecalho',`${cabecalho.getBoundingClientRect().height}px`)).observe(cabecalho);
    const num = v => Number(String(v ?? '').replace(',','.'));
    const moeda = v => v.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
    const texto = (tag,valor,pai,classe) => {const e=document.createElement(tag);e.textContent=valor;if(classe)e.className=classe;pai.append(e);return e;};
    const botao = (valor,pai) => {const b=texto('button',valor,pai);b.type='button';return b;};
    const identidade = () => JSON.stringify([operacao.contexto().cliente,operacao.contexto().pagamento]);
    let dados=[],chave='',clienteEstado='',controle=null,versao=0,foco=null,renderPendente=false,ultimaTabela='';
    let interacao=0;
    for(const evento of ['pointerdown','click','input','keydown'])painel.addEventListener(evento,()=>interacao++,true);
    for(const evento of ['wheel','touchmove'])window.addEventListener(evento,()=>interacao++,{passive:true});
    const referencias=new WeakMap();let sequenciaRef=0;
    const dispensados=new Set(),incluidos=new Map(),quantidades=new Map(),abertos=new Map(),limites=new Map();
    const itens = () => operacao.itens();
    const assinaturaTabela=()=>JSON.stringify(itens().map(i=>{if(!referencias.has(i.ref))referencias.set(i.ref,++sequenciaRef);return [i.id,i.quantidade,i.preco,i.total,referencias.get(i.ref)];}));
    function cancelar(){versao++;controle?.abort();controle=null;}
    function fechar(){cancelar();painel.close();document.body.classList.remove('sugestoes-venda-abertas');operacao.botao.focus({preventScroll:true});}
    function contextoValido(){return chave===identidade();}
    function restantes(){const presentes=new Set(itens().map(i=>String(i.id)));return dados.filter(s=>!dispensados.has(String(s.produto_id))&&!presentes.has(String(s.produto_id)));}
    function atualizarResumo(){
        const atuais=itens();let quantidade=0,valor=0;
        for(const [id,ref] of incluidos){const item=atuais.find(i=>String(i.id)===id&&i.ref===ref);if(item){quantidade++;valor+=num(item.total);}}
        resumo.textContent=`${restantes().length} restantes · ${quantidade} incluídas · ${dispensados.size} dispensadas · Valor adicional: ${moeda(valor)}`;
    }
    function destacar(id){foco=String(id);grupos.querySelectorAll('article').forEach(c=>c.classList.toggle('oc-foco',c.dataset.produtoId===foco));}
    function mostrarFoco(card){
        if(!card)return;
        const grupo=card.closest('.oc-categoria'),primeiro=grupo?.querySelector('article')===card;
        const r=card.getBoundingClientRect(),ancora=(primeiro?grupo.querySelector('summary'):card).getBoundingClientRect();
        const topo=cabecalho.getBoundingClientRect().bottom+6,fim=painel.getBoundingClientRect().bottom-12;
        if(ancora.top<topo)painel.scrollTop+=ancora.top-topo;
        else if(r.bottom>fim)painel.scrollTop+=Math.min(r.bottom-fim,Math.max(0,ancora.top-topo));
    }
    function avancar(categoria,id){
        const antes=restantes(),indice=antes.findIndex(s=>String(s.produto_id)===id);
        return () => {
            const depois=restantes();let categoriaDestino=categoria;
            if(!depois.some(s=>s.categoria===categoria)){
                abertos.set(categoria,false);
                const categorias=[...new Set(dados.map(s=>s.categoria))],pos=categorias.indexOf(categoria);
                const proxima=categorias.slice(pos+1).find(c=>depois.some(s=>s.categoria===c))||depois[0]?.categoria;
                if(proxima){abertos.set(proxima,true);categoriaDestino=proxima;}
            }
            const seguintes=antes.slice(indice+1).filter(s=>depois.some(d=>d.produto_id===s.produto_id)&&s.categoria===categoriaDestino);
            foco=String((seguintes[0]||depois.find(s=>s.categoria===categoriaDestino))?.produto_id ?? '');
            renderizar();
            const alvo=grupos.querySelector(`article[data-produto-id="${foco}"]`);
            if(alvo){alvo.querySelector('input').focus({preventScroll:true});mostrarFoco(alvo);}
        };
    }
    function dispensar(s){const id=String(s.produto_id),seguir=avancar(s.categoria,id);dispensados.add(id);status.textContent=`${s.produto}: oportunidade dispensada nesta abordagem.`;seguir();}
    function renderizar(){
        if(!painel.open||!contextoValido())return;
        ultimaTabela=assinaturaTabela();
        atualizarResumo();grupos.replaceChildren();
        const lista=restantes(),categorias=[...new Set(dados.map(s=>s.categoria))];
        if(!lista.length){texto('p','Nenhuma oportunidade restante. As associações comerciais foram preservadas.',grupos);return;}
        if(!foco||!lista.some(s=>String(s.produto_id)===foco))foco=String(lista[0].produto_id);
        for(const categoria of categorias){
            const produtos=lista.filter(s=>s.categoria===categoria);
            const grupo=document.createElement('details');grupo.className='oc-categoria';grupo.dataset.categoria=categoria;
            grupo.open=abertos.has(categoria)?abertos.get(categoria):categoria===lista[0].categoria;
            texto('summary',`${categoria} — ${produtos.length} ${produtos.length===1?'produto':'produtos'}`,grupo);
            grupo.addEventListener('toggle',()=>{if(grupo.isConnected)abertos.set(categoria,grupo.open);});
            const limite=limites.get(categoria)||5;
            for(const s of produtos.slice(0,limite)){
                const id=String(s.produto_id),card=document.createElement('article');card.dataset.produtoId=id;
                card.classList.toggle('oc-foco',foco===id);
                const nome=texto('h3',s.produto,card);texto('span',` — Estoque: ${s.estoque} ${s.estoque_unidade}`,nome);
                texto('p',`${s.preco} / ${s.unidade} · ${s.condicao==='prazo'?'A prazo':'À vista'}`,card,'oc-preco');
                const linha=texto('div','',card,'oc-operacao'),q=texto('div','',linha,'oc-quantidade');
                const menos=botao('−',q),input=document.createElement('input');input.type='text';input.inputMode='decimal';input.autocomplete='off';
                input.setAttribute('aria-label',`Quantidade em ${s.unidade} de ${s.produto}`);input.value=quantidades.get(id)??String(s.quantidade??'1').replace('.',',');q.append(input);
                const mais=botao('+',q);menos.setAttribute('aria-label',`Diminuir ${s.produto}`);mais.setAttribute('aria-label',`Aumentar ${s.produto}`);
                const acoes=texto('div','',linha,'oc-acoes'),remover=botao('× Remover',acoes),incluir=botao('✓ Incluir',acoes);
                remover.dataset.dispensar=id;incluir.dataset.incluir=id;
                const aviso=texto('p','',card,'oc-aviso');aviso.setAttribute('aria-live','polite');
                const detalhes=texto('details','',card,'oc-detalhes');texto('summary','Preços, apresentação e evidências',detalhes);
                if(s.relacao_embalagem)texto('p',s.relacao_embalagem,detalhes);
                (s.precos_exibicao||[]).forEach(p=>texto('p',p,detalhes));
                texto('p',`${s.tipo_oportunidade==='recuperacao'?'Recuperação':'Ampliação do mix'}${s.familia_nome?' · '+s.familia_nome:''}: ${s.motivo}`,detalhes);
                const validar=()=>{
                    const v=num(input.value),valido=/^\d+(?:[.,]\d{1,3})?$/.test(input.value.trim())&&v>0&&v<1e9;
                    const falta=!Number.isFinite(num(s.estoque))||v>num(s.estoque);
                    incluir.disabled=!valido||falta||!s.pode_adicionar;
                    mais.disabled=num(input.value)+1>num(s.estoque);
                    aviso.textContent=!valido?'Informe uma quantidade válida.':falta?`ESTOQUE INSUFICIENTE — disponível: ${s.estoque} ${s.unidade}`:'';
                    quantidades.set(id,input.value);
                };
                input.addEventListener('input',()=>{destacar(id);validar();});
                input.addEventListener('change',()=>{if(contextoValido()&&input.value.trim()!==''&&num(input.value)===0)dispensar(s);});
                card.addEventListener('focusin',()=>{destacar(id);mostrarFoco(card);});
                for(const [b,passo] of [[menos,-1],[mais,1]])b.addEventListener('click',()=>{
                    if(!contextoValido())return;
                    const valor=Math.max(0,Math.round((num(input.value)||0)*1000+passo*1000)/1000);
                    if(!valor)return dispensar(s);
                    input.value=String(valor).replace('.',',');destacar(id);validar();
                });
                remover.addEventListener('click',()=>{if(contextoValido())dispensar(s);});
                incluir.addEventListener('click',()=>{
                    if(!contextoValido()||incluir.disabled)return;
                    if(itens().some(i=>String(i.id)===id)){renderizar();return;}
                    const posicao={x:window.scrollX,y:window.scrollY};
                    const seguir=avancar(categoria,id),resultado=operacao.adicionar(s,input.value.replace(',','.'));
                    if(typeof resultado==='string'||!resultado){aviso.textContent=typeof resultado==='string'?resultado:'Não foi possível incluir. Confira os dados da operação.';return;}
                    const item=itens().find(i=>String(i.id)===id);if(!item){aviso.textContent='Inclusão não confirmada na operação.';return;}
                    incluidos.set(id,item.ref);status.textContent=`${s.produto} — ${input.value} ${s.unidade} incluído na operação em elaboração.`;seguir();
                    const atividade=interacao;
                    const podeVisualizar=()=>painel.open&&contextoValido()&&atividade===interacao&&painel.contains(document.activeElement);
                    operacao.mostrarItem?.(item.ref,()=>{
                        if(!podeVisualizar())return;
                        window.scrollTo({left:posicao.x,top:posicao.y,behavior:'instant'});
                        const proximo=grupos.querySelector('article.oc-foco');
                        proximo?.querySelector('input')?.focus({preventScroll:true});mostrarFoco(proximo);
                    },podeVisualizar);
                });
                validar();grupo.append(card);
            }
            if(produtos.length>limite){const mais=botao(`Ver mais oportunidades (${produtos.length-limite})`,grupo);mais.dataset.mais=categoria;mais.addEventListener('click',()=>{limites.set(categoria,limite+5);abertos.set(categoria,true);renderizar();});}
            grupos.append(grupo);
        }
    }
    async function carregar(){
        cancelar();const ctx=operacao.contexto();chave=identidade();dados=[];grupos.replaceChildren();resumo.textContent='';
        if(clienteEstado!==String(ctx.cliente)){dispensados.clear();incluidos.clear();quantidades.clear();abertos.clear();limites.clear();clienteEstado=String(ctx.cliente);}
        if(!ctx.cliente||!ctx.pagamento){status.textContent='Selecione cliente e condição de pagamento.';return;}
        const atual=versao,abort=new AbortController();controle=abort;
        const prazo=setTimeout(()=>abort.abort(),12000);
        status.textContent='Carregando oportunidades… Você pode continuar o lançamento normal.';
        const url=operacao.url(ctx);url.searchParams.set('oportunidades','1');url.searchParams.set('completo','1');
        let dadosRecebidos=false;
        try{
            const r=await fetch(url,{signal:abort.signal,cache:'no-store',headers:{Accept:'application/json'}});
            if(r.redirected)throw new Error('sessao');
            if(!r.ok)throw new Error(`HTTP ${r.status}`);
            const json=await r.json();if(atual!==versao||!painel.open||!contextoValido())return;
            if(!Array.isArray(json.sugestoes))throw new SyntaxError('Resposta inválida');
            dadosRecebidos=true;
            dados=json.sugestoes||[];foco=null;status.textContent='Selecione produtos diferentes para oferecer ao cliente.';renderizar();
        }catch(e){if(atual===versao&&painel.open){
            status.textContent=e.name==='AbortError'?'O carregamento excedeu o tempo de espera. Tente atualizar; a operação foi preservada.':
                e.message==='sessao'?'A sessão precisa ser verificada. Entre novamente no sistema para consultar oportunidades.':
                e.name==='SyntaxError'?'A consulta não retornou dados válidos. Tente atualizar; a operação foi preservada.':
                dadosRecebidos?'Os dados chegaram, mas não foi possível apresentar as oportunidades. Tente atualizar; a operação foi preservada.':
                e.message==='HTTP 403'?'Sem autorização para consultar oportunidades. A operação foi preservada.':
                'Oportunidades indisponíveis agora. Continue o lançamento normal ou tente atualizar.';
        }}
        finally{clearTimeout(prazo);if(controle===abort)controle=null;}
    }
    painel.querySelector('[data-fechar]').addEventListener('click',fechar);
    painel.querySelector('[data-atualizar]').addEventListener('click',carregar);
    painel.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Escape'){e.preventDefault();fechar();}else if(e.key==='Enter'&&e.target.tagName==='INPUT'){e.preventDefault();if(e.target.value.trim()!==''&&num(e.target.value)===0){e.target.dispatchEvent(new Event('change'));}else e.target.closest('article').querySelector('[data-incluir]')?.click();}});
    const sincronizar=()=>{if(renderPendente||!painel.open)return;renderPendente=true;queueMicrotask(()=>{renderPendente=false;if(painel.open&&contextoValido()&&ultimaTabela!==assinaturaTabela())renderizar();});};
    new MutationObserver(sincronizar).observe(operacao.tabela,{childList:true,subtree:true,attributes:true,characterData:true});
    for(const campo of operacao.camposContexto)for(const evento of ['change','input','click'])campo.addEventListener(evento,()=>queueMicrotask(()=>{
        if(!painel.open||contextoValido())return;
        const anterior=JSON.parse(chave||'[]'),ctx=operacao.contexto();
        if(anterior[0]===ctx.cliente&&ctx.pagamento){carregar();return;}
        cancelar();dados=[];grupos.replaceChildren();resumo.textContent='';status.textContent='Cliente alterado. Abra as oportunidades para o cliente selecionado.';
    }));
    return {abrir(){if(!painel.open)painel.show();document.body.classList.add('sugestoes-venda-abertas');carregar();},fechar};
};

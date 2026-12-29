/* Carregado somente pelo atalho. Estado da abordagem local; nenhuma gravação comercial. */
window.criarOportunidadesComerciais = function (operacao) {
    const estilo = document.createElement('style');
    estilo.textContent = `
      .oportunidades-painel{position:fixed;inset:auto 16px 16px auto;z-index:10011;width:min(620px,46vw);height:80dvh;max-height:80dvh;box-sizing:border-box;overflow:auto;margin:0;padding:0;border:1px solid #783EB0;border-radius:12px;background:#fff;color:#172b43;box-shadow:0 10px 30px #0f172a26;font:inherit;scroll-padding-top:calc(var(--oc-cabecalho,70px) + 6px);scroll-padding-bottom:12px}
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
      .oportunidades-painel .oc-prioritaria{border-color:#15803d}
      .oportunidades-painel .oc-prioritaria>summary{color:#15803d}
      .oportunidades-painel .oc-destaques{border-color:#B45309}
      .oportunidades-painel .oc-destaques>summary{color:#B45309}
      .oportunidades-painel article{border:2px solid #94a3b8;border-radius:8px;margin:0 0 6px;padding:8px;background:#fff;min-width:0;scroll-margin-top:4px}
      .oportunidades-painel article.oc-foco{border-color:#783EB0;box-shadow:inset 0 0 0 1px #783EB0}
      .oportunidades-painel h3{font-size:16px;font-weight:800;line-height:1.35;margin:0 0 4px;overflow-wrap:anywhere}
      .oportunidades-painel h3 span{font-size:13px;font-weight:500;color:#475569}
      .oportunidades-painel .oc-preco{color:#15803d;font-weight:750;margin:4px 0;font-size:16px}
      .oportunidades-painel .oc-operacao{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}
      .oportunidades-painel .oc-quantidade,.oportunidades-painel .oc-acoes{display:flex;gap:4px;align-items:center}
      .oportunidades-painel .oc-acoes{margin-left:auto}
      .oportunidades-painel .oc-unidade{font:inherit;min-height:34px;max-width:76px;border:1px solid #94a3b8;border-radius:6px;background:#fff;color:#172b43;padding:4px}.oportunidades-painel .oc-subtotal{font-size:12px;color:#475569;margin:4px 0}
      .oportunidades-painel input{box-sizing:border-box;width:48px;min-height:34px;border:1px solid #94a3b8;border-radius:6px;text-align:center;font:inherit;padding:4px}
      .oportunidades-painel [data-incluir]{background:#15803d;color:#fff;border-color:#15803d;font-weight:700}
      .oportunidades-painel [data-dispensar]{color:#b91c1c;border-color:#b91c1c}
      .oportunidades-painel .oc-detalhes{font-size:15px;line-height:1.4;color:#172b43;margin-top:7px;padding-top:5px;border-top:1px solid #cbd5e1}
      .oportunidades-painel .oc-detalhes summary{cursor:pointer;padding:4px 0;font-size:15px;font-weight:700}
      .oportunidades-painel .oc-detalhes p{margin:6px 0}
      .oportunidades-painel .oc-detalhe-preco{margin-top:9px}
      .oportunidades-painel .oc-aviso{font-size:12px;color:#b91c1c;margin:4px 0}.oportunidades-painel .oc-aviso:empty{display:none}
      .oportunidades-painel .oc-preferencias{padding:10px;border-bottom:1px solid #d8cde4;font-size:13px}
      .oportunidades-painel .oc-preferencias[hidden]{display:none}
      .oportunidades-painel .oc-pref-acoes{display:flex;gap:12px;flex-wrap:wrap;margin-top:4px}
      .oportunidades-painel .oc-pref-acoes button{background:none;border:0;padding:2px 0;min-height:28px;font-size:12px;font-weight:700}
      .oportunidades-painel [data-suspender]{color:#b45309}
      .oportunidades-painel [data-nao-oferecer]{color:#b91c1c}
      .oportunidades-painel .oc-pref-campos{display:flex;gap:8px;flex-wrap:wrap;margin:7px 0;align-items:center}
      .oportunidades-painel .oc-pref-campos input[type=text]{width:min(100%,300px);text-align:left}
      .oportunidades-painel .oc-pref-campos select{font:inherit;max-width:100%;min-height:34px}
      .oportunidades-painel .oc-pref-produtos{max-height:180px;overflow:auto;margin:8px 0}
      .oportunidades-painel .oc-pref-produtos label{display:flex;gap:7px;align-items:center;padding:4px 0}
      .oportunidades-painel .oc-pref-produtos input{width:18px;min-height:18px;flex-shrink:0}
      .oportunidades-painel .oc-pref-confirmar{background:#15803d;color:white;border-color:#15803d}
      .oportunidades-painel .oc-pref-form{font-size:16px;padding:14px 12px}
      .oportunidades-painel .oc-pref-titulo{font-size:19px;font-weight:750;margin:0 0 12px}
      .oportunidades-painel .oc-pref-produto{font-size:16px;font-weight:750;line-height:1.4;margin:0 0 8px;overflow-wrap:anywhere}
      .oportunidades-painel .oc-pref-cliente{font-size:15px;line-height:1.4;margin:0 0 12px;overflow-wrap:anywhere}
      .oportunidades-painel .oc-pref-prazo{display:flex;align-items:center;gap:10px;width:100%;margin:8px 0 12px;font-weight:700}
      .oportunidades-painel .oc-pref-prazo select{flex:1;min-width:0;width:100%;box-sizing:border-box;background:#fff;color:#172b43;border:1px solid #94a3b8;border-radius:8px;min-height:44px;padding:8px 10px;font:inherit;font-weight:400}
      .oportunidades-painel .oc-pref-familia{display:block;width:100%;box-sizing:border-box;text-align:center;font-size:15px;font-weight:650;min-height:44px;margin:10px 0;padding:8px}
      .oportunidades-painel .oc-pref-produtos[hidden]{display:none}
      .oportunidades-painel .oc-pref-acoes-form{display:flex;gap:10px;align-items:stretch;margin-top:12px}
      .oportunidades-painel .oc-pref-acoes-form button{font-size:16px;line-height:1.35;min-height:46px;padding:10px;min-width:0;white-space:normal}
      .oportunidades-painel .oc-pref-acoes-form .oc-pref-confirmar{flex:2;font-weight:700}
      .oportunidades-painel .oc-pref-acoes-form button:not(.oc-pref-confirmar){flex:1}
      .oportunidades-painel .oc-sucesso{background:#dcfce7;color:#166534;font-weight:700}
      .oportunidades-painel [data-preferencias]{font-size:12px}
      @keyframes oc-processando{to{transform:rotate(360deg)}}
      .oportunidades-painel .oc-processando:before{content:'';display:inline-block;width:11px;height:11px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;margin-right:5px;animation:oc-processando .7s linear infinite}
      @media(max-width:760px){.oportunidades-painel .oc-pref-acoes{gap:14px}.oportunidades-painel .oc-pref-acoes button{min-height:36px;font-size:13px}.oportunidades-painel .oc-pref-campos{gap:6px}}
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
    const acessoPreferencias=document.createElement('button');acessoPreferencias.type='button';acessoPreferencias.dataset.preferencias='1';acessoPreferencias.textContent='Suspensos / Não oferecer';acessoPreferencias.hidden=true;
    cabecalho.querySelector('div').append(acessoPreferencias);
    const areaPreferencias=document.createElement('section');areaPreferencias.className='oc-preferencias';areaPreferencias.hidden=true;grupos.before(areaPreferencias);
    let preferenciasAtivas=false,podeGerenciarPreferencias=false,versoesPreferencias={},urlPreferencias='',scrollPreferencias=0,revisaoPreferencias=0;
    const csrf=()=>document.querySelector('[name=csrfmiddlewaretoken]')?.value||decodeURIComponent(document.cookie.split('; ').find(c=>c.startsWith('csrftoken='))?.split('=').slice(1).join('=')||'');
    async function apiPreferencias(url,opcoes={}){
        const r=await fetch(url,{cache:'no-store',credentials:'same-origin',...opcoes,headers:{Accept:'application/json','Content-Type':'application/json','X-CSRFToken':csrf(),...opcoes.headers}});
        if(r.redirected)throw new Error('Entre novamente no sistema para gerenciar preferências.');
        let d;try{d=await r.json();}catch(e){throw new Error('Não foi possível confirmar a resposta. Suas escolhas foram preservadas; tente novamente.');}
        if(!r.ok||r.redirected)throw new Error(d.mensagem||'Não foi possível salvar. Confira sua conexão e tente novamente.');
        return d;
    }
    function voltarPreferencias(){revisaoPreferencias++;areaPreferencias.hidden=true;grupos.hidden=false;painel.scrollTop=scrollPreferencias;}
    function mostrarAreaPreferencias(){revisaoPreferencias++;if(areaPreferencias.hidden)scrollPreferencias=painel.scrollTop;areaPreferencias.replaceChildren();areaPreferencias.className='oc-preferencias';areaPreferencias.hidden=false;grupos.hidden=true;}
    async function listarPreferencias(pagina=1,busca=''){
        const identidadeLeitura=identidade();mostrarAreaPreferencias();const revisao=revisaoPreferencias;texto('p','Carregando preferências…',areaPreferencias);
        try{
            const url=new URL(urlPreferencias,location.origin);url.searchParams.set('pagina',pagina);url.searchParams.set('busca',busca);
            const d=await apiPreferencias(url);if(revisao!==revisaoPreferencias||identidadeLeitura!==identidade()||!painel.open)return;
            areaPreferencias.replaceChildren();texto('strong',`Produtos suspensos / Não oferecer — ${d.total}`,areaPreferencias);
            const filtros=texto('div','',areaPreferencias,'oc-pref-campos'),input=document.createElement('input');input.type='text';input.value=busca;input.placeholder='Pesquisar produto';input.setAttribute('aria-label','Pesquisar preferências');filtros.append(input);
            botao('Pesquisar',filtros).onclick=()=>listarPreferencias(1,input.value);
            input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();e.stopPropagation();listarPreferencias(1,input.value);}};
            for(const p of d.produtos){
                const row=texto('p','',areaPreferencias);texto('strong',p.produto,row);
                texto('span',` — ${p.estado==='nao_oferecer'?'Não oferecer':p.expirado?'Suspensão vencida':'Suspenso até '+new Date(p.expira_em).toLocaleString('pt-BR')} · ${p.autor}${p.motivo?' · '+p.motivo:''}${!p.ativo?' · Produto indisponível no cadastro':''} `,row);
                if(d.pode_gerenciar){const b=botao('Reativar',row);b.dataset.reativar=p.produto_id;b.onclick=()=>decidirPreferencia(p,'reativar');}
            }
            const rodape=texto('div','',areaPreferencias,'oc-pref-campos');
            if(pagina>1)botao('Anterior',rodape).onclick=()=>listarPreferencias(pagina-1,busca);
            if(d.pagina<d.paginas)botao('Próxima',rodape).onclick=()=>listarPreferencias(d.pagina+1,busca);
            botao('Voltar às oportunidades',rodape).onclick=voltarPreferencias;
        }catch(e){if(revisao!==revisaoPreferencias||identidadeLeitura!==identidade())return;areaPreferencias.replaceChildren();texto('p',e.message,areaPreferencias);botao('Voltar às oportunidades',areaPreferencias).onclick=voltarPreferencias;}
    }
    function decidirPreferencia(s,acao){
        if(!podeGerenciarPreferencias)return;
        status.classList.remove('oc-sucesso');status.textContent='Confira a decisão antes de confirmar.';
        const chaveDecisao=identidade(),urlDecisao=urlPreferencias,focoDecisao=foco;mostrarAreaPreferencias();
        const revisao=revisaoPreferencias;
        areaPreferencias.classList.add('oc-pref-form');
        texto('h3',acao==='reativar'?'Reativar produto':acao==='suspender'?'Suspender oferta':'Não oferecer mais',areaPreferencias,'oc-pref-titulo');
        texto('p',s.produto,areaPreferencias,'oc-pref-produto');
        texto('p',`Cliente: ${operacao.clienteNome?.()||'#'+operacao.contexto().cliente}`,areaPreferencias,'oc-pref-cliente');
        let prazo=null;
        if(acao==='suspender'){
            const label=texto('label','Prazo: ',areaPreferencias,'oc-pref-prazo');prazo=document.createElement('select');prazo.dataset.prazo='1';
            for(const dias of [15,30,60,90])prazo.add(new Option(dias+' dias',dias));label.append(prazo);
        }
        const selecao=texto('div','',areaPreferencias,'oc-pref-produtos');selecao.hidden=true;let familia=null;
        function linha(p,marcado){const l=texto('label','',selecao),c=document.createElement('input');c.type='checkbox';c.checked=marcado;c.dataset.prefProduto=p.id;c.dataset.versao=p.versao;l.append(c);texto('span',p.nome,l);}
        linha({id:s.produto_id,nome:s.produto,versao:s.versao??versoesPreferencias[String(s.produto_id)]??0},true);
        if(s.familia&&s.familia!=='revisar'&&acao!=='reativar'){
            const familiaBtn=botao('Selecionar produtos da família',areaPreferencias);familiaBtn.className='oc-pref-familia';familiaBtn.title=s.familia_nome;
            familiaBtn.onclick=async()=>{
                familiaBtn.disabled=true;
                try{
                    const u=new URL(urlDecisao,location.origin);u.searchParams.set('familia',s.familia);const d=await apiPreferencias(u);
                    if(revisao!==revisaoPreferencias||chaveDecisao!==identidade())return;
                    envio=null;familia={chave:d.chave,token:d.token};selecao.replaceChildren();selecao.hidden=false;d.produtos.forEach(p=>linha(p,p.id===s.produto_id));
                    const marcar=botao('Marcar todos desta família',selecao);marcar.onclick=()=>{envio=null;selecao.querySelectorAll('input').forEach(c=>c.checked=true);};
                }catch(e){aviso.textContent=e.message;}finally{familiaBtn.disabled=false;}
            };
        }
        areaPreferencias.append(selecao);
        const aviso=texto('p','',areaPreferencias,'oc-aviso');aviso.setAttribute('role','alert');
        const acoes=texto('div','',areaPreferencias,'oc-pref-acoes-form'),confirmar=botao('Confirmar '+(acao==='reativar'?'reativação':acao==='suspender'?'suspensão':'não oferecer'),acoes);confirmar.dataset.confirmarPreferencia='1';confirmar.className='oc-pref-confirmar';
        botao('Cancelar',acoes).onclick=voltarPreferencias;
        let envio=null;
        areaPreferencias.oninput=areaPreferencias.onchange=()=>{envio=null;};
        confirmar.onclick=async()=>{
            if(chaveDecisao!==identidade()||confirmar.disabled)return;
            const selecionados=[...selecao.querySelectorAll('input:checked')];if(!selecionados.length){aviso.textContent='Selecione ao menos um produto.';return;}
            envio=envio||{acao,produtos:selecionados.map(c=>Number(c.dataset.prefProduto)),versoes:Object.fromEntries(selecionados.map(c=>[c.dataset.prefProduto,Number(c.dataset.versao)])),
                solicitacao:crypto.randomUUID(),contexto:operacao.contextoOperacao,motivo:'',origem_decisao:'operador',
                operador_id:Number(operacao.operador?.())||null,...(prazo?{dias:Number(prazo.value)}:{}),...(familia?{familia}:{} )};
            const controles=[...areaPreferencias.querySelectorAll('input,select,button')];controles.forEach(c=>c.disabled=true);
            confirmar.textContent='Salvando alterações...';confirmar.classList.add('oc-processando');aviso.textContent='';
            try{
                const r=await apiPreferencias(urlDecisao,{method:'POST',body:JSON.stringify(envio)});
                if(chaveDecisao!==identidade())return;
                cancelar();revisaoPreferencias++;  // Não reapresentar leitura iniciada antes da gravação.
                versoesPreferencias=r.versoes;const seguir=avancar(s.categoria,String(s.produto_id));
                if(acao==='reativar'){
                    await carregar();if(chaveDecisao!==identidade())return;
                    foco=focoDecisao;renderizar();painel.scrollTop=scrollPreferencias;
                    status.textContent=dados.some(p=>p.produto_id===s.produto_id)?'Preferência reativada com sucesso.':'Preferência reativada. O produto continua sujeito ao histórico recente, associações, preço e estoque atuais.';
                }else{
                    const bloqueados=new Set(r.bloqueados.map(String));dados=dados.filter(p=>!bloqueados.has(String(p.produto_id)));
                    voltarPreferencias();seguir();status.textContent=r.mensagem+(r.preservados.length?' Restrições mais fortes foram preservadas.':'');
                }
                status.classList.add('oc-sucesso');
            }catch(e){if(chaveDecisao===identidade()){aviso.textContent=e.message;controles.forEach(c=>c.disabled=false);confirmar.textContent='Tentar salvar novamente';}}
            finally{confirmar.classList.remove('oc-processando');}
        };
    }
    acessoPreferencias.onclick=()=>listarPreferencias();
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
    const dispensados=new Set(),incluidos=new Map(),quantidades=new Map(),unidades=new Map(),abertos=new Map(),limites=new Map();
    const itens = () => operacao.itens();
    const assinaturaTabela=()=>JSON.stringify(itens().map(i=>{if(!referencias.has(i.ref))referencias.set(i.ref,++sequenciaRef);return [i.id,i.quantidade,i.preco,i.total,referencias.get(i.ref)];}));
    function cancelar(){versao++;controle?.abort();controle=null;}
    function fechar(){if(recuperando())painel.querySelector('[data-aba=tratados]').click();cancelar();painel.close();document.body.classList.remove('sugestoes-venda-abertas');operacao.botao.focus({preventScroll:true});}
    function contextoValido(){return chave===identidade();}
    const recuperando=()=>painel.hasAttribute('data-recuperar');
    painel.addEventListener('recuperar-produtos',()=>{
        if(!areaPreferencias.hidden)voltarPreferencias();
        renderizar();
    });
    function restantes(){const tratados=window.piloto?.estado();const presentes=new Set(itens().map(i=>String(i.id)));return dados.filter(s=>(recuperando()?window.piloto.removido(tratados.get(+s.produto_id),'Oportunidades'):
            !tratados?.has(+s.produto_id)&&!dispensados.has(String(s.produto_id)))&&!presentes.has(String(s.produto_id)));}
    function atualizarResumo(){
        const atuais=itens();let quantidade=0,valor=0;
        for(const [id,ref] of incluidos){const item=atuais.find(i=>String(i.id)===id&&i.ref===ref);if(item){quantidade++;valor+=num(item.total);}}
        resumo.textContent=`${restantes().length} restantes · ${quantidade} incluídas · ${dispensados.size} dispensadas · Valor incluído: ${moeda(valor)}`;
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
    const caminho=s=>s.caminho_comercial?.length?s.caminho_comercial:[s.categoria];
    const chaveGrupo=s=>JSON.stringify(caminho(s));
    const fonte=s=>caminho(s)[0]==='Produtos em destaque'?'Destaques':'Oportunidades';
    document.addEventListener('piloto-sugestao',()=>{if(painel.open)renderizar()});
    document.addEventListener('piloto-corrigido',e=>{dispensados.delete(String(e.detail));renderizar()});
    function abrirCaminho(s){const partes=caminho(s);partes.forEach((_,n)=>abertos.set(JSON.stringify(partes.slice(0,n+1)),true));}
    function avancar(categoria,id){
        const topo=grupos.querySelector('article[data-produto-id="'+id+'"]')?.getBoundingClientRect().top;
        const antes=restantes(),indice=antes.findIndex(s=>String(s.produto_id)===id),origem=antes[indice];
        return () => {
            const depois=restantes(),grupoOrigem=origem?chaveGrupo(origem):null;
            if(origem){
                const partes=caminho(origem);
                partes.forEach((_,n)=>{const prefixo=partes.slice(0,n+1);
                    if(!depois.some(s=>prefixo.every((p,i)=>caminho(s)[i]===p)))abertos.set(JSON.stringify(prefixo),false);
                });
            }
            const disponiveis=new Set(depois.map(s=>s.produto_id));
            const seguintes=antes.slice(indice+1).filter(s=>disponiveis.has(s.produto_id));
            const alvoSeguinte=recuperando()?seguintes[0]:seguintes.find(s=>chaveGrupo(s)===grupoOrigem)||depois.find(s=>chaveGrupo(s)===grupoOrigem)||seguintes[0]||depois[0];
            if(!recuperando()&&alvoSeguinte&&chaveGrupo(alvoSeguinte)===grupoOrigem)abrirCaminho(alvoSeguinte);
            foco=String(alvoSeguinte?.produto_id ?? '');
            renderizar();
            const alvo=grupos.querySelector(`article[data-produto-id="${foco}"]`);
            if(alvo&&alvo.getClientRects().length){alvo.tabIndex=-1;alvo.focus({preventScroll:true});if(topo!=null&&(recuperando()||grupoOrigem===chaveGrupo(alvoSeguinte)))painel.scrollTop+=alvo.getBoundingClientRect().top-topo;else mostrarFoco(alvo);}
        };
    }
    function dispensar(s,recusa=false){const id=String(s.produto_id),seguir=avancar(s.categoria,id);if(recusa)window.piloto?.recusar(s,quantidades.get(id)||s.quantidade,fonte(s));
        dispensados.add(id);if(recusa)document.dispatchEvent(new Event('piloto-tratado'));status.textContent=`${s.produto}: oportunidade dispensada nesta abordagem.`;seguir();}
    function renderizar(){
        if(!painel.open||!contextoValido())return;
        ultimaTabela=assinaturaTabela();
        atualizarResumo();grupos.replaceChildren();
        const recuperar=recuperando();
        resumo.hidden=recuperar;
        status.hidden=recuperar;
        painel.querySelector('header small').hidden=recuperar;
        const lista=restantes(),folhas=recuperar?[[null,[]]]:[...new Map(lista.map(s=>[chaveGrupo(s),caminho(s)])).entries()],nos=new Map();
        if(!lista.length){texto('p',recuperar?window.piloto.vazio:'Nenhuma oportunidade restante. As associações comerciais foram preservadas.',grupos);return;}
        if(!foco||!lista.some(s=>String(s.produto_id)===foco))foco=String(lista[0].produto_id);
        for(const [categoria,partes] of folhas){
            let pai=grupos,grupo=grupos;
            partes.forEach((nome,n)=>{
                const prefixo=partes.slice(0,n+1),key=JSON.stringify(prefixo);
                grupo=nos.get(key);
                if(!grupo){
                    grupo=document.createElement('details');grupo.className='oc-categoria';grupo.dataset.categoria=nome;grupo.dataset.grupo=key;
                    grupo.classList.toggle('oc-prioritaria',n===0&&nome==='Sacos e sacolas');
                    grupo.classList.toggle('oc-destaques',n===0&&nome==='Produtos em destaque');
                    grupo.open=abertos.get(key)===true;
                    const quantidade=lista.filter(s=>prefixo.every((p,i)=>caminho(s)[i]===p)).length;
                    const sondagem=nome==='Sacos para lixo'&&lista.some(s=>chaveGrupo(s)===categoria&&s.sondagem_comercial);
                    texto('summary',`${nome}${sondagem?' · sondagem comercial':''} — ${quantidade} ${quantidade===1?'produto':'produtos'}`,grupo);
                    const atual=grupo;
                    grupo.addEventListener('toggle',()=>{
                        if(!atual.isConnected)return;
                        const aberto=abertos.get(key);abertos.set(key,atual.open);
                        if(atual.open&&!aberto&&window.piloto){
                            const origem=partes[0]==='Produtos em destaque'?'Destaques':'Oportunidades';
                            if(origem==='Destaques'&&n===0)window.piloto.abrir(origem);
                            window.piloto.classe(origem,prefixo.join(' › '));
                        }
                    });
                    pai.append(grupo);nos.set(key,grupo);
                }
                pai=grupo;
            });
            const produtos=recuperar?lista:lista.filter(s=>chaveGrupo(s)===categoria),limite=recuperar?lista.length:limites.get(categoria)||5;
            for(const original of produtos.slice(0,limite)){
                const s={...original};
                const opcoes=original.apresentacoes||[];
                const selecionada=opcoes.find(op=>op.unidade===unidades.get(String(s.produto_id)));
                if(selecionada)Object.assign(s,selecionada);
                const id=String(s.produto_id),card=document.createElement('article');card.dataset.produtoId=id;
                card.classList.toggle('oc-foco',foco===id);
                const nome=texto('h3',s.produto,card);const estoqueTexto=texto('span',` — Estoque: ${s.estoque} ${s.estoque_unidade}`,nome);
                const precoTexto=texto('p',`${s.preco} / ${s.unidade} · ${s.condicao==='prazo'?'A prazo':'À vista'}`,card,'oc-preco');
                const linha=texto('div','',card,'oc-operacao'),q=texto('div','',linha,'oc-quantidade');
                const menos=botao('−',q),input=document.createElement('input');input.type='text';input.inputMode='decimal';input.autocomplete='off';
                input.setAttribute('aria-label',`Quantidade em ${s.unidade} de ${s.produto}`);input.value=quantidades.get(id)??String(s.quantidade??'1').replace('.',',');q.append(input);
                const mais=botao('+',q);menos.setAttribute('aria-label',`Diminuir ${s.produto}`);mais.setAttribute('aria-label',`Aumentar ${s.produto}`);
                let seletor=null;
                if(opcoes.length>1){
                    seletor=document.createElement('select');seletor.className='oc-unidade';seletor.dataset.unidade=id;
                    seletor.setAttribute('aria-label',`Apresentação de ${s.produto}`);
                    for(const op of opcoes)seletor.add(new Option(op.unidade,op.unidade));
                    seletor.value=s.unidade;q.append(seletor);
                }
                const acoes=texto('div','',linha,'oc-acoes'),remover=botao('× Remover',acoes),incluir=botao('✓ Adicionar',acoes);
                if(recuperar)remover.remove();
                remover.dataset.dispensar=id;incluir.dataset.incluir=id;
                const subtotal=texto('p','',card,'oc-subtotal');
                const aviso=texto('p','',card,'oc-aviso');aviso.setAttribute('aria-live','polite');
                const detalhes=texto('details','',card,'oc-detalhes');
                texto('summary',preferenciasAtivas&&!recuperar?'Preços, apresentação e preferências':'Preços e apresentação',detalhes);
                if(preferenciasAtivas&&!recuperar){
                    const prefs=texto('div','',detalhes,'oc-pref-acoes');
                    for(const [rotulo,acao,atributo] of [['Suspender oferta','suspender','suspender'],['Não oferecer mais','nao_oferecer','naoOferecer']]){
                        const b=botao(rotulo,prefs);b.dataset[atributo]=id;b.disabled=!podeGerenciarPreferencias;
                        if(!podeGerenciarPreferencias)b.title='Sem permissão para registrar preferências';
                        b.onclick=()=>decidirPreferencia(s,acao);
                    }
                }

                if(s.relacao_embalagem)texto('strong',s.relacao_embalagem,texto('p','',detalhes));
                (s.precos_exibicao||[]).forEach(linha=>{
                    const [principal,...complementos]=linha.split(' · ');
                    texto('strong',principal,texto('p','',detalhes,'oc-detalhe-preco'));
                    if(complementos.length)texto('p',complementos.map(p=>p.replace(/^equivalente/,'Equivalente').replace(/^avulso/,'Avulso')).join(' · '),detalhes);
                });
                const validar=()=>{
                    const v=num(input.value),valido=/^\d+(?:[.,]\d{1,3})?$/.test(input.value.trim())&&v>0&&v<1e9;
                    const falta=!Number.isFinite(num(s.estoque))||v>num(s.estoque);
                    incluir.disabled=!valido||falta||!s.pode_adicionar;
                    mais.disabled=num(input.value)+1>num(s.estoque);
                    aviso.textContent=!valido?'Informe uma quantidade válida.':falta?`ESTOQUE INSUFICIENTE — disponível: ${s.estoque} ${s.unidade}`:'';
                    subtotal.textContent=`Subtotal: ${(v>0?v*num(s.preco_valor):0).toLocaleString('pt-BR',{style:'currency',currency:'BRL'})}`;
                    quantidades.set(id,input.value);
                };
                if(seletor)seletor.addEventListener('change',()=>{
                    const op=opcoes.find(op=>op.unidade===seletor.value);if(!op)return;
                    Object.assign(s,op);unidades.set(id,s.unidade);
                    input.value=String(s.quantidade).replace('.',',');
                    input.setAttribute('aria-label',`Quantidade em ${s.unidade} de ${s.produto}`);
                    estoqueTexto.textContent=` — Estoque: ${s.estoque} ${s.estoque_unidade}`;
                    precoTexto.textContent=`${s.preco} / ${s.unidade} · ${s.condicao==='prazo'?'A prazo':'À vista'}`;
                    destacar(id);validar();
                });
                input.addEventListener('input',()=>{destacar(id);validar();});
                input.addEventListener('change',()=>{if(!recuperar&&contextoValido()&&input.value.trim()!==''&&num(input.value)===0)dispensar(s);});
                card.addEventListener('focusin',()=>{destacar(id);mostrarFoco(card);});
                for(const [b,passo] of [[menos,-1],[mais,1]])b.addEventListener('click',()=>{
                    if(!contextoValido())return;
                    const valor=Math.max(0,Math.round((num(input.value)||0)*1000+passo*1000)/1000);
                    if(!valor)return recuperar?validar():dispensar(s);
                    input.value=String(valor).replace('.',',');destacar(id);validar();
                });
                remover.addEventListener('click',()=>{if(contextoValido())dispensar(s,true);});
                incluir.addEventListener('click',()=>{
                    if(!contextoValido()||incluir.disabled)return;
                    if(itens().some(i=>String(i.id)===id)){renderizar();return;}
                    const posicao={x:window.scrollX,y:window.scrollY};
                    const seguir=avancar(categoria,id),resultado=operacao.adicionar(s,input.value.replace(',','.'));
                    if(typeof resultado==='string'||!resultado){aviso.textContent=typeof resultado==='string'?resultado:'Não foi possível incluir. Confira os dados da operação.';return;}
                    const item=itens().find(i=>String(i.id)===id);if(!item){aviso.textContent='Inclusão não confirmada na operação.';return;}
                    window.piloto?.incluir(s,input.value,fonte(s));
                    document.dispatchEvent(new Event('piloto-tratado'));
                    dispensados.delete(id);incluidos.set(id,item.ref);status.textContent=`${s.produto} — ${input.value} ${s.unidade} incluído na operação em elaboração.`;seguir();
                    if(window.piloto){
                        window.scrollTo({left:posicao.x,top:posicao.y,behavior:'instant'});
                        return;
                    }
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
        }
    }
    async function carregar(){
        status.hidden=false;
        revisaoPreferencias++;acessoPreferencias.hidden=true;
        areaPreferencias.hidden=true;grupos.hidden=false;status.classList.remove('oc-sucesso');
        cancelar();const ctx=operacao.contexto();chave=identidade();dados=[];grupos.replaceChildren();resumo.textContent='';
        const visita=window.piloto?.pacote()?.id||'';
        if(clienteEstado!==String(ctx.cliente)+visita){dispensados.clear();incluidos.clear();quantidades.clear();unidades.clear();abertos.clear();limites.clear();clienteEstado=String(ctx.cliente)+visita;}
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
            preferenciasAtivas=!!json.preferencias_habilitadas;podeGerenciarPreferencias=!!json.preferencias_pode_gerenciar;
            versoesPreferencias=json.preferencias_versoes||{};urlPreferencias=json.preferencias_url||'';
            acessoPreferencias.hidden=!json.preferencias_pode_consultar;
            const ordem=s=>({'Produtos em destaque':0,'Sacos e sacolas':1}[caminho(s)[0]]??2);
            dados=json.sugestoes.sort((a,b)=>ordem(a)-ordem(b));
            for(const origem of ['Oportunidades','Destaques'])window.piloto?.lista(origem,dados.filter(s=>fonte(s)===origem));
            foco=null;status.textContent='Selecione produtos diferentes para oferecer ao cliente.';renderizar();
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
    painel.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Escape'){e.preventDefault();fechar();}else if(e.key==='Enter'&&e.target.tagName==='INPUT'){e.preventDefault();const card=e.target.closest('article');if(!card)return;if(e.target.value.trim()!==''&&num(e.target.value)===0){e.target.dispatchEvent(new Event('change'));}else card.querySelector('[data-incluir]')?.click();}});
    const sincronizar=()=>{if(renderPendente||!painel.open)return;renderPendente=true;queueMicrotask(()=>{renderPendente=false;if(painel.open&&contextoValido()&&ultimaTabela!==assinaturaTabela())renderizar();});};
    new MutationObserver(sincronizar).observe(operacao.tabela,{childList:true,subtree:true,attributes:true,characterData:true});
    for(const campo of operacao.camposContexto)for(const evento of ['change','input','click'])campo.addEventListener(evento,()=>queueMicrotask(()=>{
        if(!painel.open||contextoValido())return;
        const anterior=JSON.parse(chave||'[]'),ctx=operacao.contexto();
        if(anterior[0]===ctx.cliente&&ctx.pagamento){carregar();return;}
        cancelar();revisaoPreferencias++;areaPreferencias.hidden=true;grupos.hidden=false;acessoPreferencias.hidden=true;
        dados=[];grupos.replaceChildren();resumo.textContent='';status.hidden=false;status.textContent='Cliente alterado. Abra as oportunidades para o cliente selecionado.';
    }));
    return {abrir(){if(!painel.open){window.piloto?.abrir('Oportunidades');abertos.clear();painel.show();}document.body.classList.add('sugestoes-venda-abertas');carregar();},fechar};
};

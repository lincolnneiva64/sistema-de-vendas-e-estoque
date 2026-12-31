/* Executado só na cópia dos templates da carga. O fluxo online não é alterado. */
(function(){
    const aviso='Modo Rua: esta operação ainda não está habilitada. Pedidos, recebimentos e checklists de entrega podem ser salvos localmente. Vendas definitivas e checklists de locações permanecem bloqueados. Para descarregar, acesse Modo Rua. Nenhum dado foi enviado.';
    function feedback(){
        let box=document.getElementById('rua-operacao-bloqueada');
        if(!box){box=document.createElement('div');box.id='rua-operacao-bloqueada';box.className='alert alert-warning rua-aviso';box.setAttribute('role','alert');document.body.prepend(box);}
        box.textContent=aviso;
    }
    const localOrder=()=>!!document.getElementById('rua-pedido');
    const localReceipt=()=>JSON.parse(document.getElementById('rua-recebimento')?.textContent||'null')?.pode_salvar;
    const localChecklist=()=>JSON.parse(document.getElementById('rua-checklist')?.textContent||'null')?.pode_salvar;
    window.ModoRua={ativo:true,somenteConsulta:true,bloquearGravacao:feedback};
    // Somente códigos de tela, sem URLs, cliente, dispositivo ou valores.
    const atalhos={btnReceberClientePainel:'/receber-cliente/',btnConsultarVendasPainel:'/vendas/consultar/'};
    function registrar(evento,tela){
        try{
            const key='modo-rua:navegacao';
            const recentes=JSON.parse(sessionStorage.getItem(key)||'[]').slice(-11);
            recentes.push([Date.now(),evento,tela]);sessionStorage.setItem(key,JSON.stringify(recentes));
        }catch{/* A navegação local independe do diagnóstico. */}
    }
    function atual(){
        const path=location.pathname.replace(/^\/estoque\//,'/');
        return path==='/'?'painel':Object.keys(atalhos).find(id=>atalhos[id]===path);
    }
    window.addEventListener('pageshow',e=>{
        const tela=atual();
        if(tela)registrar(e.persisted?'restaurada':'aberta',tela);
    });
    document.addEventListener('visibilitychange',()=>{
        const tela=atual();
        if(tela||document.getElementById('checklistForm'))registrar(document.visibilityState,tela||'checklist');
    });
    let pressionado;
    document.addEventListener('pointerdown',e=>{
        pressionado=e.target.closest('a')?.id;
        if(Object.hasOwn(atalhos,pressionado))registrar('toque',pressionado);
    },true);
    document.addEventListener('pointercancel',()=>{pressionado=null;},true);
    document.addEventListener('submit',e=>{
        if(e.target.matches('form[data-auth-session]'))return;
        if(localOrder()&&e.target.querySelector('#btn-salvar'))return;
        if(e.target.id==='formReceberCliente'&&localReceipt())return;
        if(e.target.id==='checklistForm'&&localChecklist())return;
        if((e.target.method||'get').toLowerCase()!=='get'){e.preventDefault();e.stopImmediatePropagation();feedback();}
    },true);
    document.addEventListener('click',e=>{
        const a=e.target.closest('a');if(!a)return;
        const url=new URL(a.href,location.href);
        if(Object.hasOwn(atalhos,a.id)){
            const destino=atalhos[a.id];
            const mudou=e.detail>0 && Object.hasOwn(atalhos,pressionado) && pressionado!==a.id;
            pressionado=null;
            if(mudou||url.origin!==location.origin||url.pathname.replace(/^\/estoque\//,'/')!==destino||url.search){
                e.preventDefault();e.stopImmediatePropagation();
                registrar('divergente',a.id);
                window.alert('O atalho mudou durante a abertura. Toque novamente na opção desejada.');
                return;
            }
            registrar('clique',a.id);
        }
        if(url.origin===location.origin && (/^\/vendas\/$/.test(url.pathname)||/\/(excluir|cancelar|desativar|reativar|editar\/cabecalho|finalizar|criar-entrega)\//.test(url.pathname))){e.preventDefault();e.stopImmediatePropagation();feedback();}
    },true);
    function prepare(){
        if(!document.body)return;
        let badge=document.getElementById('rua-referencia');
        if(!badge){badge=document.createElement('div');badge.id='rua-referencia';badge.className='rua-referencia';
            badge.textContent='Modo Rua · Base local';document.body.prepend(badge);}
        for(const b of document.querySelectorAll('form[method="post"] button[type="submit"],#btn-salvar,#btn-salvar-venda')) {
            if(b.closest('form[data-auth-session]'))continue;
            if(localOrder()&&b.id==='btn-salvar')continue;
            if(b.id==='btnConfirmarRecebimentoCliente'&&localReceipt())continue;
            if(b.matches('[data-save-button]')&&b.closest('#checklistForm')&&localChecklist())continue;
            b.disabled=true;b.title=aviso;
        }
        for(const b of document.querySelectorAll('button')) {
            if(/^(Suspender oferta|Não oferecer mais|Confirmar suspensão|Confirmar exclusão|Reativar)$/i.test(b.textContent.trim())){b.disabled=true;b.title=aviso;}
        }
    }
    document.addEventListener('DOMContentLoaded',()=>{
        prepare();let scheduled=false;
        new MutationObserver(()=>{if(scheduled)return;scheduled=true;requestAnimationFrame(()=>{scheduled=false;prepare();});})
            .observe(document.body,{childList:true,subtree:true});
    });
})();

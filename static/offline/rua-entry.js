// Só metadados locais na abertura normal. Nenhuma carga, consulta ao Neon ou sincronização.
import {repository, ACTIVE, announce, logout,lastUnloaded} from './rua-store.js';
const actor=document.querySelector('script[data-rua-user]')?.dataset.ruaUser;
if(actor) {
    const repo=await repository();
    const active=await repo.get('metadata',ACTIVE);
    async function atualizarPainel(atual){
        const carregado=!!atual&&atual.actor_id===actor;
        const card=document.getElementById('btnModoRuaPainel');
        if(card){
            const descarregado=!carregado&&await lastUnloaded(repo,actor,document.getElementById('offline-global')?.dataset.environment||'');
            if(window.ModoRua)window.ModoRua.ativo=carregado;
            const pendente=carregado && atual.painel_pendente;
            card.textContent=pendente?'Abrindo painel local…':carregado?'Modo Rua carregado':descarregado?'Modo Rua descarregado':'Modo Rua';
            card.classList.toggle('modo-rua-carregado',carregado);
            card.style.backgroundColor=carregado?'#15803d':'';card.style.borderColor=carregado?'#15803d':'';card.style.color=carregado?'#fff':'';
            card.title=pendente?'Carga salva. Aguardando o painel local.':carregado?'Modo Rua carregado neste dispositivo':descarregado?'Última descarga concluída neste dispositivo':'Carregar e acompanhar o Modo Rua';
        }
        const badge=document.getElementById('modo-rua-indicador');if(badge)badge.hidden=!carregado;
        return !!card;
    }
    await atualizarPainel(active);
    if(active && active.actor_id!==actor) {
        // Troca de usuário desativa o acesso, sem apagar carga, fila ou evidências.
        await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(ACTIVE));
        announce();
    } else if(active) {
        const badge=document.getElementById('modo-rua-indicador');if(badge)badge.hidden=false;
    }
    // Outra aba pode ativar/substituir a carga enquanto há um formulário aberto.
    // Não misturar esse formulário antigo com respostas da nova fonte, nem
    // recarregar automaticamente e descartar o que foi digitado.
    async function conferirContexto(){
        const atual=await repo.get('metadata',ACTIVE);
        const painel=await atualizarPainel(atual);
        if((atual?.carga_id||null)===(active?.carga_id||null) && !!atual===!!window.ModoRua?.ativo)return;
        // Painel de navegação não contém lançamento em edição; seus links usarão
        // a fonte atual. Formulários antigos ficam bloqueados, sem perder campos.
        if(painel&&(!atual||atual.actor_id===actor))return;
        if(window.ModoRua)window.ModoRua.bloqueado=true;
        if(document.getElementById('rua-contexto-alterado'))return;
        const box=document.createElement('div');box.id='rua-contexto-alterado';box.setAttribute('role','alert');
        box.style.cssText='position:fixed;inset:0;z-index:2147483647;background:#fff;padding:24px;color:#172033;font:16px system-ui;overflow:auto';
        const texto=document.createElement('p');texto.textContent='O modo de trabalho ou a carga mudou em outra aba. Esta tela foi pausada para preservar seus dados. Anote os campos ainda não salvos e reabra a tela para continuar com a fonte correta.';
        const abrir=document.createElement('a');abrir.href=location.href;abrir.textContent='Reabrir esta tela';
        box.append(texto,abrir);document.body.append(box);
        for(const child of document.body.children)if(child!==box)child.inert=true;
    }
    if(typeof BroadcastChannel!=='undefined'){
        const channel=new BroadcastChannel('modo-rua-carga');channel.onmessage=conferirContexto;
    }
    window.addEventListener('focus',conferirContexto);
    window.addEventListener('pageshow',conferirContexto);
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)void conferirContexto();});
    await conferirContexto();
    document.addEventListener('submit',async e=>{
        if(!e.target.matches('form[data-auth-session]'))return;
        e.preventDefault();const form=e.target;
        try{await logout(form,repo);}
        catch{alert('Não foi possível bloquear a carga local. Tente sair novamente.');}
    },true);
}

/* Fonte local compartilhada pelos componentes existentes e pelo Service Worker.
   Não usa rede, não grava e não recalcula o motor comercial. */
(function(root){
    const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
    function comercial(data,params) {
        const cid=params.get('sugestoes_cliente_id')||params.get('cliente_id'),cond=params.get('condicao')||'vista';
        const c=data.comerciais[String(cid)]?.[cond];
        if(!c)return {sugestoes:[],total:0,cliente_id:String(cid),condicao:cond};
        const incluidos=new Set(params.getAll('produto_incluido').map(String));
        const expand=ids=>ids.map(i=>data.comercial_itens[i]).filter(p=>!incluidos.has(String(p.produto_id)));
        if(params.get('oportunidades')!=='1')return {sugestoes:expand(c.sugestoes)};
        const original=c.oportunidades;
        let rows=expand(original.sugestoes).filter(p=>(!params.get('categoria')||p.categoria===params.get('categoria'))&&(!params.get('familia')||p.familia===params.get('familia')));
        const total=rows.length,inicio=Math.max(0,Number(params.get('inicio'))||0);
        if(params.get('completo')!=='1')rows=rows.slice(inicio,inicio+6);
        const perms=data.permissions||[];
        return {...original,sugestoes:rows,total,inicio,cliente_id:String(cid),condicao:cond,
            preferencias_pode_gerenciar:perms.includes('estoque.gerenciar_preferenciascomerciais'),
            preferencias_pode_consultar:perms.includes('estoque.view_preferenciacomercialcliente')||perms.includes('estoque.gerenciar_preferenciascomerciais'),
            preferencias_url:'/clientes/'+cid+'/preferencias-comerciais/'};
    }
    function clientes(data,params) {
        const partes=norm(params.get('q')).split(/\s+/).filter(Boolean),id=params.get('cliente_id');
        let rows=(data.clientes_interface||[]).filter(c=>id?String(c.id)===id:partes.every(p=>norm([c.nome,c.apelido,c.documento,c.telefone].join(' ')).includes(p)));
        const rota=norm(params.get('rota'));
        if(rota)rows=rows.filter(c=>norm(c.bairro)===rota || (rota.startsWith('furo')&&norm(c.bairro).startsWith('furo')));
        return {clientes:rows.slice(0,id?1:12),cliente_fora_rota:false};
    }
    function preferencias(data,cid,params) {
        const q=norm(params.get('busca')),map=new Map(data.produtos.map(p=>[p.id,p]));
        const rows=data.preferencias.filter(p=>String(p.cliente_id)===String(cid)&&p.estado!=='liberado')
            .map(p=>({...p,produto:map.get(p.produto_id)?.nome||'Produto #'+p.produto_id,
                ativo:map.has(p.produto_id),autor:p.usuario__username||'',atualizado_em:p.atualizado_em,
                expirado:p.estado==='suspenso'&&Date.parse(p.expira_em)<=Date.parse(data.gerado_em)}))
            .filter(p=>norm(p.produto).includes(q)).sort((a,b)=>a.produto.localeCompare(b.produto,'pt-BR'));
        const pagina=Math.max(1,Number(params.get('pagina'))||1);
        return {cliente_id:cid,total:rows.length,pagina,paginas:Math.max(1,Math.ceil(rows.length/20)),
            produtos:rows.slice((pagina-1)*20,pagina*20),pode_gerenciar:false};
    }
    root.RuaDados={comercial,clientes,preferencias,norm};
})(globalThis);

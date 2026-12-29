"""Recomendações de leitura. Não grava preços, estoque, pedidos ou crédito."""
from decimal import Decimal, ROUND_DOWN

from django.utils import timezone
from inventario.conversao import snapshot
from .relatorios_produtos import vendas_comerciais
from estoque.models import ItemVenda
from django.db.models import Exists, OuterRef, Count, Min, Max, Q, F, Window, Value, CharField
from django.db.models.functions import RowNumber, Cast
from statistics import median, pstdev, mean
from datetime import date
import hashlib
import json
from contextlib import contextmanager
from django.db import connection, transaction
from . import associacoes_comerciais as associacoes
from . import familias_comerciais as familias

CENTAVO = Decimal('.01')
LIMITE_NOTAS_RECENTES = 10
MIN_DATAS_RECUPERACAO = 3
FATOR_INTERVALO_RECUPERACAO = Decimal('1.5')
LIMITE_DATAS_INTERVALO = 6
PRIORIDADE_SACOS_INICIO = date(2026, 12, 7)
PRIORIDADE_SACOS_FIM = date(2027, 6, 7)  # Fim exclusivo, seis meses de campanha.
FAMILIAS_SACOS = ('sacos', 'polpas', 'papel', 'rolos', 'lixo', 'lanches', 'farinha')
FAMILIAS_PRIORITARIAS = ('sacolas', *FAMILIAS_SACOS)
SEGMENTOS_USO_ESPECIFICO = {
    'polpas': {'ponto de açaí', 'sorveteria', 'balneário', 'ambulante'},
    'lanches': {'lanchonete', 'padaria', 'bomboniere', 'conveniência', 'restaurante', 'mercadinho', 'ambulante'},
    'farinha': {'mercadinho'},
}


def _datas_oportunidades(historico_base, historico, recuperar, campanha):
    """Datas de produtos e famílias na mesma ida, com seis datas por grupo."""
    ids={pk for chave in FAMILIAS_PRIORITARIAS for pk in familias.FAMILIAS[chave][1]}
    consultas=[]
    def datas(consulta,grupo):
        return (consulta.annotate(_grupo=grupo).order_by().values('_grupo','venda__data_venda')
            .annotate(_itens=Count('pk')).annotate(_posicao=Window(RowNumber(),
                partition_by=[F('_grupo')],order_by=F('venda__data_venda').desc()))
            .filter(_posicao__lte=LIMITE_DATAS_INTERVALO).values('_grupo','venda__data_venda'))
    if recuperar:
        consultas.append(datas(historico_base.filter(produto_id__in=recuperar),Cast('produto_id',CharField())))
    if campanha and ids.intersection(historico):
        consultas.append(datas(historico_base.filter(produto__categoria=familias.CATEGORIA,produto_id__in=ids),familias.expressao('produto__')))
    produtos={};ciclos={}
    if consultas:
        linhas=consultas[0].union(*consultas[1:],all=True) if len(consultas)>1 else consultas[0]
        for linha in linhas:
            chave=linha['_grupo'];destino=ciclos if chave in FAMILIAS_PRIORITARIAS else produtos
            destino.setdefault(chave if destino is ciclos else int(chave),[]).append(linha['venda__data_venda'])
    return produtos,{chave:sorted(set(ds)) for chave,ds in ciclos.items()}


def _familia_regular(datas, hoje):
    if len(datas)<MIN_DATAS_RECUPERACAO:return False
    intervalos=[(b-a).days for a,b in zip(datas,datas[1:])]
    media=mean(intervalos);mediana=median(intervalos)
    return media>0 and pstdev(intervalos)/media<=.75 and (hoje-datas[-1]).days<=max(1.5*mediana,mediana+7)


def numero(valor):
    return format(Decimal(valor).normalize(), 'f')


def moeda(valor):
    return 'R$ ' + format(Decimal(valor), '.2f').replace('.', ',')


def apresentacoes_produto(produto):
    """Preço vigente por apresentação; equivalente não autoriza venda avulsa.

    O fator é exclusivamente cadastral, nunca inferido do nome do produto.
    Os preços canônicos já contêm a política dos grupos vinculados.
    """
    try:
        cadastro = snapshot(produto)
    except ValueError:
        return None
    base, secundaria = cadastro['base'], cadastro['secundaria']
    fator = Decimal(cadastro['fator'])
    vista = Decimal(produto.preco_vista or 0)
    prazo = Decimal(produto.preco_prazo or 0)
    # Compatibilidade com produtos antigos que só têm preço de venda.
    if not produto.precos_canonicos_adotados and not vista:
        vista = Decimal(produto.preco_venda_1 or produto.preco_venda or 0)
    precos = {base: {'vista': vista, 'prazo': prazo}}
    if cadastro['fracionado'] and secundaria and secundaria != base and fator > 0:
        avista = Decimal(produto.preco_vista_fracionado or 0)
        if not produto.precos_canonicos_adotados and not avista:
            avista = Decimal(produto.preco_venda_2 or 0)
        precos[secundaria] = {'vista': avista,
                            'prazo': Decimal(produto.preco_prazo_fracionado or 0)}
    equivalente = {}
    # Uma relação conhecida pode ser apenas informativa, sem autorizar avulsos.
    unidade_equivalente = (produto.unidade_venda_2 or '').strip().upper()
    conversao_informativa = bool(base != 'UN' and unidade_equivalente and unidade_equivalente != base
                                and fator.is_finite() and fator > 1)
    if conversao_informativa:
        equivalente = {condicao: (valor / fator).quantize(CENTAVO)
                       for condicao, valor in precos[base].items() if valor > 0}
    return dict(base=base, secundaria=secundaria, fator=fator,
                precos=precos, equivalente=equivalente,
                unidade_equivalente=unidade_equivalente, conversao_informativa=conversao_informativa)


def _vendas_cliente(cliente_id, hoje):
    # Não muda a definição dos relatórios nem inclui rascunhos de pedidos.
    positivas = ItemVenda.objects.filter(venda_id=OuterRef('pk'), quantidade__gt=0)
    return vendas_comerciais().filter(cliente_id=cliente_id, data_venda__lte=hoje).filter(Exists(positivas))


def _notas_recentes(cliente_id, hoje):
    return _vendas_cliente(cliente_id, hoje).order_by('-data_venda','-pk').values_list('pk',flat=True)[:LIMITE_NOTAS_RECENTES]


def _recentes(cliente_id, hoje):
    # A máscara usa todos os IDs presentes, mesmo com unidade histórica inválida.
    campos_produto=('id','nome','codigo','categoria','ativo','excluido','quantidade','unidade_compra',
        'unidade_venda_1','unidade_venda_2','fator_conversao','vende_fracionado','precos_canonicos_adotados',
        'preco_vista','preco_prazo','preco_vista_fracionado','preco_prazo_fracionado',
        'preco_venda','preco_venda_1','preco_venda_2','preco_compra','preco_compra_fracionado',
        'estoque_conferido','preco_conferido')
    itens = list(ItemVenda.objects.filter(venda_id__in=_notas_recentes(cliente_id,hoje))
        .select_related('venda','produto').only('id','venda_id','produto_id','quantidade','unidade','preco_unitario',
            'venda__data_venda',*('produto__'+c for c in campos_produto))
        .order_by('-venda__data_venda','-venda_id','-pk'))
    notas=list(dict.fromkeys(i.venda_id for i in itens))
    return notas, itens


def _mascara_recente(cliente_id, hoje):
    # Oportunidades precisam só dos IDs; não materializar produtos, preços e itens completos.
    pares=list(ItemVenda.objects.filter(venda_id__in=_notas_recentes(cliente_id,hoje))
        .order_by('-venda__data_venda','-venda_id').values_list('venda_id','produto_id'))
    return list(dict.fromkeys(n for n,p in pares)),{p for n,p in pares if p},any(p is None for n,p in pares)


def _configuracao_oportunidades(cliente_id, *, incluir_destaques=False):
    from estoque.models import Categoria,SegmentoComercial,AssociacaoCategoriaSegmento as A,ExcecaoProdutoSegmento as E
    # Uma ida ao Neon; a interpretação continua em produtos_efetivos(), sem novas regras.
    categorias=Categoria.objects.filter(ativa=True).order_by().annotate(
        _segmento=Value(0),_tipo=Value('catalogo'),_chave=F('pk'),_valor=F('nome'))
    afinidades=A.objects.filter(segmento__clientes__pk=cliente_id,segmento__ativo=True).order_by().annotate(
        _segmento=F('segmento_id'),_tipo=Value('afinidade'),_chave=F('categoria_id'),_valor=F('afinidade'))
    excecoes=E.objects.filter(segmento__clientes__pk=cliente_id,segmento__ativo=True).order_by().annotate(
        _segmento=F('segmento_id'),_tipo=Value('excecao'),_chave=F('produto_id'),_valor=F('acao'))
    segmentos=SegmentoComercial.objects.filter(clientes__pk=cliente_id,ativo=True).order_by().annotate(
        _segmento=F('pk'),_tipo=Value('segmento'),_chave=F('pk'),_valor=F('nome'))
    campos=('_segmento','_tipo','_chave','_valor')
    consultas=[afinidades.values_list(*campos),excecoes.values_list(*campos),segmentos.values_list(*campos)]
    if incluir_destaques:
        from . import produtos_destaque as destaque
        if destaque.disponivel():
            from estoque.models import ProdutoDestaque
            destaques=ProdutoDestaque.objects.filter(ativo=True).order_by().annotate(
                _segmento=Value(0),_tipo=Value('destaque'),_chave=F('produto_id'),_valor=Cast('ordem',CharField()))
            consultas.append(destaques.values_list(*campos))
    linhas=categorias.values_list(*campos).union(*consultas,all=True)
    cats=[];cfg={};ordens={}
    for sid,tipo,pk,valor in linhas:
        if tipo=='catalogo':cats.append(Categoria(pk=pk,nome=valor,ativa=True))
        elif tipo=='destaque':ordens[pk]=int(valor)
        else:
            c=cfg.setdefault(sid,dict(categorias=[],produtos=[]))
            if tipo=='segmento':c['nome']=valor
            elif tipo=='afinidade':c['categorias'].append((pk,valor))
            else:c['produtos'].append((pk,valor,''))
    return (cats,cfg,ordens) if incluir_destaques else (cats,cfg)


def _perfis_fisicos(produto_ids):
    from .estoque_fisico import habilitado
    from estoque.models import EstoqueFisicoIndivisivel
    if not habilitado() or not produto_ids:
        return {}
    return {c.produto_id:c for c in EstoqueFisicoIndivisivel.objects.filter(produto_id__in=produto_ids)}


def _serializar(produto, a, unidade, quantidade, condicao, contexto, perfis, *, data=None, frequencia=0, preco_historico=None,preparacao=None):
    if preparacao:
        return preparacao.serializar(produto,a,unidade,quantidade,condicao,contexto,data=data,frequencia=frequencia,preco_historico=preco_historico)
    from estoque.views import _estoque_disponivel_na_unidade, _custo_produto_para_unidade_venda
    quantidade=Decimal(quantidade)
    preco=a['precos'][unidade][condicao]
    estoque=produto.quantidade
    disponivel=None if estoque is None else max(_estoque_disponivel_na_unidade(
        produto,unidade,controle_fisico=perfis.get(produto.pk)),Decimal(0))
    atende=disponivel is not None and disponivel>=quantidade
    linhas=[]
    for cond,rotulo in (('vista','À vista'),('prazo','A prazo')):
        principal=a['precos'][a['base']][cond]
        texto=f'{rotulo}: {moeda(principal)} / {a["base"]}' if principal>0 else f'{rotulo}: preço não informado'
        if cond in a['equivalente']:
            texto+=f' · equivalente {moeda(a["equivalente"][cond])} / {a["unidade_equivalente"]}'
        if a['secundaria'] in a['precos'] and a['secundaria']!=a['base']:
            avulso=a['precos'][a['secundaria']][cond]
            if avulso>0: texto+=f' · avulso {moeda(avulso)} / {a["secundaria"]}'
        linhas.append(texto)
    resultado=dict(produto_id=produto.pk,produto=produto.nome,quantidade=numero(quantidade),unidade=unidade,
        preco=moeda(preco),preco_valor=str(preco),preco_historico=moeda(preco_historico) if preco_historico is not None else '—',
        unidade_historica=unidade if preco_historico is not None else '',condicao=condicao,contexto=contexto,
        data=data.strftime('%d/%m/%Y') if data else '—',frequencia=frequencia,
        estoque=numero(disponivel) if disponivel is not None else None,estoque_unidade=unidade,
        atende_estoque=atende,pode_adicionar=preco>0 and (contexto=='pedido' or atende),
        precos_exibicao=linhas,relacao_embalagem=(f'1 {a["base"]} = {numero(a["fator"])} {a["unidade_equivalente"]}'
            if a['conversao_informativa'] else ''))
    if contexto=='venda':
        secundaria=a['secundaria'] if a['secundaria'] in a['precos'] else ''
        resultado['catalogo_atual']=dict(unidade1=a['base'],unidade2=secundaria,fracionado=bool(secundaria),
            fator=str(a['fator']),estoque_base=str(estoque) if estoque is not None else None,
            preco_base=str(a['precos'][a['base']][condicao]),preco_avulso=str(a['precos'].get(secundaria,{}).get(condicao,0)),
            custo_base=str(_custo_produto_para_unidade_venda(produto,a['base'])),
            custo_avulso=str(_custo_produto_para_unidade_venda(produto,secundaria)) if secundaria else '0',
            estoque_conferido=produto.estoque_conferido,preco_conferido=produto.preco_conferido)
    return resultado


def recomendar_produtos_cliente(cliente_id, *, condicao='vista', contexto='pedido', produtos_incluidos=(), hoje=None, preparacao=None):
    """Dez notas em uma consulta, mais uma se o controle físico estiver ativo."""
    from estoque.views import _quantidade_estoque_para_unidade_base
    if condicao not in ('vista','prazo') or contexto not in ('pedido','venda'):
        raise ValueError('Condição ou contexto inválido.')
    _,itens=preparacao.recentes(cliente_id) if preparacao else _recentes(cliente_id,hoje or timezone.localdate())
    incluidos={str(pk) for pk in produtos_incluidos}
    perfis=preparacao.perfis if preparacao else _perfis_fisicos({i.produto_id for i in itens if i.produto_id})
    grupos={};catalogo={}
    for item in itens:
        p=item.produto
        if not p or not p.ativo or p.excluido or str(p.pk) in incluidos:continue
        if p.pk not in catalogo:catalogo[p.pk]=preparacao.apresentacao(p) if preparacao else apresentacoes_produto(p)
        a=catalogo[p.pk];u=(item.unidade or '').strip().upper()
        if not a or u not in a['precos'] or item.quantidade<=0:continue
        try:_quantidade_estoque_para_unidade_base(p,item.quantidade,u)
        except ValueError:continue
        if u!=a['base'] and u not in ('KG','MIL') and item.quantidade!=item.quantidade.to_integral_value():continue
        g=grupos.setdefault(p.pk,dict(item=item,produto=p,a=a,u=u,notas=set()))
        g['notas'].add(item.venda_id)
    resultado=[]
    for g in grupos.values():
        i=g['item']
        linha=_serializar(g['produto'],g['a'],g['u'],i.quantidade,condicao,contexto,perfis,
            data=i.venda.data_venda,frequencia=len(g['notas']),preco_historico=i.preco_unitario,preparacao=preparacao)
        if len(g['a']['precos']) > 1:
            opcoes = (preparacao.opcoes(g['produto'], g['a'], condicao, contexto) if preparacao else
                      _apresentacoes_oportunidade(g['produto'], g['a'], condicao, contexto, perfis))
            if len(opcoes) > 1:
                # Pedidos admitem entrega futura. Preservar opções compartilhadas com oportunidades.
                linha['apresentacoes'] = [dict(op, pode_adicionar=True) for op in opcoes] if contexto == 'pedido' else opcoes
        linha['_ordem']=(len(g['notas']),i.venda.data_venda,i.venda_id)
        resultado.append(linha)
    resultado.sort(key=lambda r:r['_ordem'],reverse=True)
    for r in resultado:r.pop('_ordem')
    return resultado


@contextmanager
def _leitura_coerente():
    if connection.vendor=='postgresql' and not connection.in_atomic_block:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            yield
    else:
        yield


def oportunidades_produtos_cliente(cliente_id, **opcoes):
    # Uma fotografia consistente por consulta; nunca reutilizada em outra requisição.
    with _leitura_coerente():
        return _oportunidades_produtos_cliente(cliente_id,**opcoes)


def _fracao_disponivel_valida(produto, unidade, disponivel):
    """Maior fração representável até o saldo, validada pelo lançamento normal.

    Só é chamada quando nenhuma apresentação já atendia à seleção habitual.
    A busca tem no máximo 999 passos locais (a precisão do estoque é 0,001),
    sem duplicar as regras de unidades/conversão e sem consultar o banco.
    """
    from estoque.views import _quantidade_estoque_para_unidade_base
    quantidade=min(Decimal(1),disponivel).quantize(Decimal('.001'),rounding=ROUND_DOWN)
    while quantidade>0:
        try:
            _quantidade_estoque_para_unidade_base(produto,quantidade,unidade)
        except ValueError:
            quantidade-=Decimal('.001')
        else:
            return quantidade
    return None


def _apresentacoes_oportunidade(produto, apresentacao, condicao, contexto, perfis, preparacao=None):
    """Conversões oficiais; resultado depende só da fotografia do produto."""
    from estoque.views import _quantidade_estoque_para_unidade_base, _estoque_disponivel_na_unidade
    resultado=[]
    for unidade in apresentacao['precos']:
        if apresentacao['precos'][unidade][condicao]<=0:continue
        saldo=_estoque_disponivel_na_unidade(produto,unidade,controle_fisico=perfis.get(produto.pk))
        inicial=Decimal(1)
        if 0<saldo<1 and (unidade==apresentacao['base'] or unidade in ('KG','MIL')):
            inicial=_fracao_disponivel_valida(produto,unidade,saldo) or Decimal(1)
        try:_quantidade_estoque_para_unidade_base(produto,inicial,unidade)
        except ValueError:continue
        opcao=_serializar(produto,apresentacao,unidade,inicial,condicao,contexto,perfis,preparacao=preparacao)
        opcao['pode_adicionar']=opcao['pode_adicionar'] and opcao['atende_estoque']
        resultado.append({chave:opcao[chave] for chave in (
            'unidade','quantidade','preco','preco_valor','estoque','estoque_unidade',
            'atende_estoque','pode_adicionar')})
    return resultado


def _oportunidades_produtos_cliente(cliente_id, *, condicao='vista', contexto='venda', produtos_incluidos=(),
                                   hoje=None, limite=6, inicio=0, janela='', categoria='', familia='', completo=False, preparacao=None,
                                   sondagem=False):
    """Oportunidades calculadas somente por leitura; máscara obrigatória antes dos filtros e da paginação."""
    from estoque.models import Produto
    from estoque.views import _quantidade_estoque_para_unidade_base,_estoque_disponivel_na_unidade,_custo_produto_para_unidade_venda
    if condicao not in ('vista','prazo') or contexto not in ('pedido','venda'):
        raise ValueError('Condição ou contexto inválido.')
    hoje=hoje or timezone.localdate()
    notas,recentes,sem_identificacao=preparacao.mascara(cliente_id) if preparacao else _mascara_recente(cliente_id,hoje)
    from . import preferencias_comerciais as preferencias
    inicio=max(0,int(inicio))
    limite=max(1,min(24,int(limite)))
    historico_base=None if preparacao else ItemVenda.objects.filter(venda__in=_vendas_cliente(cliente_id,hoje),quantidade__gt=0,produto_id__isnull=False)
    historico=preparacao.historicos.get(cliente_id,{}) if preparacao else {h['produto_id']:h for h in historico_base.values('produto_id').annotate(
        compras=Count('venda_id',distinct=True),primeira=Min('venda__data_venda'),ultima=Max('venda__data_venda'))}
    cats,cfg,destaques=preparacao.configuracao(cliente_id) if preparacao else _configuracao_oportunidades(cliente_id,incluir_destaques=True)
    campanha=PRIORIDADE_SACOS_INICIO<=hoje<PRIORIDADE_SACOS_FIM
    segmentos={c.get('nome','').casefold() for c in cfg.values()}
    individuais={pk for c in cfg.values() for pk,acao,_ in c['produtos'] if acao=='incluir'}
    # Curadoria global dispensa herança/vínculo, mas nunca uma exclusão expressa
    # em um dos segmentos ativos do cliente. Não grava associações.
    vetados={pk for c in cfg.values() for pk,acao,_ in c['produtos'] if acao=='excluir'}
    destaques_elegiveis=set(destaques)-vetados
    excluidos=recentes|{int(pk) for pk in produtos_incluidos if str(pk).isdigit() and len(str(pk))<=18}
    if preparacao:
        candidatos=preparacao.candidatos(cliente_id,cfg,historico,destaques_elegiveis,excluidos|(set(destaques)&vetados))
        versoes_preferencias={str(p.pk):preparacao.versoes.get((cliente_id,p.pk),0) for p in candidatos if preparacao.versoes.get((cliente_id,p.pk),0)}
        perfis=preparacao.perfis
    else:
        efetivos=associacoes.produtos_efetivos(cfg,configuracoes=cfg,categorias=cats)
        consulta_candidatos=preferencias.filtrar_candidatos(Produto.objects.filter(ativo=True,excluido=False,quantidade__gt=0),cliente_id)
        candidatos=list(consulta_candidatos.filter(Q(pk__in=efetivos.values('pk'))|Q(pk__in=list(historico))|Q(pk__in=destaques_elegiveis))
            .exclude(pk__in=excluidos|(set(destaques)&vetados)).order_by('pk'))
        versoes_preferencias={str(p.pk):p._preferencia_versao for p in candidatos if getattr(p,'_preferencia_versao',0)}
        perfis=_perfis_fisicos({p.pk for p in candidatos})
    familias_ids={pk:chave for chave in FAMILIAS_PRIORITARIAS for pk in familias.FAMILIAS[chave][1]}
    recuperar=[p.pk for p in candidatos if p.pk in historico and not (campanha and p.categoria==familias.CATEGORIA and p.pk in familias_ids)]
    datas,ciclos=preparacao.datas(cliente_id,recuperar,campanha) if preparacao else _datas_oportunidades(historico_base,historico,recuperar,campanha)
    afinidades={c.nome:'sem' for c in cats}
    nomes={c.pk:c.nome for c in cats}
    prioridade={'sem':0,'individual':1,'complementar':2,'principal':3}
    for c in cfg.values():
        for cid,afin in c['categorias']:
            nome=nomes.get(cid)
            if nome and prioridade[afin]>prioridade[afinidades[nome]]:afinidades[nome]=afin
    resultado=[]
    for p in candidatos:
        h=historico.get(p.pk);evidencia={}
        fam=next((ch for ch,(_,ids) in familias.FAMILIAS.items() if p.pk in ids),'revisar') if p.categoria==familias.CATEGORIA else ''
        prioritario=campanha and fam in FAMILIAS_PRIORITARIAS
        ciclo=ciclos.get(fam,[]) if prioritario else []
        if prioritario:
            if _familia_regular(ciclo,hoje):continue
            # A associação continua obrigatória para expansão. Atividades específicas
            # exigem também segmento pertinente, histórico da família ou inclusão expressa.
            if fam in SEGMENTOS_USO_ESPECIFICO and not (ciclo or p.pk in individuais or segmentos&SEGMENTOS_USO_ESPECIFICO[fam]):continue
        if h and p.pk in destaques_elegiveis and not prioritario:
            # Oferta deliberada não é inferência de abandono. A máscara das dez
            # notas já foi aplicada, junto de estoque e preferências individuais.
            tipo='destaque';motivo='Prioridade comercial selecionada pelo administrador.'
            evidencia=dict(compras=h['compras'])
        elif h:
            ds=ciclo if prioritario else sorted(set(datas.get(p.pk,[])))
            if len(ds)<MIN_DATAS_RECUPERACAO:continue
            intervalo=Decimal(str(median([(b-a).days for a,b in zip(ds,ds[1:])])))
            atraso=(hoje-ds[-1]).days
            limite_atraso=max(intervalo*FATOR_INTERVALO_RECUPERACAO,intervalo+7) if prioritario else intervalo*FATOR_INTERVALO_RECUPERACAO
            if intervalo<=0 or Decimal(atraso)<=limite_atraso:continue
            tipo='recuperacao';motivo=f'Retomada: {atraso} dias sem compra; intervalo observado de {numero(intervalo)} dias.'
            evidencia=dict(dias_sem_compra=atraso,intervalo_dias=numero(intervalo),datas_observadas=len(ds),compras=h['compras'])
        else:
            tipo='ampliacao';motivo='Ampliação do mix: sem compra localizada no histórico comercial disponível.'
        a=preparacao.apresentacao(p) if preparacao else apresentacoes_produto(p)
        if not a:continue
        apresentacoes=(preparacao.opcoes(p,a,condicao,contexto) if preparacao else
                       _apresentacoes_oportunidade(p,a,condicao,contexto,perfis))
        escolhida=next((op for op in apresentacoes if op['pode_adicionar']),None)
        if not escolhida:continue
        # Mesma elegibilidade da ferramenta, sem montar os cartões e a ordenação.
        if sondagem:
            resultado.append(p.pk)
            continue
        u=escolhida['unidade'];qtd=Decimal(escolhida['quantidade'])
        linha=_serializar(p,a,u,qtd,condicao,contexto,perfis,data=h['ultima'] if h else None,
            frequencia=h['compras'] if h else 0,preparacao=preparacao)
        linha['apresentacoes']=apresentacoes
        custo=_custo_produto_para_unidade_venda(p,u);preco=a['precos'][u][condicao]
        margem=(preco-custo)/preco if custo>0 and preco>0 else None
        linha.update(tipo_oportunidade=tipo,motivo=motivo,categoria=p.categoria or 'Sem categoria',familia=fam,
            familia_nome=familias.FAMILIAS.get(fam,('Família a revisar',[]))[0] if fam else '',evidencias=evidencia,
            margem_atual_estimada=str((margem*100).quantize(CENTAVO)) if margem is not None else None)
        if prioritario:
            linha['caminho_comercial']=['Sacos e sacolas','Sacolas'] if fam=='sacolas' else ['Sacos e sacolas','Sacos',familias.FAMILIAS[fam][0]]
            linha['sondagem_comercial']=fam=='lixo' and not ciclo
            if linha['sondagem_comercial']:linha['motivo']='Sondagem comercial: confirmar necessidade de sacos para lixo, sem compra localizada dessa família.'
            linha['evidencias']['familia_datas_observadas']=len(ciclo)
        elif p.pk in destaques:
            linha['caminho_comercial']=['Produtos em destaque']
        linha['_prioridade']=((0 if prioritario else 1 if p.pk in destaques else 2 if p.categoria==familias.CATEGORIA else 3),
                              FAMILIAS_PRIORITARIAS.index(fam) if prioritario else destaques.get(p.pk,0),
                              -int(tipo=='recuperacao'),-prioridade.get(afinidades.get(p.categoria,'sem'),0),
                              -(margem or Decimal(0)),p.nome.casefold(),p.pk)
        resultado.append(linha)
    if sondagem:
        return dict(disponiveis=resultado)
    resultado.sort(key=lambda s:s['_prioridade'])
    categorias=sorted({s['categoria'] for s in resultado},key=str.casefold)
    familias_disponiveis=sorted({(s['familia'],s['familia_nome']) for s in resultado if s['familia'] and (not categoria or s['categoria']==categoria)})
    filtradas=[s for s in resultado if (not categoria or s['categoria']==categoria) and (not familia or s['familia']==familia)]
    for s in resultado:s.pop('_prioridade')
    # Também renova páginas quando preço, estoque ou elegibilidade mudar.
    # Não é cache: todos os dados vieram das consultas desta requisição.
    assinatura=hashlib.sha256(json.dumps([notas,sorted(recentes),resultado],sort_keys=True).encode()).hexdigest()
    reiniciado=bool(janela and janela!=assinatura)
    if reiniciado:inicio=0
    return dict(sugestoes=filtradas if completo else filtradas[inicio:inicio+limite],total=len(filtradas),inicio=inicio,janela=assinatura,
        reiniciado=reiniciado,categorias=categorias,familias=[dict(id=k,nome=n) for k,n in familias_disponiveis],
        notas_consideradas=len(notas),historico_sem_identificacao=sem_identificacao,
        preferencias_habilitadas=preferencias.habilitado(),preferencias_versoes=versoes_preferencias)

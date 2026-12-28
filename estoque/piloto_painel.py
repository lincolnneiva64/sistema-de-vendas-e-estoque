"""Projeção transitória da abertura. As decisões de faturamento são compartilhadas."""
from collections import Counter, defaultdict
from itertools import batched, chain
from types import SimpleNamespace

from .models import AcaoComercial, ItemVenda, Venda, Produto
from .efetividade import financeiro, valida, percentual, FERRAMENTAS, ESP
from .services.relatorios_produtos_indicadores import validar_custos


def calcular_painel(a, acoes, produtos, logs=(), saldos=()):
    a.valores=Counter()
    a.base=None
    a.iniciais={}
    abertas=set()
    ofertas={}
    for pk,e in acoes:
        origem=e.get('origem')
        acao=e['tipo']
        if acao=='Consulta':
            abertas.add(origem)
        elif pk and origem and acao!='Selecionei':
            if acao in ('Desfazer','Espontâneo'):
                ofertas.pop(pk,None)
            else:
                ofertas[pk]=e
    vendidos=financeiro(a,logs,saldos,ofertas,produtos,bool,{'painel':True})
    for pk,e in ofertas.items():
        if pk in produtos and e['origem'] in abertas and e['origem'] in FERRAMENTAS:
            if e['tipo'] in ('Aceitou','Desistiu','Recusou','Retirado'):
                a.valores['trabalhados']+=1
                a.valores['aceitos']+=e['tipo'] in ('Aceitou','Desistiu')
                a.valores['vendidos']+=pk in vendidos


def diretas(qs):
    campos = ('pk','cliente_id','cliente__nome','responsavel','canal','fim','resultado',
              'linhas','venda_id','venda__cancelada','venda__total','venda__cliente_id',
              'venda__data_venda','venda__tipo_pagamento')
    linhas = qs.filter(pedido_id=None).order_by().values_list(*campos)
    for lote in batched(linhas.iterator(chunk_size=1000), 1000):
        eventos = defaultdict(list)
        ids = {i['produto'] for r in lote for i in r[7]}
        # Preservar a ordem de desfazer, substituir e aceitar. Listas podem ter centenas de IDs.
        acoes = AcaoComercial.objects.filter(atendimento_id__in=[r[0] for r in lote])
        for chave, pk, e in acoes.exclude(dados__tipo__in=['Lista','Classe']).values_list(
                'atendimento_id','produto_id','dados'):
            eventos[chave].append((pk,e))
            if pk:
                ids.add(pk)
        itens = defaultdict(list)
        ativos = {r[8]:r[12] for r in lote if r[8] and not r[9]}
        dados = list(ItemVenda.objects.filter(venda_id__in=ativos).order_by().values(
            'pk','venda_id','produto_id','preco_unitario','quantidade','valor_total','unidade','estoque_antes',
            'estoque_depois','estoque_movimentado','estoque_unidade_snapshot','custo_unitario_snapshot',
            'custo_total_snapshot','custo_unidade_snapshot','custo_origem_snapshot'))
        for i in dados:
            i.update(venda__data_venda=ativos[i['venda_id']],unidade_comercial=i['unidade'].strip().upper())
            ids.add(i['produto_id'])
        custos = validar_custos(dados) if dados else {}
        for i in dados:
            itens[i['venda_id']].append(SimpleNamespace(**i,custo_validado=custos[i['pk']]['custo']))
        produtos = {p.pk:p for p in Produto.objects.filter(pk__in=ids).order_by().values_list(
            'pk','nome','categoria',named=True)}
        for chave, cliente, nome, vendedor, canal, fim, resultado, originais, vid, cancelada, total, cid, dia, tipo in lote:
            doc = SimpleNamespace(pk=vid, cancelada=cancelada, total=total, cliente_id=cid,
                tipo_pagamento=tipo, TIPO_PAGAMENTO_CONSUMO_PROPRIO=Venda.TIPO_PAGAMENTO_CONSUMO_PROPRIO,
                linhas_relatorio=itens[vid]) if vid else None
            a = SimpleNamespace(cliente_id=cliente, nome=nome, responsavel=vendedor, canal=canal,
                fim=fim, resultado=resultado, linhas=originais, pedido_id=None, venda_id=vid,
                venda=doc)
            calcular_painel(a,eventos[chave],produtos)
            yield a


def painel(qs, pedidos):
    geral=Counter()
    grupos=defaultdict(Counter)
    nomes, equipe, canais=set(),set(),set()
    for a in chain(diretas(qs),pedidos):
        nomes.add(a.nome)
        equipe.add(a.responsavel)
        canais.add(a.canal)
        c=a.valores
        ok=valida(a)
        if not ok and not c['notas']:
            continue
        ferramentas=sum(c['faturado',o] for o in FERRAMENTAS)
        for g in (geral,grupos[a.responsavel]):
            g['faturado']+=c['faturado']
            g['faturado_ferramentas']+=ferramentas
            g['faturado_espontaneo']+=c['faturado',ESP]
            g['incompletos']+=c['incompletos']+int(not ok)
            g['itens']+=c['itens']
            g['com_custo']+=c['com_custo']
            if ok:
                for k in ('trabalhados','aceitos','vendidos'):
                    g[k]+=c[k]
    for g in (geral,*grupos.values()):
        g['faturado_participacao']=percentual(g['faturado_ferramentas'],g['faturado'])
        g['aceitacao']=percentual(g['aceitos'],g['trabalhados'])
    return dict(geral=geral,vendedores=sorted(grupos.items()),registros=bool(equipe),
                nomes=sorted(nomes)[:100],equipe=sorted(equipe),canais=sorted(canais),painel=True)

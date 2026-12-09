"""Leituras agrupadas para uma carga. Sem cache entre requisições ou regras novas."""
from collections import defaultdict
from types import SimpleNamespace

from django.db.models import Count, Min, Max, F, Window, Exists, OuterRef
from django.db.models.functions import RowNumber, Cast
from django.db.models import CharField
from django.utils import timezone

from estoque import models as m
from estoque.services import recomendacoes_clientes as motor
from estoque.services import associacoes_comerciais as associacoes
from estoque.services import preferencias_comerciais as preferencias


class PreparacaoComercial:
    """Fontes da mesma fotografia, interpretadas pelo motor habitual."""
    def __init__(self, clientes, produtos, hoje):
        self.produtos = produtos
        self._ordenados=sorted(produtos.values(),key=lambda p:p.pk)
        self._efetivos={};self._apresentacoes={};self._serializados={};self._opcoes={}
        self.categorias = list(m.Categoria.objects.filter(ativa=True))
        self.perfis = motor._perfis_fisicos(set(produtos))
        self.segmentos = {s.pk: dict(nome=s.nome, categorias=[], produtos=[])
                          for s in m.SegmentoComercial.objects.filter(ativo=True)}
        for sid, cid, afin in m.AssociacaoCategoriaSegmento.objects.values_list('segmento_id','categoria_id','afinidade'):
            if sid in self.segmentos:self.segmentos[sid]['categorias'].append((cid,afin))
        for sid, pid, acao in m.ExcecaoProdutoSegmento.objects.values_list('segmento_id','produto_id','acao'):
            if sid in self.segmentos:self.segmentos[sid]['produtos'].append((pid,acao,''))
        self.por_cliente = defaultdict(dict)
        relacao = m.Cliente.segmentos_comerciais.through
        for cid, sid in relacao.objects.filter(cliente_id__in=clientes).values_list('cliente_id','segmentocomercial_id'):
            if sid in self.segmentos:self.por_cliente[cid][sid]=self.segmentos[sid]
        self.destaques = dict(m.ProdutoDestaque.objects.filter(ativo=True).values_list('produto_id','ordem'))
        self.versoes = {}; self.bloqueados = defaultdict(set); self.preferencias=[]
        if preferencias.habilitado():
            agora=timezone.now()
            for p in m.PreferenciaComercialCliente.objects.filter(cliente_id__in=clientes).values(
                    'cliente_id','produto_id','estado','expira_em','versao'):
                self.preferencias.append(p)
                self.versoes[p['cliente_id'],p['produto_id']]=p['versao']
                if p['estado']=='nao_oferecer' or (p['estado']=='suspenso' and p['expira_em']>agora):
                    self.bloqueados[p['cliente_id']].add(p['produto_id'])
        positivas=m.ItemVenda.objects.filter(venda_id=OuterRef('pk'),quantidade__gt=0)
        vendas=motor.vendas_comerciais().filter(cliente_id__in=clientes,data_venda__lte=hoje).filter(Exists(positivas))
        ultimas=vendas.annotate(_pos=Window(RowNumber(),partition_by=[F('cliente_id')],
                    order_by=[F('data_venda').desc(),F('pk').desc()])).filter(_pos__lte=motor.LIMITE_NOTAS_RECENTES)
        self.itens=defaultdict(list);self.notas=defaultdict(list)
        campos=('id','venda_id','produto_id','quantidade','unidade','preco_unitario','venda__cliente_id','venda__data_venda')
        for r in m.ItemVenda.objects.filter(venda_id__in=ultimas.values('pk')).order_by('-venda__data_venda','-venda_id','-pk').values(*campos):
            cid=r.pop('venda__cliente_id');data=r.pop('venda__data_venda')
            item=SimpleNamespace(**r,produto=produtos.get(r['produto_id']),venda=SimpleNamespace(data_venda=data))
            self.itens[cid].append(item)
            if r['venda_id'] not in self.notas[cid]:self.notas[cid].append(r['venda_id'])
        historico=m.ItemVenda.objects.filter(venda_id__in=vendas.values('pk'),quantidade__gt=0,produto_id__isnull=False)
        self.historicos=defaultdict(dict)
        for r in historico.values('venda__cliente_id','produto_id').annotate(compras=Count('venda_id',distinct=True),
                    primeira=Min('venda__data_venda'),ultima=Max('venda__data_venda')):
            self.historicos[r.pop('venda__cliente_id')][r['produto_id']]=r
        # Seis datas distintas por cliente/produto ou finalidade; não transportar o histórico inteiro.
        def datas(qs, grupo):
            return (qs.annotate(_grupo=grupo).order_by().values('venda__cliente_id','_grupo','venda__data_venda')
                .annotate(_n=Count('pk')).annotate(_pos=Window(RowNumber(),
                    partition_by=[F('venda__cliente_id'),F('_grupo')],order_by=F('venda__data_venda').desc()))
                .filter(_pos__lte=motor.LIMITE_DATAS_INTERVALO).values('venda__cliente_id','_grupo','venda__data_venda'))
        self.produto_datas=defaultdict(dict);self.familia_datas=defaultdict(dict)
        for r in datas(historico,Cast('produto_id',CharField())):
            self.produto_datas[r['venda__cliente_id']].setdefault(int(r['_grupo']),[]).append(r['venda__data_venda'])
        ids={pk for chave in motor.FAMILIAS_PRIORITARIAS for pk in motor.familias.FAMILIAS[chave][1]}
        for r in datas(historico.filter(produto__categoria=motor.familias.CATEGORIA,produto_id__in=ids),motor.familias.expressao('produto__')):
            self.familia_datas[r['venda__cliente_id']].setdefault(r['_grupo'],[]).append(r['venda__data_venda'])

    def recentes(self,cid):return self.notas[cid],self.itens[cid]

    def apresentacao(self,produto):
        if produto.pk not in self._apresentacoes:
            self._apresentacoes[produto.pk]=motor.apresentacoes_produto(produto)
        return self._apresentacoes[produto.pk]

    def opcoes(self,produto,apresentacao,condicao,contexto):
        key=(produto.pk,condicao,contexto)
        if key not in self._opcoes:
            self._opcoes[key]=motor._apresentacoes_oportunidade(produto,apresentacao,condicao,contexto,self.perfis,self)
        return [dict(opcao) for opcao in self._opcoes[key]]

    def serializar(self,produto,a,unidade,quantidade,condicao,contexto,*,data=None,frequencia=0,preco_historico=None):
        from decimal import Decimal
        key=(produto.pk,unidade,Decimal(quantidade),condicao,contexto)
        if key not in self._serializados:
            self._serializados[key]=motor._serializar(produto,a,unidade,quantidade,condicao,contexto,self.perfis)
        base=self._serializados[key]
        linha={**base,'precos_exibicao':list(base['precos_exibicao'])}
        if 'catalogo_atual' in base:linha['catalogo_atual']=dict(base['catalogo_atual'])
        linha.update(data=data.strftime('%d/%m/%Y') if data else '—',frequencia=frequencia,
            preco_historico=motor.moeda(preco_historico) if preco_historico is not None else '—',
            unidade_historica=unidade if preco_historico is not None else '')
        return linha

    def mascara(self,cid):
        itens=self.itens[cid]
        return self.notas[cid],{i.produto_id for i in itens if i.produto_id},any(i.produto_id is None for i in itens)

    def configuracao(self,cid):return self.categorias,self.por_cliente[cid],self.destaques

    def candidatos(self,cid,cfg,historico,destaques,excluidos):
        nomes={c.pk:c.nome for c in self.categorias}
        efetivos=set()
        for sid,c in cfg.items():
            if sid not in self._efetivos:
                cats={nomes[pk] for pk,a in c['categorias'] if pk in nomes and a in associacoes.HERDAVEIS}
                exs={pk:a for pk,a,_ in c['produtos']}
                self._efetivos[sid]={p.pk for p in self._ordenados if associacoes.situacao_produto(p,'principal' if p.categoria in cats else 'sem',exs.get(p.pk,''))['vinculado']}
            efetivos.update(self._efetivos[sid])
        return [p for p in self._ordenados if p.quantidade and p.quantidade>0
                and p.pk not in excluidos and p.pk not in self.bloqueados[cid]
                and (p.pk in historico or p.pk in destaques or p.pk in efetivos)]

    def datas(self,cid,recuperar,campanha):
        return ({pk:self.produto_datas[cid].get(pk,[]) for pk in recuperar},
                {ch:sorted(ds) for ch,ds in self.familia_datas[cid].items()} if campanha else {})

"""Oportunidades individuais; qualquer gravação ocorre só no banco descartável."""
from datetime import timedelta
from decimal import Decimal
from django.test import TestCase,TransactionTestCase,override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.urls import reverse
from .tests_associacoes_comerciais import Base
from .models import Cliente,Venda,ItemVenda,Produto,ExcecaoProdutoSegmento as E
from .services import recomendacoes_clientes as svc


def produto(nome,**opcoes):
    dados=dict(nome=nome,categoria='Bebidas',unidade_compra='UN',quantidade=10,
               preco_compra=5,preco_vista=8,preco_prazo=9)
    dados.update(opcoes)
    return Produto.objects.create(**dados)


class MotorOportunidadesTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.cliente=Cliente.objects.create(nome='Cliente oportunidades')
        self.cliente.segmentos_comerciais.add(self.bar,self.sorv)
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'individual'})
        self.salvar(self.sorv,afinidades={self.beb.pk:'complementar',self.desc.pk:'principal'})
        self.hoje=timezone.localdate()

    def nota(self,produtos,dias=0,**campos):
        v=Venda.objects.create(cliente=self.cliente,data_venda=self.hoje-timedelta(days=dias),
            total=10,tipo_pagamento=campos.pop('tipo_pagamento','Pix'),**campos)
        ItemVenda.objects.bulk_create([ItemVenda(venda=v,produto=p,quantidade=1,unidade=u,
            preco_unitario=8,valor_total=8) for p,u in produtos])
        return v

    def oportunidades(self,**kw):
        return svc.oportunidades_produtos_cliente(self.cliente.pk,hoje=self.hoje,**kw)

    def ids(self,**kw):return {s['produto_id'] for s in self.oportunidades(**kw)['sugestoes']}

    def test_mascara_e_configuracao_agrupadas_preservam_servicos_existentes(self):
        self.nota([(self.p1,'UN')])
        notas,itens=svc._recentes(self.cliente.pk,self.hoje)
        with self.assertNumQueries(1):mascara=svc._mascara_recente(self.cliente.pk,self.hoje)
        self.assertEqual(mascara,(notas,{i.produto_id for i in itens},False))
        esperados=set(svc.associacoes.produtos_efetivos([self.bar.pk,self.sorv.pk]).values_list('pk',flat=True))
        with self.assertNumQueries(1):cats,cfg=svc._configuracao_oportunidades(self.cliente.pk)
        obtidos=set(svc.associacoes.produtos_efetivos(cfg,configuracoes=cfg,categorias=cats).values_list('pk',flat=True))
        self.assertEqual(esperados,obtidos)

    def test_conjunto_completo_para_interacoes_locais_preserva_mascara_e_consultas(self):
        recentes=[produto('Recente completo %s'%i) for i in range(3)]
        self.nota([(p,'UN') for p in recentes])
        novos=[produto('Novo completo %s'%i) for i in range(31)]
        with CaptureQueriesContext(connection) as q:
            pagina=self.oportunidades(limite=5)
        consultas=len(q)
        with self.assertNumQueries(consultas):completo=self.oportunidades(completo=True)
        ids={s['produto_id'] for s in completo['sugestoes']}
        self.assertEqual(len(completo['sugestoes']),completo['total'])
        self.assertGreater(completo['total'],24)
        self.assertEqual(len(pagina['sugestoes']),5)
        self.assertTrue({p.pk for p in novos}<=ids)
        self.assertFalse({p.pk for p in recentes}&ids)
        self.assertEqual(completo['janela'],pagina['janela'])

    def test_dez_notas_nao_dez_produtos_e_mascara_prevalece_em_todos_filtros(self):
        recentes=[produto('Recente %02d'%i) for i in range(12)]
        self.nota([(p,'UN') for p in recentes[:3]],dias=0)
        for i,p in enumerate(recentes[3:]):self.nota([(p,'UN')],dias=i+1)
        # Todos estão em dez notas, inclusive os produtos da sétima à décima.
        E.objects.create(segmento=self.bar,produto=recentes[-1],acao='incluir')
        proibidos={p.pk for p in recentes}
        for categoria in ('',self.beb.nome):
            primeira=self.oportunidades(limite=2,categoria=categoria)
            vistos=[]
            for inicio in range(0,primeira['total'],2):
                vistos.extend(s['produto_id'] for s in self.oportunidades(limite=2,inicio=inicio,categoria=categoria)['sugestoes'])
            self.assertFalse(set(vistos)&proibidos)
            self.assertEqual(len(vistos),len(set(vistos)))
        habituais=svc.recomendar_produtos_cliente(self.cliente.pk,hoje=self.hoje)
        self.assertEqual({s['produto_id'] for s in habituais},proibidos)

    def test_menos_de_dez_canceladas_consumo_vazias_e_outra_apresentacao(self):
        p=produto('Pacote',unidade_venda_1='UN')
        self.nota([(p,'UN')],dias=30)
        for _ in range(12):
            self.nota([(self.p1,'UN')],cancelada=True)
            self.nota([(self.p1,'UN')],tipo_pagamento='consumo_proprio')
            self.nota([])
        # Mesmo mudando a unidade/apresentação atual, a compra bloqueia o ID.
        type(p).objects.filter(pk=p.pk).update(unidade_venda_1='PCT',unidade_compra='PCT')
        self.assertNotIn(p.pk,self.ids())
        self.assertEqual(self.oportunidades()['notas_consideradas'],1)

    def test_recuperacao_exige_intervalo_e_nao_converte_ocasionais_em_mix(self):
        recuperar=produto('Retomar',categoria=self.desc.nome)
        ocasional=produto('Ocasional')
        for dias in (60,50,40):self.nota([(recuperar,'UN')],dias)
        self.nota([(ocasional,'UN')],45)
        for dias in range(10):self.nota([(self.p1,'UN')],dias)
        resultado={s['produto_id']:s for s in self.oportunidades(limite=24)['sugestoes']}
        self.assertEqual(resultado[recuperar.pk]['tipo_oportunidade'],'recuperacao')
        self.assertEqual(resultado[recuperar.pk]['evidencias']['intervalo_dias'],'10')
        self.assertNotIn(ocasional.pk,resultado)
        self.assertEqual(resultado[self.p2.pk]['tipo_oportunidade'],'ampliacao')

    def test_nova_venda_reinicia_paginacao_e_remove_produto_de_todas_oportunidades(self):
        for i in range(18):produto('Mix %02d'%i)
        antes=self.oportunidades()
        comprado=antes['sugestoes'][0]['produto_id']
        p=type(self.p1).objects.get(pk=comprado)
        self.nota([(p,'UN')])
        depois=self.oportunidades(inicio=6,janela=antes['janela'])
        self.assertTrue(depois['reiniciado']);self.assertEqual(depois['inicio'],0)
        self.assertNotIn(comprado,{s['produto_id'] for s in depois['sugestoes']})
        self.assertNotIn(comprado,self.ids(categoria=p.categoria,limite=24))

    def test_estoque_e_preco_alterados_renovam_as_paginas_sem_cache(self):
        for i in range(14):produto('Disponivel %02d'%i)
        antes=self.oportunidades()
        p=antes['sugestoes'][0]['produto_id']
        Produto.objects.filter(pk=p).update(quantidade=0)
        depois=self.oportunidades(inicio=6,janela=antes['janela'])
        self.assertTrue(depois['reiniciado']);self.assertEqual(depois['inicio'],0)
        self.assertNotIn(p,{s['produto_id'] for s in depois['sugestoes']})
        outro=depois['sugestoes'][0]['produto_id']
        Produto.objects.filter(pk=outro).update(preco_vista=99)
        atualizado=self.oportunidades(inicio=6,janela=depois['janela'])
        self.assertTrue(atualizado['reiniciado'])

    def test_inativos_excluidos_sem_estoque_e_sem_preco_nao_sao_ofertados(self):
        ps=[produto('Inativo',ativo=False),produto('Excluido',excluido=True),
            produto('Sem estoque',quantidade=0),produto('Sem preco')]
        Produto.objects.filter(pk=ps[-1].pk).update(preco_vista=0,preco_venda=0,preco_venda_1=0)
        self.assertFalse(self.ids(limite=24)&{p.pk for p in ps})

    def test_configuracoes_reais_nao_sao_modificadas_nem_duplicadas_por_segmento(self):
        antes={s:svc.associacoes.estado(s) for s in (self.bar.pk,self.sorv.pk)}
        dados=self.oportunidades(limite=24)
        self.assertEqual(len(dados['sugestoes']),len({s['produto_id'] for s in dados['sugestoes']}))
        self.assertEqual({s:svc.associacoes.estado(s) for s in antes},antes)

    def test_apresentacao_preco_atual_avulso_equivalente_e_estoque(self):
        p=produto('Caixa',unidade_compra='CX',unidade_venda_1='CX',unidade_venda_2='UN',fator_conversao=12,
            vende_fracionado=True,quantidade=Decimal('.5'),preco_vista=72,preco_prazo=84,
            preco_vista_fracionado=7,preco_prazo_fracionado=8)
        for cond,valor in (('vista','7.00'),('prazo','8.00')):
            s=next(s for s in self.oportunidades(condicao=cond,limite=24)['sugestoes'] if s['produto_id']==p.pk)
            # Nova escolha inicial: principal vendável; avulso continua selecionável
            # pelo preço próprio, sem usar o equivalente como preço de venda.
            self.assertEqual(s['unidade'],'CX');self.assertEqual(Decimal(s['quantidade']),Decimal('.5'))
            avulso=next(a for a in s['apresentacoes'] if a['unidade']=='UN')
            self.assertEqual(avulso['preco_valor'],valor);self.assertEqual(Decimal(avulso['estoque']),6)
            self.assertTrue(s['atende_estoque']);self.assertIn('equivalente R$ 6,00',s['precos_exibicao'][0])

    def test_quatorze_saldos_fracionados_da_auditoria_mantem_quantidades_validas(self):
        # Mesmos saldos/unidades dos 14 casos reais, em produtos descartáveis.
        casos=[('MIL',v) for v in ('.5','.9','.5','.8','.6','.2','.2','.7','.3','.2')]
        casos += [('KG','.2'),('MIL','.8'),('MIL','.9'),('MIL','.8')]
        esperados={}
        for n,(u,q) in enumerate(casos):
            p=produto('Fracionado auditado %02d'%n,unidade_compra=u,quantidade=Decimal(q))
            esperados[p.pk]=(u,Decimal(q))
        from estoque.views import _quantidade_estoque_para_unidade_base
        for contexto in ('venda','pedido'):
            for condicao in ('vista','prazo'):
                dados={s['produto_id']:s for s in self.oportunidades(contexto=contexto,condicao=condicao,completo=True)['sugestoes']}
                for pk,(u,q) in esperados.items():
                    with self.subTest(contexto=contexto,condicao=condicao,produto=pk):
                        s=dados[pk]
                        self.assertEqual((s['unidade'],Decimal(s['quantidade'])),(u,q))
                        self.assertTrue(s['pode_adicionar']);self.assertTrue(s['atende_estoque'])
                        _quantidade_estoque_para_unidade_base(Produto.objects.get(pk=pk),q,u)

    def test_saldo_inferior_a_um_usa_somente_fracao_comercial_valida(self):
        casos=[('Meia duzia','DZ','.5','.5',{}),('Saldo duzia nao exato','DZ','.6','.5',{}),
               ('Menos de fracao representavel','DZ','.249',None,{}),
               ('Meio pacote','PCT','.75','.5',{}),('Unidade indivisivel','UN','.75',None,{}),
               ('Residuo nao e unidade avulsa','CX','.003',None,dict(unidade_venda_2='UN',fator_conversao=12,vende_fracionado=True,preco_vista_fracionado=8,preco_prazo_fracionado=9)),
               ('Caixa com tres unidades','CX','.4','.25',dict(unidade_venda_2='UN',fator_conversao=12,vende_fracionado=True)),
               ('Cento autorizado','CT','.25','.25',dict(unidade_venda_2='UN',fator_conversao=100,vende_fracionado=True)),
               ('Saco autorizado','SC','.2','.2',dict(unidade_venda_2='KG',fator_conversao=30,vende_fracionado=True))]
        ps=[]
        for nome,u,saldo,q,extra in casos:
            ps.append((produto(nome,unidade_compra=u,quantidade=Decimal(saldo),**extra),q))
        for contexto in ('venda','pedido'):
            for condicao in ('vista','prazo'):
                dados={s['produto_id']:s for s in self.oportunidades(contexto=contexto,condicao=condicao,completo=True)['sugestoes']}
                for p,q in ps:
                    with self.subTest(contexto=contexto,condicao=condicao,produto=p.nome):
                        if q is None:self.assertNotIn(p.pk,dados);continue
                        s=dados[p.pk]
                        self.assertEqual(Decimal(s['quantidade']),Decimal(q))
                        self.assertLessEqual(Decimal(s['quantidade']),Decimal(s['estoque']))
                        self.assertEqual(Decimal(s['preco_valor']),Decimal(8 if condicao=='vista' else 9))
                        self.assertTrue(s['pode_adicionar'])

    def test_fracoes_nao_criam_consultas_nem_enfraquecem_mascara_e_cadastro(self):
        p=produto('Duzia recente',unidade_compra='DZ',quantidade=Decimal('.5'))
        self.nota([(p,'UN')])
        invalido=produto('Conversao invalida preservada',unidade_compra='MIL',unidade_venda_2='MIL',
                         vende_fracionado=True,fator_conversao=10,quantidade=Decimal('1.9'))
        antes=Produto.objects.values().get(pk=invalido.pk)
        with CaptureQueriesContext(connection) as q:self.oportunidades(completo=True)
        for n in range(16):produto('Lote fracionado %02d'%n,unidade_compra='DZ',quantidade=Decimal('.6'))
        with CaptureQueriesContext(connection) as depois:dados=self.oportunidades(completo=True)
        self.assertEqual(len(q),len(depois))
        self.assertNotIn(p.pk,{s['produto_id'] for s in dados['sugestoes']})
        self.assertNotIn(invalido.pk,{s['produto_id'] for s in dados['sugestoes']})
        self.assertEqual(Produto.objects.values().get(pk=invalido.pk),antes)

    def test_consultas_agrupadas_com_mecanismo_fisico_e_endpoints_protegidos(self):
        counts=[]
        with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True):
            for n in (0,35):
                for i in range(n):produto('Lote %02d'%i)
                with CaptureQueriesContext(connection) as q:self.oportunidades()
                counts.append(len(q))
        self.assertEqual(counts[0],counts[1])
        for url,param in ((reverse('estoque:vendas'),{'sugestoes_produtos':1,'cliente_id':self.cliente.pk,'tipo_pagamento':'À vista'}),
                          (reverse('estoque:pedido_criar'),{'sugestoes_cliente_id':self.cliente.pk,'condicao':'vista'})):
            r=self.client.get(url,{**param,'oportunidades':1})
            self.assertEqual(r.status_code,200);self.assertIn('no-store',r['Cache-Control'])
            self.assertTrue(r.json()['sugestoes'])
        self.client.logout()
        self.assertEqual(self.client.get(reverse('estoque:vendas'),{'sugestoes_produtos':1,'oportunidades':1}).status_code,302)

    def test_familias_e_limites_zero_nove_dez_onze(self):
        sacola=produto('Sacola recente',pk=132,categoria=self.desc.nome)
        outro=produto('Sacola nova',pk=133,categoria=self.desc.nome)
        self.nota([(sacola,'UN')],dias=20)
        for n in range(12):
            dados=self.oportunidades(categoria=self.desc.nome,familia='sacolas',limite=24)
            ids={s['produto_id'] for s in dados['sugestoes']}
            self.assertNotIn(sacola.pk,ids)
            self.assertIn(outro.pk,ids)
            self.nota([(self.p1,'UN')],dias=0)
        # Após sair das dez notas, a compra única não vira recuperação.
        self.assertNotIn(sacola.pk,self.ids(limite=24))

    @override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True)
    def test_saldo_fisico_exato_leitura_em_lote_sem_movimentacoes(self):
        from .services import estoque_fisico as fisico
        from .models import EstoqueFisicoIndivisivel,EventoEstoqueFisico
        p=produto('Pacotes fechados',unidade_compra='FD',unidade_venda_2='KG',fator_conversao=30,
                  vende_fracionado=True,quantidade=0,preco_vista=60,preco_prazo=66,
                  preco_vista_fracionado=2,preco_prazo_fracionado=Decimal('2.20'))
        fisico.autorizar(p.pk,self.user,'Referência descartável, pacotes indivisíveis de 1 KG.')
        fisico.escrever(p.pk,saldo=2,evidencia={'teste':'referencia'})
        antes=EstoqueFisicoIndivisivel.objects.values().get(produto=p);eventos=EventoEstoqueFisico.objects.count()
        s=next(s for s in self.oportunidades(limite=24)['sugestoes'] if s['produto_id']==p.pk)
        self.assertEqual((s['unidade'],s['estoque']),('KG','2'))
        self.assertEqual(EstoqueFisicoIndivisivel.objects.values().get(produto=p),antes)
        self.assertEqual(EventoEstoqueFisico.objects.count(),eventos)
        self.nota([(self.p1,'UN')])
        with self.assertNumQueries(2):svc.recomendar_produtos_cliente(self.cliente.pk,hoje=self.hoje)


class MotorSnapshotTests(Base,TransactionTestCase):
    def test_consulta_propria_repeatable_read_somente_leitura(self):
        cliente=Cliente.objects.create(nome='Cliente snapshot')
        cliente.segmentos_comerciais.add(self.bar)
        self.salvar(afinidades={self.beb.pk:'principal'})
        antes=svc.associacoes.estado(self.bar.pk)
        with CaptureQueriesContext(connection) as q:
            dados=svc.oportunidades_produtos_cliente(cliente.pk)
        self.assertTrue(dados['sugestoes'])
        sql=[s['sql'].upper() for s in q]
        self.assertTrue(any('REPEATABLE READ, READ ONLY' in s for s in sql))
        self.assertFalse(any(s.lstrip().startswith(('INSERT','UPDATE','DELETE')) for s in sql))
        self.assertEqual(svc.associacoes.estado(self.bar.pk),antes)

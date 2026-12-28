from uuid import uuid4
from django.test import TestCase,Client
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.urls import reverse
from . import models as m
from .tests_saldos_pedido import Cenario,sp
from .services.vendas import criar_ou_atualizar_venda
from .piloto_relatorio import resumo
from .piloto import registrar
from .fixtures_testes_comerciais import acao


class Conferencia(Cenario,TestCase):
    def pacote(self,ev):
        return dict(id=str(uuid4()),versao=2,inicio=timezone.now().isoformat(),cliente=self.c.pk,
                    usuario=self.u.pk,canal='Balcão',acoes=ev)

    def consulta(self,**kwargs):
        return resumo(dict(inicio=sp.hoje(),fim=sp.hoje(),**kwargs))

    def montar(self,tipo='A prazo',aceita=4):
        x,y=[self.item(k,1,100).produto for k in ('Base','Oferta')]
        o='Sugestões'
        pacote=self.pacote([acao('Consulta',origem=o,base=[dict(produto=x.pk,qtd='1',preco='10',unidade='UN')]),
            acao('Lista',origem=o,elegiveis=[y.pk],jaIncluidos=[x.pk]),
            acao('Aceitou',produto=y.pk,qtd=str(aceita),preco='10',unidade='UN',origem=o)])
        d=dict(cliente_id=self.c.pk,data_venda=str(sp.hoje()),tipo_pagamento=tipo,
            data_vencimento=str(sp.hoje()+timezone.timedelta(days=10)),operador=self.u.username,piloto=pacote,
            itens=[dict(produto_id=p.pk,produto_nome=p.nome,unidade='UN',quantidade=q,preco_unitario='10') for p,q in [(x,'1'),(y,'4')]])
        v=criar_ou_atualizar_venda(usuario=self.u,dados=d).venda
        d.pop('piloto')
        d['venda_id']=v.pk
        for item in d['itens']:
            item['item_id']=v.itens.get(produto_id=item['produto_id']).pk
        return d,v

    def conferir(self,total,oferta):
        g=self.consulta()['geral']
        self.assertEqual((g['faturado'],g['faturado_ferramentas']),(total,oferta))
        self.assertEqual(m.Atendimento.objects.count(),1)
        return g

    def test_edicao_remocao(self):
        d,v=self.montar()
        self.conferir(50,40)
        d['itens'][1]['preco_unitario']='8'
        criar_ou_atualizar_venda(usuario=self.u,dados=d)
        self.conferir(42,32)
        d['itens'][1]['quantidade']='2'
        criar_ou_atualizar_venda(usuario=self.u,dados=d)
        self.assertEqual(self.conferir(26,16)['parciais'],1)
        d['itens'].pop()
        criar_ou_atualizar_venda(usuario=self.u,dados=d)
        self.assertEqual(self.conferir(10,0)['vendidos'],0)
        self.assertEqual(m.ItemVendaRemovido.objects.filter(venda=v).count(),1)

    def test_cancelar(self):
        d,v=self.montar('Dinheiro')
        self.conferir(50,40)
        self.client.post(reverse('estoque:venda_cancelar',args=[v.pk]),dict(
            motivo_padrao='Cliente desistiu da compra',confirmacao_cancelamento='CANCELAR',ciencia_cancelamento='1'))
        v.refresh_from_db()
        self.assertTrue(v.cancelada)
        self.assertEqual(self.conferir(0,0)['canceladas'],1)
        from .views import _movimentos_venda_a_vista_integralmente_estornados
        self.assertTrue(_movimentos_venda_a_vista_integralmente_estornados(v))

    def test_sem_rateio(self):
        d,v=self.montar()
        m.Venda.objects.filter(pk=v.pk).update(total=45)
        g=self.conferir(45,0)
        self.assertEqual(g['faturado','A conferir'],45)
        self.assertTrue(g['incompletos'])
        self.assertEqual(g['bases'],0)
        self.assertEqual(self.consulta(produto='Oferta')['geral']['faturado'],0)

    def test_mista_sem_prova(self):
        d,v=self.montar(aceita=2)
        self.conferir(50,20)
        d['itens'][1]['quantidade']='3'
        criar_ou_atualizar_venda(usuario=self.u,dados=d)
        self.assertEqual(self.conferir(40,0)['faturado','A conferir'],30)
        m.ItemVenda.objects.filter(pk=d['itens'][1]['item_id']).update(unidade='CX')
        self.assertTrue(self.conferir(40,0)['incompletos'])

    def test_unidade_convertida(self):
        i=self.item('Caixa',20,100,'UN',10)
        o='Sugestões'
        registrar(self.u,self.pacote([acao('Consulta',origem=o,base=[]),
            acao('Lista',origem=o,elegiveis=[i.produto_id],jaIncluidos=[]),
            acao('Aceitou',origem=o,produto=i.produto_id,qtd='20',unidade='UN',preco='10')]),documento=self.p)
        i.unidade='CX'
        self.vender((i,1))
        a=self.consulta()['registros'][0]
        self.assertEqual(a.demandas[0]['faturada'],10)
        self.assertEqual(a.demandas[0]['pendente'],10)
        self.assertEqual(a.valores['parciais'],1)
        self.assertEqual(a.valores['faturado'],10)

    def test_dez(self):
        i=self.item('Parcial',10,100)
        registrar(self.u,self.pacote([]),documento=self.p)
        def conferir(q,p,l):
            r=self.consulta()
            self.assertEqual(len(r['registros']),1)
            linha,=r['registros'][0].demandas
            self.assertEqual((linha['faturada'],linha['pendente'],linha['perdida']),(q,p,l))
            self.assertEqual(r['geral']['faturado'],10*q)
        self.vender((i,4))
        conferir(4,6,0)
        self.vender((i,3))
        conferir(7,3,0)
        self.post(acao='encerrar',item=i.pk,motivo='Desistência',confirmar='sim',perda_comercial='sim')
        conferir(7,0,3)
        self.assertEqual(self.consulta()['total'],30)

    def test_recusa_substituicao(self):
        i=self.item('Teste',1,10)
        p=self.pacote([acao('Substituição recusada',produto=i.produto_id,qtd='2',preco='10',unidade='UN',motivo='Falta de estoque'),acao('Sem pedido',motivo='Mercadoria em falta')])
        for _ in range(2):
            self.assertEqual(self.client.post('/atendimento/sincronizar/',p,content_type='application/json').status_code,200)
        self.assertIsNone(self.consulta()['total'])
        self.assertEqual(len(self.consulta()['perdas']),1)

    def test_acesso(self):
        url='/relatorios/atendimentos/'
        c=Client(enforce_csrf_checks=True)
        self.assertEqual(c.get(url).status_code,302)
        for staff in (False,True):
            c.force_login(get_user_model().objects.create_user('op'+str(staff),is_staff=staff))
            self.assertEqual(c.get(url+'?pessoa=Lincoln').status_code,403)
        c.force_login(self.u)
        r=c.get(url)
        self.assertIn('private',r['Cache-Control'])
        self.assertIn('no-store',r['Cache-Control'])
        self.assertEqual(c.post('/atendimento/sincronizar/',{},content_type='application/json').status_code,403)

    def test_demandas_com_fecho_e_reenvio(self):
        produto=self.item('Original',1,10).produto
        alt=self.item('Alternativo',1,10).produto
        for tipo in ['Procura','Substituição','Perda confirmada']:
            ev=acao(tipo,produto=produto.pk,motivo='Falta de estoque',qtd='2',unidade='UN',preco='10')
            if tipo=='Substituição':
                ev.update(substituto=alt.pk,substitutoNome=alt.nome)
            pacote=self.pacote([ev,acao('Sem pedido',motivo='Mercadoria em falta')])
            for _ in range(2):
                self.assertEqual(self.client.post('/atendimento/sincronizar/',pacote,content_type='application/json').status_code,200)
            r=self.consulta()
            self.assertEqual(r['total'],20 if tipo=='Perda confirmada' else None)
            self.assertEqual(r['geral']['faturado'],0)
        self.assertEqual(len(r['perdas']),3)

    def test_estorno_pagamento_sem_cancelar_venda(self):
        dados,v=self.montar('Dinheiro')
        self.conferir(50,40)
        dados['tipo_pagamento']='A prazo'
        criar_ou_atualizar_venda(usuario=self.u,dados=dados)
        v.refresh_from_db()
        self.assertFalse(v.cancelada)
        self.assertEqual(m.ContaReceber.objects.get(venda=v).valor_original,50)
        self.conferir(50,40)

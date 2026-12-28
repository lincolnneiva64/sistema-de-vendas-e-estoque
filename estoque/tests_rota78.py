from uuid import uuid4
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from .fixtures_testes_comerciais import acao
from .tests_saldos_pedido import Cenario, sp, m, D, criar_ou_atualizar_venda
from .piloto import registrar
from .piloto_relatorio import resumo
from .efetividade import FERRAMENTAS


class Rota(Cenario,TestCase):
    def pacote(self,ev):
        return dict(id=str(uuid4()),versao=2,cliente=self.c.pk,usuario=self.u.pk,
                    inicio=timezone.now().isoformat(),canal='Presencial',acoes=ev)

    def consulta(self,**f):
        return resumo(dict(inicio=sp.hoje(),fim=sp.hoje(),**f))

    def oferta(self,i,o,n=1,preco=10,acao_final='Aceitou'):
        return [acao('Consulta',origem=o,base=[]),acao('Lista',origem=o,elegiveis=[i.produto_id],jaIncluidos=[]),
                acao(acao_final,origem=o,produto=i.produto_id,qtd=str(n),preco=str(preco),unidade='UN')]

    def test_rota(self):
        deposito=get_user_model().objects.create_superuser('Deposito')
        vendedor=self.u
        for n in range(1,11):
            self.c=m.Cliente.objects.create(nome=f'Rota {n:02}',vende_a_prazo=True)
            ev=[]
            pares=[]
            if n in (1,2,3,8,9,10):
                self.p=m.Pedido.objects.create(cliente=self.c,data_pedido=sp.hoje())
                for j in range({2:2,3:3}.get(n,1)):
                    i=self.item(f'Produto {n}-{j}',10 if n==9 else 1,100)
                    if n==3 or n==2 and j==1 or n==9:
                        ev+=self.oferta(i,FERRAMENTAS[j if n==3 else 0],10 if n==9 else 1)
                    pares.append((i,4 if n==9 else 1))
            if n in (6,7,8):
                produto=m.Produto.objects.create(nome='Falta '+str(n),quantidade=0,preco_compra=1,
                    preco_vista=10,preco_prazo=11,unidade_compra='UN',unidade_venda_1='UN')
                falta=m.ItemPedido(produto=produto)
                if n==6:ev+=self.oferta(falta,FERRAMENTAS[0],acao_final='Recusou')
                else:
                    ev.append(acao('Substituição' if n==8 else 'Procura',produto=falta.produto_id,
                        qtd='1',preco='10',unidade='UN',motivo='Falta de estoque',
                        **({'substituto':i.produto_id} if n==8 else {})))
                    if n==7:ev.append(acao('Perda confirmada',produto=falta.produto_id,qtd='1',preco='10',unidade='UN',motivo='Falta de estoque'))
            if n==10:
                ev.append(acao('Início'))
                pacote=self.pacote(ev)
                registrar(vendedor,pacote,rua=True)
                ev.append(acao('Retomada'))
            else:pacote=self.pacote(ev)
            if not pares:ev.append(acao('Sem pedido',motivo={4:'Cliente abastecido',5:'Estabelecimento fechado',6:'Outro motivo',7:'Mercadoria em falta'}[n]))
            visita=registrar(vendedor,pacote,documento=self.p if pares else None,rua=True)
            if pares:
                self.u=deposito if n==10 else vendedor
                self.vender(*pares)
                self.u=vendedor
            r=self.consulta(visita=visita.pk)
            g=r['geral']
            esperado=[10,20,30,0,0,0,0,10,40,10][n-1]
            ferramenta={2:10,3:30,9:40}.get(n,0)
            self.assertEqual((g['faturado'],g['faturado_ferramentas'],g['visitas'],g['pedidos'],g['notas']),
                             (esperado,ferramenta,int(n!=5),int(bool(pares)),int(bool(pares))))
            self.assertEqual(g['margem'],D(esperado)*D('.9'))
            print('ROTA',n,visita.resultado,g['faturado'],g['faturado_ferramentas'],g['margem'],g['aceitacao'],g['pendente'],r['total'],r['registros'][0].conferencias)
        self.assertEqual(r['registros'][0].conferencias[0][1],'Deposito')
        registrar(vendedor,self.pacote([acao('Início')]),rua=True)
        registrar(vendedor,self.pacote([acao('Sem pedido',motivo='Cancelar atendimento')]),rua=True)
        r=self.consulta()
        g=r['geral']
        self.assertEqual([g[k] for k in ('clientes','visitas','pedidos','notas','faturado','faturado_espontaneo','faturado_ferramentas','margem','pendente','trabalhados','aceitos','vendidos','aceitacao','faturado_participacao')],
                         [9,9,6,6,120,40,80,108,60,6,5,5,'83,33%','66,67%'])
        self.assertEqual((r['total'],r['indicadores']['Sem contato'],r['indicadores']['Recusas'],len(r['outros'])),(10,1,1,2))
        self.assertEqual([t['aberturas'] for t in g['por_ferramenta']],[4,1,1])
        self.assertEqual(self.consulta(painel=True)['geral']['faturado_ferramentas'],80)

    def test_preco(self):
        i=self.item('Skol 269 ml',10,100)
        extra=self.item('Posterior',1,100)
        dados=dict(cliente_id=self.c.pk,data_venda=str(sp.hoje()),tipo_pagamento='A prazo',operador='Caixa',
            data_vencimento=str(sp.hoje()+timezone.timedelta(days=8)),piloto=self.pacote(self.oferta(i,'Sugestões',10,45)),
            itens=[dict(produto_id=i.produto_id,produto_nome=i.produto.nome,unidade='UN',quantidade='10',preco_unitario='43')])
        v=criar_ou_atualizar_venda(usuario=self.u,dados=dados).venda
        dados.pop('piloto')
        dados.update(venda_id=v.pk,operador='Revisora')
        dados['itens'][0]['item_id']=v.itens.get().pk
        a=m.Atendimento.objects.get()
        for qt,preco,total in [(10,43,430),(8,43,344),(8,46,368)]:
            if qt!=10:
                dados['itens'][0].update(quantidade=str(qt),preco_unitario=str(preco))
                criar_ou_atualizar_venda(usuario=self.u,dados=dados)
            for filtro in ({},{'produto':'Skol'},{'conta':self.c.pk},{'pessoa':self.u.username}):
                g=self.consulta(**filtro)['geral']
                self.assertEqual((g['faturado'],g['faturado_ferramentas'],g['margem']),(total,total,total-qt))
            self.assertEqual(self.consulta(painel=True)['geral']['faturado_ferramentas'],total)
            self.assertIsNone(self.consulta()['total'])
        dados['itens'].append(dict(produto_id=extra.produto_id,produto_nome=extra.produto.nome,unidade='UN',quantidade='1',preco_unitario='10'))
        criar_ou_atualizar_venda(usuario=self.u,dados=dados)
        g=self.consulta()['geral']
        self.assertEqual((g['faturado'],g['faturado_ferramentas'],g['margem'],g['faturado','A conferir']),(378,368,369,10))
        r=self.client.get('/relatorios/atendimentos/',{'visita':a.pk})
        for texto in ('Caixa','Revisora','Preço ofertado','45,00','46,00','Posterior'):
            self.assertContains(r,texto)

    def test_edicoes_pedido(self):
        for inicial in (10,6):
            self.p=m.Pedido.objects.create(cliente=self.c,data_pedido=sp.hoje())
            i=self.item('Pedido '+str(inicial),10,100)
            a=registrar(self.u,self.pacote(self.oferta(i,'Sugestões',10)),documento=self.p)
            v=self.vender((i,inicial))
            self.vender((i,inicial-2),venda=v)
            r=self.consulta(visita=a.pk)
            g=r['geral']
            print('EDITADO',inicial,g['faturado'],g['faturado_ferramentas'],g['pendente'],r['total'],r['registros'][0].demandas)
            self.assertEqual((g['faturado'],g['faturado_ferramentas'],g['pendente'],r['total']),((inicial-2)*10,(inicial-2)*10,(12-inicial)*10,None))

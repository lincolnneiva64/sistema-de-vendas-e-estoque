"""Apresentações autorizadas: consultas e gravações só no banco isolado."""
from decimal import Decimal
from unittest.mock import patch
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .tests_produtos_destaque import ProdutosDestaqueTests,produto,motor


class ApresentacoesOportunidadesTests(ProdutosDestaqueTests):
    def test_apresentacoes_precos_efetivos_saldos_principal_e_historico(self):
        casos=[]
        for base,sec,fator in [('MIL','CT',10),('CX','UN',12),('FD','UN',30),
                               ('FD','KG',30),('PCT','UN',6)]:
            p=produto('Conversao '+base+'/'+sec,unidade_compra=base,unidade_venda_1=base,
                unidade_venda_2=sec,fator_conversao=fator,vende_fracionado=True,
                quantidade=5,preco_vista=50,preco_prazo=60,
                preco_vista_fracionado=7,preco_prazo_fracionado=8)
            casos.append((p,base,sec,fator))
        fracao=produto('Fracao principal',unidade_compra='MIL',quantidade=Decimal('.2'),
            unidade_venda_2='CT',fator_conversao=10,vende_fracionado=True,
            preco_vista_fracionado=7,preco_prazo_fracionado=8)
        fechado=produto('Somente fechado',unidade_compra='CX',unidade_venda_2='UN',
            fator_conversao=12,vende_fracionado=False)
        for contexto in ('venda','pedido'):
            for cond,preco,menor in [('vista','50','7'),('prazo','60','8')]:
                rows={r['produto_id']:r for r in self.oportunidades(contexto=contexto,condicao=cond)}
                for p,base,sec,fator in casos:
                    row=rows[p.pk];self.assertEqual(row['unidade'],base)
                    self.assertEqual(Decimal(row['quantidade']),1)
                    ops={a['unidade']:a for a in row['apresentacoes']}
                    self.assertEqual(set(ops),{base,sec})
                    self.assertEqual(Decimal(ops[base]['preco_valor']),Decimal(preco))
                    self.assertEqual(Decimal(ops[sec]['preco_valor']),Decimal(menor))
                    self.assertEqual(Decimal(ops[sec]['estoque']),5*fator)
                    self.assertNotEqual(Decimal(preco)/fator,Decimal(menor))
                self.assertEqual(rows[fracao.pk]['unidade'],'MIL')
                self.assertEqual(Decimal(rows[fracao.pk]['quantidade']),Decimal('.2'))
                self.assertEqual(len(rows[fechado.pk]['apresentacoes']),1)
        # Habitual mantém a apresentação e a quantidade da compra, com as alternativas comerciais válidas.
        self.nota([(casos[0][0],'CT')])
        habitual={r['produto_id']:r for r in motor.recomendar_produtos_cliente(self.cli.pk)}
        self.assertEqual(habitual[casos[0][0].pk]['unidade'],'CT')
        self.assertEqual({op['unidade']:op['preco_valor'] for op in habitual[casos[0][0].pk]['apresentacoes']},
                         {'MIL':'50.00','CT':'7.00'})
        self.assertNotIn(casos[0][0].pk,{r['produto_id'] for r in self.oportunidades()})

    def test_estoque_fisico_reutilizado_e_consultas_nao_crescem_por_apresentacao(self):
        p=produto('Fisico',unidade_compra='FD',unidade_venda_1='FD',unidade_venda_2='KG',
            fator_conversao=30,vende_fracionado=True,quantidade=Decimal('1.467'),
            preco_vista_fracionado=7,preco_prazo_fracionado=8)
        from types import SimpleNamespace
        perfil=SimpleNamespace(unidade='KG',saldo=44)
        with patch.object(motor,'_perfis_fisicos',return_value={p.pk:perfil}):
            row=next(r for r in self.oportunidades() if r['produto_id']==p.pk)
        self.assertEqual(Decimal(next(a for a in row['apresentacoes'] if a['unidade']=='KG')['estoque']),44)
        motor.oportunidades_produtos_cliente(self.cli.pk,completo=True)
        with CaptureQueriesContext(connection) as q:self.oportunidades()
        antes=len(q)
        for n in range(12):
            produto('Escala '+str(n),unidade_compra='CX',unidade_venda_2='UN',fator_conversao=12,
                vende_fracionado=True,preco_vista_fracionado=2,preco_prazo_fracionado=3)
        with CaptureQueriesContext(connection) as q:self.oportunidades()
        self.assertEqual(antes,len(q))

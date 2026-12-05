"""Destinos idempotentes sem repetir estoque/financeiro; PostgreSQL descartável."""
import copy
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.db import connection,close_old_connections
from django.test import TestCase,TransactionTestCase,Client
from django.urls import reverse

from .tests_decisoes_precos_compra import DecisoesFixture
from .models import (Compra, ContaPagar, ListaCompraFornecedor, MovimentoFinanceiro)
from inventario.models import MovimentoObservado


class ReenvioFinalizacaoCompraTests(DecisoesFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(connection.vendor,'postgresql')
        self.assertEqual(connection.settings_dict['HOST'],'127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'],'inventario_fixture')

    def vincular_lista(self):
        lista=ListaCompraFornecedor.objects.create(fornecedor=self.fornecedor,
            data_lista=date(2026,10,29),data_inicio_periodo=date(2026,10,1),data_fim_periodo=date(2026,10,29))
        self.compra.lista_fornecedor=lista
        self.compra.save(update_fields=['lista_fornecedor'])

    def estado(self):
        self.compra.refresh_from_db();self.produto.refresh_from_db()
        return (list(Compra.objects.filter(pk=self.compra.pk).values()),
                list(self.compra.itens.order_by('pk').values()),
                list(MovimentoFinanceiro.objects.filter(compra=self.compra).order_by('pk').values()),
                list(ContaPagar.objects.filter(compra=self.compra).order_by('pk').values()),
                list(MovimentoObservado.objects.filter(origem='compra',referencia=f'Compra #{self.compra.pk}').order_by('pk').values()),
                self.produto.quantidade,self.produto.preco_compra,self.produto.preco_vista,self.produto.preco_prazo)

    def executar(self, prazo, revisao, vinculada, endpoint):
        if vinculada:self.vincular_lista()
        self.compra.tipo_pagamento='aprazo' if prazo else 'avista'
        self.compra.data_vencimento=date(2026,11,29) if prazo else None
        self.compra.save(update_fields=['tipo_pagamento','data_vencimento'])
        dados=self.payload(tipo_pagamento=self.compra.tipo_pagamento,
            data_vencimento='2026-11-29' if prazo else '')
        if revisao=='concluida':dados=self.decisao(payload=dados)
        elif revisao=='adiada':dados.update(previa_decisao_precos=self.previa(dados),decisao_precos_compra='adiar')
        else:dados.update({'preco_unitario[]':['36'],'origem_banco':'540'})
        stale=copy.copy(self.compra)
        r=self.client.post(reverse('estoque:'+endpoint,args=[self.compra.pk]),dados,HTTP_X_COMPRA_DECISAO='1')
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()['redirect'],reverse('estoque:compras_lista'))
        self.compra.refresh_from_db();self.produto.refresh_from_db()
        self.assertEqual(self.compra.status,Compra.STATUS_FINALIZADA)
        self.assertTrue(self.compra.estoque_entrada_realizada)
        self.assertEqual(self.produto.quantidade,Decimal('25'))
        self.assertEqual(self.produto.preco_vista,Decimal('45'))
        self.assertEqual(self.produto.preco_prazo,Decimal('46'))
        self.assertEqual(self.compra.revisao_precos_pendente,revisao=='adiada')
        self.assertEqual(MovimentoFinanceiro.objects.filter(compra=self.compra).count(),int(not prazo))
        self.assertEqual(ContaPagar.objects.filter(compra=self.compra).count(),int(prazo))
        self.assertEqual(MovimentoObservado.objects.filter(origem='compra',referencia=f'Compra #{self.compra.pk}').count(),1)
        antes=self.estado()
        destino=reverse('estoque:compras_lista') if vinculada else reverse('estoque:compras_detalhe',args=[self.compra.pk])
        for nome in ('compra_editar','compra_finalizar'):
            url=reverse('estoque:'+nome,args=[self.compra.pk])
            # Reenvio comum e requisição que só percebe a finalização após o lock.
            for concorrente in (False,True):
                with self.subTest(endpoint=nome,concorrente=concorrente):
                    if concorrente:
                        with patch('estoque.views.get_object_or_404',return_value=copy.copy(stale)):
                            r=self.client.post(url,dados,HTTP_X_COMPRA_DECISAO='1')
                    else:r=self.client.post(url,dados,HTTP_X_COMPRA_DECISAO='1')
                    self.assertEqual(r.status_code,200,r.content)
                    self.assertEqual(r.json(),{'ok':True,'redirect':destino})
                    self.assertEqual(self.estado(),antes)
            r=self.client.post(url,dados)
            self.assertRedirects(r,destino,fetch_redirect_response=False)
            self.assertEqual(self.estado(),antes)

    def test_compra_cancelada_nao_redireciona_como_finalizada(self):
        self.vincular_lista()
        self.compra.status=Compra.STATUS_CANCELADA
        self.compra.save(update_fields=['status'])
        antes=self.estado()
        for nome in ('compra_editar','compra_finalizar'):
            r=self.client.post(reverse('estoque:'+nome,args=[self.compra.pk]),self.payload(),HTTP_X_COMPRA_DECISAO='1')
            self.assertEqual(r.json()['redirect'],reverse('estoque:compras_detalhe',args=[self.compra.pk]))
            self.assertEqual(self.estado(),antes)


def caso(prazo,revisao,vinculada,endpoint):
    def testar(self):self.executar(prazo,revisao,vinculada,endpoint)
    return testar


for prazo in (False,True):
    for revisao in ('concluida','adiada','dispensada'):
        for vinculada in (False,True):
            for endpoint in ('compra_editar','compra_finalizar'):
                nome='test_%s_%s_%s_%s'%('prazo' if prazo else 'vista',revisao,'lista' if vinculada else 'direta',endpoint)
                setattr(ReenvioFinalizacaoCompraTests,nome,caso(prazo,revisao,vinculada,endpoint))


class ReenvioListaConcorrenciaTests(DecisoesFixture,TransactionTestCase):
    def conferir(self,prazo):
        self.assertEqual(connection.vendor,'postgresql')
        self.assertEqual(connection.settings_dict['USER'],'inventario_fixture')
        ReenvioFinalizacaoCompraTests.vincular_lista(self)
        if prazo:
            self.compra.tipo_pagamento='aprazo';self.compra.data_vencimento=date(2026,11,29)
            self.compra.save(update_fields=['tipo_pagamento','data_vencimento'])
        dados=self.decisao(payload=self.payload(tipo_pagamento='aprazo' if prazo else 'avista',
                                                data_vencimento='2026-11-29' if prazo else ''))
        clientes=[Client(),Client()]
        for cliente in clientes:cliente.force_login(self.usuario)
        barreira=Barrier(2)
        def enviar(par):
            cliente,nome=par
            close_old_connections()
            try:
                barreira.wait(timeout=15)
                r=cliente.post(reverse('estoque:'+nome,args=[self.compra.pk]),dados,HTTP_X_COMPRA_DECISAO='1')
                return r.status_code,r.json()
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            respostas=list(pool.map(enviar,zip(clientes,('compra_editar','compra_finalizar'))))
        self.assertEqual(respostas,[(200,{'ok':True,'redirect':reverse('estoque:compras_lista')})]*2)
        self.compra.refresh_from_db();self.produto.refresh_from_db()
        self.assertEqual(self.compra.status,Compra.STATUS_FINALIZADA)
        self.assertEqual(self.produto.quantidade,Decimal('25'))
        self.assertEqual(MovimentoFinanceiro.objects.filter(compra=self.compra).count(),int(not prazo))
        self.assertEqual(ContaPagar.objects.filter(compra=self.compra).count(),int(prazo))
        self.assertEqual(MovimentoObservado.objects.filter(origem='compra',referencia=f'Compra #{self.compra.pk}').count(),1)

    def test_duas_telas_concorrentes_lista_a_vista(self):self.conferir(False)

    def test_duas_telas_concorrentes_lista_a_prazo(self):self.conferir(True)

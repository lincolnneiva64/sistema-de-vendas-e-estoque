"""Cancelamentos e descartes com dados inteiramente fictícios."""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Compra, ItemCompra, ContaPagar, MovimentoFinanceiro
from .tests_coleta_lista_mobile import ColetaFixture
from .views import (_compra_existente_lista_fornecedor, _itens_revisao_precos_posterior,
                    _finalizar_compra_com_financeiro, _criar_contas_pagar_compra)
from .services.compras_origem_consulta import anotar_compras_listas_desktop


class ComprasCanceladasTests(ColetaFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.compra = Compra.objects.create(data_compra=timezone.localdate(),
            fornecedor=self.fornecedor, lista_fornecedor=self.lista, status='rascunho',
            total=35.35, observacao=f'Gerada a partir da Lista de Compras #{self.lista.pk}')
        self.item = ItemCompra.objects.create(compra=self.compra, produto=self.produtos[0],
            quantidade=1, preco_unitario=10.05, valor_total=10.05, unidade='CX',
            preco_compra_anterior=9)
        self.editar = reverse('estoque:compra_editar', args=[self.compra.pk])
        self.detalhe = reverse('estoque:compras_detalhe', args=[self.compra.pk])
        self.descartar = reverse('estoque:compras_lista_fornecedor_descartar_compra', args=[self.lista.pk])
        self.gerar = reverse('estoque:compras_lista_fornecedor_gerar_compra', args=[self.lista.pk])

    def cancelar(self, **extra):
        Compra.objects.filter(pk=self.compra.pk).update(status='cancelada', cancelada=True,
            motivo_cancelamento='Compra rascunho descartada pela lista fictícia.', **extra)
        self.compra.refresh_from_db()

    def estado(self):
        return (list(Compra.objects.values()), list(ItemCompra.objects.values()),
                list(ContaPagar.objects.values()), list(MovimentoFinanceiro.objects.values()),
                list(type(self.produtos[0]).objects.values()))

    def test_consulta_normal_exclui_ambos_indicadores_e_historico_preserva(self):
        self.cancelar()
        outra = Compra.objects.create(data_compra=timezone.localdate(), status='finalizada', cancelada=True)
        terceira = Compra.objects.create(data_compra=timezone.localdate(), status='cancelada', cancelada=False)
        url = reverse('estoque:compras_lista')
        self.assertEqual(len(self.client.get(url).context['compras']), 0)
        response = self.client.get(url, {'historico': 'canceladas'})
        self.assertEqual({c.pk for c in response.context['compras']}, {self.compra.pk, outra.pk, terceira.pk})
        self.assertNotContains(response, 'Editar Compra #')
        self.assertNotContains(response, 'data-url="'+reverse('estoque:compra_excluir', args=[self.compra.pk])+'"')

    def test_detalhe_historico_sem_botoes_de_alteracao(self):
        self.cancelar()
        response = self.client.get(self.detalhe)
        self.assertContains(response, 'Rascunho descartado')
        self.assertNotContains(response, '>Editar compra</a>')
        self.assertNotContains(response, '>Correção antiga de itens</a>')

    def test_edicao_get_post_e_urls_antigas_bloqueadas_sem_efeitos(self):
        self.cancelar()
        antes = self.estado()
        response = self.client.get(self.editar, follow=True)
        self.assertContains(response, 'Rascunho descartado')
        self.assertNotContains(response, 'Compra finalizada deve ser editada')
        self.assertEqual(self.client.post(self.editar, {'acao_compra': 'salvar_rascunho'}).status_code, 409)
        for nome in ('compra_corrigir_itens', 'compra_corrigir_financeiro', 'compra_corrigir_origem_pagamento', 'compra_finalizar', 'compra_excluir'):
            self.client.post(reverse('estoque:'+nome, args=[self.compra.pk]))
        self.assertEqual(self.estado(), antes)

    def test_cancelada_com_status_finalizada_nao_abre_editor(self):
        Compra.objects.filter(pk=self.compra.pk).update(status='finalizada', cancelada=True)
        self.assertRedirects(self.client.get(self.editar), self.detalhe, fetch_redirect_response=False)

    def test_descarte_nao_bloqueia_lista_e_nao_duplica_nova_tentativa(self):
        antes = self.estado()[-1]
        response = self.client.post(self.descartar)
        self.compra.refresh_from_db()
        self.assertTrue(self.compra.encerrada)
        self.assertEqual(self.compra.situacao_historica, 'Rascunho descartado')
        self.assertIsNone(_compra_existente_lista_fornecedor(self.lista))
        self.assertIsNone(anotar_compras_listas_desktop([self.lista])[0].compra_gerada)
        self.assertContains(self.client.get(response.url), 'Agora voce pode gerar uma nova compra')
        self.assertEqual(self.client.post(self.gerar).status_code, 302)
        nova = _compra_existente_lista_fornecedor(self.lista)
        self.assertIsNotNone(nova)
        self.assertNotEqual(nova.pk, self.compra.pk)
        self.compra.refresh_from_db()
        self.assertIsNone(self.compra.lista_fornecedor_id)
        self.assertEqual(nova.lista_fornecedor_id, self.lista.pk)
        self.assertIn(f'Lista de Compras #{self.lista.pk}', self.compra.observacao)
        self.client.post(self.gerar)
        self.assertEqual(Compra.objects.count(), 2)
        self.assertEqual(self.estado()[-1], antes)
        self.assertFalse(ContaPagar.objects.exists())
        self.assertFalse(MovimentoFinanceiro.objects.exists())
        self.assertEqual(anotar_compras_listas_desktop([self.lista])[0].compra_gerada.pk, nova.pk)

    def test_descarte_preserva_compra_com_estoque_confirmado(self):
        Compra.objects.filter(pk=self.compra.pk).update(estoque_entrada_realizada=True)
        antes = self.estado()
        self.client.post(self.descartar)
        self.assertEqual(self.estado(), antes)

    def test_descarte_preserva_compra_com_conta_financeira(self):
        ContaPagar.objects.create(compra=self.compra, fornecedor=self.fornecedor,
            data_emissao=timezone.localdate(), data_vencimento=timezone.localdate(),
            valor_original=10, valor_em_aberto=10)
        antes = self.estado()
        self.client.post(self.descartar)
        self.assertEqual(self.estado(), antes)

    def test_canceladas_fora_revisoes_estoque_e_criacao_financeira(self):
        self.cancelar(revisao_precos_pendente=True)
        Compra.objects.filter(pk=self.compra.pk).update(status='finalizada')
        self.compra.refresh_from_db()
        self.assertFalse(_itens_revisao_precos_posterior().exists())
        antes = self.estado()
        for acao in (_finalizar_compra_com_financeiro, _criar_contas_pagar_compra):
            with self.assertRaisesMessage(ValueError, 'cancelad'):
                acao(self.compra)
        self.assertEqual(self.estado(), antes)

    def test_distingue_cancelamento_pos_finalizacao(self):
        self.cancelar(estoque_entrada_realizada_em=timezone.now())
        self.assertEqual(self.compra.situacao_historica, 'Compra cancelada após finalização')
        self.assertContains(self.client.get(self.detalhe), 'Compra cancelada após finalização')

    def test_cancelada_com_historico_financeiro_nao_gera_nova_pela_mesma_lista(self):
        self.cancelar(estoque_entrada_realizada_em=timezone.now())
        antes = self.estado()
        self.client.post(self.gerar)
        self.assertEqual(self.estado(), antes)

    def test_cancelada_nao_entra_na_fila_financeira_nem_aceita_baixa(self):
        self.cancelar()
        conta = ContaPagar.objects.create(compra=self.compra, fornecedor=self.fornecedor,
            data_emissao=timezone.localdate(), data_vencimento=timezone.localdate(), valor_original=10, valor_em_aberto=10)
        antes = self.estado()
        response = self.client.get(reverse('estoque:contas_pagar'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(conta.pk, [c.pk for c in response.context['contas']])
        response = self.client.post(reverse('estoque:conta_pagar_baixar', args=[conta.pk]), {'valor_pago': '10,00'})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.estado(), antes)

    def test_origem_nao_confunde_prefixos_de_numero_da_lista(self):
        self.cancelar()
        Compra.objects.create(data_compra=timezone.localdate(), status='rascunho',
            observacao=f'Gerada a partir da Lista de Compras #{self.lista.pk}0')
        self.assertIsNone(_compra_existente_lista_fornecedor(self.lista))

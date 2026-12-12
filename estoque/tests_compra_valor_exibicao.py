"""Valor cobrado versus mercadoria: somente compras fictícias em banco isolado."""
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from .models import Compra, ContaPagar, ListaCompraFornecedor
from .tests_edicao_compra import EdicaoFixture
from .tests_compra_pre_revisao import CompraPreRevisaoFixture


class ValorCompraConsultaTests(EdicaoFixture, TestCase):
    def conferir(self, valor):
        resposta = self.client.get(reverse('estoque:compras_lista'))
        compra = next(c for c in resposta.context['compras'] if c.pk == self.compra.pk)
        self.assertEqual(compra.total_lista, Decimal(valor))
        detalhe = self.client.get(reverse('estoque:compras_detalhe', args=[self.compra.pk]))
        self.assertEqual(detalhe.context['compra'].valor_cobrado_exibicao, Decimal(valor))

    def test_caso_355_valor_financeiro_e_produtos_permanecem_separados(self):
        self.compra.total = self.compra.valor_nota_boleto = Decimal('224.36')
        self.compra.total_produtos = self.item.valor_total = Decimal('224.40')
        self.compra.ajuste_total = Decimal('-.04')
        self.compra.save(); self.item.save()
        self.conta.valor_original = self.conta.valor_em_aberto = Decimal('224.36'); self.conta.save()
        self.conferir('224.36')
        self.compra.refresh_from_db(); self.item.refresh_from_db()
        self.assertEqual(self.item.valor_total, Decimal('224.40'))
        self.assertEqual(self.compra.total_produtos, Decimal('224.40'))
        self.assertEqual(self.compra.contas_pagar.get().valor_original, Decimal('224.36'))

    def test_edicao_de_boleto_unico_usa_plano_sem_mudar_itens(self):
        self.editar(('99.96',))

    def test_edicao_multiplos_boletos_preserva_valores_e_total_financeiro(self):
        self.editar(('49.97', '50.07'))

    def test_edicao_multiplos_boletos_da_lista_de_origem(self):
        self.compra.lista_fornecedor = ListaCompraFornecedor.objects.create(fornecedor=self.fornecedor,
            data_lista=self.compra.data_compra, data_inicio_periodo=self.compra.data_compra,
            data_fim_periodo=self.compra.data_compra)
        self.compra.save()
        self.editar(('49.98', '49.98'))

    def editar(self, valores):
        dados = self.payload(acao_compra='salvar_correcao_simples',
            compra_forma_cobranca_nota='boleto_unico' if len(valores) == 1 else 'varios_boletos',
            compra_quantidade_boletos=str(len(valores)),
            compra_valor_nota_boleto=str(sum(map(Decimal, valores))))
        for n, valor in enumerate(valores, 1):
            dados.update({f'compra_parcela_valor_{n}': valor,
                f'compra_parcela_vencimento_{n}': '2026-11-08',
                f'compra_conta_id_{n}': str(self.conta.pk) if n == 1 else ''})
        estoque = self.produto.quantidade
        itens = list(self.compra.itens.values())
        resposta = self.client.post(self.url, dados, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(resposta.status_code, 200, resposta.content)
        self.assertTrue(resposta.json()['sucesso'])
        self.conferir(sum(map(Decimal, valores)))
        origem = self.compra.lista_fornecedor if self.compra.lista_fornecedor_id else self.compra
        self.assertEqual(list(origem.parcelas_nota.order_by('numero').values_list('valor', flat=True)), list(map(Decimal, valores)))
        self.assertEqual(list(self.compra.contas_pagar.exclude(status=ContaPagar.STATUS_CANCELADA).order_by('numero_parcela').values_list('valor_original', flat=True)), list(map(Decimal, valores)))
        self.assertEqual(list(self.compra.itens.values()), itens)
        self.produto.refresh_from_db(); self.assertEqual(self.produto.quantidade, estoque)

    def test_plano_na_lista_de_origem_sem_consulta_por_compra(self):
        lista = ListaCompraFornecedor.objects.create(fornecedor=self.fornecedor,
            data_lista=self.compra.data_compra, data_inicio_periodo=self.compra.data_compra,
            data_fim_periodo=self.compra.data_compra, valor_nota_boleto=Decimal('99.96'))
        self.compra.lista_fornecedor = lista; self.compra.save()
        self.conferir('99.96')
        from .views import _valor_cobrado_compra
        compras = list(Compra.objects.select_related('lista_fornecedor'))
        with self.assertNumQueries(0):
            self.assertEqual(_valor_cobrado_compra(compras[0]), Decimal('99.96'))

    def test_prazo_legado_sem_plano_usa_total_nao_soma_de_itens(self):
        self.compra.total = Decimal('99.96'); self.compra.save()
        self.conferir('99.96')

    def test_avista_preserva_apresentacao_existente_e_ignora_plano_antigo(self):
        self.compra.tipo_pagamento = 'avista'
        self.compra.valor_nota_boleto = Decimal('99.96'); self.compra.save()
        self.conferir('100')


class ValorCompraCriacaoTests(CompraPreRevisaoFixture, TestCase):
    def criar(self, valores, direta=True):
        if direta:
            self.compra.lista_fornecedor = None; self.compra.save()
        total = sum(map(Decimal, valores))
        dados = self.payload(valor_cobrado=str(total), compra_valor_nota_boleto=str(total),
            compra_forma_cobranca_nota='boleto_unico' if len(valores) == 1 else 'varios_boletos',
            compra_quantidade_boletos=str(len(valores)))
        for n, valor in enumerate(valores, 1):
            dados[f'compra_parcela_valor_{n}'] = valor
        self.assertEqual(self.client.post(self.salvar_url, dados).status_code, 200)
        resposta = self.client.post(self.finalizar_url, {**dados, 'acao_compra': 'confirmar_financeiro'})
        self.assertEqual(resposta.status_code, 302, resposta.content)
        self.compra.refresh_from_db()
        self.assertEqual(self.compra.status, Compra.STATUS_FINALIZADA)
        self.assertEqual(self.compra.total_produtos, Decimal('90'))
        self.assertEqual(list(self.compra.contas_pagar.order_by('numero_parcela').values_list('valor_original', flat=True)), list(map(Decimal, valores)))
        pagina = self.client.get(reverse('estoque:compras_lista'))
        compra = next(c for c in pagina.context['compras'] if c.pk == self.compra.pk)
        self.assertEqual(compra.total_lista, total)
        self.assertEqual(self.compra.itens.get().preco_unitario, Decimal('10'))

    def test_criacao_boleto_unico_diferenca_negativa(self): self.criar(('89.96',))
    def test_criacao_boleto_unico_diferenca_positiva(self): self.criar(('90.04',))
    def test_criacao_boleto_unico_sem_diferenca(self): self.criar(('90.00',))
    def test_criacao_multiplos_diferenca_negativa(self): self.criar(('40.01', '49.95'))
    def test_criacao_multiplos_diferenca_positiva(self): self.criar(('40.01', '50.03'))
    def test_criacao_multiplos_sem_diferenca_por_lista(self): self.criar(('40.01', '49.99'), direta=False)

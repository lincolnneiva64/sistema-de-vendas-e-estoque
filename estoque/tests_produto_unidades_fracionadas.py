from django.test import TestCase
from django.urls import reverse

from .forms import ProdutoForm
from .models import Produto
from .tests_protecao_custos_cadastro import CadastroCustosTests


class UnidadesFracionadasTests(TestCase):
    setUp = CadastroCustosTests.setUp
    dados = CadastroCustosTests.dados
    mensagem = "A unidade fracionada deve ser diferente da unidade de compra."

    def test_cadastro_recusa_unidades_iguais_sem_gravar(self):
        response = self.client.post(reverse('estoque:cadastrar_produto'),
                                    self.dados(vende_fracionado='True', unidade_venda_2='PCT'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].errors['unidade_venda_2'], [self.mensagem])
        self.assertFalse(Produto.objects.exists())

    def test_edicao_recusa_sem_alterar_produto(self):
        form = ProdutoForm(self.dados(vende_fracionado='True'))
        self.assertTrue(form.is_valid(), form.errors)
        produto = form.save()
        antes = Produto.objects.values().get(pk=produto.pk)
        response = self.client.post(reverse('estoque:produto_editar', args=[produto.pk]),
                                    self.dados(vende_fracionado='True', unidade_venda_2='PCT'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].errors['unidade_venda_2'], [self.mensagem])
        self.assertEqual(Produto.objects.values().get(pk=produto.pk), antes)

    def test_unidades_diferentes_e_nao_fracionado_preservados(self):
        for fracionado, unidade in [('True', 'UN'), ('False', 'PCT')]:
            with self.subTest(fracionado=fracionado):
                form = ProdutoForm(self.dados(vende_fracionado=fracionado, unidade_venda_2=unidade))
                self.assertTrue(form.is_valid(), form.errors)
                produto = form.save()
                self.assertEqual(produto.unidade_venda_2, unidade if fracionado == 'True' else '')
                produto.delete()

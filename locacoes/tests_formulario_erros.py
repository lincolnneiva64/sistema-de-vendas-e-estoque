"""Reserva com endereço opcional e retorno acessível dos erros, com dados fictícios."""

from django.test import TestCase
from django.contrib.auth import get_user_model
from .apoio_testes_reserva import enviar
from django.urls import reverse

from .forms import LocacaoForm
from .models import ConfiguracaoLocacao, FaixaPrecoLocacao, Locacao, PagamentoLocacao
from . import tests as testes_existentes


class FormularioErrosTests(TestCase):
    dados_nova_locacao = testes_existentes.LocacoesUxPadraoTests.dados_nova_locacao

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser('teste_formulario'))
        config = ConfiguracaoLocacao.obter()
        config.total_mesas = 10
        config.total_cadeiras = 40
        config.save()
        self.faixa, _ = FaixaPrecoLocacao.objects.get_or_create(
            codigo=FaixaPrecoLocacao.CENTRO_PERTO,
            defaults={"nome": "Faixa fictícia", "preco_jogo_diaria": 8},
        )

    def salvar_endereco(self, endereco, esperado):
        resposta = enviar(self.client, reverse("locacoes:nova"), self.dados_nova_locacao(endereco_entrega=endereco))
        self.assertEqual(resposta.json()["estado"], "confirmada", resposta.json())
        locacao = Locacao.objects.get()
        self.assertEqual(locacao.endereco_entrega, esperado)
        self.assertEqual(PagamentoLocacao.objects.count(), 0)

    def test_endereco_vazio(self):
        self.salvar_endereco("", "")

    def test_endereco_so_espacos(self):
        self.salvar_endereco("   \n  ", "")

    def test_endereco_normalizado(self):
        self.salvar_endereco("  rua fictícia,   10 ", "Rua Fictícia, 10")

    def resposta_invalida(self, **campos):
        dados = self.dados_nova_locacao(endereco_entrega="", horario_entrega="", observacao="Não perder esta observação", **campos)
        resposta = enviar(self.client, reverse("locacoes:nova"), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Locacao.objects.exists())
        self.assertEqual(resposta.json()['estado'], 'recusada')
        self.assertIn("horario_entrega", resposta.json()['erros'])
        self.assertNotIn("endereco_entrega", resposta.json()['erros'])
        return resposta

    def test_obrigatorio_ausente_preserva_dados(self):
        self.resposta_invalida()

    def test_erros_dos_dois_formularios(self):
        resposta = self.resposta_invalida(jogos="-1")
        self.assertIn("jogos", resposta.json()["erros"])

    def test_endereco_continua_opcional(self):
        self.assertFalse(LocacaoForm().fields["endereco_entrega"].required)

    def test_sinal_sem_forma_de_pagamento_continua_bloqueado(self):
        dados = self.dados_nova_locacao(endereco_entrega="", sinal_valor="5.00", sinal_forma_pagamento="")
        resposta = enviar(self.client, reverse("locacoes:nova"), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertIn("sinal_forma_pagamento", resposta.json()["erros"])
        self.assertFalse(Locacao.objects.exists())
        self.assertFalse(PagamentoLocacao.objects.exists())
        self.assertEqual(resposta.json()["estado"], "recusada")

    def test_material_indisponivel_continua_bloqueado(self):
        dados = self.dados_nova_locacao(endereco_entrega="", jogos="100")
        resposta = enviar(self.client, reverse("locacoes:nova"), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()["estado"], "recusada")
        self.assertFalse(Locacao.objects.exists())
        self.assertFalse(PagamentoLocacao.objects.exists())

    def test_edicao_permite_remover_endereco(self):
        self.salvar_endereco("Rua fictícia", "Rua Fictícia")
        locacao = Locacao.objects.get()
        resposta = enviar(self.client, reverse("locacoes:editar", args=[locacao.pk]), self.dados_nova_locacao(endereco_entrega="   "))
        self.assertEqual(resposta.json()["estado"], "confirmada", resposta.json())
        locacao.refresh_from_db()
        self.assertEqual(locacao.endereco_entrega, "")

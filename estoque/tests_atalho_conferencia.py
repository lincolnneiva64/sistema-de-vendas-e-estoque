from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from inventario.models import Inventario
from inventario.tests import produto

from .models import Fornecedor, ProdutoFornecedor
from .services.avisos_fornecedores import _montar_aviso
from .views import _incluir_conferencias_fornecedores


class AtalhoConferenciaTests(TestCase):
    def setUp(self):
        self.gestor = get_user_model().objects.create_superuser("gestor", "", "teste")
        self.client.force_login(self.gestor)
        self.garcia = Fornecedor.objects.create(nome="Garcia Distribuidora")
        self.outro = Fornecedor.objects.create(nome="Outro fornecedor")
        ProdutoFornecedor.objects.create(produto=produto(), fornecedor=self.garcia)

    def avisos(self, incluir_futuros=False):
        hoje = date(2026, 12, 13)
        return [
            _montar_aviso(f, hoje + timedelta(days=dias), None, False, hoje)
            for f, dias in [(self.garcia, 0), (self.outro, 1), (self.outro, -1), (self.garcia, 4)]
            if (dias > 1) == incluir_futuros
        ]

    def test_paineis_uma_consulta_ultima_finalizacao_valida_em_belem(self):
        fim = datetime(2026, 12, 11, 1, tzinfo=timezone.utc)
        for chave, data, cancelada, ciclo in [
            (self.garcia.pk, fim - timedelta(days=1), None, 1),
            (str(self.garcia.pk), fim, None, 1),
            (str(self.garcia.pk), fim + timedelta(days=1), fim + timedelta(days=2), 1),
            (str(self.outro.pk), None, None, 1),
            (str(self.outro.pk), None, None, 2),
        ]:
            Inventario.objects.create(
                criado_por=self.gestor, criterio="fornecedor", filtro={"fornecedor_id": chave},
                finalizada_em=data, cancelada_em=cancelada, ciclo=ciclo,
            )
        with patch("estoque.views.obter_avisos_visitas_fornecedores", self.avisos):
            with CaptureQueriesContext(connection) as sql:
                html = self.client.get(reverse("estoque:vendas"), {"paineis_vendas": "1"}).json()["avisos"]
        self.assertEqual(sum('FROM "inventario_inventario"' in q["sql"] for q in sql), 1)
        self.assertEqual(html.count(">Conferir estoque</a>"), 4)
        self.assertEqual(html.count("<summary>Sem compra</summary>"), 4)
        self.assertEqual(html.count("Última conferência: <strong>10/12</strong>"), 2)
        self.assertEqual(html.count("Sem conferência anterior"), 2)
        for f in (self.garcia, self.outro):
            link = f'{reverse("inventario:lista")}?nova=1&amp;fornecedor={f.pk}#nova-conferencia'
            self.assertEqual(html.count(link), 2)

    def test_atalho_preenche_somente_fornecedor_elegivel_sem_criar(self):
        url = reverse("inventario:lista")
        resposta = self.client.get(url, {"nova": "1", "fornecedor": self.garcia.pk})
        self.assertContains(resposta, 'id="nova-conferencia" open')
        self.assertContains(resposta, 'value="fornecedor" selected')
        self.assertContains(resposta, f'value="{self.garcia.pk}" selected>Garcia Distribuidora')
        for params in ({"fornecedor": self.garcia.pk}, {"nova": 1, "fornecedor": self.outro.pk},
                       {"nova": 1, "fornecedor": "invalido"}):
            resposta = self.client.get(url, params)
            self.assertEqual(resposta.context["fornecedor_criacao"], "")
            self.assertEqual(resposta.context["criterio_criacao"], "categoria")
        self.assertFalse(Inventario.objects.exists())

    def test_sem_permissao_nao_expoe_atalho_ou_historico(self):
        usuario = get_user_model().objects.create_user("sem-inventario")
        avisos = self.avisos()
        _incluir_conferencias_fornecedores(usuario, avisos)
        for aviso in avisos:
            self.assertNotIn("pode_conferir_estoque", aviso)
            self.assertNotIn("ultima_conferencia", aviso)
        self.client.force_login(usuario)
        resposta = self.client.get(reverse("inventario:lista"), {"nova": 1, "fornecedor": self.garcia.pk})
        self.assertEqual(resposta.status_code, 403)

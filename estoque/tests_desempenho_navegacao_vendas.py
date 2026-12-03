"""Query budgets and behavior checks; run only on the disposable database."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import Cliente, Venda, EventoVenda
from . import views


class NavegacaoVendasTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('navegacao-admin', is_superuser=True, is_staff=True)
        self.client.force_login(self.user)
        self.cliente = Cliente.objects.create(nome='Cliente navegação')

    def venda(self, **kwargs):
        dados = dict(cliente=self.cliente, data_venda=date(2026, 11, 6), total=Decimal('12.50'), tipo_pagamento='À vista')
        dados.update(kwargs)
        return Venda.objects.create(**dados)

    def consulta(self, **params):
        return self.client.get(reverse('estoque:consultar_vendas'), dict(data_inicial='2026-11-06', data_final='2026-11-06', **params))

    def test_lista_cresce_sem_consultas_por_nota_e_sem_itens(self):
        self.venda()
        with CaptureQueriesContext(connection) as poucas:
            self.assertEqual(self.consulta().status_code, 200)
        for _ in range(20):
            self.venda()
        with CaptureQueriesContext(connection) as muitas:
            response = self.consulta()
        self.assertEqual(len(poucas), len(muitas))
        self.assertEqual(response.context['total_vendas'], 21)
        self.assertFalse(any('estoque_itemvenda' in q['sql'] for q in muitas))

    def test_selos_preservam_edicao_e_reenvios(self):
        v = self.venda()
        for tipo, canal in [('whatsapp_confirmado', 'whatsapp'), ('quantidade_item_alterada', 'sistema'),
                            ('whatsapp_confirmado', 'whatsapp'), ('item_adicionado_na_nota', 'sistema')]:
            EventoVenda.objects.create(venda=v, tipo_evento=tipo, canal=canal)
        esperado = views._status_whatsapp_consulta_venda(v)
        response = self.consulta()
        self.assertEqual(response.context['vendas'][0].whatsapp_status_selos, esperado)

    def test_totais_filtros_e_canceladas(self):
        self.venda()
        self.venda(total=Decimal('20.00'), tipo_pagamento='A prazo')
        cancelada = self.venda(total=Decimal('90.00'), cancelada=True)
        response = self.consulta()
        self.assertEqual(response.context['total_vendas_geral'], Decimal('32.50'))
        self.assertEqual(response.context['total_vendas_vista'], Decimal('12.50'))
        self.assertEqual(response.context['total_vendas_prazo'], Decimal('20.00'))
        self.assertEqual(self.consulta(numero=cancelada.pk).context['total_vendas'], 0)
        response = self.client.get(reverse('estoque:consultar_vendas_canceladas'), {'numero': cancelada.pk})
        self.assertEqual(response.context['total_vendas'], 1)
        self.assertEqual(self.consulta(cliente_id='invalido').context['total_vendas'], 0)

    def test_resumo_do_dia_preserva_classificacao_sem_carregar_notas(self):
        self.venda(tipo_pagamento=' À vista ')
        self.venda(tipo_pagamento=' A PRAZO ', total=Decimal('7.50'))
        self.venda(cancelada=True)
        with patch('estoque.views.timezone.localdate', return_value=date(2026, 11, 6)):
            with self.assertNumQueries(1):
                resumo = views._resumo_vendas_hoje()
        self.assertEqual(resumo, dict(vista=Decimal('12.50'), prazo=Decimal('7.50'), geral=Decimal('20.00'), quantidade=2))

    def test_abertura_nao_calcula_paineis_nem_recomendacoes(self):
        with patch('estoque.views._paineis_vendas') as paineis, patch('estoque.views.painel_operacional_rapido_locacoes') as locacoes, \
                patch('estoque.views._clientes_cobranca_acionaveis_vendas') as cobrancas, \
                patch('estoque.services.recomendacoes_clientes.recomendar_produtos_cliente') as recomendar:
            response = self.client.get(reverse('estoque:vendas'))
        self.assertEqual(response.status_code, 200)
        for servico in (paineis, locacoes, cobrancas, recomendar):
            servico.assert_not_called()
        self.assertContains(response, 'vendas-paineis.js')
        self.assertContains(response, 'id="produtoBusca"')
        self.assertContains(response, 'id="btnSugestoesProdutosVenda"')

    def test_fragmento_preserva_paineis_e_nao_carrega_catalogo(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('estoque:vendas'), {'paineis_vendas': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'].split(', '))
        self.assertIn('private', response['Cache-Control'].split(', '))
        dados = response.json()
        self.assertIn('btnVendasPendencias', dados['avisos'])
        self.assertIn('btnCobrancasVendas', dados['avisos'])
        self.assertIn('locacoesOperacionaisVendaPainel', dados['locacoes'])
        self.assertEqual(dados['actor'], str(self.user.pk))
        self.assertFalse(any('"estoque_produto"."preco_venda"' in q['sql'] for q in queries))
        self.assertNotIn('paineis_vendas=1', dados['locacoes'])

    def test_endpoint_continua_exigindo_permissoes_normais(self):
        self.client.logout()
        response = self.client.get(reverse('estoque:vendas'), {'paineis_vendas': '1'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('/entrar/', response.url)


from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from .tests_relatorios import PostgreSQLIsoladoTests
from . import tests_sugestoes_vendas as suporte


class PaineisVendasBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    nota = suporte.SugestoesVendasBrowserTests.nota
    setUp = suporte.SugestoesVendasBrowserTests.setUp
    abrir = suporte.SugestoesVendasBrowserTests.abrir
    lancar_manual = suporte.SugestoesVendasBrowserTests.lancar_manual

    def test_paineis_lentos_ou_indisponiveis_preservam_lancamento_desktop_mobile(self):
        import base64
        import tempfile
        from pathlib import Path
        from offline.browser_support import Chrome
        from django.conf import settings
        out = Path(__file__).resolve().parents[1] / 'artifacts/desempenho-vendas-20261203'
        out.mkdir(exist_ok=True)
        for width in (1366, 390):
            with tempfile.TemporaryDirectory(prefix='paineis-vendas-browser-') as profile:
                chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
                try:
                    tab = chrome.tab()
                    tab.call('Page.addScriptToEvaluateOnNewDocument', {'source': """
                        window.painelRequests=0;
                        const fetchOriginal=window.fetch;
                        window.fetch=function(url, ...rest) {
                            if (!String(url).includes('paineis_vendas=1')) return fetchOriginal.call(this,url,...rest);
                            window.painelRequests++;
                            return new Promise((resolve,reject)=>{
                                window.liberarPainel=()=>fetchOriginal(url,...rest).then(resolve,reject);
                                window.falharPainel=()=>reject(Error('Falha de rede simulada'));
                            });
                        };
                    """})
                    self.abrir(tab, width)
                    tab.wait('window.painelRequests===1')
                    self.lancar_manual(tab)
                    tab.wait("document.querySelectorAll('#tabelaProdutos tr').length>0")
                    antes = tab.evaluate("document.querySelector('#tabelaProdutos').innerHTML")
                    tab.evaluate('window.falharPainel()')
                    tab.wait("document.getElementById('vendasAvisosSecundarios').textContent.includes('Painéis indisponíveis')")
                    self.assertEqual(tab.evaluate("document.querySelector('#tabelaProdutos').innerHTML"), antes)
                    tab.evaluate("document.querySelector('#vendasAvisosSecundarios button').click()")
                    tab.wait('window.painelRequests===2')
                    tab.evaluate('window.liberarPainel()')
                    tab.wait("document.getElementById('vendasAvisosSecundarios').getAttribute('aria-busy')==='false' && !!document.getElementById('btnVendasPendencias')")
                    self.assertEqual(tab.evaluate("document.querySelector('#tabelaProdutos').innerHTML"), antes)
                    tab.evaluate("document.getElementById('btnVendasPendencias').click()")
                    self.assertFalse(tab.evaluate("document.getElementById('vendasPendenciasPainel').hidden"))
                    tab.evaluate("document.getElementById('btnFecharVendasPendencias').click(); document.getElementById('btnCobrancasVendas').click()")
                    self.assertFalse(tab.evaluate("document.getElementById('cobrancasVendasPainel').hidden"))
                    self.assertEqual(tab.evaluate('window.painelRequests'), 2)
                    self.assertEqual(tab.evaluate('window.errosJS'), [])
                    (out / f'paineis-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot', {'format':'png'})['data']))
                finally:
                    chrome.stop()

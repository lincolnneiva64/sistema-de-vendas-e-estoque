"""Navigation only; generation remains on the existing transactional services."""
import json
from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from .models import Compra, ContaPagar, MovimentoFinanceiro
from .tests_coleta_lista_mobile import ColetaFixture


class NavegacaoComprasTests(ColetaFixture, TestCase):
    def test_itens_gerados_ordenados_apenas_na_tela_preservam_identidade_e_valores(self):
        from .models import ItemCompra
        from .views import _linhas_item_compra
        # A ordem inserida é deliberadamente diferente da ordem alfabética.
        self.produtos[0].nome = 'Zebra'
        self.produtos[0].save(update_fields=['nome'])
        self.produtos[1].nome = 'Água'
        self.produtos[1].save(update_fields=['nome'])
        resposta = self.client.post(reverse('estoque:compras_lista_fornecedor_gerar_compra', args=[self.lista.pk]))
        compra = Compra.objects.get()
        antes = list(ItemCompra.objects.filter(compra=compra).order_by('pk').values())
        self.conferir_destino(resposta)
        tela = self.client.get(resposta.url)
        linhas = tela.context['item_linhas']
        self.assertEqual([l['produto_nome'] for l in linhas], ['Água', 'Zebra'])
        self.assertEqual({l['item_id']: l for l in linhas}, {l['item_id']: l for l in _linhas_item_compra(compra)})
        self.assertEqual(list(ItemCompra.objects.filter(compra=compra).order_by('pk').values()), antes)
        self.assertEqual(tela.context['lista_origem_compra'].pk, self.lista.pk)
        # Sem lista, mantém a ordem atual do lançamento manual.
        compra.lista_fornecedor = None
        compra.observacao = ''
        compra.save(update_fields=['lista_fornecedor', 'observacao'])
        tela_manual = self.client.get(resposta.url)
        self.assertEqual(tela_manual.context['item_linhas'], _linhas_item_compra(compra))

    def conferir_destino(self, response):
        compra = Compra.objects.get()
        self.assertRedirects(response, reverse('estoque:compra_editar', args=[compra.pk]) + '?continuar_itens=1', fetch_redirect_response=False)
        self.assertEqual(compra.status, Compra.STATUS_RASCUNHO)
        self.assertFalse(compra.estoque_entrada_realizada)
        self.assertEqual(ContaPagar.objects.count(), 0)
        self.assertEqual(MovimentoFinanceiro.objects.count(), 0)
        for produto in self.produtos:
            produto.refresh_from_db()
            self.assertEqual(produto.quantidade, 10)
        destino = self.client.get(response.url)
        self.assertTemplateUsed(destino, 'estoque/compras_nova.html')
        self.assertEqual(destino.context['compra'].pk, compra.pk)
        self.assertEqual(destino.context['lista_origem_compra'].pk, compra.lista_fornecedor_id)
        self.assertFalse(destino.context['finalizando'])
        self.assertEqual(len(destino.context['item_linhas']), compra.itens.count())
        self.assertContains(destino, f'Compra #{compra.pk} criada em rascunho a partir da Lista #{compra.lista_fornecedor_id}')
        compra.refresh_from_db()
        self.assertEqual(compra.status, Compra.STATUS_RASCUNHO)
        self.assertFalse(compra.estoque_entrada_realizada)

    def test_gerar_pelo_detalhe(self):
        response = self.client.post(reverse('estoque:compras_lista_fornecedor_gerar_compra', args=[self.lista.pk]))
        self.conferir_destino(response)

    def test_salvar_lista_existente_e_gerar(self):
        response = self.client.post(self.url, {'lista_payload': json.dumps(self.payload(mobile=False)), 'gerar_compra': '1'})
        self.conferir_destino(response)

    def test_salvar_lista_nova_e_gerar(self):
        response = self.client.post(reverse('estoque:compras_lista_fornecedor_gravar'), {
            'lista_payload': json.dumps(self.payload(mobile=False)), 'gerar_compra': '1'})
        self.conferir_destino(response)

    def test_erro_nao_redireciona_para_consulta_nem_gera_compra(self):
        with patch('estoque.views._criar_compra_rascunho_da_lista_fornecedor', side_effect=ValueError('Unidade inválida.')):
            response = self.client.post(reverse('estoque:compras_lista_fornecedor_gerar_compra', args=[self.lista.pk]))
        self.assertRedirects(response, reverse('estoque:compras_lista_fornecedor_detalhe', args=[self.lista.pk]), fetch_redirect_response=False)
        self.assertEqual(Compra.objects.count(), 0)
        self.assertContains(self.client.get(response.url), 'Unidade inválida.')

    def test_reenvio_nao_duplica_compra(self):
        url = reverse('estoque:compras_lista_fornecedor_gerar_compra', args=[self.lista.pk])
        self.client.post(url)
        response = self.client.post(url)
        self.assertEqual(Compra.objects.count(), 1)
        self.assertRedirects(response, reverse('estoque:compras_lista_fornecedor_detalhe', args=[self.lista.pk]), fetch_redirect_response=False)

    def test_atalho_usa_rota_existente(self):
        response = self.client.get(reverse('estoque:compras_lista'))
        html = response.content.decode()
        header = html.split('<header class="compras-lista-header">')[1].split('</header>')[0]
        self.assertIn(reverse('estoque:compras_listas_fornecedor'), header)
        self.assertLess(header.index('Listas por Fornecedor'), header.index('Nova compra'))


from django.contrib.staticfiles.testing import StaticLiveServerTestCase


class NavegacaoComprasBrowserTests(ColetaFixture, StaticLiveServerTestCase):
    def test_cabecalho_responsivo_e_destino_do_atalho(self):
        import base64
        import tempfile
        from pathlib import Path
        from offline.browser_support import Chrome
        from django.conf import settings
        out = Path(__file__).resolve().parents[1] / 'artifacts/navegacao-compras-20261203'
        out.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='compras-navegacao-') as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                for width in (1366, 390, 320):
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=width, height=950, deviceScaleFactor=1, mobile=width<700))
                    tab.call('Page.navigate', {'url': self.live_server_url + reverse('estoque:compras_lista')})
                    tab.wait("document.readyState==='complete' && !!document.querySelector('.compras-lista-actions')")
                    botoes = tab.evaluate("Array.from(document.querySelectorAll('.compras-lista-header .compras-lista-actions a')).map(a=>({texto:a.textContent.trim(),left:a.getBoundingClientRect().left,right:a.getBoundingClientRect().right,href:a.pathname}))")
                    self.assertEqual([b['texto'] for b in botoes], ['Listas por Fornecedor', 'Nova compra'])
                    self.assertTrue(all(b['left']>=0 and b['right']<=width for b in botoes), botoes)
                    self.assertEqual(botoes[0]['href'], reverse('estoque:compras_listas_fornecedor'))
                    (out/f'cabecalho-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot', {'format':'png'})['data']))
                tab.evaluate("document.querySelectorAll('.compras-lista-header .compras-lista-actions a')[0].click()")
                tab.wait('location.pathname===' + json.dumps(reverse('estoque:compras_listas_fornecedor')))
            finally:
                chrome.stop()

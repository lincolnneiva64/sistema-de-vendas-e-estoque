"""Cronologia e divergência restante; dados fictícios no PostgreSQL isolado."""
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from urllib.parse import urlsplit, parse_qs

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from estoque.models import Produto, Venda, Compra
from . import ajustes, services, temporalidade
from .models import AplicacaoAjuste, EventoInventario, ConfirmacaoContagem
from .tests import produto
from .tests_ajustes import AjustesFixture
from .tests_marco_fisico import Operacoes
from .conversao_fisica import representacao_fisica
from offline.browser_support import Chrome
from .tests_browser import CHROME


class CasoRetroativo(Operacoes, AjustesFixture):
    def finalizar_contagem(self):
        self.inv.refresh_from_db()
        services.finalizar_conferencia(self.inv.acessos.latest('pk').pk, self.inv.versao)
        self.inv.refresh_from_db()
        self.assertIsNotNone(self.inv.finalizada_em)

    def preparar_caso(self, entrada=False, outros=False, retroativo=True):
        Produto.objects.filter(pk=self.produto.pk).update(quantidade=3 if entrada else 5,
            unidade_compra='PCT', unidade_venda_1='PCT', unidade_venda_2='UN',
            fator_conversao=15, vende_fracionado=True)
        self.produto.refresh_from_db()
        adicionais = [produto(nome=f'AAA ficticio {n:02d}').pk for n in range(31)] if outros else []
        self.inv = services.criar_inventario(self.usuario, 'Conferencia retroativa ficticia',
                                            'manual', [self.produto.pk, *adicionais])
        r = self.inv.itens.get(produto=self.produto).rodadas.get()
        acesso, _ = services.gerar_acesso(self.usuario, self.inv.pk, self.funcionario.pk, [r.pk])
        services.salvar_contagem(acesso.pk, r.pk, 0, '3', '13', True)
        self.rodada = self.fresca(r.pk)
        self.url = reverse('inventario:ajustes', args=[self.inv.pk])
        self.principal = reverse('inventario:detalhe', args=[self.inv.pk])
        self.documento(entrada, 1, unidade='PCT')
        if retroativo:
            doc = (Compra if entrada else Venda).objects.latest('pk')
            field = 'data_compra' if entrada else 'data_venda'
            setattr(doc, field, timezone.localdate() - timedelta(days=1))
            doc.save(update_fields=[field])

    def decidir_pela_tela(self, opcao='anterior', outros=False):
        response = self.client.get(self.principal)
        self.assertContains(response, 'Revisar momento físico')
        self.assertContains(response, f'?rodada={self.rodada.pk}#momento-fisico-{self.rodada.pk}')
        target = self.url + f'?rodada={self.rodada.pk}'
        response = self.client.get(target)
        self.assertContains(response, 'Registrar decisão e atualizar prévia')
        self.assertContains(response, f'id="momento-fisico-{self.rodada.pk}"')
        if outros:
            self.assertEqual(response.context['linhas'].number, 2)
        evaluation = self.avaliar()
        result = self.client.post(target, {'acao': 'momento_fisico', 'rodada': self.rodada.pk,
            'previa': evaluation['conflito_temporal']['previa'], 'momento': opcao,
            'justificativa': 'Cronologia fisica confirmada no teste isolado.'})
        self.assertEqual(result.status_code, 302)
        self.assertIn(f'?rodada={self.rodada.pk}', result.url)


@override_settings(INVENTARIO_AJUSTES_HABILITADOS=True)
class RetroativaPainelTests(CasoRetroativo, TestCase):
    def test_venda_anterior_contagem_preservada_ajuste_somente_duas_unidades(self):
        self.preparar_caso()
        original = ConfirmacaoContagem.objects.values().get(rodada=self.rodada)
        self.decidir_pela_tela()
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.quantidade, 4)  # Decidir não regulariza.
        a = self.avaliar()
        self.assertEqual((a['resultante'], a['diferenca']), (D('3.867'), D('-.133')))
        self.assertEqual(a['documentos'][0]['efeito'], '0')
        self.assertEqual(a['documentos'][0]['efeito_documental'], '-1.000')
        self.assertEqual(D(representacao_fisica(self.fresca())['total_unidades']), 58)
        self.assertEqual(D(58) - self.produto.quantidade * 15, -2)
        token = ajustes.previa_atualizacao(self.inv.pk, [a])
        first = ajustes.atualizar(self.usuario, self.inv.pk, token, True)[0]
        replay = ajustes.atualizar(self.usuario, self.inv.pk, token, True)[0]
        self.assertEqual(first.pk, replay.pk)
        self.assertEqual((first.antes, first.depois), (D(4), D('3.867')))
        self.assertEqual(AplicacaoAjuste.objects.count(), 1)
        self.assertEqual(original, ConfirmacaoContagem.objects.values().get(pk=original['id']))
        self.assertEqual(self.inv.itens.get(produto=self.produto).rodadas.count(), 1)
        self.assertNotContains(self.client.get(self.principal), 'Revisar momento físico')

    def test_compra_retroativa_nao_soma_novamente_embalagem_ja_contada(self):
        self.preparar_caso(entrada=True)
        self.decidir_pela_tela()
        a = self.avaliar()
        self.assertEqual((a['atual'], a['resultante'], a['diferenca']), (D(4), D('3.867'), D('-.133')))
        self.assertEqual(a['documentos'][0]['efeito'], '0')
        self.assertEqual(self.aplicar_marco().depois, D('3.867'))

    def test_movimentacao_realmente_posterior_preservada_sem_dupla_baixa(self):
        self.preparar_caso()
        self.decidir_pela_tela('posterior')
        a = self.avaliar()
        self.assertEqual((a['resultante'], a['diferenca']), (D('2.867'), D('-1.133')))
        self.assertEqual(self.aplicar_marco().depois, D('2.867'))

    def test_venda_posterior_do_dia_nao_ganha_pergunta_retroativa(self):
        self.preparar_caso(retroativo=False)
        self.assertNotContains(self.client.get(self.principal), 'Revisar momento físico')
        self.assertEqual(self.avaliar()['resultante'], D('2.867'))

    def test_link_atinge_produto_fora_da_primeira_pagina(self):
        self.preparar_caso(outros=True)
        self.decidir_pela_tela(outros=True)
        self.assertFalse(AplicacaoAjuste.objects.exists())
        self.assertEqual(EventoInventario.objects.filter(acao=temporalidade.ACAO).count(), 1)

    def test_conferencia_finalizada_reutiliza_acesso_protegido_sem_reabrir(self):
        anterior = self.rodada.pk
        self.preparar_caso()
        self.finalizar_contagem()
        instante = self.inv.finalizada_em
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertContains(self.client.get(self.principal), 'Revisar momento físico')
        self.assertEqual(self.client.post(self.principal, {'acao':'revisar_ajustes_historicos','rodada':anterior}).status_code, 404)
        access = self.client.post(self.principal, {'acao':'revisar_ajustes_historicos','rodada':self.rodada.pk})
        self.assertEqual(access.status_code, 302)
        query = parse_qs(urlsplit(access.url).query)
        self.assertEqual(query['rodada'], [str(self.rodada.pk)])
        token = query['revisao_historica'][0]
        self.assertContains(self.client.get(access.url), 'Registrar decisão e atualizar prévia')
        a = self.avaliar()
        response = self.client.post(access.url, {'acao':'momento_fisico','rodada':self.rodada.pk,
            'previa':a['conflito_temporal']['previa'],'momento':'anterior','justificativa':'Venda anterior comprovada no teste.',
            'revisao_historica':token})
        self.assertEqual(response.status_code, 302)
        self.assertIn('revisao_historica=', response.url)
        self.assertEqual(self.client.get(response.url).status_code, 200)
        self.assertFalse(AplicacaoAjuste.objects.exists())
        a = self.avaliar()
        confirmation = self.client.post(response.url, {'acao':'atualizar','confirmacao':'sim',
            'previa':ajustes.previa_atualizacao(self.inv.pk,[a]),'revisao_historica':token})
        self.assertIn(confirmation.status_code, (200,302))
        self.inv.refresh_from_db();self.produto.refresh_from_db()
        self.assertEqual(self.inv.finalizada_em, instante)
        self.assertEqual(self.produto.quantidade, D('3.867'))
        self.assertEqual(self.inv.itens.get(produto=self.produto).rodadas.count(), 1)
        self.assertEqual(AplicacaoAjuste.objects.count(), 1)


@skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
@override_settings(INVENTARIO_AJUSTES_HABILITADOS=True)
class RetroativaPainelBrowserTests(CasoRetroativo, StaticLiveServerTestCase):
    def test_acesso_pelo_painel_decisao_e_confirmacao_desktop_mobile(self):
        self.preparar_caso()
        self.finalizar_contagem()
        with TemporaryDirectory(prefix='retroativa-painel-') as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                tab.call('Page.navigate', {'url':self.live_server_url + self.principal})
                tab.wait('!!document.querySelector(".situacao-atualizacao form button")')
                tab.evaluate('document.querySelector(".situacao-atualizacao form button").click();true')
                tab.wait('!!document.querySelector(".revisao-temporal")')
                for width in (1366, 390, 320):
                    tab.call('Emulation.setDeviceMetricsOverride', {'width':width,'height':900,'deviceScaleFactor':1,'mobile':width<500})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                self.assertFalse(tab.evaluate('!!document.querySelector("input[type=radio]:checked")'))
                tab.evaluate('document.querySelector("input[value=anterior]").click();document.querySelector("textarea[name=justificativa]").value="Saida anterior confirmada no teste.";document.querySelector(".revisao-temporal button").click();true')
                tab.wait('!document.querySelector(".revisao-temporal") && !!document.querySelector(".proposta-ajuste .button")')
                self.produto.refresh_from_db()
                self.assertEqual(self.produto.quantidade, 4)
                tab.evaluate('document.querySelector(".proposta-ajuste .button").click();true')
                tab.wait('!!document.querySelector("#confirmar-aplicacao button")')
                tab.evaluate('document.querySelector("#confirmar-aplicacao button").click();true')
                tab.wait('!!document.querySelector(".estado-aplicado, [data-estado=Aplicado]")')
                self.produto.refresh_from_db()
                self.assertEqual(self.produto.quantidade, D('3.867'))
                self.assertEqual(AplicacaoAjuste.objects.count(), 1)
            finally:
                chrome.stop()

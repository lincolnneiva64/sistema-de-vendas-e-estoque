"""Regression of sale #1573; no operational records are read or changed."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.test import TestCase, override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone
from django.urls import reverse

from estoque.models import Produto, Venda, Compra
from . import ajustes, services, temporalidade
from .models import EventoInventario, DetalheMovimentoEstoque, MovimentoObservado
from .tests_ajustes import AjustesFixture
from .tests_marco_fisico import Operacoes


@override_settings(INVENTARIO_AJUSTES_HABILITADOS=True)
class TemporalidadeTests(Operacoes, AjustesFixture, TestCase):
    def preparar_caso(self, entrada=False, detalhe=False):
        # Reproduce 2.833 DZ documentary, 1 DZ / 12 cans counted, then 1 DZ sold.
        Produto.objects.filter(pk=self.produto.pk).update(quantidade=Decimal('2.833'),
            unidade_compra='DZ', unidade_venda_1='DZ', unidade_venda_2='UN',
            fator_conversao=12, vende_fracionado=True)
        self.produto.refresh_from_db()
        self.inv = services.criar_inventario(self.usuario, 'Reprodução fictícia #1573', 'manual', [self.produto.pk])
        self.url = reverse('inventario:ajustes', args=[self.inv.pk])
        self.rodada = self.confirmar(self.inv, 1)
        m = self.documento(entrada, 12 if detalhe else 1, unidade='UN' if detalhe else 'DZ', fator=12 if detalhe else None)
        doc = (Compra if entrada else Venda).objects.latest('pk')
        campo = 'data_compra' if entrada else 'data_venda'
        setattr(doc, campo, timezone.localdate() - timedelta(days=3))
        doc.save(update_fields=[campo])
        return m, doc

    def decidir(self, opcao='anterior', justificativa='Responsável confirma o momento físico.'):
        a = self.avaliar()
        self.assertIn('conflito_temporal', a, a['bloqueio'])
        return temporalidade.decidir(self.usuario, self.inv.pk, self.rodada.pk,
            a['conflito_temporal']['previa'], opcao, justificativa)

    def test_saida_anterior_lancada_depois_saldo_um_e_reenvio(self):
        m, doc = self.preparar_caso()
        self.assertEqual(self.avaliar()['estado'], 'Bloqueado')
        evento = self.decidir()
        a = self.avaliar()
        self.assertFalse(a['bloqueio'])
        self.assertEqual((a['resultante'], a['diferenca']), (Decimal(1), Decimal('-.833')))
        self.assertEqual(a['documentos'][0]['efeito_documental'], '-1.000')
        self.assertEqual(a['documentos'][0]['decisao_temporal'], evento.pk)
        previa = ajustes.previa_atualizacao(self.inv.pk, [a])
        primeiro = ajustes.atualizar(self.usuario, self.inv.pk, previa, True)[0]
        segundo = ajustes.atualizar(self.usuario, self.inv.pk, previa, True)[0]
        self.assertEqual(primeiro.pk, segundo.pk)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.quantidade, 1)
        self.assertEqual(EventoInventario.objects.filter(acao=temporalidade.ACAO).count(), 1)

    def test_saida_realmente_posterior_saldo_zero(self):
        self.preparar_caso()
        self.decidir('posterior')
        registro = self.aplicar_marco()
        self.assertEqual(registro.depois, 0)
        self.assertEqual(registro.diferenca, Decimal('-1.833'))

    def test_incerto_bloqueia_individual_e_lote_sem_escrever(self):
        self.preparar_caso()
        self.decidir('incerto')
        a = self.avaliar()
        self.assertEqual(a['estado'], 'Bloqueado')
        falsa = ajustes.previa_atualizacao(self.inv.pk, [dict(rodada=self.rodada, assinatura='invalida')])
        with self.assertRaises(ValueError):
            ajustes.atualizar(self.usuario, self.inv.pk, falsa, True)
        resultado = ajustes.preparar_resultado(self.inv)
        self.assertEqual(resultado['aptas'], [])
        self.assertEqual(MovimentoObservado.objects.filter(produto=self.produto).latest('sequencia').depois, Decimal('1.833'))

    def test_lote_misto_nao_contorna_bloqueio_temporal(self):
        self.preparar_caso()
        outra = self.segunda()
        a = self.avaliar(outra)
        previa = ajustes.previa_atualizacao(self.inv.pk, [a,
            dict(rodada=self.rodada, assinatura='tentativa-sem-prova')])
        with self.assertRaises(ValueError):
            ajustes.atualizar(self.usuario, self.inv.pk, previa, True)
        self.assertFalse(EventoInventario.objects.filter(acao='ajuste_aplicado').exists())

    def test_ajuste_manual_e_sincronizacao_exigem_momento_fisico(self):
        from .rastreabilidade import identificar
        for origem, acao in [('ajuste_manual', 'ajuste'), ('sincronizacao_firebird', 'entrada')]:
            with self.subTest(origem=origem), transaction.atomic():
                self.produto.refresh_from_db()
                antes = self.produto.quantidade
                depois = antes + 1
                Produto.objects.filter(pk=self.produto.pk).update(quantidade=depois)
                identificar(self.produto.pk, antes, depois, origem, 'Operação fictícia')
                m = MovimentoObservado.objects.filter(produto=self.produto).latest('sequencia')
                DetalheMovimentoEstoque.objects.create(movimento=m, operacao_id=uuid4(), ordem=1,
                    acao=acao, documento_tipo='teste', documento_id=str(m.pk),
                    executor=self.usuario, executor_nome=self.usuario.username, contexto='autenticado',
                    unidade_base='CX', quantidade_entrada=depois if acao == 'ajuste' else 1,
                    unidade_entrada='CX', conversao='nenhuma', fator=None)
                self.decidir('anterior')
                self.assertEqual(self.avaliar()['resultante'], 8)

    def test_compra_retroativa_anterior_e_posterior(self):
        self.preparar_caso(entrada=True)
        self.decidir('anterior')
        self.assertEqual(self.avaliar()['resultante'], 1)
        # Append a new decision; the earlier testimony stays in the journal.
        a = self.avaliar()
        m = a['movimentos'][-1]
        c = temporalidade.contexto(self.fresca(), m)
        temporalidade.decidir(self.usuario, self.inv.pk, self.rodada.pk, c['previa'], 'posterior', 'Entrada confirmada após a contagem.')
        self.assertEqual(self.avaliar()['resultante'], 2)
        self.assertEqual(EventoInventario.objects.filter(acao=temporalidade.ACAO).count(), 2)

    def test_atribuicao_imutavel_nao_ignora_data_comercial(self):
        self.preparar_caso(detalhe=True)
        self.decidir()
        self.assertEqual(self.aplicar_marco().depois, 1)

    def test_previa_invalida_com_movimento_novo(self):
        self.preparar_caso()
        self.decidir()
        a = self.avaliar()
        previa = ajustes.previa_atualizacao(self.inv.pk, [a])
        self.documento(True, 1, unidade='DZ')
        with self.assertRaisesMessage(ValueError, 'Dados alterados'):
            ajustes.atualizar(self.usuario, self.inv.pk, previa, True)
        self.assertEqual(self.avaliar()['resultante'], 2)

    def test_decisao_sem_escolha_ou_justificativa_nao_grava(self):
        self.preparar_caso()
        for opcao, motivo in [('', 'Evidência'), ('anterior', '')]:
            with self.assertRaises(ValueError):
                self.decidir(opcao, motivo)
        self.assertFalse(EventoInventario.objects.filter(acao=temporalidade.ACAO).exists())

    def test_post_permissoes_csrf_e_campos_sem_pre_selecao(self):
        self.preparar_caso()
        a = self.avaliar()
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'A mercadoria já havia saído ou entrado')
        self.assertContains(resposta, 'type="radio"', count=3)
        self.assertNotContains(resposta, ' checked')
        from django.test import Client
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.usuario)
        self.assertEqual(csrf.post(self.url, {}).status_code, 403)
        self.usuario.is_superuser = False
        self.usuario.save(update_fields=['is_superuser'])
        from django.contrib.auth import get_user_model
        usuario = get_user_model().objects.get(pk=self.usuario.pk)
        with self.assertRaises(PermissionDenied):
            temporalidade.decidir(usuario, self.inv.pk, self.rodada.pk,
                a['conflito_temporal']['previa'], 'anterior', 'Evidência')

    def test_edicao_e_cancelamento_nao_ganham_prova_por_decisao_temporal(self):
        m, doc = self.preparar_caso()
        self.decidir()
        doc.cancelada = True
        doc.save(update_fields=['cancelada'])
        self.assertEqual(self.avaliar()['estado'], 'Bloqueado')
        doc.cancelada = False
        doc.save(update_fields=['cancelada'])
        from inventario.rastreabilidade import identificar
        with transaction.atomic():
            Produto.objects.filter(pk=self.produto.pk).update(quantidade=Decimal('2.833'))
            identificar(self.produto.pk, Decimal('1.833'), Decimal('2.833'), 'devolucao_venda', f'Venda #{doc.pk}')
            novo = MovimentoObservado.objects.filter(produto=self.produto).latest('sequencia')
            DetalheMovimentoEstoque.objects.create(movimento=novo, operacao_id=uuid4(), ordem=1,
                acao='edicao', documento_tipo='venda', documento_id=str(doc.pk),
                executor=self.usuario, executor_nome=self.usuario.username, contexto='autenticado',
                unidade_base='DZ', quantidade_entrada=1, unidade_entrada='DZ', conversao='nenhuma', fator=None)
        self.assertEqual(self.avaliar()['estado'], 'Bloqueado')

    def test_painel_e_previa_apresentam_mesmo_ajuste(self):
        self.preparar_caso()
        self.decidir('posterior')
        from .views import linhas_revisao
        from .painel import resumo_painel
        linhas = linhas_revisao(self.inv)
        resumo_painel(linhas)
        self.assertEqual(linhas[0]['comparacao_atual']['diferenca'], self.avaliar()['diferenca'])
        self.assertEqual(linhas[0]['comparacao_atual']['diferenca'], Decimal('-1.833'))

    def test_decisao_alterada_invalida_previa_e_doc_alterado_invalida_decisao(self):
        m, doc = self.preparar_caso()
        self.decidir('anterior')
        a = self.avaliar()
        previa = ajustes.previa_atualizacao(self.inv.pk, [a])
        c = temporalidade.contexto(self.fresca(), m)
        temporalidade.decidir(self.usuario, self.inv.pk, self.rodada.pk, c['previa'], 'posterior', 'Correção justificada pelo responsável.')
        with self.assertRaisesMessage(ValueError, 'Dados alterados'):
            ajustes.atualizar(self.usuario, self.inv.pk, previa, True)
        doc.data_venda -= timedelta(days=1)
        doc.save(update_fields=['data_venda'])
        self.assertEqual(self.avaliar()['estado'], 'Bloqueado')

    def test_pedido_de_nova_contagem_resolve_incerto_sem_reescrever_ok(self):
        self.preparar_caso()
        original = self.rodada.confirmacoes.latest('pk')
        evento = self.decidir('incerto')
        self.assertTrue(evento.dados['nova_rodada'])
        self.rodada = self.confirmar(self.inv, 1)
        self.assertFalse(self.avaliar()['bloqueio'])
        self.assertEqual(self.aplicar_marco().depois, 1)
        original.refresh_from_db()
        self.assertEqual(original.contado_base, 1)


@override_settings(INVENTARIO_AJUSTES_HABILITADOS=True)
class TemporalidadeBrowserTests(Operacoes, AjustesFixture, StaticLiveServerTestCase):
    preparar_caso = TemporalidadeTests.preparar_caso

    def test_fluxo_real_decisao_previa_confirmacao_e_mobile(self):
        import base64
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from offline.browser_support import Chrome
        from .tests_browser import CHROME
        self.preparar_caso()
        with TemporaryDirectory(prefix='temporalidade-browser-') as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', dict(name='sessionid',
                    value=self.client.cookies['sessionid'].value, url=self.live_server_url))
                destino = Path('diagnostics/temporalidade'); destino.mkdir(parents=True, exist_ok=True)
                for largura in (1366, 390, 320):
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=largura,
                        height=900, deviceScaleFactor=1, mobile=largura < 800))
                    tab.call('Page.navigate', dict(url=self.live_server_url + self.url))
                    tab.wait('!!document.querySelector(".revisao-temporal")')
                    self.assertFalse(tab.evaluate('!!document.querySelector("input[type=radio]:checked")'))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    tab.evaluate('document.querySelector(".revisao-temporal").scrollIntoView(); true')
                    (destino / f'conflito-{largura}.png').write_bytes(base64.b64decode(
                        tab.call('Page.captureScreenshot', dict(format='png'))['data']))
                tab.evaluate('document.querySelector("input[value=anterior]").click(); document.querySelector("textarea[name=justificativa]").value="Saída confirmada antes da contagem pelo proprietário."; document.querySelector(".revisao-temporal button").click(); true')
                tab.wait('!document.querySelector(".revisao-temporal") && !!document.querySelector(".proposta-ajuste .button")')
                self.assertFalse(EventoInventario.objects.filter(acao='ajuste_aplicado').exists())
                tab.evaluate('document.querySelector(".proposta-ajuste .button").click(); true')
                tab.wait('!!document.querySelector("#confirmar-aplicacao button")')
                self.assertIn('1,833', tab.evaluate('document.querySelector("#confirmar-aplicacao").textContent'))
                tab.evaluate('document.querySelector("#confirmar-aplicacao button").click(); true')
                tab.wait('!!document.querySelector("[data-estado=Aplicado]")')
                self.produto.refresh_from_db()
                self.assertEqual(self.produto.quantidade, 1)
            finally:
                chrome.stop()

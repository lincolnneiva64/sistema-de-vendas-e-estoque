"""Boundary checks for request-local receipt reuse on fictitious stock only."""
from unittest.mock import patch

from django.test import TestCase, override_settings

from . import ajustes, contagem_admin, marco_fisico, views
from .contexto_ajustes import carregar
from .models import PropostaAjuste, RodadaContagem, DecisaoAjuste
from .tests_ajustes import AjustesFixture
from .tests_marco_fisico import Operacoes


@override_settings(INVENTARIO_AJUSTES_HABILITADOS=True)
class OtimizacaoTemporalidadeTests(Operacoes, AjustesFixture, TestCase):
    def test_marco_zero_em_rodada_anterior_bloqueia_item_inteiro(self):
        token = contagem_admin.autorizacao(self.usuario, self.inv, self.rodada)
        contagem_admin.confirmar(self.usuario, self.inv.pk, self.rodada.pk, token, '10', '0')
        self.rodada = self.fresca()
        self.aplicar_marco()
        self.assertFalse(DecisaoAjuste.objects.exists())  # Zero receipt has no manual decision.
        # Defensive historical state: the application service must not overlook
        # an applied older round just because this newer one has no proposal.
        nova = RodadaContagem.objects.create(item=self.rodada.item, numero=2)
        nova = self.fresca(nova.pk)
        individual = ajustes.avaliar(nova)
        with carregar([nova]) as lote:
            self.assertIn(nova.item_id, lote.itens_aplicados)
            em_lote = ajustes.avaliar(nova, _lote=lote)
        self.assertEqual(individual['estado'], 'Aplicado')
        self.assertEqual(em_lote['estado'], individual['estado'])

    def test_aplicado_sem_recibo_permanece_bloqueado_com_e_sem_contexto(self):
        proposta = self.aprovar()
        PropostaAjuste.objects.filter(pk=proposta.pk).update(estado='aplicado')
        linhas = views.linhas_revisao(self.inv)
        self.assertTrue(linhas[0]['sem_recibo'])
        self.assertIsNone(linhas[0]['marco'])
        com_contexto = ajustes.projetar_resultado(linhas)
        sem_contexto = [dict(l) for l in linhas]
        for linha in sem_contexto:
            linha.pop('recibos_consultados')
        fallback = ajustes.projetar_resultado(sem_contexto)
        self.assertEqual(com_contexto['linhas'][0]['estado'], 'Bloqueado')
        self.assertEqual(fallback['linhas'][0]['bloqueio'], com_contexto['linhas'][0]['bloqueio'])
        self.assertFalse(ajustes.preparar_resultado(self.inv)['aptas'])

    def test_recibos_validados_reutilizados_e_nova_consulta_atualiza_saldo(self):
        antes = views.linhas_revisao(self.inv)
        self.assertIsNone(antes[0]['marco'])
        aplicado = self.aplicar_marco()
        with patch.object(marco_fisico, 'recibos', wraps=marco_fisico.recibos) as validar:
            atuais = views.linhas_revisao(self.inv)
        self.assertEqual(validar.call_count, 1)
        with patch.object(marco_fisico, 'recibos', side_effect=AssertionError('Receipt reloaded')):
            resultado = ajustes.projetar_resultado(atuais)
        self.assertEqual(resultado['linhas'][0]['saldo_aplicado'], aplicado.depois)
        self.assertEqual(resultado['linhas'][0]['estado'], 'Aplicado')
        self.assertEqual(resultado['linhas'][0]['atual'], 8)
        # A new read must still run signature/evidence validation, not trust a
        # persistent result of the earlier request-local proof.
        with patch.object(ajustes, 'assinatura', return_value='assinatura-incompativel'):
            with self.assertRaisesMessage(ValueError, 'Auditoria da referência física aplicada incompatível'):
                views.linhas_revisao(self.inv)

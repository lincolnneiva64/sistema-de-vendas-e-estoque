"""Marco e cancelamento: exclusivamente registros fictícios no banco isolado."""
import json
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.contrib.auth.models import Permission
from django.utils import timezone
from django.urls import reverse
from estoque import models as m, views
from estoque.tests_aviso_pendencias_atrasadas import AvisoFixture
from estoque.services import pendencias_operacionais as fila, gestao_pendencias_entrega as g


class MarcoOperacionalTests(AvisoFixture, TestCase):
    def clone(self, b, c, entregue=False):
        rota = m.EntregaRota.objects.create(data=b.rota.data, tipo='rota')
        outro = m.EntregaRotaItem.objects.create(rota=rota, venda=b.venda,
            observacao='[checklist_entrega_salva]' if entregue else '[checklist_carregamento_salvo]',
            conferido_cliente=entregue, entrega_concluida=entregue, status='entregue' if entregue else 'pendente')
        ck = m.EntregaChecklistItem.objects.create(rota_item=outro, item_venda=c.item_venda, carregado=True, entregue=entregue)
        return outro, ck

    def test_marco_exclui_carga_historica_sem_apagar_e_preserva_pendencia_anterior_reconhecida(self):
        b, _ = self.aberta()
        m.EntregaRota.objects.filter(pk=b.rota_id).update(data=g.MARCO_OPERACIONAL-timedelta(days=1))
        antes = self.retrato()
        self.assertEqual(fila.resumo()['total'], 0)
        self.assertEqual(self.retrato(), antes)
        m.EntregaRotaItem.objects.filter(pk=b.pk).update(status='parcial', observacao='[checklist_entrega_salva]')
        self.assertEqual(fila.resumo()['total'], 1)

    def test_conferencia_completa_em_outro_checklist_cobre_mesmos_itens_sem_regravar(self):
        b, c = self.aberta()
        outro, _ = self.clone(b,c,entregue=True)
        antes = self.retrato()
        self.assertEqual(fila.resumo()['total'], 0)
        rota = m.EntregaRota.objects.prefetch_related('itens__venda__cliente','itens__checklist_itens__item_venda').get(pk=b.rota_id)
        from estoque.services.andamento_entregas import preparar_andamento
        preparar_andamento([rota]);g.preparar_cards([rota])
        self.assertEqual(rota.pendencias_cards, [])
        self.assertEqual(rota.andamento['concluidas_depois'], 1)
        self.assertEqual(self.retrato(), antes)

    def test_quantidade_alterada_nao_e_coberta_por_snapshot_antigo(self):
        b, c = self.aberta();outro, ck = self.clone(b,c,entregue=True)
        m.EventoVenda.objects.create(venda=b.venda,tipo_evento='conferencia_entrega_registrada',descricao=json.dumps(dict(
            bloco_id=outro.pk,quantidades={str(c.item_venda_id):dict(original='1',entregue='1',faltante='0',
                produto_id=c.item_venda.produto_id,unidade=c.item_venda.unidade)})))
        m.ItemVenda.objects.filter(pk=c.item_venda_id).update(quantidade=2)
        self.assertEqual(fila.resumo()['total'], 1)

    def test_alteracao_posterior_invalida_cobertura_legada_sem_quantidades(self):
        b,c = self.aberta();self.clone(b,c,entregue=True)
        m.EventoVenda.objects.create(venda=b.venda,tipo_evento='quantidade_item_alterada',descricao='Alteração fictícia posterior')
        self.assertEqual(fila.resumo()['total'], 1)

    def test_duas_rotas_pendentes_nao_duplicam_produtos_na_fila(self):
        b,c = self.aberta();self.clone(b,c)
        antes = self.retrato();ps=views.listar_pendencias_entrega()
        self.assertEqual(len(ps),1)
        self.assertEqual(fila.resumo()['total'],1)
        self.assertEqual(len(fila.grupos()[0]['blocos']),1)
        self.assertEqual(self.retrato(),antes)

    def test_corrigir_e_cancelar_estao_nas_duas_interfaces(self):
        b,c = self.aberta()
        for url in ['/entregas/pendencias/','/entregas/?data='+str(b.rota.data)]:
            response=self.client.get(url)
            self.assertContains(response,'Corrigir nota de venda')
            self.assertContains(response,'Cancelar nota de venda')
            self.assertContains(response,reverse('estoque:venda_cancelar',args=[b.venda_id]))

    def test_cancelar_exige_permissao_especifica(self):
        b,c=self.aberta();usuario=self.funcionario()
        url=reverse('estoque:venda_cancelar',args=[b.venda_id])
        self.assertNotContains(self.client.get('/entregas/pendencias/'),'Cancelar nota de venda')
        self.assertEqual(self.client.get(url).status_code,403)
        usuario.user_permissions.add(Permission.objects.get(content_type__app_label='estoque',codename='change_venda'))
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertContains(self.client.get('/entregas/pendencias/'),'Cancelar nota de venda')

    def cancelar_url(self,b):
        return reverse('estoque:venda_cancelar',args=[b.venda_id])+f'?next=/entregas/pendencias/&origem_pendencia={b.pk}'

    def payload(self):
        return dict(motivo_padrao='Cliente desistiu da compra',confirmacao_cancelamento='CANCELAR',ciencia_cancelamento='1')

    def test_abrir_abandonar_ou_nao_confirmar_cancelamento_preserva_pendencia(self):
        b,c=self.aberta();antes=self.retrato()
        self.assertEqual(self.client.get(self.cancelar_url(b)).status_code,200)
        self.assertEqual(self.client.post(self.cancelar_url(b),{}).status_code,200)
        self.assertEqual(self.retrato(),antes)
        self.assertEqual(fila.resumo()['total'],1)

    def test_cancelamento_confirmado_reutiliza_transacao_e_historico_existentes(self):
        b,c=self.aberta()
        response=self.client.post(self.cancelar_url(b),self.payload())
        self.assertRedirects(response,'/entregas/pendencias/',fetch_redirect_response=False)
        b.venda.refresh_from_db();self.assertTrue(b.venda.cancelada)
        self.assertEqual(fila.resumo()['total'],0)
        self.assertTrue(m.ItemVenda.objects.filter(pk=c.item_venda_id).exists())
        c.refresh_from_db();self.assertFalse(c.entregue)
        evento=m.EventoVenda.objects.get(tipo_evento='venda_cancelada')
        self.assertIn('Origem: pendencia de entrega',evento.descricao)
        self.assertFalse(m.EventoVenda.objects.filter(tipo_evento='gestao_pendencia_entrega').exists())
        estado=self.retrato();self.client.post(self.cancelar_url(b),self.payload());self.assertEqual(self.retrato(),estado)
        self.assertContains(self.client.get('/entregas/pendencias/?status=resolvidas'),'Nota de venda cancelada')

    def test_falha_cancelamento_reverte_transacao_e_mantem_pendencia(self):
        b,c=self.aberta();antes=self.retrato()
        with patch('estoque.views._devolver_estoque_cancelamento_venda',side_effect=ValueError('Bloqueio fictício de estoque')):
            self.client.post(self.cancelar_url(b),self.payload())
        self.assertEqual(self.retrato(),antes)
        self.assertEqual(fila.resumo()['total'],1)

    def test_reentrega_programada_sem_sucesso_volta_a_decisao(self):
        b,c=self.aberta()
        post=self.post_gestao(b,'reprogramar')
        post.update(modalidade='data',nova_data=str(timezone.localdate()+timedelta(days=2)))
        self.client.post('/entregas/pendencias/',post)
        self.assertEqual(fila.resumo()['programadas'],1)
        self.assertEqual(fila.resumo()['total'],0)
        # A conferência é a evidência da tentativa, mesmo sem entrega de produtos.
        from estoque.services.checklist_entrega import salvar_fase
        novo=m.EntregaRotaItem.objects.get(origem_pendencia=b)
        checks=list(novo.checklist_itens.select_related('item_venda'))
        salvar_fase(novo,checks,'entrega',{c.item_venda_id:False},usuario=self.user,observacao='Cliente ausente')
        self.assertEqual(fila.resumo()['programadas'],0)
        self.assertEqual(fila.resumo()['total'],1)


from estoque import tests as testes_legados


class CancelamentoProtecoesExistentesTests(AvisoFixture, TestCase):
    """Mesmas asserções comerciais anteriores, com autenticação fictícia atual."""
    _produto_teste = testes_legados.PixRecebidoTests._produto_teste
    _post_cancelar_venda = testes_legados.PixRecebidoTests._post_cancelar_venda
    test_conta_parcial_e_recebimentos = testes_legados.PixRecebidoTests.test_cancelamento_manual_preserva_conta_parcial_e_recebimentos
    test_conta_paga_e_recebimentos = testes_legados.PixRecebidoTests.test_cancelamento_manual_preserva_conta_paga_e_recebimentos
    test_recebimento_exige_destino = testes_legados.PixRecebidoTests.test_cancelamento_manual_com_recebimento_sem_destino_financeiro_bloqueia_cancelamento
    test_a_vista_sem_movimento_bloqueia = testes_legados.PixRecebidoTests.test_cancelamento_manual_venda_a_vista_sem_movimento_bloqueia_sem_parcial
    test_estoque_itens_ativos = testes_legados.PixRecebidoTests.test_cancelamento_manual_devolve_estoque_dos_itens_ativos

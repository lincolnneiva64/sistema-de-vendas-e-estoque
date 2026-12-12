"""Aviso/fila/permissões: somente notas e usuários fictícios em banco isolado."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from sistema.acesso import TRATAR_PENDENCIAS_ENTREGA
from estoque import models as m, views
from estoque.services import pendencias_operacionais as fila, gestao_pendencias_entrega as gestao
from estoque.services.andamento_entregas import preparar_andamento
from estoque.tests_pendencias_entrega_500 import PendenciasEntregaFixtures


class AvisoFixture(PendenciasEntregaFixtures):
    def aberta(self, dias=1, sem_checklist=False):
        b, c = self.criar(status='pendente', dias=dias, sem_checklist=sem_checklist)
        b.observacao = '[checklist_carregamento_salvo]'
        b.save(update_fields=['observacao'])
        return b, c

    def funcionario(self, autorizado=True):
        usuario = get_user_model().objects.create_user('entregas-autorizado' if autorizado else 'vendas-ficticias', password='isolado')
        nomes = ['estoque.view_venda', 'estoque.view_cliente', 'estoque.view_produto']
        if autorizado:
            nomes += list(TRATAR_PENDENCIAS_ENTREGA)
        usuario.user_permissions.add(*Permission.objects.filter(content_type__app_label='estoque',
            codename__in=[nome.split('.')[1] for nome in nomes]))
        self.client.force_login(usuario)
        return usuario

    def post_gestao(self, b, acao='manter'):
        grupo = next(g for g in fila.grupos() if g['venda'].pk == b.venda_id)
        bloco = grupo['blocos'][0]['bloco']
        return dict(acao='gestao_pendencia', bloco_id=str(b.pk), acao_gestao=acao,
            operacao_pendencia=str(uuid4()), versao_entrega=bloco.gestao_versao,
            observacao='Aguardar conferência fictícia', confirmacao='sim',
            data_efetiva=timezone.localdate().isoformat(), modalidade='proxima', motivo='Cliente ausente')


class AvisoPendenciasAtrasadasTests(AvisoFixture, TestCase):
    def test_rota_quatro_de_cinco_concluidas_sem_conferencia_da_quinta(self):
        b, c = self.aberta()
        for _ in range(4):
            outro, _ = self.criar(status='entregue', entregue=True, dias=1)
            outro.rota = b.rota
            outro.save(update_fields=['rota'])
        rota = m.EntregaRota.objects.prefetch_related('itens__checklist_itens__item_venda').get(pk=b.rota_id)
        preparar_andamento([rota])
        self.assertEqual((rota.andamento['total'], rota.andamento['concluidas']), (5, 4))
        antes = self.retrato()
        with CaptureQueriesContext(connection) as consultas:
            resumo = self.client.get('/vendas/?pendencias_entrega=1').json()
        self.assertEqual(resumo['total'], 1)
        self.assertEqual(resumo['programadas'], 0)
        self.assertEqual(resumo['mais_antiga'], b.rota.data.isoformat())
        self.assertEqual(len(fila.grupos()), 1)
        self.assertTrue(fila.grupos()[0]['blocos'][0]['permite_acao'])
        self.assertEqual(self.retrato(), antes)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')) for q in consultas))

    def test_virada_do_dia_inclui_pendente_sem_salvar_checklist(self):
        b, _ = self.aberta(dias=0)
        antes = self.retrato()
        self.assertEqual(fila.resumo()['total'], 0)
        with patch('django.utils.timezone.localdate', return_value=b.rota.data + timedelta(days=1)):
            self.assertEqual(fila.resumo()['total'], 1)
        self.assertEqual(self.retrato(), antes)

    def test_antiguidade_nao_elimina_a_pendencia(self):
        b, _ = self.aberta()
        with patch('django.utils.timezone.localdate', return_value=b.rota.data + timedelta(days=450)):
            self.assertEqual(fila.resumo()['total'], 1)
            self.assertEqual(fila.resumo()['mais_antiga'], b.rota.data)

    def test_planejamento_antigo_sem_uso_nao_vira_falso_aviso(self):
        b, c = self.aberta()
        b.observacao = ''
        b.save(update_fields=['observacao'])
        c.carregado = False
        c.save(update_fields=['carregado'])
        self.assertEqual(fila.resumo()['total'], 0)

    def test_rota_operada_inclui_cliente_sem_marcacoes(self):
        b, c = self.aberta()
        b.observacao = ''
        b.save(update_fields=['observacao'])
        c.carregado = False
        c.save(update_fields=['carregado'])
        outro, _ = self.criar(status='entregue', entregue=True, dias=1)
        outro.rota = b.rota
        outro.save(update_fields=['rota'])
        self.assertEqual(fila.resumo()['total'], 1)

    def test_sem_checklist_anterior_tambem_exige_decisao_sem_criar_linhas(self):
        b, _ = self.aberta(sem_checklist=True)
        antes = self.retrato()
        self.assertEqual(fila.resumo()['total'], 1)
        self.assertEqual(fila.grupos()[0]['venda'].pk, b.venda_id)
        self.assertEqual(self.retrato(), antes)

    def test_canceladas_substituidas_concluidas_e_futuras_fora_do_aviso(self):
        for _ in range(4):
            self.aberta()
        blocos = list(m.EntregaRotaItem.objects.order_by('pk'))
        m.Venda.objects.filter(pk=blocos[0].venda_id).update(cancelada=True)
        m.EntregaRota.objects.filter(pk=blocos[1].rota_id).update(status='substituida')
        m.EntregaChecklistItem.objects.filter(rota_item=blocos[2]).update(entregue=True)
        m.EntregaRotaItem.objects.filter(pk=blocos[2].pk).update(status='entregue', conferido_cliente=True)
        m.EntregaRota.objects.filter(pk=blocos[3].rota_id).update(data=timezone.localdate()+timedelta(days=2))
        self.assertEqual(fila.resumo()['total'], 0)

    def test_funcionario_autorizado_ve_aviso_e_abre_resolver(self):
        self.aberta()
        usuario = self.funcionario()
        self.assertFalse(usuario.is_superuser)
        self.assertContains(self.client.get('/vendas/'), '<aside id="avisoPendenciasEntrega"')
        self.assertEqual(self.client.get('/vendas/?pendencias_entrega=1').json()['total'], 1)
        response = self.client.get(reverse('estoque:pendencias_entrega'))
        self.assertContains(response, 'Já foi entregue')
        self.assertContains(response, 'Programar nova entrega')
        self.assertNotContains(response, '>Encerrar administrativamente</button>')

    def test_usuario_sem_autorizacao_nao_ve_aviso_nem_acessa_fila(self):
        self.aberta()
        self.funcionario(autorizado=False)
        self.assertNotContains(self.client.get('/vendas/'), '<aside id="avisoPendenciasEntrega"')
        self.assertEqual(self.client.get('/vendas/?pendencias_entrega=1').status_code, 403)
        self.assertEqual(self.client.get('/entregas/pendencias/').status_code, 403)

    def test_funcionario_trata_no_servico_existente_sem_mudar_estoque_financeiro(self):
        b, _ = self.aberta()
        usuario = self.funcionario()
        estoque = list(m.Produto.objects.values())
        post = self.post_gestao(b, 'reprogramar')
        resposta = self.client.post('/entregas/pendencias/', post)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        self.assertEqual(fila.resumo()['total'], 0)
        self.assertEqual(fila.resumo()['programadas'], 1)
        self.assertEqual(self.client.post('/entregas/pendencias/', post).status_code, 200)
        self.assertEqual(m.EventoVenda.objects.filter(tipo_evento=gestao.EVENTO).count(), 1)
        self.assertEqual(m.EventoVenda.objects.get(tipo_evento=gestao.EVENTO).usuario, usuario.username)
        self.assertEqual(list(m.Produto.objects.values()), estoque)
        self.assertFalse(m.ContaReceber.objects.exists())
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_post_card_entregas_nao_libera_planejamento_geral(self):
        b, _ = self.aberta()
        self.funcionario()
        post = self.post_gestao(b)
        self.assertEqual(self.client.post('/entregas/', post).status_code, 200)
        self.assertEqual(self.client.post('/entregas/', {'acao': 'criar_rota'}).status_code, 403)

    def test_encerramento_administrativo_permanece_restrito(self):
        b, _ = self.aberta()
        usuario = self.funcionario()
        post = self.post_gestao(b, 'encerrar')
        antes = self.retrato()
        self.assertEqual(self.client.post('/entregas/pendencias/', post).status_code, 403)
        with self.assertRaises(PermissionDenied):
            gestao.executar(usuario=usuario, post=post)
        self.assertEqual(self.retrato(), antes)

    def test_funcionario_autorizado_continua_sujeito_a_csrf(self):
        b, _ = self.aberta()
        usuario = self.funcionario()
        post = self.post_gestao(b)
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(usuario)
        antes = self.retrato()
        self.assertEqual(cliente.post('/entregas/pendencias/', post).status_code, 403)
        self.assertEqual(self.retrato(), antes)

    def test_resumo_nao_acrescenta_consultas_por_nota(self):
        self.aberta()
        with CaptureQueriesContext(connection) as um:
            fila.resumo()
        for _ in range(15):
            self.aberta()
        with CaptureQueriesContext(connection) as varios:
            self.assertEqual(fila.resumo()['total'], 16)
        self.assertEqual(len(um), len(varios))


from tempfile import TemporaryDirectory
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline.browser_support import Chrome


class AvisoPendenciasAtrasadasBrowserTests(AvisoFixture, StaticLiveServerTestCase):
    def test_aviso_horizontal_autorizado_responsivo_atualiza_e_resolver_funciona(self):
        b, c = self.aberta()
        self.funcionario()
        with TemporaryDirectory(prefix='aviso-entrega-isolado-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe', profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                tab.call('Page.navigate', {'url': self.live_server_url + '/vendas/'})
                tab.wait("document.readyState==='complete' && !!document.querySelector('#avisoPendenciasEntrega:not([hidden])')")
                self.assertEqual(tab.evaluate("document.querySelector('[data-entregas-texto]').textContent"), '1 pendência de entrega')
                self.assertEqual(tab.evaluate('document.activeElement.id'), 'clienteBusca')
                for width in (1366, 390, 320):
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=width, height=900,
                        deviceScaleFactor=1, mobile=width < 700))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    if width == 1366:
                        self.assertTrue(tab.evaluate("Math.abs(document.querySelector('.titulo-venda h2').getBoundingClientRect().top-document.querySelector('#avisoPendenciasEntrega').getBoundingClientRect().top)<20"))
                tab.call('Emulation.setDeviceMetricsOverride', dict(width=1366, height=900, deviceScaleFactor=1, mobile=False))
                altura = tab.evaluate("document.querySelector('.topo-venda').getBoundingClientRect().height")
                # Resolver envia somente GET. Nenhuma pendência real é usada aqui.
                tab.evaluate("document.querySelector('#avisoPendenciasEntrega a').click()")
                tab.wait("location.pathname==='/entregas/pendencias/' && !!document.querySelector('[data-resolver-form]')")
                tab.call('Page.navigate', {'url': self.live_server_url + '/vendas/'})
                tab.wait("!!document.querySelector('#avisoPendenciasEntrega:not([hidden])')")
                m.EntregaChecklistItem.objects.filter(pk=c.pk).update(entregue=True)
                m.EntregaRotaItem.objects.filter(pk=b.pk).update(status='entregue', conferido_cliente=True)
                tab.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                tab.wait("document.querySelector('#avisoPendenciasEntrega').hidden")
                self.assertEqual(tab.evaluate("document.querySelector('.topo-venda').getBoundingClientRect().height"), altura)
            finally:
                chrome.stop()

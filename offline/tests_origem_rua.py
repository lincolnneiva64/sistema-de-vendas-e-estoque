"""Origem comprovada e consultas internas; apenas fixtures descartáveis."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.template import Context, Template
from django.template.loader import get_template, render_to_string
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from estoque import models as m
from estoque.services.vendas import criar_ou_atualizar_venda
from .browser_support import Chrome
from .models import OperacaoSincronizacao
from .origem_rua import identificar
from .rua_descarga import processar, referencia_bloco
from .tests_descarga_rua import Common

RUA = '2026-12-08T11:12:13-03:00'
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


class OrigemFixture(Common):
    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(PAGAMENTO_PIX={
            'chave': '00000000000', 'titular': 'Favorecido fictício', 'banco': 'Banco de teste'}))

    def comprovante(self, tipo, registro, **extra):
        cmd = self.command({}, tipo)
        cmd['created_at'] = RUA
        dados = dict(operation_id=cmd['operation_id'], device_id=cmd['device_id'], actor=self.user,
            environment_id='testserver', type=tipo, schema_version=1, aggregate_id=cmd['aggregate_id'],
            payload=cmd['payload'], payload_hash='f'*64, comando=cmd, status='confirmada',
            resultado={'record_id': registro}, concluido_em=timezone.now())
        dados.update(extra)
        return OperacaoSincronizacao.objects.create(**dados)


class OrigemRuaTests(OrigemFixture, TestCase):
    def test_somente_comprovante_confirmado_identifica_pedido(self):
        op = self.comprovante('modo_rua.pedido', self.pedido.pk)
        outro = m.Pedido.objects.create(cliente=self.cliente, data_pedido=self.hoje)
        self.comprovante('modo_rua.pedido', outro.pk, status='conflito')
        identificar([self.pedido, outro], 'pedido')
        self.assertFalse(outro.origens_modo_rua)
        origem = self.pedido.origens_modo_rua[0]
        self.assertEqual(origem['referencia'], str(op.operation_id))
        self.assertEqual(origem['registro_rua'], datetime.fromisoformat(RUA))
        self.assertEqual(origem['confirmado_servidor'], op.concluido_em)
        self.assertEqual(origem['usuario'], self.user.username)
        # Nova consulta do banco, sem depender de memória/sessão do dispositivo.
        relido = m.Pedido.objects.get(pk=self.pedido.pk)
        identificar(relido, 'pedido')
        self.assertEqual(relido.origens_modo_rua, self.pedido.origens_modo_rua)

    def test_horario_ausente_nao_e_inventado_e_fuso_distingue_dispositivo_servidor(self):
        op = self.comprovante('modo_rua.pedido', self.pedido.pk)
        identificar(self.pedido, 'pedido')
        html = render_to_string('estoque/includes/origem_modo_rua.html',
            {'origens': self.pedido.origens_modo_rua, 'detalhes': True})
        self.assertIn('08/12/2026 às 11:12:13', html)
        self.assertIn('horário informado pelo dispositivo', html)
        self.assertIn('Descarregamento confirmado (servidor)', html)
        self.assertIn('Belém', html)
        OperacaoSincronizacao.objects.filter(pk=op.pk).update(comando={})
        identificar(self.pedido, 'pedido')
        self.assertIsNone(self.pedido.origens_modo_rua[0]['registro_rua'])

    def test_pagamentos_mistos_identificados_individualmente_sem_marcar_legado(self):
        self.comprovante('modo_rua.recebimento', 123)
        pagamentos = [{'id': 123, 'tipo': 'operacao'}, {'id': 124, 'tipo': 'operacao'},
                      {'id': 'legado-123', 'tipo': 'legado'}]
        identificar(pagamentos, 'recebimento')
        self.assertTrue(pagamentos[0]['origens_modo_rua'])
        self.assertFalse(pagamentos[1]['origens_modo_rua'])
        self.assertFalse(pagamentos[2]['origens_modo_rua'])

    def test_venda_requer_referencia_explicita_ao_pedido_comprovado(self):
        self.comprovante('modo_rua.pedido', self.pedido.pk)
        rua, online, sem_evidencia = self.notas[:3]
        m.EventoVenda.objects.create(venda=rua, tipo_evento='venda_gravada', canal='sistema',
            descricao=f'Venda gravada com sucesso. Estoque baixado para os itens vendidos. Pedido de origem #{self.pedido.pk}.')
        m.EventoVenda.objects.create(venda=online, tipo_evento='observacao', canal='sistema',
            descricao=f'Pedido #{self.pedido.pk} Modo Rua')
        identificar([rua, online, sem_evidencia], 'venda')
        self.assertEqual(rua.origens_modo_rua[0]['pedido_id'], self.pedido.pk)
        self.assertFalse(online.origens_modo_rua)
        self.assertFalse(sem_evidencia.origens_modo_rua)
        html = render_to_string('estoque/includes/origem_modo_rua.html', dict(
            origens=rua.origens_modo_rua, detalhes=True, efetivada_em=rua.criado_em, efetivada_por='Operador teste'))
        self.assertIn('Pedido registrado na rua', html)
        self.assertIn('Venda efetivada no servidor', html)
        self.assertIn(reverse('estoque:pedido_detalhe', args=[self.pedido.pk]), html)

    def test_parcial_historica_com_evento_explicito_preserva_origem(self):
        self.comprovante('modo_rua.pedido', self.pedido.pk)
        venda = self.notas[0]
        m.EventoVenda.objects.create(venda=venda, canal='sistema', tipo_evento='pedido_parcial',
            descricao=f'Venda gerada parcialmente a partir do Pedido #{self.pedido.pk}.\nItens pendentes do pedido:\n- Teste')
        identificar(venda, 'venda')
        self.assertEqual(venda.origens_modo_rua[0]['pedido_id'], self.pedido.pk)

    def test_checklist_preserva_operacoes_fases_e_horarios_individuais(self):
        for fase in ['carregamento', 'entrega']:
            self.comprovante('modo_rua.checklist_entrega', self.entrega.pk, payload={'fase': fase})
        identificar(self.entrega, 'checklist')
        self.assertEqual([o['fase'] for o in self.entrega.origens_modo_rua], ['carregamento', 'entrega'])
        self.assertEqual(len({o['referencia'] for o in self.entrega.origens_modo_rua}), 2)

    def test_consulta_em_lote_sem_n_mais_um_e_carga_sem_consultas_adicionais(self):
        self.comprovante('modo_rua.pedido', self.pedido.pk)
        m.EventoVenda.objects.create(venda=self.notas[0], canal='sistema', tipo_evento='venda_gravada',
            descricao=f'Venda gravada com sucesso. Estoque baixado para os itens vendidos. Pedido de origem #{self.pedido.pk}.')
        for quantidade in [1, 100]:
            with self.assertNumQueries(1):
                identificar([self.pedido]*quantidade, 'pedido')
            with self.assertNumQueries(2):
                identificar(self.notas[:1]*quantidade, 'venda')
        trecho = Template("{% load origem_modo_rua %}{% origens_rua objetos 'pedido' %}")
        with self.assertNumQueries(0):
            trecho.render(Context({'rua_shell': True, 'objetos': [self.pedido]}))

    def test_telas_internas_e_templates_compilam_sem_vazar_para_whatsapp(self):
        self.comprovante('modo_rua.pedido', self.pedido.pk)
        response = self.client.get(reverse('estoque:pedido_detalhe', args=[self.pedido.pk]))
        self.assertContains(response, 'Modo Rua')
        self.assertContains(response, 'horário informado pelo dispositivo')
        for arquivo in ['pedidos_lista', 'vendas_consulta', 'venda_detalhe', 'receber_cliente',
                        'receber_cliente_confirmado', 'receber_cliente_recebimentos_dia',
                        'receber_cliente_recebimentos_rota', 'entrega_checklist', 'entrega_checklist_cliente']:
            get_template('estoque/' + arquivo + '.html')
        from estoque.views import _gerar_nota_whatsapp_imagem
        venda = self.notas[0]
        venda.refresh_from_db()
        venda.refresh_from_db()
        m.EventoVenda.objects.create(venda=venda, canal='sistema', tipo_evento='venda_gravada',
            descricao=f'Venda gravada com sucesso. Estoque baixado para os itens vendidos. Pedido de origem #{self.pedido.pk}.')
        antes = _gerar_nota_whatsapp_imagem(venda).getvalue()
        identificar(venda, 'venda')
        self.assertTrue(venda.origens_modo_rua)
        self.assertEqual(_gerar_nota_whatsapp_imagem(venda).getvalue(), antes)


class OrigemDescargaTests(OrigemFixture, TransactionTestCase):
    def test_recebimento_misto_mesma_nota_e_recibo_sem_metadados_internos(self):
        from estoque import views
        row = m.ContaReceber.objects.get(cliente=self.cliente)
        payload = dict(cliente_id=self.cliente.pk, data_recebimento=str(self.hoje), valor='1.00',
            responsavel_snapshot=self.user.username,
            forma_pagamento='Dinheiro', destino_diferenca='troco', confirmar_credito=False,
            selecionadas=[], credito_gerado='0.00',
            saldo_anterior='4.00', saldo_apos='3.00', depende_de=[],
            distribuicao=[dict(token='conta:'+str(row.pk), tipo='conta', id=row.pk, valor=100,
                              saldo_anterior=400, referencia_carga=str(row.atualizado_em))])
        cmd = self.command(payload, 'modo_rua.recebimento', str(self.cliente.pk))
        resultado, status = processar(cmd, self.user)
        self.assertEqual(status, 200, resultado)
        rua = m.OperacaoRecebimentoCliente.objects.get(pk=resultado['record_id'])
        online = views._criar_operacao_recebimento_cliente(self.cliente, Decimal('1.00'), self.hoje, 'Dinheiro',
            destino_diferenca='troco', usuario=self.user)['operacao']
        pagamentos = list(row.recebimentos.order_by('pk'))
        identificar([rua, online], 'recebimento')
        self.assertTrue(rua.origens_modo_rua)
        self.assertFalse(online.origens_modo_rua)
        self.assertEqual({p.operacao_id for p in pagamentos}, {rua.pk, online.pk})
        resposta = self.client.get(reverse('estoque:receber_cliente_confirmado', args=[self.cliente.pk, rua.pk]))
        self.assertContains(resposta, 'horário informado pelo dispositivo')
        self.assertContains(resposta, str(cmd['operation_id']))
        lista = self.client.get(reverse('estoque:receber_cliente_recebimentos_dia'))
        self.assertContains(lista, 'class="origem-modo-rua"', count=1)
        pendentes = self.client.get(reverse('estoque:recebimentos_recibos_pendentes'))
        self.assertContains(pendentes, 'class="origem-modo-rua"', count=1)
        dados = views._dados_comprovante_operacao_recebimento(rua)
        antes = views._gerar_comprovante_recebimento_imagem(dados).getvalue()
        identificar(rua, 'recebimento')
        self.assertEqual(views._gerar_comprovante_recebimento_imagem(
            views._dados_comprovante_operacao_recebimento(rua)).getvalue(), antes)

    def test_checklist_descarregado_tem_rastro_persistido_sem_duplicar_eventos(self):
        self.entrega.refresh_from_db()
        rows = list(self.entrega.checklist_itens.select_related('item_venda__produto'))
        payload = dict(rota_id=self.rota.pk, venda_id=self.entrega.venda_id, fase='entrega',
            base_carga=referencia_bloco(self.entrega, rows), depende_de=[],
            itens=[dict(item_venda_id=r.item_venda_id, valor=True) for r in rows],
            conferido_cliente=True, entrega_concluida=True, observacao='Checklist fictício')
        cmd = self.command(payload, 'modo_rua.checklist_entrega', str(self.entrega.pk))
        resultado, status = processar(cmd, self.user)
        self.assertEqual(status, 200, resultado)
        self.assertEqual(processar(cmd, self.user), (resultado, 200))
        relido = m.EntregaRotaItem.objects.get(pk=self.entrega.pk)
        identificar(relido, 'checklist')
        self.assertEqual(relido.origens_modo_rua[0]['fase'], 'entrega')
        self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='checklist_modo_rua').count(), 1)

    def test_pedido_sincronizado_reenvio_idempotente_e_venda_com_referencia_persistida(self):
        cmd = self.command(self.order_payload())
        cmd['created_at'] = RUA
        primeiro, status = processar(cmd, self.user)
        self.assertEqual(status, 200, primeiro)
        pedido = m.Pedido.objects.get(pk=primeiro['record_id'])
        identificar(pedido, 'pedido')
        origem = deepcopy(pedido.origens_modo_rua)
        self.assertEqual(processar(cmd, self.user), (primeiro, 200))
        identificar(pedido, 'pedido')
        self.assertEqual(pedido.origens_modo_rua, origem)
        dados = dict(cliente_id=self.cliente.pk, data_venda=str(self.hoje),
            data_vencimento=str(self.hoje), tipo_pagamento='A prazo', operador=self.operador.nome,
            pedido_id=pedido.pk, itens=self.order_payload()['itens'])
        dados['itens'][0]['produto_nome'] = self.p1.nome
        venda = criar_ou_atualizar_venda(usuario=self.user, dados=dados).venda
        identificar(venda, 'venda')
        self.assertEqual(venda.origens_modo_rua[0]['pedido_id'], pedido.pk)
        self.assertEqual(m.EventoVenda.objects.filter(venda=venda, tipo_evento='venda_gravada').count(), 1)
        self.assertEqual(venda.origens_modo_rua[0]['registro_rua'], datetime.fromisoformat(RUA))


@skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
class OrigemRuaBrowserTests(OrigemFixture, StaticLiveServerTestCase):
    host = '127.0.0.1'

    def test_etiqueta_discreta_e_rastro_desktop_mobile(self):
        self.comprovante('modo_rua.pedido', self.pedido.pk)
        self.comprovante('modo_rua.checklist_entrega', self.entrega.pk, payload={'fase': 'entrega'})
        m.EventoVenda.objects.create(venda=self.notas[0], canal='sistema', tipo_evento='venda_gravada',
            descricao=f'Venda gravada com sucesso. Estoque baixado para os itens vendidos. Pedido de origem #{self.pedido.pk}.')
        with TemporaryDirectory(prefix='origem-rua-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie', {'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value, 'url': self.live_server_url})
                for largura in [1366, 390]:
                    tab.call('Emulation.setDeviceMetricsOverride', {'width': largura, 'height': 850,
                        'deviceScaleFactor': 1, 'mobile': largura < 500})
                    tab.call('Page.navigate', {'url': self.live_server_url + reverse('estoque:pedido_detalhe', args=[self.pedido.pk])})
                    tab.wait('!!document.querySelector(".rastro-modo-rua")')
                    self.assertEqual(tab.evaluate('document.querySelector(".origem-modo-rua").textContent.trim()'), '🚚 Modo Rua')
                    self.assertEqual(tab.evaluate('getComputedStyle(document.querySelector(".origem-modo-rua")).color'), 'rgb(107, 56, 148)')
                    self.assertTrue(tab.evaluate('document.querySelector(".rastro-modo-rua").textContent.includes("Descarregamento confirmado (servidor)")'))
                    for nome, args, rastro in [
                        ('pedidos', [], False), ('consultar_vendas', [], False),
                        ('venda_detalhe', [self.notas[0].pk], True),
                        ('entrega_rota_checklist_item', [self.rota.pk, self.entrega.pk], True),
                    ]:
                        with self.subTest(largura=largura, tela=nome):
                            tab.call('Page.navigate', {'url': self.live_server_url + reverse('estoque:'+nome, args=args)})
                            tab.wait('!!document.querySelector(".origem-modo-rua")')
                            self.assertEqual(tab.evaluate('getComputedStyle(document.querySelector(".origem-modo-rua")).color'), 'rgb(107, 56, 148)')
                            if rastro:
                                self.assertTrue(tab.evaluate('document.querySelector(".rastro-modo-rua").textContent.includes("Descarregamento confirmado (servidor)")'))
            finally:
                chrome.stop()

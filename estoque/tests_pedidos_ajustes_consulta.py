"""Consulta/cancelamento apenas em banco descartável; nenhum servidor Django extra."""
import re
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from offline.browser_support import Chrome
from offline.models import OperacaoSincronizacao
from . import models as m
from .tests_protecao_custos_cadastro import CadastroCustosTests

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


class AjustesPedidosTests(TestCase):
    def setUp(self):
        CadastroCustosTests.setUp(self)
        self.enterContext(override_settings(MIDDLEWARE=[*settings.MIDDLEWARE,
            'sistema.acesso.AcessoComercialMiddleware']))
        self.cliente = m.Cliente.objects.create(nome='Cliente fictício dos pedidos', bairro='Rota teste')
        self.produto = m.Produto.objects.create(nome='Produto fictício dos pedidos', unidade_compra='UN',
            preco_compra=Decimal('5'), preco_vista=Decimal('8'), preco_prazo=Decimal('9'), quantidade=10)
        self.pedido = self.criar_pedido()
        self.venda = m.Venda.objects.create(cliente=self.cliente, data_venda=timezone.localdate(),
            tipo_pagamento='Pix', total=Decimal('8'))
        self.url = reverse('estoque:pedidos')
        self.filtros = self.url + '?status=aberto&localidade=Rota+teste&cliente_id=' + str(self.cliente.pk)
        OperacaoSincronizacao.objects.create(operation_id=uuid4(), device_id=uuid4(), actor=self.user,
            environment_id='teste-isolado', type='modo_rua.pedido', schema_version=1, aggregate_id=str(uuid4()),
            payload={}, payload_hash='a'*64, comando={'created_at':timezone.now().isoformat()},
            status='confirmada', resultado={'record_id':self.pedido.pk}, concluido_em=timezone.now())
        m.EventoVenda.objects.create(venda=self.venda, canal='sistema', tipo_evento='venda_gravada',
            descricao=f'Venda gravada com sucesso. Estoque baixado para os itens vendidos. Pedido de origem #{self.pedido.pk}.')

    def criar_pedido(self, status='aberto'):
        pedido = m.Pedido.objects.create(cliente=self.cliente, data_pedido=timezone.localdate(), status=status)
        m.ItemPedido.objects.create(pedido=pedido, produto=self.produto, quantidade=1, unidade='UN',
                                   preco_unitario=8, valor_total=8)
        return pedido

    def efeitos(self):
        return {modelo.__name__: list(modelo.objects.order_by('pk').values()) for modelo in
            (m.Produto, m.Venda, m.ItemVenda, m.ContaReceber, m.MovimentoFinanceiro)}

    def test_cancelar_reutiliza_endpoint_csrf_confirmacao_e_filtros(self):
        response = self.client.get(self.filtros)
        self.assertContains(response, 'form-cancelar-pedido-lista')
        self.assertContains(response, reverse('estoque:pedido_cancelar', args=[self.pedido.pk]))
        self.assertContains(response, 'csrfmiddlewaretoken')
        self.assertContains(response, 'Cancelar o pedido #')
        self.assertContains(response, self.filtros.replace('&', '&amp;'))
        antes = self.efeitos()
        for _ in range(2):
            resposta = self.client.post(reverse('estoque:pedido_cancelar', args=[self.pedido.pk]), {'next':self.filtros})
            self.assertEqual(resposta.status_code, 302)
            self.assertEqual(resposta.url, self.filtros)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'cancelado')
        self.assertEqual(antes, self.efeitos())

    def test_convertido_sem_botao_e_cancelamento_rejeitado(self):
        pedido = self.criar_pedido('convertido_em_venda')
        response = self.client.get(self.url + '?status=convertido_em_venda')
        self.assertNotContains(response, 'class="form-cancelar-pedido-lista"')
        antes = self.efeitos()
        self.client.post(reverse('estoque:pedido_cancelar', args=[pedido.pk]), {'next':self.filtros})
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, 'convertido_em_venda')
        self.assertEqual(antes, self.efeitos())

    def test_parcial_cancela_somente_saldo_sem_alterar_venda(self):
        pedido = self.criar_pedido('parcial')
        response = self.client.get(self.url + '?status=parcial')
        self.assertContains(response, 'As vendas já geradas serão preservadas.')
        antes = self.efeitos()
        self.client.post(reverse('estoque:pedido_cancelar', args=[pedido.pk]), {'next':self.url+'?status=parcial'})
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, 'cancelado')
        self.assertEqual(antes, self.efeitos())

    def test_permissoes_metodo_e_csrf_preservados(self):
        url = reverse('estoque:pedido_cancelar', args=[self.pedido.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(url).status_code, 403)
        comum = get_user_model().objects.create_user('consulta-sem-autorizacao')
        self.client.force_login(comum)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'aberto')

    def test_etiquetas_no_cabecalho_e_historico_com_rastro_preservado(self):
        for nome, pk in [('pedido_detalhe',self.pedido.pk), ('venda_detalhe',self.venda.pk)]:
            with self.subTest(tela=nome):
                response = self.client.get(reverse('estoque:'+nome,args=[pk]))
                self.assertContains(response, 'class="origem-modo-rua origem-modo-rua-maior"', count=2)
                self.assertContains(response, 'class="rastro-modo-rua"', count=1)
                self.assertContains(response, 'Descarregamento confirmado (servidor)')

    @skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
    def test_geometria_desktop_mobile_sem_servidor_adicional_ou_envio(self):
        html = self.client.get(self.filtros).content.decode()
        # HTML/CSS originais renderizados com fixtures, sem rede nem operações comerciais.
        css = (Path(settings.BASE_DIR)/'static/estoque/origem-modo-rua.css').read_text(encoding='utf-8')
        html = re.sub(r'<link[^>]+href="[^"]*origem-modo-rua\.css"[^>]*>', lambda _: '<style>'+css+'</style>', html)
        html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S|re.I)
        with TemporaryDirectory(prefix='pedido-layout-',ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME,profile).start()
            try:
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setBlockedURLs', {'urls':['http://*','https://*']})
                for largura in [1600,1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride', {'width':largura,'height':900,
                        'deviceScaleFactor':1,'mobile':largura<500})
                    frame = tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                    tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                    resultado = tab.evaluate('''(() => {
                        const b=document.querySelector('.pedido-identidade .origem-modo-rua');
                        const n=document.querySelector('.pedido-identidade .pedido-id');
                        const c=b.closest('td'); const a=document.querySelector('.form-cancelar-pedido-lista');
                        const rb=b.getBoundingClientRect(),rn=n.getBoundingClientRect(),rc=c.getBoundingClientRect();
                        window.confirm=()=>false;
                        const bloqueado=!a.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
                        return {abaixo:rb.top>=rn.bottom,centralizado:Math.abs((rb.left+rb.right)-(rn.left+rn.right))<2,
                            contido:rb.right<=rc.right-6,fonte:getComputedStyle(b).fontSize,
                            semTransbordamento:document.documentElement.scrollWidth<=innerWidth+1,
                            confirmacao:bloqueado && !a.querySelector('button').disabled};
                    })()''')
                    self.assertEqual(resultado,dict(abaixo=True,centralizado=True,contido=True,fonte='14px',
                                                   semTransbordamento=True,confirmacao=True),largura)
            finally:
                chrome.stop()

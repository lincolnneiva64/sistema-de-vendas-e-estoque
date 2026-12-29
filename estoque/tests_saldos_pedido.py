import base64
import os
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase
from django.urls import reverse

from . import models as m
from .services import saldos_pedido as sp
from .services.vendas import criar_ou_atualizar_venda
from .services.exportacao_compras import pendencias


class Cenario:
    def setUp(self):
        self.u = get_user_model().objects.create_superuser('gestora', '', 'teste')
        self.client.force_login(self.u)
        self.c = m.Cliente.objects.create(nome='Mercado das Flores')
        self.p = m.Pedido.objects.create(cliente=self.c, data_pedido=sp.hoje()-timedelta(days=16))
        self.url = reverse('estoque:pedido_encerrar_pendencia', args=[self.p.pk])

    def item(self, nome, qtd, saldo, un='UN', fator=0):
        produto = m.Produto.objects.create(nome=nome, quantidade=D(saldo), preco_compra=1,
            preco_vista=10, preco_prazo=11, unidade_compra='CX' if fator else un,
            unidade_venda_1='CX' if fator else un, unidade_venda_2=un if fator else '',
            vende_fracionado=bool(fator), fator_conversao=fator)
        self.p.total += D(qtd)*10
        self.p.save()
        return m.ItemPedido.objects.create(pedido=self.p, produto=produto, quantidade=D(qtd),
            unidade=un, preco_unitario=10, valor_total=D(qtd)*10)

    def vender(self, *pares, venda=None):
        itens = []
        for i, q in pares:
            anterior = venda.itens.filter(produto=i.produto).first() if venda else None
            itens.append(dict(produto_id=i.produto_id, produto_nome=i.produto.nome, unidade=i.unidade,
                preco_unitario='10', quantidade=str(q), item_id=anterior.pk if anterior else ''))
        dados = dict(cliente_id=self.c.pk, data_venda=str(sp.hoje()),
            data_vencimento=str(sp.hoje()+timedelta(days=10)), tipo_pagamento='A prazo',
            operador='Teste', itens=itens, pedido_id=None if venda else self.p.pk,
            venda_id=venda.pk if venda else None)
        return criar_ou_atualizar_venda(usuario=self.u, dados=dados).venda

    def post(self, **dados):
        self.p.refresh_from_db()
        return self.client.post(self.url, dict(versao=self.p.atualizado_em.isoformat(), **dados))


class Saldos(Cenario, TestCase):
    def test_fracoes(self):
        a = self.item('Ovos',4,1,'CB',12)
        b = self.item('Sabão',5,1,'UN',24)
        c = self.item('Sabão floral',5,2,'UN',24)
        d = self.item('Peso','1.004','1.003','KG')
        v = self.vender((a,4),(b,5),(c,5),(d,'1.004'))
        self.assertEqual(list(v.itens.order_by('pk').values_list('quantidade',flat=True)), [4,5,5,D('1.003')])
        self.assertEqual(list(self.p.itens.order_by('pk').values_list('quantidade',flat=True)), [0,0,0,D('.001')])

    def test_disponibilidade_fracionada_e_peso(self):
        a = self.item('Sabão',5,'0.125','UN',24)
        self.assertEqual(sp.quantidade_atendivel(a.produto,'UN',D(5),D('.125')), (3,D('.125')))
        b = self.item('Perecível','1.004','1.003','KG')
        self.assertEqual(sp.quantidade_atendivel(b.produto,'KG',D('1.004'),D('1.003'))[0],D('1.003'))
        self.assertEqual(sp.quantidade_atendivel(a.produto,'UN',D('.008'),D(1))[0],None)

    def test_multiplas_reducao_remocao_cancelamento(self):
        a = self.item('Macarrão',10,18)
        b = self.item('Mortadela',2,4)
        v = self.vender((a,5),(b,2))
        self.vender((a,5))
        self.p.refresh_from_db()
        self.assertEqual(self.p.status, 'convertido_em_venda')
        self.vender((a,4), venda=v)
        self.assertEqual(list(self.p.itens.values_list('quantidade', flat=True)), [1,2])
        self.client.post(reverse('estoque:venda_cancelar',args=[v.pk]), dict(
            motivo_padrao='Cliente desistiu da compra', confirmacao_cancelamento='CANCELAR', ciencia_cancelamento='1'))
        v.refresh_from_db()
        self.assertTrue(v.cancelada)
        self.assertEqual(list(self.p.itens.values_list('quantidade',flat=True)), [5,2])

    def test_encerramento_parcial_e_integral(self):
        a = self.item('Macarrão',10,18)
        b = self.item('Carne',4,10)
        v = self.vender((a,5),(b,2))
        self.post(acao='encerrar',item=a.pk,motivo='Desistência',confirmar='sim')
        self.vender((a,4),(b,1),venda=v)
        self.assertEqual(list(self.p.itens.values_list('quantidade',flat=True)), [1,3])
        antes = list(m.Produto.objects.values_list('quantidade',flat=True))
        self.assertEqual(pendencias({a.produto_id:a.produto,b.produto_id:b.produto})[0][b.produto_id],3)
        self.post(acao='encerrar', item='todos', motivo='Prazo', confirmar='sim')
        self.p.refresh_from_db()
        self.assertEqual(self.p.status, 'encerrado')
        from .views import _quantidades_pedidos_abertos_por_produto_em_unidade_base
        self.assertFalse(_quantidades_pedidos_abertos_por_produto_em_unidade_base(
            [a.produto_id,b.produto_id], sp.ATIVOS))
        self.assertEqual(pendencias({a.produto_id:a.produto,b.produto_id:b.produto})[1],[])
        self.assertEqual(list(m.Produto.objects.values_list('quantidade',flat=True)), antes)
        self.assertEqual(self.p.pendencias_encerradas.count(),3)
        self.assertIn('gestora',self.p.pendencias_encerradas.first().motivo)

    def test_reenvio_encerramento_e_edicao_posterior(self):
        a = self.item('Produto A',10,12)
        v = self.vender((a,5))
        self.p.refresh_from_db()
        dados = dict(acao='encerrar', motivo='Desistência', confirmar='sim', item='todos',
                     versao=self.p.atualizado_em.isoformat())
        self.client.post(self.url,dados)
        self.client.post(self.url,dados)
        self.vender((a,3),venda=v)
        self.p.refresh_from_db()
        self.assertEqual(self.p.pendencias_encerradas.count(),1)
        self.assertEqual(self.p.status,'encerrado')
        self.assertEqual(self.p.total,0)

    def test_pedido_aberto_sem_baixa_e_fora_da_fila(self):
        a = self.item('Café',5,12)
        b = self.item('Biscoito',4,9)
        self.assertEqual(sp.avisos_painel(),1)
        self.post(acao='manter',revisao=sp.hoje()+timedelta(days=1))
        self.assertEqual(sp.avisos_painel(),0)
        self.post(acao='encerrar',item=a.pk,confirmar='sim',motivo='Troca solicitada')
        self.p.refresh_from_db()
        self.assertEqual(self.p.total,40)
        tela = self.client.get(reverse('estoque:pedido_editar',args=[self.p.pk]))
        self.assertEqual([i['produto_id'] for i in tela.context['pedido_itens_iniciais']], [b.produto_id])
        self.assertEqual(self.p.status,'aberto')
        self.assertEqual(self.p.itens.count(),2)
        self.assertFalse(m.Venda.objects.exists())
        self.assertFalse(m.ContaReceber.objects.exists())
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())
        self.assertEqual(m.Produto.objects.get(pk=a.produto_id).quantidade,12)

    def test_revisao_somente_quando_pertinente(self):
        item = self.item('Farinha', 5, 3)
        url = reverse('estoque:pedido_detalhe', args=[self.p.pk])
        fila = reverse('estoque:pedidos')
        for dias, status, permitido in [(0,'aberto',False),(7,'aberto',False),
                                          (8,'aberto',True),(0,'parcial',True)]:
            self.p.data_pedido = sp.hoje()-timedelta(days=dias)
            self.p.status = status
            self.p.save()
            detalhe = self.client.get(url)
            self.assertEqual('Revisar saldo' in detalhe.content.decode(),permitido)
            self.assertEqual('Revisar saldo' in self.client.get(fila).content.decode(),permitido)
            self.assertNotContains(detalhe, 'Disponível agora')
            revisao = self.client.get(url, {'revisar_saldo':1})
            self.assertEqual('Disponível agora' in revisao.content.decode(),permitido)
            self.assertContains(revisao,'<table',count=1)
        item.produto.quantidade = 0
        item.produto.save()
        self.assertContains(self.client.get(url, {'revisar_saldo':1}),'Sem saldo livre')

    def test_revisao_recalcula_fila_e_conversao_confere_estoque(self):
        item = self.item('Café', 10, 10)
        url = reverse('estoque:pedido_detalhe',args=[self.p.pk])
        self.assertNotContains(self.client.get(url),'saldo-atual')
        item.produto.quantidade = D('4')
        item.produto.save()
        revisao = self.client.get(url, {'revisar_saldo':1})
        self.assertContains(revisao,'Parcial · 4 UN')
        item.produto.quantidade = D('2')
        item.produto.save()
        venda = self.vender((item,10))
        self.assertEqual(venda.itens.get().quantidade,2)
        item.refresh_from_db()
        self.assertEqual(item.quantidade,8)
        self.assertContains(self.client.get(url, {'revisar_saldo':1}),'Sem saldo livre')

    def test_fila_e_revisao(self):
        a = self.item('Macarrão',10,12)
        outro = m.Pedido.objects.create(cliente=self.c, data_pedido=sp.hoje())
        m.ItemPedido.objects.create(pedido=outro, produto=a.produto, quantidade=8, unidade='UN',
            preco_unitario=10,valor_total=80)
        sp.sinalizar([outro])
        self.assertEqual(outro.itens_alerta[0].disponivel,2)
        self.assertEqual([sp.status_idade(i) for i in (7,8,14,15)],['Normal','Atenção','Atenção','Revisar'])
        original = self.p.data_pedido
        self.post(acao='manter',revisao=sp.hoje()+timedelta(days=2))
        self.p.refresh_from_db()
        sp.sinalizar([self.p])
        self.assertEqual(self.p.revisao,sp.hoje()+timedelta(days=2))
        self.assertEqual(original,self.p.data_pedido)
        self.post(acao='encerrar',item='todos')
        self.assertFalse(self.p.pendencias_encerradas.exists())
        self.assertContains(self.client.get(reverse('estoque:pedidos')), 'Revisar saldo')


class Interface(Cenario, StaticLiveServerTestCase):
    def test_pedido(self):
        from . import tests_compra_mobile_total_browser as mobile
        self.item('Macarrão 400 g',10,5)
        self.item('Café 100 g',4,8)
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = mobile.Chrome(mobile.CHROME,perfil).start()
            try:
                for largura in (390,1366):
                    tab = chrome.tab()
                    tab.call('Network.enable')
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=844,deviceScaleFactor=1,mobile=largura<800))
                    tab.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
                    for pagina, url in [('fila',reverse('estoque:pedidos')), ('detalhe',reverse('estoque:pedido_detalhe',args=[self.p.pk]))]:
                        tab.call('Page.navigate',dict(url=self.live_server_url+url))
                        if pagina=='detalhe':
                            from .tests_lembrete import foto
                            tab.wait("document.readyState==='complete' && !!document.querySelector('#itens-pedido')")
                            self.assertFalse(tab.evaluate("!!document.querySelector('#decisao-pedido')"))
                            foto(tab,'pedido-limpo-'+str(largura))
                            tab.evaluate("""document.querySelector('a[href*="revisar_saldo=1"]').click();true""")
                            tab.wait("document.readyState==='complete' && !!document.querySelector('#decisao-pedido')?.offsetHeight")
                            self.assertEqual(tab.evaluate("document.querySelectorAll('table').length"),1)
                            self.assertEqual(tab.evaluate("document.querySelectorAll('.saldo-atual').length"),2)
                            self.assertTrue(tab.evaluate("document.body.innerText.includes('Parcial · 5 UN') && document.body.innerText.includes('Integral')"))
                            self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                        else:
                            tab.wait("document.readyState==='complete' && !!document.querySelector('.saldo-comercial details')")
                            tab.evaluate("document.querySelector('.saldo-comercial details').open=true;true")
                        tab.evaluate("window.scrollTo({top:document.querySelector('.saldo-comercial').getBoundingClientRect().top+scrollY-50,behavior:'instant'});true")
                        self.assertTrue(tab.evaluate("document.querySelector('.saldo-comercial').getBoundingClientRect().right<=innerWidth+1"))
                        if os.environ.get('PEDIDOS_FOTOS'):
                            d = Path(os.environ['PEDIDOS_FOTOS'])
                            d.mkdir(exist_ok=True)
                            (d/f'{pagina}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate("document.querySelector('#encerrar-saldo summary').click();true")
                    tab.wait("!!document.querySelector('.saldo-escolha input').offsetHeight")
                    tab.evaluate("document.querySelector('.saldo-escolha input').click();true")
                    self.assertTrue(tab.evaluate("""new FormData(document.querySelector('#form-encerrar-saldo')).get('item')
                        ===document.querySelector('.saldo-escolha input').value"""))
                    self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                    if largura == 390:
                        continue
                    tab.evaluate("""const f=document.querySelector('#itens-pedido form');
                        f.closest('details').open=true;f.revisao.value=f.revisao.min;
                        f.querySelector('button').click();true""")
                    tab.wait("document.body.innerText.includes('Revisão agendada para')")
                    tab.evaluate("""const f2=document.querySelector('#encerrar-saldo form');
                        f2.closest('details').open=true;document.querySelector('.saldo-escolha input').click();
                        f2.motivo.value='Decisão comercial';f2.confirmar.checked=true;
                        f2.querySelector('button').click();true""")
                    tab.wait("document.body.innerText.includes('Decisão comercial')")
                    self.assertEqual(tab.evaluate("document.querySelectorAll('table').length"),1)
                self.assertEqual(self.p.pendencias_encerradas.count(),1)
            finally:
                chrome.stop()

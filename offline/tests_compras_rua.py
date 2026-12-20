from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TransactionTestCase, override_settings

from estoque import models as m
from . import tests_modo_rua as rua
from .rua import REQUIRED
from .rua_compartilhados import LeitorPaginas
from .rua_recursos import validar_links

INDEX = '/compras/listas-fornecedor/'


class Compras(rua.Fixtures):

    def setUp(self):
        super().setUp()
        self.url = '/api/modo-rua/carga/?paginas=blocos1&incremental=1&device_id=' + str(uuid4())
        self.dia = date(2026, 12, 18)
        self.a = self.lista('Distribuidora Norte')
        self.b = self.lista('Atacado Sul', 'enviada')
        m.ProdutoFornecedor.objects.create(produto=self.p1, fornecedor=m.Fornecedor.objects.create(nome='Vínculo local'))
        self.ver = f'{INDEX}{self.a.pk}/ver/'
        m.Produto.objects.filter(pk=self.p1.pk).update(quantidade='8.125', preco_compra='13.21',
            preco_vista='16.22', preco_prazo='17.23', estoque_minimo=3, unidade_compra='KG')
        for status, preco in [('finalizada',21), ('aberta',22), ('finalizada',23), ('finalizada',24),
                              ('rascunho',91), ('cancelada',92), ('finalizacao_iniciada',93)]:
            compra = m.Compra.objects.create(fornecedor=self.a.fornecedor, status=status, data_compra=self.dia)
            m.ItemCompra.objects.create(compra=compra, produto=self.p1, unidade='KG',
                quantidade='1.125', preco_unitario=preco, valor_total=preco * 1.125)

        compra = m.Compra.objects.create(fornecedor=self.b.fornecedor, status='finalizada', data_compra=self.dia)
        m.ItemCompra.objects.create(compra=compra, produto=self.p2, unidade='UN',
                                    quantidade=2, preco_unitario=37, valor_total=74)

    def lista(self, nome, status='aberta'):
        lista = m.ListaCompraFornecedor.objects.create(fornecedor=m.Fornecedor.objects.create(nome=nome),
            data_lista=self.dia, data_inicio_periodo=self.dia, data_fim_periodo=self.dia,
            total_lista='19.50', status=status)
        m.ItemListaCompraFornecedor.objects.create(lista=lista, produto=self.p1, unidade='KG',
            quantidade_sugerida='1.125', quantidade_final='1.5', estoque_atual=99, preco_compra=13, total='19.50')
        return lista

    def carga(self, token=''):
        return self.client.post(self.url, data=token, content_type='text/plain').json()

    def html(self, data, url):
        return LeitorPaginas(data).ler(data['paginas'][url]).decode()


@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ComprasTests(Compras, TransactionTestCase):
    def test_listas_historico_e_atualizacao(self):
        self.lista('Cancelada', 'cancelada')
        encerrada = self.lista('Encerrada', 'finalizada')
        direta = self.lista('Compra direta')
        antiga = self.lista('Origem antiga')
        m.Compra.objects.create(lista_fornecedor=direta, data_compra=self.dia, status='finalizada')
        m.Compra.objects.create(observacao=f'Gerada a partir da Lista de Compras #{antiga.pk}',
                               data_compra=self.dia, status='finalizada')
        m.Compra.objects.create(lista_fornecedor=self.b, data_compra=self.dia, cancelada=True)
        data = self.carga()
        urls = {url for url in data['paginas'] if url.startswith(INDEX)}
        self.assertEqual(urls, {INDEX, self.ver, f'{INDEX}{self.b.pk}/ver/', f'{INDEX}{encerrada.pk}/ver/'})
        online = self.client.get(self.ver).content.decode()
        detalhe = self.html(data, self.ver)
        for valor in ['Distribuidora Norte','18/12/2026','19.50','13.00','24.00','23.00','22.00']:
            self.assertIn(valor, online)
            self.assertIn(valor, detalhe)
        for valor in ['21.00','91.00','92.00','93.00','data-gerar-compra-lista-form="1"']:
            self.assertNotIn(valor, detalhe)
        self.assertIn('8.125 KG', detalhe)
        self.assertIn('1.125', detalhe)
        home = self.html(data, '/')
        self.assertIn('37.00', home.split(f'id="produto-{self.p2.pk}"')[1].split('</tr>')[0])
        for valor in ['Vínculo local','16.22','17.23','13.21','24.00','Sem compras registradas']:
            self.assertIn(valor, home)
        indice = self.html(data, INDEX)
        del data['paginas'][self.ver]
        with self.assertRaises(ValueError):
            validar_links(data, [indice], origens=[INDEX])
        m.Produto.objects.filter(pk=self.p1.pk).update(quantidade=7)
        m.Compra.objects.filter(itens__preco_unitario=24).update(cancelada=True)
        m.ListaCompraFornecedor.objects.filter(pk=self.b.pk).update(status='cancelada')
        novo = self.carga(data['incremental']['indice'])
        self.assertIn('7 KG', self.html(novo, self.ver))
        self.assertNotIn('24.00', self.html(novo, self.ver))
        self.assertIn('21.00', self.html(novo, self.ver))
        self.assertNotIn(f'{INDEX}{self.b.pk}/ver/', novo['paginas'])

    def test_revogacao(self):
        token = self.carga()['incremental']['indice']
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        self.user.groups.clear()
        self.user.user_permissions.clear()
        for nome in (*REQUIRED, 'estoque.view_compra'):
            app, code = nome.split('.')
            self.user.user_permissions.add(Permission.objects.get(content_type__app_label=app,codename=code))
        self.assertEqual(self.client.get(INDEX).status_code, 403)
        data = self.carga(token)
        self.assertFalse(any(url.startswith(INDEX) for url in data['paginas']))
        self.assertNotIn('class="compras-rua"', self.html(data, '/'))
        self.assertEqual(data['incremental']['reutilizadas'], 0)


@skipUnless(Path(rua.CHROME).is_file(), 'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True, PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ComprasBrowser(Compras, StaticLiveServerTestCase):
    open = rua.ModoRuaBrowserTests.open
    loaded = rua.ModoRuaBrowserTests.loaded

    def test_tarde_sem_rede(self):
        with TemporaryDirectory() as profile:
            chrome = rua.Chrome(rua.CHROME, profile).start()
            try:
                self.loaded(self.open(chrome))
                chrome.stop()
                chrome = rua.Chrome(rua.CHROME, profile).start()
                tab = chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.emulateNetworkConditions', dict(offline=True, latency=0,
                         downloadThroughput=0, uploadThroughput=0))
                tab.call('ServiceWorker.enable')
                tab.call('ServiceWorker.startWorker', {'scopeURL':self.live_server_url+'/'})
                worker = chrome.worker(self.live_server_url+'/service-worker.js')
                worker.call('Network.enable')
                worker.call('Network.emulateNetworkConditions', dict(offline=True,latency=0,
                            downloadThroughput=0,uploadThroughput=0))
                tab.call('Emulation.setDeviceMetricsOverride', dict(width=390,height=844,mobile=True,deviceScaleFactor=1))
                tab.call('Page.addScriptToEvaluateOnNewDocument', {'source':
                    'const agora=Date.now;Date.now=()=>agora()+6*3600000'})
                tab.call('Page.navigate', {'url':self.live_server_url+'/'})
                tab.wait('!!window.ModoRua && !!document.querySelector(".compras-rua")')
                tab.evaluate('document.querySelector("#buscarProduto").value='+rua.json.dumps(self.p1.nome)+
                             ';document.querySelector("#buscarProduto").dispatchEvent(new Event("input"));true')
                tab.evaluate(f'document.querySelector("#produto-{self.p1.pk} .compras-rua summary").click();true')
                tab.wait('document.querySelector(".compras-rua[open]").innerText.includes("24.00")')
                self.assertTrue(tab.evaluate('document.querySelector("#btnConsultarListasFornecedorPainel").offsetWidth>0'))
                tab.evaluate('document.querySelector("#btnConsultarListasFornecedorPainel").click();true')
                tab.wait('document.querySelectorAll("[data-mobile-lista-id]").length===2')
                for lista in (self.a,self.b):
                    tab.evaluate(f'document.querySelector(\'[data-mobile-lista-id="{lista.pk}"] a\').click();true')
                    tab.wait('document.body.innerText.includes("8.125 KG")')
                    tab.evaluate('document.querySelector("[data-lista-ver-historico-toggle]").click();true')
                    tab.wait('document.body.innerText.includes("24.00")')
                    self.assertIn(lista.fornecedor.nome,tab.evaluate('document.body.innerText'))
                    tab.evaluate('document.querySelector(".lista-ver-actions a").click();true')
                    tab.wait('document.querySelectorAll("[data-mobile-lista-id]").length===2')
            finally:
                chrome.stop()

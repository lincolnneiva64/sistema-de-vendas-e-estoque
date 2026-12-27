import base64
import os
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from inventario.models import MovimentoObservado
from . import models as m
from . import tests_compra_mobile_total_browser as mobile
from .services.inteligencia_clientes import CLIENTE_BALCAO_ID


def abrir(dados):
    with ZipFile(BytesIO(dados)) as z:
        assert z.testzip() is None
        assert not any('externalLinks' in n or 'vbaProject' in n for n in z.namelist())
    return load_workbook(BytesIO(dados))


class Exportacao(TransactionTestCase):
    def setUp(self):
        self.hoje = timezone.localdate()
        self.url = reverse('estoque:exportar_compras')
        self.client.force_login(get_user_model().objects.create_superuser('gestor', 'teste@example.test', 'teste'))
        self.f = m.Fornecedor.objects.create(nome='Atacado')
        self.p = m.Produto.objects.create(nome='=1+1', codigo='00123', preco_compra=8,
            preco_vista=10, preco_prazo=12, quantidade=0, estoque_minimo=1,
            unidade_compra='CX', unidade_venda_1='CX', unidade_venda_2='UN', fator_conversao=10,
            vende_fracionado=True)
        m.ProdutoFornecedor.objects.create(produto=self.p, fornecedor=self.f)
        self.outro = m.Produto.objects.create(nome='Sem histórico', preco_vista=5, preco_prazo=6, quantidade=None)

    def baixar(self, **params):
        r = self.client.get(self.url, {'escopo':'todos', **params})
        self.assertEqual(r.status_code, 200)
        self.assertIn('no-store', r['Cache-Control'])
        return abrir(r.content)

    def test_catalogo_permissoes_texto(self):
        m.Produto.objects.create(nome='Excluído', preco_vista=5, preco_prazo=6, excluido=True)
        m.Produto.objects.create(nome='Inativo', preco_vista=5, preco_prazo=6, ativo=False)
        wb = self.baixar()
        self.assertEqual(len(wb.sheetnames), 9)
        self.assertTrue(all(s.auto_filter.ref for s in wb))
        self.assertEqual(wb['Produtos'].max_row, 3)
        self.assertEqual(wb['Produtos']['D2'].data_type, 's')
        self.assertEqual(wb['Produtos']['B2'].value, '00123')
        self.assertEqual(wb['Produtos']['N2'].value, 0)
        self.assertIsNone(wb['Produtos']['N3'].value)
        self.assertEqual(wb['Histórico de Compras'].max_row, 1)
        self.assertIsNone(wb['Estoque']['E2'].value)
        self.assertEqual(wb['Margens']['G2'].value, .2)
        self.assertEqual(wb['Margens']['H2'].value, .25)
        self.assertIsNone(wb['Margens']['J2'].value)
        self.assertEqual(self.client.get(self.url, {'escopo':'fornecedor'}).status_code, 400)
        self.client.force_login(get_user_model().objects.create_user('operador'))
        resposta = self.client.get(self.url, {'escopo':'todos'})
        self.assertIn(resposta.status_code, (302,403))
        self.assertNotIn('Content-Disposition', resposta)

    def test_notas_e_custos(self):
        outro = m.Fornecedor.objects.create(nome='Outro')
        def nota(dias, preco, status='finalizada', un='CX', cancelada=False):
            c = m.Compra.objects.create(fornecedor=outro, data_compra=self.hoje-timedelta(days=dias),
                                         status=status, cancelada=cancelada)
            m.ItemCompra.objects.create(compra=c, produto=self.p, unidade=un, quantidade=1,
                                         preco_unitario=preco, valor_total=preco)
            return c
        nota(60, 3)
        nota(15, 5)
        nota(9, 2, un='UN')
        nota(5, 8)
        c = nota(2, 7)
        m.ItemCompra.objects.create(compra=c, produto=self.p, unidade='CX', quantidade=3,
                                     preco_unitario=9, valor_total=27)
        nota(0, 1, 'rascunho')
        nota(0, 1, 'cancelada')
        nota(0, 1, cancelada=True)
        nota(0, 1, 'aberta')
        wb = self.baixar(escopo='fornecedor', fornecedor=self.f.pk, periodo=1)
        self.assertEqual(wb['Produtos'].max_row, 2)
        h = list(wb['Histórico de Compras'].values)[1:]
        self.assertEqual(len(h), 4)
        self.assertEqual(len({r[2] for r in h}), 3)
        self.assertEqual(h[0][5], 'Outro')
        self.assertEqual(h[0][-1], 8.5)
        custos = {r[1]: r for r in list(wb['Análise de Custos'].values)[1:]}
        self.assertEqual(custos['CX'][5:8], (5,3,8.5))
        self.assertAlmostEqual(custos['CX'][8], 50/7)
        self.assertEqual(custos['CX'][12], 4)
        self.assertEqual(custos['UN'][3], 2)

    def test_preco_fracionado_sem_arredondar_pelo_subtotal(self):
        compra = m.Compra.objects.create(fornecedor=self.f, data_compra=self.hoje, status='finalizada')
        m.ItemCompra.objects.create(compra=compra, produto=self.p, unidade='KG',
                                     quantidade='0.125', preco_unitario='10.03', valor_total='1.25')
        wb = self.baixar()
        linha = list(wb['Histórico de Compras'].values)[1]
        self.assertEqual(linha[8:10], (10.03, 1.25))
        self.assertEqual(linha[-1], 10.03)
        self.assertEqual(wb['Análise de Custos']['D2'].value, 10.03)
        self.assertEqual(wb['Análise de Custos']['I2'].value, 10.03)

    def test_ruptura_anterior_a_reposicao_e_a_janela(self):
        for saldo, dias in [(3, 60), (0, 50), (7, 40)]:
            m.Produto.objects.filter(pk=self.p.pk).update(quantidade=saldo)
            ultimo = MovimentoObservado.objects.filter(produto=self.p).latest('sequencia')
            MovimentoObservado.objects.filter(pk=ultimo.pk).update(
                registrado_em=timezone.now()-timedelta(days=dias))
        linha = list(self.baixar()['Estoque'].values)[1]
        self.assertEqual(linha[2].date(), self.hoje-timedelta(days=50))
        self.assertEqual(linha[3:6], (0, 30, 0))

    def test_giro_saldos_e_pedidos(self):
        cliente = m.Cliente.objects.create(nome='Nome privado')
        balcao = m.Cliente.objects.create(pk=CLIENTE_BALCAO_ID, nome='Balcão')
        def venda(dias, pessoa, tipo='avista', cancelada=False):
            v = m.Venda.objects.create(data_venda=self.hoje-timedelta(days=dias),
                cliente=pessoa, tipo_pagamento=tipo, cancelada=cancelada)
            m.ItemVenda.objects.create(venda=v, produto=self.p, quantidade=5, unidade='UN',
                estoque_movimentado='0.5', estoque_unidade_snapshot='CX', preco_unitario=2, valor_total=10)
        venda(0, cliente)
        venda(6, balcao)
        venda(30, cliente)
        venda(2, cliente, 'consumo_proprio')
        venda(1, cliente, cancelada=True)
        ped = m.Pedido.objects.create(data_pedido=self.hoje, cliente=cliente, status='parcial')
        m.ItemPedido.objects.create(pedido=ped, produto=self.p, unidade='UN', quantidade=3, preco_unitario=2, valor_total=6)
        lista = m.ListaCompraFornecedor.objects.create(data_lista=self.hoje, fornecedor=self.f,
            data_inicio_periodo=self.hoje, data_fim_periodo=self.hoje)
        m.ItemListaCompraFornecedor.objects.create(lista=lista, produto=self.p, unidade='CX', quantidade_final=4)
        wb = self.baixar()
        self.assertEqual(wb['Produtos']['P2'].value, .3)
        self.assertEqual(wb['Produtos']['Q2'].value, -.3)
        self.assertEqual(wb['Pendências'].max_row, 3)
        linhas = list(wb['Vendas e Giro'].values)
        self.assertEqual(linhas[1][5:7], (1, 20))
        self.assertEqual(linhas[1][8:10], (2, 1))
        self.assertEqual(linhas[1][11], .5)
        self.assertEqual(linhas[7][5], .5)
        self.assertIn((self.p.pk,'Escolhido','UN',10,20,5), list(wb['Vendas por apresentação'].values))
        self.assertFalse(any('Nome privado' in str(r) for s in wb for r in s.values))
        tela = self.client.get(reverse('estoque:sugestao_compra_fornecedor'), {'fornecedor':self.f.pk,'periodo':30})
        self.assertEqual(float(tela.context['linhas'][0]['sugestao']), wb['Produtos']['AC2'].value)

    def test_unidade_incerta_e_sem_sugestao(self):
        m.Produto.objects.filter(pk=self.p.pk).update(quantidade=100)
        cliente = m.Cliente.objects.create(nome='Consumidor')
        v = m.Venda.objects.create(data_venda=self.hoje, cliente=cliente)
        m.ItemVenda.objects.create(venda=v, produto=self.p, unidade='UN', quantidade=3,
                                   preco_unitario=2, valor_total=6)
        wb = self.baixar(escopo='fornecedor', fornecedor=self.f.pk)
        self.assertEqual(wb['Produtos'].max_row, 2)
        self.assertIsNone(wb['Vendas e Giro']['F2'].value)
        self.assertEqual(wb['Vendas por apresentação']['D2'].value, 3)
        self.assertIsNone(wb['Produtos']['AC2'].value)

    def test_disponibilidade(self):
        m.Produto.objects.filter(pk=self.p.pk).update(quantidade=4)
        movs = MovimentoObservado.objects.filter(produto=self.p)
        movs.update(registrado_em=timezone.now()-timedelta(days=40))
        m.Produto.objects.filter(pk=self.p.pk).update(quantidade=0)
        movs.filter(depois=0).update(registrado_em=timezone.now()-timedelta(days=4))
        self.assertEqual(list(self.baixar()['Estoque'].values)[1][3:6], (4,26,4))
        movs.filter(depois=0).update(antes=8)
        self.assertIsNone(self.baixar()['Estoque']['E2'].value)

    def test_cobertura_parcial_retroativa_e_janelas(self):
        for saldo, dias in [(5, 9), (0, 3)]:
            m.Produto.objects.filter(pk=self.p.pk).update(quantidade=saldo)
            MovimentoObservado.objects.filter(produto=self.p, depois=saldo).update(
                registrado_em=timezone.now()-timedelta(days=dias))
        cliente = m.Cliente.objects.create(nome='Cliente')
        for dias, qtd in [(12, 8), (6, 2), (1, 3)]:
            v = m.Venda.objects.create(data_venda=self.hoje-timedelta(days=dias), cliente=cliente)
            m.ItemVenda.objects.create(venda=v, produto=self.p, quantidade=qtd, unidade='CX',
                                       preco_unitario=10, valor_total=10*qtd)
        wb = self.baixar()
        linhas = {r[2]:r for r in wb['Vendas e Giro'].values if r[0] == self.p.pk}
        for n in (7, 15, 30, 60, 90):
            r = linhas[f'{n} dias']
            com = 4 if n == 7 else 7
            self.assertEqual(r[12:15], (com, 2, n-com-2))
            self.assertEqual(r[8], 2 if n == 7 else 3)
            self.assertAlmostEqual(r[15], 2/com)
            self.assertAlmostEqual(r[16], (com+2)/n)
            self.assertEqual(r[17], 'Parcial')
            self.assertIn('Venda em dia', r[18])
        self.assertEqual(list(wb['Estoque'].values)[1][8:10], (21, 3))
        self.assertEqual(list(wb['Estoque'].values)[2][7:9], ('Indisponível', 30))

    def test_fontes_separadas(self):
        data = timezone.now().replace(year=2026, month=7, day=27, hour=15)
        m.Produto.objects.filter(pk=self.p.pk).update(
            codigo_legado='ANT', criado_em=data, revisado_importacao=True)
        m.Produto.objects.filter(pk=self.outro.pk).update(codigo_legado='ANT2', criado_em=data)
        m.ProdutoFornecedor.objects.filter(produto=self.p).update(
            ultima_compra_em=self.hoje, ultimo_preco_compra=12)
        wb = self.baixar()
        r = list(wb['Produtos'].values)[1]
        self.assertEqual(r[17], 8)
        self.assertEqual(r[32], 'Lote revisado sem nota')
        self.assertEqual(r[34:], (self.f.pk, self.f.nome, 12))
        self.assertIsNone(list(wb['Produtos'].values)[2][32])
        self.assertEqual(wb['Histórico de Compras'].max_row, 1)
        c = m.Compra.objects.create(fornecedor=self.f, data_compra=self.hoje, status='finalizada')
        m.ItemCompra.objects.create(compra=c, produto=self.p, quantidade=1, unidade='CX',
                                    preco_unitario=9, valor_total=9)
        wb = self.baixar()
        self.assertIsNone(list(wb['Produtos'].values)[1][32])
        self.assertEqual(wb['Histórico de Compras']['I2'].value, 9)

    def test_volume(self):
        def medir():
            t = perf_counter()
            with CaptureQueriesContext(connection) as consultas:
                r = self.client.get(self.url, {'escopo':'todos'})
            self.assertEqual(r.status_code, 200)
            print('XLSX', m.Produto.objects.count(), len(consultas), len(r.content), round(perf_counter()-t,3))
            return len(consultas)
        pequenas = medir()
        ps = m.Produto.objects.bulk_create([m.Produto(nome=f'Produto {i}', quantidade=i%12,
            preco_compra=4, preco_vista=6, preco_prazo=7, estoque_minimo=2, unidade_compra='PCT',
            unidade_venda_1='PCT') for i in range(598)])
        c = m.Compra.objects.create(fornecedor=self.f, data_compra=self.hoje, status='finalizada')
        m.ItemCompra.objects.bulk_create([m.ItemCompra(compra=c, produto=p, unidade='PCT',
            quantidade=1, preco_unitario=4, valor_total=4) for p in ps])
        cliente = m.Cliente.objects.create(nome='Cliente de teste')
        for dias in (0, 8, 35, 65):
            venda = m.Venda.objects.create(cliente=cliente, data_venda=self.hoje-timedelta(days=dias))
            m.ItemVenda.objects.bulk_create([m.ItemVenda(venda=venda, produto=p, unidade='PCT',
                quantidade=1, preco_unitario=6, valor_total=6) for p in ps])
        self.assertLessEqual(medir(), pequenas+1)


class TelaExportacao(StaticLiveServerTestCase):
    setUp = mobile.CompraMobileTotalBrowserTests.setUp
    open_page = mobile.CompraMobileTotalBrowserTests.open_page

    def test_download(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = mobile.Chrome(mobile.CHROME, perfil).start()
            try:
                for largura in (360, 1366):
                    caminho = reverse('estoque:sugestao_compra_fornecedor')+'?nova=1' if largura==360 else None
                    tab = self.open_page(chrome, largura, caminho)
                    tab.call('Page.setDownloadBehavior', {'behavior':'allow','downloadPath':perfil})
                    tab.evaluate("""window.menu=document.querySelector('#exportar-compras');
                        menu.querySelector('summary').click();true""")
                    tab.wait('menu.open && menu.querySelector("button").getBoundingClientRect().height>0')
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    if largura==360:
                        tab.wait('menu.querySelector("button").disabled')
                    if os.environ.get('COMPRAS_FOTOS'):
                        destino = Path(os.environ['COMPRAS_FOTOS'])
                        destino.mkdir(exist_ok=True)
                        tab.evaluate('menu.scrollIntoView({block:"center",behavior:"instant"});true')
                        (destino/f'{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                    tab.evaluate("""window.download=null;const criar=URL.createObjectURL;
                        URL.createObjectURL=b=>{window.download=b;return criar.call(URL,b)};
                        menu.querySelector('button:not(:disabled)').click();true""")
                    tab.wait('!!window.download')
                    tab.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=-1,uploadThroughput=-1))
                    dados=tab.evaluate('(async()=>btoa(String.fromCharCode(...new Uint8Array(await window.download.arrayBuffer()))))()')
                    conteudo = base64.b64decode(dados)
                    wb = abrir(conteudo)
                    if os.environ.get('COMPRAS_FOTOS'):
                        (destino/f'Exemplo-{largura}.xlsx').write_bytes(conteudo)
                    self.assertEqual(wb['Produtos'].max_row, 5)
                    self.assertIn('Todos' if largura==360 else self.supplier.nome, wb['Guia']['B4'].value)
                    tab.call('Network.emulateNetworkConditions',dict(offline=False,latency=0,downloadThroughput=-1,uploadThroughput=-1))
            finally:
                chrome.stop()


"""Regressões comerciais executadas somente no PostgreSQL descartável."""
from datetime import date, timedelta
from decimal import Decimal as D
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import Cliente, Produto, Venda, ItemVenda, Pedido, ItemPedido, GrupoProdutoVinculado, MembroGrupoProduto
from .services.recomendacoes_clientes import recomendar_produtos_cliente, apresentacoes_produto
from .tests_relatorios import PostgreSQLIsoladoTests


@override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=False)
class RecomendacoesClientesTests(PostgreSQLIsoladoTests, TestCase):
    def setUp(self):
        self.cliente = Cliente.objects.create(pk=31, nome='Márcio Oliveira (teste)')
        self.produto = Produto.objects.create(nome='Coca-Cola 6/1 L', unidade_compra='PCT',
            unidade_venda_1='PCT', unidade_venda_2='UN', fator_conversao=6,
            vende_fracionado=True, preco_compra=40, preco_vista=49, preco_prazo=52,
            preco_vista_fracionado=9, preco_prazo_fracionado=10, quantidade=3)
        self.hoje = date(2026, 12, 2)
        self.venda = self.nota(self.produto, 'UN', 2, '8.50')

    def nota(self, produto, unidade, qtd, preco, *, dias=1, tipo='Pix', cancelada=False):
        venda = Venda.objects.create(cliente=self.cliente, data_venda=self.hoje-timedelta(days=dias),
            total=D(qtd)*D(preco),tipo_pagamento=tipo,cancelada=cancelada)
        ItemVenda.objects.create(venda=venda, produto=produto, unidade=unidade,
            quantidade=qtd, preco_unitario=preco, valor_total=D(qtd)*D(preco))
        return venda

    def sugestoes(self, **kwargs):
        return recomendar_produtos_cliente(31, hoje=self.hoje, **kwargs)

    def test_regressao_marcio_unidade_preco_historico_e_atual(self):
        with self.assertNumQueries(1):
            s = self.sugestoes()[0]
        self.assertEqual((s['quantidade'],s['unidade'],s['preco_valor']),('2','UN','9.00'))
        self.assertEqual(s['preco_historico'],'R$ 8,50')
        self.assertEqual(s['estoque'],'18')
        self.assertEqual(self.sugestoes(condicao='prazo')[0]['preco_valor'],'10.00')
        self.assertIn('equivalente R$ 8,17 / UN',s['precos_exibicao'][0])
        self.assertIn('avulso R$ 9,00 / UN',s['precos_exibicao'][0])
        self.assertIn('equivalente R$ 8,67 / UN',s['precos_exibicao'][1])
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.preco_vista,D(49))
        self.assertEqual(self.venda.itens.get().preco_unitario,D('8.50'))

    def test_embalagens_caixa_duzia_e_unidade_sem_redundancia(self):
        for base,fator in [('PCT',6),('CX',24),('DZ',12)]:
            self.produto.unidade_venda_1=base
            self.produto.fator_conversao=fator
            a=apresentacoes_produto(self.produto)
            self.assertEqual(a['equivalente']['vista'],(D(49)/fator).quantize(D('.01')))
        self.produto.unidade_venda_1='UN'
        self.produto.unidade_venda_2=''
        self.produto.vende_fracionado=False
        a=apresentacoes_produto(self.produto)
        self.assertEqual(a['equivalente'],{})
        self.assertEqual(set(a['precos']),{'UN'})

    def test_equivalente_nao_autoriza_avulso(self):
        self.produto.vende_fracionado=False
        self.produto.save()
        a=apresentacoes_produto(self.produto)
        self.assertEqual(a['equivalente']['vista'],D('8.17'))
        self.assertNotIn('UN',a['precos'])
        self.assertEqual(self.sugestoes(),[])

    def test_equivalente_embalagem_sem_permissao_avulsa_e_sem_inferir_nome(self):
        self.produto.vende_fracionado=False
        self.produto.fator_conversao=12
        self.produto.save()
        self.nota(self.produto,'PCT',1,'49')
        s=self.sugestoes(contexto='venda')[0]
        self.assertEqual(s['relacao_embalagem'],'1 PCT = 12 UN')
        self.assertIn('equivalente R$ 4,08 / UN',s['precos_exibicao'][0])
        self.assertIn('equivalente R$ 4,33 / UN',s['precos_exibicao'][1])
        self.assertTrue(all('avulso' not in linha for linha in s['precos_exibicao']))
        self.assertFalse(s['catalogo_atual']['fracionado'])
        self.produto.nome='Embalagem 12/1L'
        for fator in (0,1):
            self.produto.fator_conversao=fator
            self.produto.unidade_venda_2=''
            self.produto.save()
            s=self.sugestoes()[0]
            self.assertEqual(s['relacao_embalagem'],'')
            self.assertTrue(all('equivalente' not in linha for linha in s['precos_exibicao']))
        self.nota(self.produto,'PCT',1,48,dias=2)
        s=self.sugestoes()[0]
        self.assertEqual((s['unidade'],s['quantidade'],s['preco_valor']),('PCT','1','49.00'))

    def test_exclusoes_comerciais_produtos_e_operacao_atual(self):
        self.assertEqual(self.sugestoes(produtos_incluidos=[self.produto.pk]),[])
        outro=Produto.objects.create(nome='Fora',ativo=True,unidade_venda_1='UN',preco_vista=5,preco_prazo=6)
        for tipo,cancelada in [('consumo_proprio',False),('Pix',True)]:
            self.nota(outro,'UN',1,5,tipo=tipo,cancelada=cancelada)
        self.assertEqual(len(self.sugestoes()),1)
        self.produto.ativo=False;self.produto.save()
        self.assertEqual(self.sugestoes(),[])
        self.produto.ativo=True;self.produto.excluido=True;self.produto.save()
        self.assertEqual(self.sugestoes(),[])

    def test_estoque_imediato_e_pedido_futuro(self):
        self.produto.quantidade=D('.100');self.produto.save()
        s=self.sugestoes()[0]
        self.assertFalse(s['atende_estoque'])
        self.assertTrue(s['pode_adicionar'])
        self.assertFalse(self.sugestoes(contexto='venda')[0]['pode_adicionar'])
        self.produto.quantidade=None;self.produto.save()
        self.assertIsNone(self.sugestoes()[0]['estoque'])
        self.assertFalse(self.sugestoes(contexto='venda')[0]['pode_adicionar'])

    def test_fracao_quantidade_conservada_e_conversao_invalida(self):
        self.nota(self.produto,'PCT',D('.5'),48,dias=0)
        s=self.sugestoes()[0]
        self.assertEqual(s['quantidade'],'0.5')
        self.assertEqual(s['unidade'],'PCT')
        self.produto.fator_conversao=0;self.produto.save()
        self.assertEqual(self.sugestoes(),[])

    def test_preco_ausente_nao_reutiliza_historico_nem_equivalente(self):
        self.produto.preco_prazo_fracionado=0;self.produto.save()
        self.assertFalse(self.sugestoes(condicao='prazo')[0]['pode_adicionar'])
        self.assertEqual(self.sugestoes(condicao='prazo')[0]['preco_valor'],'0')

    def test_vinculados_usam_precos_canonicos_preservam_legados(self):
        self.produto = Produto.objects.create(nome='Vinculado', unidade_venda_1='PCT',
            unidade_venda_2='UN', fator_conversao=6, vende_fracionado=True,
            preco_compra=40, preco_vista=49, preco_prazo=52, preco_vista_fracionado=9,
            preco_prazo_fracionado=10, preco_venda_2=99, precos_canonicos_adotados=True)
        self.venda.itens.all().delete()
        self.nota(self.produto,'UN',2,'8.50')
        grupo=GrupoProdutoVinculado.objects.create(nome='Grupo teste',precos_regularizados=True)
        MembroGrupoProduto.objects.create(grupo=grupo,produto=self.produto)
        with self.assertNumQueries(1):s=self.sugestoes()[0]
        self.assertEqual(s['preco_valor'],'9.00')
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.preco_venda_2,D(99))

    def test_janela_contagem_sem_consultas_por_produto(self):
        self.venda.delete()
        outro=Produto.objects.create(nome='Outro',unidade_venda_1='UN',preco_vista=5,preco_prazo=6)
        for i in range(8):self.nota(outro,'UN',1,4,dias=i)
        with self.assertNumQueries(1):s=self.sugestoes()
        self.assertEqual(len(s),1)
        self.assertEqual(s[0]['frequencia'],8)
        self.assertEqual(recomendar_produtos_cliente(999999,hoje=self.hoje),[])

    def test_criacao_edicao_endpoints_e_historico_preservado(self):
        admin=get_user_model().objects.create_user('admin-sugestoes',is_superuser=True,is_staff=True)
        self.client.force_login(admin)
        pedido=Pedido.objects.create(cliente=self.cliente,data_pedido=self.hoje,total=17)
        item=ItemPedido.objects.create(pedido=pedido,produto=self.produto,quantidade=2,
            unidade='UN',preco_unitario=D('8.50'),valor_total=17)
        for url in (reverse('estoque:pedido_criar'),reverse('estoque:pedido_editar',args=[pedido.pk])):
            r=self.client.get(url,{'sugestoes_cliente_id':31,'condicao':'prazo'})
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()['sugestoes'][0]['preco_valor'],'10.00')
            r=self.client.get(url,{'sugestoes_cliente_id':31,'produto_incluido':self.produto.pk})
            self.assertEqual(r.json()['sugestoes'],[])
            self.assertEqual(self.client.get(url,{'sugestoes_cliente_id':31,'condicao':'invalida'}).status_code,400)
        item.refresh_from_db()
        self.assertEqual(item.preco_unitario,D('8.50'))

    def test_gravacao_criacao_e_edicao_com_quantidade_unidade_e_preco_atual(self):
        import json
        admin=get_user_model().objects.create_user('admin-gravacao',is_superuser=True,is_staff=True)
        self.client.force_login(admin)
        sugestao=self.sugestoes()[0]
        dados=dict(cliente_id=31,data_pedido=self.hoje.isoformat(),operador='Operador teste',
            itens_json=json.dumps([dict(produto_id=self.produto.pk,quantidade=sugestao['quantidade'],
                unidade=sugestao['unidade'],preco_unitario=sugestao['preco_valor'],valor_total='18.00')]))
        r=self.client.post(reverse('estoque:pedido_criar'),dados)
        self.assertTrue(r.json()['sucesso'],r.content)
        pedido=Pedido.objects.get(cliente_id=31)
        item=pedido.itens.get()
        self.assertEqual((item.quantidade,item.unidade,item.preco_unitario),(D(2),'UN',D(9)))
        atual=self.sugestoes(condicao='prazo')[0]
        dados['itens_json']=json.dumps([dict(item_id=item.pk,produto_id=self.produto.pk,
            quantidade='2',unidade='UN',preco_unitario=atual['preco_valor'],valor_total='20.00')])
        r=self.client.post(reverse('estoque:pedido_editar',args=[pedido.pk]),dados)
        self.assertTrue(r.json()['sucesso'],r.content)
        item.refresh_from_db()
        self.assertEqual((item.quantidade,item.unidade,item.preco_unitario),(D(2),'UN',D(10)))
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.quantidade,D(3))

    def test_volume_mantem_uma_consulta_e_registra_tempo(self):
        from time import perf_counter
        from statistics import median
        medidas=[]
        for volume in (1,40):
            if volume == 40:
                produtos=Produto.objects.bulk_create([Produto(nome=f'Produto volume {i}',
                    unidade_venda_1='UN',preco_vista=5,preco_prazo=6,quantidade=20) for i in range(39)])
                ItemVenda.objects.bulk_create([ItemVenda(venda=self.venda,produto=p,
                    unidade='UN',quantidade=1,preco_unitario=4,valor_total=4) for p in produtos])
            tempos=[]
            for _ in range(3):
                inicio=perf_counter()
                with self.assertNumQueries(1):resultado=self.sugestoes()
                tempos.append((perf_counter()-inicio)*1000)
            self.assertEqual(len(resultado),volume)
            medidas.append(dict(produtos=volume,consultas=1,mediana_ms=round(median(tempos),2)))
        print('RECOMENDACOES_DESEMPENHO',medidas)


from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.conf import settings


class RecomendacoesBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    setUp = RecomendacoesClientesTests.setUp
    nota = RecomendacoesClientesTests.nota

    def test_criacao_edicao_mobile_precos_inclusao_e_falha_de_rede(self):
        import tempfile, json
        from offline.browser_support import Chrome
        admin=get_user_model().objects.create_user('admin-browser',is_superuser=True,is_staff=True)
        self.client.force_login(admin)
        pedido=Pedido.objects.create(cliente=self.cliente,data_pedido=self.hoje,total=0)
        with tempfile.TemporaryDirectory(prefix='recomendacoes-chrome-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=900,deviceScaleFactor=1,mobile=width<700))
                    for path in (reverse('estoque:pedido_criar')+'?cliente_id=31',reverse('estoque:pedido_editar',args=[pedido.pk])):
                        tab.call('Page.navigate',dict(url=self.live_server_url+path))
                        tab.wait("document.querySelectorAll('[data-suggestion-card]').length===1")
                        texto=tab.evaluate("document.querySelector('[data-suggestion-card]').innerText")
                        self.assertIn('2 UN',texto)
                        self.assertIn('R$ 8,50',texto)
                        self.assertIn('R$ 9,00',texto)
                        self.assertIn('8,17',texto)
                        self.assertEqual(tab.evaluate('document.documentElement.scrollWidth>innerWidth'),False)
                        import os
                        if os.environ.get('RECOMENDACOES_VISUAL_OUT') and 'criar' in path:
                            import base64
                            from pathlib import Path
                            out=Path(os.environ['RECOMENDACOES_VISUAL_OUT'])
                            out.mkdir(parents=True,exist_ok=True)
                            tab.evaluate("document.querySelector('#sugestoes-cliente-card').scrollIntoView()")
                            (out/f'{width}-sugestoes.png').write_bytes(base64.b64decode(
                                tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                        tab.evaluate("document.querySelector('#sugestoes-condicao').value='prazo';document.querySelector('#sugestoes-condicao').dispatchEvent(new Event('change'))")
                        tab.wait("document.querySelector('#sugestoes-cliente-tbody .sugestoes-col-preco')?.innerText.includes('10,00')")
                        tab.evaluate("document.querySelector('[data-suggestion-add]').click()")
                        tab.wait("document.querySelectorAll('[data-suggestion-card]').length===0")
                        lancados=tab.evaluate("JSON.parse(document.querySelector('#itens_json').value)")
                        self.assertEqual((lancados[0]['unidade'],lancados[0]['quantidade'],lancados[0]['preco_unitario']),('UN','2.000','10.00'))
                # Recommendation failures leave existing items and save controls usable.
                tab.call('Network.setBlockedURLs',dict(urls=['*sugestoes_cliente_id*']))
                tab.evaluate("document.querySelector('#sugestoes-condicao').dispatchEvent(new Event('change'))")
                tab.wait("document.querySelector('#sugestoes-cliente-vazio').innerText.includes('indisponíveis')")
                self.assertEqual(len(tab.evaluate("JSON.parse(document.querySelector('#itens_json').value)")),1)
                self.assertFalse(tab.evaluate("document.querySelector('#btn-salvar').disabled"))
                tab.call('Network.setBlockedURLs',dict(urls=[]))
                ItemPedido.objects.create(pedido=pedido,produto=self.produto,quantidade=2,
                    unidade='UN',preco_unitario=D('8.50'),valor_total=17)
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_editar',args=[pedido.pk])))
                tab.wait("document.querySelector('#sugestoes-cliente-wrap')?.style.display==='block'")
                self.assertEqual(tab.evaluate("document.querySelectorAll('[data-suggestion-card]').length"),0)
                self.assertEqual(tab.evaluate("JSON.parse(document.querySelector('#itens_json').value)[0].preco_unitario"),'8.50')
            finally:
                browser.stop()

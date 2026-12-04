"""Reposição por mínimo e recência; gravações somente no PostgreSQL descartável."""
import json
import os
import time
import base64
from tempfile import TemporaryDirectory
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.db import connection
from django.test import TestCase, SimpleTestCase
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .models import Produto, ProdutoFornecedor, Compra, ItemCompra, Venda, ItemVenda, Cliente, Pedido, ItemPedido
from .tests_coleta_lista_mobile import ColetaFixture
from .services.reposicao_fornecedor import quantidade_reposicao, atividades_comerciais, classificar_reposicao
from offline.browser_support import Chrome


class ReposicaoFornecedorTests(ColetaFixture, TestCase):
    def produto(self, nome, dias=0, **extras):
        dados = dict(nome=nome, quantidade=0, estoque_minimo=4, preco_compra=10,
                     preco_vista=15, preco_prazo=16, unidade_compra='PCT', unidade_venda_1='PCT')
        dados.update(extras)
        p = Produto.objects.create(**dados)
        Produto.objects.filter(pk=p.pk).update(criado_em=timezone.now()-timedelta(days=dias))
        p.refresh_from_db()
        ProdutoFornecedor.objects.create(produto=p, fornecedor=self.fornecedor)
        return p

    def gerar(self, **params):
        return self.client.get(reverse('estoque:sugestao_compra_fornecedor'),
                               {'fornecedor': self.fornecedor.pk, 'periodo': 7, **params})

    def compra(self, p, dias=0, **extras):
        dados = dict(fornecedor=self.fornecedor, data_compra=timezone.localdate()-timedelta(days=dias),
                     status=Compra.STATUS_FINALIZADA, total=10)
        dados.update(extras)
        c = Compra.objects.create(**dados)
        ItemCompra.objects.create(compra=c, produto=p, quantidade=1, unidade=p.unidade_compra,
                                  preco_unitario=10, valor_total=10)
        return c

    def catalogo(self, r):
        return {p['id']: p for p in r.context['produtos_manual_payload']}

    def test_limites_30_31_40_41_e_total_apenas_automaticos(self):
        ps = [self.produto(f'Faixa {d}', dias=100) for d in (30,31,40,41)]
        for p,d in zip(ps,(30,31,40,41)): self.compra(p,d)
        r = self.gerar()
        self.assertEqual(r.status_code,200)
        self.assertEqual([l['produto_id'] for l in r.context['linhas']],[ps[0].pk])
        self.assertEqual(r.context['total_sugerido'],Decimal('40'))
        catalogo = self.catalogo(r)
        self.assertEqual([catalogo[p.pk]['faixa_reposicao'] for p in ps],
                         ['automatica','revisar','revisar','manual'])
        self.assertEqual([catalogo[p.pk]['sugestao'] for p in ps],['4.000']*4)

    def test_cadastro_recente_e_sem_historico_antigo(self):
        ps=[self.produto(f'Cadastro {d}',dias=d) for d in (0,30,31,100)]
        r=self.gerar();cat=self.catalogo(r)
        self.assertEqual([cat[p.pk]['faixa_reposicao'] for p in ps],
                         ['automatica','automatica','manual','manual'])
        self.assertTrue(all(cat[p.pk]['dias_sem_movimentacao'] is None for p in ps))

    def test_pedido_pendente_supera_inatividade_e_nao_duplica_demanda(self):
        p=self.produto('Pedido sem historico',dias=100,quantidade=1,estoque_minimo=4)
        cliente=Cliente.objects.create(nome='Cliente teste')
        for estado in (Pedido.STATUS_ABERTO,Pedido.STATUS_PARCIAL):
            pedido=Pedido.objects.create(cliente=cliente,data_pedido=timezone.localdate(),status=estado)
            ItemPedido.objects.create(pedido=pedido,produto=p,quantidade=1,unidade='PCT',preco_unitario=10,valor_total=10)
        cat=self.catalogo(self.gerar())[p.pk]
        self.assertEqual(cat['faixa_reposicao'],'automatica')
        self.assertEqual(cat['sugestao'],'5.000')  # 2 pedidos + reserva 4 - estoque 1.

    def test_ultima_compra_ou_venda_valida_independe_do_periodo(self):
        p=self.produto('Historico fora do periodo',dias=100)
        self.compra(p,35)
        cliente=Cliente.objects.create(nome='Cliente historico')
        for dias,cancelada,tipo in ((25,False,'avista'),(1,True,'avista'),(0,False,'consumo_proprio')):
            v=Venda.objects.create(cliente=cliente,data_venda=timezone.localdate()-timedelta(days=dias),
                                   cancelada=cancelada,tipo_pagamento=tipo)
            ItemVenda.objects.create(venda=v,produto=p,quantidade=1,unidade='PCT',preco_unitario=10,valor_total=10)
        self.compra(p,0,status=Compra.STATUS_RASCUNHO)
        self.compra(p,1,cancelada=True)
        for periodo in (7,14,60):
            c=self.catalogo(self.gerar(periodo=periodo))[p.pk]
            self.assertEqual(c['dias_sem_movimentacao'],25)
            self.assertEqual(c['faixa_reposicao'],'automatica')

    def test_unidades_e_conversoes_na_formula_manual_e_automatica(self):
        cliente=Cliente.objects.create(nome='Cliente unidades')
        for unidade,fator in (('UN',1),('PCT',15),('CX',24),('DZ',12),('FD',30)):
            with self.subTest(unidade=unidade):
                p=self.produto('Unidade '+unidade,unidade_compra=unidade,unidade_venda_1=unidade,
                               unidade_venda_2='KG' if unidade=='FD' else 'UN',
                               fator_conversao=fator,vende_fracionado=unidade!='UN')
                v=Venda.objects.create(cliente=cliente,data_venda=timezone.localdate(),tipo_pagamento='avista')
                ItemVenda.objects.create(venda=v,produto=p,quantidade=fator,unidade=p.unidade_venda_2,
                                         preco_unitario=1,valor_total=fator)
                r=self.gerar();c=self.catalogo(r)[p.pk]
                l=next(x for x in r.context['linhas'] if x['produto_id']==p.pk)
                self.assertEqual(c['quantidade_vendida'],'1.000')
                self.assertEqual(Decimal(c['sugestao']),l['sugestao'])
                self.assertEqual(c['unidade'],unidade)
                self.assertEqual(c['sugestao'],'4.000')

    def test_inativos_excluidos_vinculos_inativos_e_sem_fornecedor(self):
        inativo=self.produto('Inativo',ativo=False)
        excluido=self.produto('Excluido',excluido=True)
        desvinculado=self.produto('Vinculo inativo')
        ProdutoFornecedor.objects.filter(produto=desvinculado).update(ativo=False)
        r=self.gerar();cat=self.catalogo(r)
        self.assertNotIn(inativo.pk,cat);self.assertNotIn(excluido.pk,cat)
        self.assertFalse(cat[desvinculado.pk]['vinculado'])
        self.assertFalse(r.context['linhas'])
        self.fornecedor.ativo=False;self.fornecedor.save(update_fields=['ativo'])
        self.assertEqual(self.gerar().status_code,404)

    def test_edicao_preserva_itens_antigos_e_minimos_sem_gravar(self):
        p=self.produto('Revisar na edicao',dias=100);self.compra(p,35)
        antigo=self.lista.itens.first().produto
        Produto.objects.filter(pk=antigo.pk).update(ativo=False)
        antes=list(self.lista.itens.values());dados=list(Produto.objects.values('id','quantidade','estoque_minimo'))
        r=self.client.get(self.url);self.assertEqual(r.status_code,200)
        self.assertIn(antigo.pk,[x['produto_id'] for x in r.context['linhas']])
        self.assertEqual(self.catalogo(r)[p.pk]['faixa_reposicao'],'revisar')
        self.assertEqual(self.catalogo(r)[p.pk]['sugestao'],'4,000')
        self.assertEqual(list(self.lista.itens.values()),antes)
        self.assertEqual(list(Produto.objects.values('id','quantidade','estoque_minimo')),dados)

    def test_atividade_em_duas_consultas_para_qualquer_quantidade(self):
        for n in (1,20):
            ps=[self.produto(f'Lote {n}-{i}',dias=100) for i in range(n)]
            with self.assertNumQueries(2):
                atividades_comerciais([p.pk for p in ps])

    def test_salvar_e_reabrir_inclusao_manual_antiga_sem_reclassificar_itens(self):
        p=self.produto('Manual antigo salvo',dias=100)
        payload=self.payload(False)
        anteriores={i.produto_id:(i.quantidade_final,i.preco_compra,i.unidade) for i in self.lista.itens.all()}
        payload['linhas'].append(dict(produtoId=str(p.pk),sugestao='2',unidade='PCT',
                                      precoCompra='12',precoUnitario='12',total='24'))
        r=self.salvar(payload)
        self.assertEqual(r.status_code,200,r.content)
        item=self.lista.itens.get(produto=p)
        self.assertEqual(item.quantidade_final,Decimal(2))
        self.assertEqual(item.preco_compra,Decimal(12))
        self.assertEqual(item.unidade,'PCT')
        for i in self.lista.itens.exclude(produto=p):
            self.assertEqual((i.quantidade_final,i.preco_compra,i.unidade),anteriores[i.produto_id])
        pagina=self.client.get(self.url)
        self.assertIn(p.pk,[l['produto_id'] for l in pagina.context['linhas']])
        self.assertEqual(self.catalogo(pagina)[p.pk]['sugestao'],'2,000')
        p.refresh_from_db();self.assertEqual(p.quantidade,0);self.assertEqual(p.estoque_minimo,4)
        self.sem_operacoes()

    def test_medicao_mesmo_cenario(self):
        pasta = Path('artifacts/reposicao-fornecedor-20261204')
        pasta.mkdir(parents=True, exist_ok=True)
        medidas = []
        for n in (10, 100):
            for i in range(n-(0 if n == 10 else 10)):
                self.produto(f'Medicao {n}-{i}', dias=35 if i % 2 else 0)
            for tela in ('criacao', 'edicao'):
                url = (reverse('estoque:sugestao_compra_fornecedor')+f'?fornecedor={self.fornecedor.pk}&periodo=7'
                       if tela == 'criacao' else self.url)
                self.assertEqual(self.client.get(url).status_code, 200)
                for _ in range(3):
                    inicio = time.perf_counter()
                    with CaptureQueriesContext(connection) as consultas:
                        r = self.client.get(url)
                    self.assertEqual(r.status_code, 200)
                    medidas.append(dict(produtos=n, tela=tela, sql=len(consultas),
                                        ms=round((time.perf_counter()-inicio)*1000, 2), bytes=len(r.content)))
        for tela in ('criacao', 'edicao'):
            self.assertEqual(len({x['sql'] for x in medidas if x['tela'] == tela}), 1,
                             'Consultas não podem crescer por produto.')
        fase = os.environ.get('REPOSICAO_FASE', 'depois')
        (pasta/(fase+'.json')).write_text(json.dumps(medidas, indent=2), encoding='utf8')


class FormulaReposicaoTests(SimpleTestCase):
    def test_minimo_integral_periodos_ciclos_e_demanda(self):
        for periodo in (1,7,14,30,60):
            for ciclo in (None,7,14,21):
                for estoque,vendas,esperado in ((0,0,4),(1,0,3),(2,1,2),(0,10,12)):
                    with self.subTest(periodo=periodo,ciclo=ciclo,estoque=estoque,vendas=vendas):
                        incluir,q=quantidade_reposicao(estoque,4,vendas,0,periodo,ciclo)
                        self.assertTrue(incluir);self.assertEqual(q,Decimal(esperado))

    def test_filtros_preservados_sem_necessidade_minimo(self):
        self.assertEqual(quantidade_reposicao(5,4,0,0),(False,Decimal(0)))
        self.assertEqual(quantidade_reposicao(5,4,1,0),(False,Decimal(0)))
        self.assertEqual(quantidade_reposicao(5,4,0,3),(True,Decimal(2)))
        self.assertEqual(quantidade_reposicao(1,4,0,6),(True,Decimal(9)))


class ReposicaoFornecedorBrowserTests(ColetaFixture, StaticLiveServerTestCase):
    produto = ReposicaoFornecedorTests.produto
    compra = ReposicaoFornecedorTests.compra

    def test_criacao_desktop_e_celular(self):
        self.verificar(False)

    def test_edicao_desktop_e_celular_preserva_itens(self):
        self.verificar(True)

    def test_edicao_respeita_inicio_obrigatorio_da_coleta(self):
        self.verificar(True, iniciar=False)

    def test_tres_inclusoes_sucessivas_e_foco_na_criacao(self):
        self.verificar_inclusoes_sucessivas(False)

    def test_tres_inclusoes_sucessivas_e_foco_na_edicao(self):
        self.verificar_inclusoes_sucessivas(True)

    def verificar_inclusoes_sucessivas(self, edicao):
        self.assertEqual(connection.settings_dict['HOST'],'127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'],'inventario_fixture')
        for i in range(2):
            self.compra(self.produto(f'Automatico foco {i}',dias=100),5)
        revisar=[self.produto(f'Revisar sucessivo {i}',dias=100) for i in range(3)]
        for p in revisar:self.compra(p,35)
        if edicao:
            self.lista.coleta_mobile={'iniciada':True,'itens':{
                str(i.produto_id):'pego' for i in self.lista.itens.all()}}
            self.lista.save(update_fields=['coleta_mobile'])
        antes=list(self.lista.itens.values())
        saldos=list(Produto.objects.values('id','quantidade','estoque_minimo'))
        pasta=Path('artifacts/reposicao-acabamento-20261204');pasta.mkdir(exist_ok=True,parents=True)
        url=self.url if edicao else reverse('estoque:sugestao_compra_fornecedor')+f'?fornecedor={self.fornecedor.pk}&periodo=7'
        with TemporaryDirectory(prefix='reposicao-sucessiva-',ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=chrome.tab()
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.errosReposicao=[];addEventListener('error',e=>errosReposicao.push(e.message));"})
                tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                for width in (1366,390,320):
                    with self.subTest(edicao=edicao,width=width):
                        mobile=width<700
                        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=844,deviceScaleFactor=1,mobile=mobile))
                        tab.call('Page.navigate',{'url':self.live_server_url+url})
                        tab.wait("document.readyState==='complete'&&typeof adicionarCardSugestaoNaLista==='function'&&performance.now()>2200")
                        tab.evaluate("window.requisicoesRevisao=[];const fetchAntes=fetch;window.fetch=(url,...args)=>{requisicoesRevisao.push(String(url));return fetchAntes(url,...args)};const sendAntes=XMLHttpRequest.prototype.send;XMLHttpRequest.prototype.send=function(...args){requisicoesRevisao.push('XHR');return sendAntes.apply(this,args)};window.enviosRevisao=0;document.addEventListener('submit',e=>{e.preventDefault();enviosRevisao++},true);")
                        # Focus selection uses the existing navigation, without changing quantities.
                        if not mobile:
                            tab.evaluate("window.linhasFoco=[...document.querySelectorAll('#tbodySugestaoProdutos tr[data-produto-id]')];linhasFoco[0].querySelector('.sugestao-qtd-input').focus({preventScroll:true});")
                            self.assertTrue(tab.evaluate("linhasFoco[0].classList.contains('selecionado')&&getComputedStyle(linhasFoco[0].cells[0]).backgroundColor==='rgb(247, 191, 208)'"))
                            tab.evaluate("linhasFoco[0].querySelector('.sugestao-total-input').focus({preventScroll:true})")
                            for _ in range(8):
                                tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Tab',code='Tab',windowsVirtualKeyCode=9))
                                tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Tab',code='Tab',windowsVirtualKeyCode=9))
                                if tab.evaluate("document.activeElement.closest('tr[data-produto-id]')===linhasFoco[1]"):break
                            self.assertTrue(tab.evaluate("linhasFoco[1].classList.contains('selecionado')&&!linhasFoco[0].classList.contains('selecionado')"))
                            tab.evaluate("selecionarProdutoSugestao(linhasFoco[0].dataset.produtoId,{rolar:false});document.activeElement.blur();")
                            tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='ArrowDown',code='ArrowDown',windowsVirtualKeyCode=40))
                            tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='ArrowDown',code='ArrowDown',windowsVirtualKeyCode=40))
                            self.assertTrue(tab.evaluate("linhasFoco[1].classList.contains('selecionado')&&!linhasFoco[0].classList.contains('selecionado')"))
                            tab.evaluate("linhasFoco[0].cells[0].click();linhasFoco[0].scrollIntoView({block:'center',behavior:'instant'});")
                            self.assertTrue(tab.evaluate("linhasFoco[0].classList.contains('selecionado')&&!linhasFoco[1].classList.contains('selecionado')"))
                            (pasta/f'foco-{edicao}-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                        else:
                            tab.evaluate("window.cardFoco=[...document.querySelectorAll('.sugestao-mobile-card,.sugestao-item-lista-mobile')].find(e=>e.getClientRects().length);cardFoco.querySelector('input').focus({preventScroll:true});")
                            self.assertTrue(tab.evaluate("cardFoco.classList.contains('selecionado')&&getComputedStyle(cardFoco).backgroundColor==='rgb(247, 191, 208)'"))
                        self.assertFalse(tab.evaluate('reposicaoRevisar.open'))
                        tab.evaluate("window.totalOriginalRevisao=document.querySelectorAll('.sugestao-resumo-final-valor')[0].textContent;window.lerTotalRevisao=()=>{let t=document.querySelector('[data-total-lista-selecionada]').textContent.replace(/[^0-9,.-]/g,'');if(t.includes(','))t=t.replace(/\\./g,'').replace(',','.');return Number(t)};window.totalInicialRevisao=lerTotalRevisao();window.nosRevisao=[...document.querySelectorAll('[data-reposicao-id]')];reposicaoRevisar.querySelector('summary').click();")
                        self.assertEqual(tab.evaluate('reposicaoRevisarContagem.textContent'),'(3)')
                        self.assertEqual(tab.evaluate('getComputedStyle(reposicaoRevisarContagem).backgroundColor'),'rgb(143, 29, 44)')
                        for i,p in enumerate(revisar):
                            seletor=json.dumps(f'[data-incluir-reposicao="{p.pk}"]')
                            ponto=tab.evaluate("(()=>{const b=document.querySelector("+seletor+");b.scrollIntoView({block:'center',behavior:'instant'});const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                            if i==0:
                                (pasta/f'revisao-{edicao}-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                            if mobile:
                                tab.call('Input.dispatchTouchEvent',dict(type='touchStart',touchPoints=[ponto]))
                                tab.call('Input.dispatchTouchEvent',dict(type='touchEnd',touchPoints=[]))
                            else:
                                for tipo in ('mousePressed','mouseReleased'):
                                    tab.call('Input.dispatchMouseEvent',dict(type=tipo,**ponto,button='left',clickCount=1))
                            tab.wait('reposicaoRevisarContagem.textContent==='+json.dumps(f'({2-i})'))
                            self.assertTrue(tab.evaluate("document.querySelectorAll('.sugestao-resumo-final-valor')[0].textContent===totalOriginalRevisao"))
                            self.assertTrue(tab.evaluate('Math.abs(lerTotalRevisao()-(totalInicialRevisao+'+str((i+1)*40)+'))<0.001'))
                            self.assertEqual(tab.evaluate('document.querySelectorAll('+json.dumps(f'#mobileSugestaoProdutos [data-produto-id="{p.pk}"]')+').length'),1)
                            if i<2:
                                self.assertTrue(tab.evaluate('reposicaoRevisar.open&&!reposicaoRevisar.hidden'))
                                self.assertTrue(tab.evaluate('nosRevisao['+str(i+1)+'].isConnected'))
                                if i==0:
                                    tab.evaluate("reposicaoRevisar.querySelector('summary').click()")
                                    self.assertFalse(tab.evaluate('reposicaoRevisar.open'))
                                    tab.evaluate("reposicaoRevisar.querySelector('summary').click()")
                            else:self.assertTrue(tab.evaluate('reposicaoRevisar.hidden'))
                        self.assertEqual(tab.evaluate('requisicoesRevisao'),[])
                        self.assertEqual(tab.evaluate('enviosRevisao'),0)
                        self.assertEqual(tab.evaluate('errosReposicao'),[])
                        self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            finally:chrome.stop()
        self.assertEqual(list(self.lista.itens.values()),antes)
        self.assertEqual(list(Produto.objects.values('id','quantidade','estoque_minimo')),saldos)

    def verificar(self, edicao, iniciar=True):
        self.assertEqual(connection.settings_dict['HOST'],'127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'],'inventario_fixture')
        automatico=self.produto('Automatico recente',dias=100);self.compra(automatico,5)
        revisar=self.produto('Produto revisar 35 dias',dias=100);self.compra(revisar,35)
        manual=self.produto('Manual 41 dias',dias=100);self.compra(manual,41)
        if edicao and iniciar:
            self.lista.coleta_mobile={'iniciada':True,'itens':{
                str(i.produto_id):'pego' for i in self.lista.itens.all()}}
            self.lista.save(update_fields=['coleta_mobile'])
        antes=list(self.lista.itens.values())
        saldos=list(Produto.objects.values('id','quantidade','estoque_minimo'))
        pasta=Path('artifacts/reposicao-fornecedor-20261204');pasta.mkdir(exist_ok=True,parents=True)
        url=self.url if edicao else reverse('estoque:sugestao_compra_fornecedor')+f'?fornecedor={self.fornecedor.pk}&periodo=7'
        with TemporaryDirectory(prefix='reposicao-browser-',ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=chrome.tab()
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.errosReposicao=[];addEventListener('error',e=>errosReposicao.push(e.message));"})
                tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                for width in ((1366,390,320) if iniciar else (390,)):
                    with self.subTest(edicao=edicao,width=width):
                        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=844,deviceScaleFactor=1,mobile=width<700))
                        tab.call('Page.navigate',{'url':self.live_server_url+url})
                        tab.wait("document.readyState==='complete'&&typeof adicionarCardSugestaoNaLista==='function'&&performance.now()>2200")
                        self.assertEqual(tab.evaluate('errosReposicao'),[])
                        self.assertFalse(tab.evaluate('reposicaoRevisar.hidden'))
                        self.assertFalse(tab.evaluate('reposicaoRevisar.open'))
                        self.assertEqual(tab.evaluate('document.querySelectorAll("[data-incluir-reposicao]").length'),1)
                        self.assertTrue(tab.evaluate('JSON.parse(produtosManualSugestaoData.textContent).some(p=>p.id==='+str(manual.pk)+')'))
                        tab.evaluate("window.reqsReposicao=[];const fetchAntes=fetch;window.fetch=(url,...args)=>{reqsReposicao.push(String(url));return fetchAntes(url,...args)};window.enviosReposicao=0;document.addEventListener('submit',e=>{e.preventDefault();enviosReposicao++},true);reposicaoRevisar.querySelector('summary').click();reposicaoRevisar.scrollIntoView({block:'center',behavior:'instant'});")
                        self.assertTrue(tab.evaluate('reposicaoRevisar.open'))
                        self.assertTrue(tab.evaluate("reposicaoRevisar.getBoundingClientRect().top>=document.querySelector('.sugestao-header').getBoundingClientRect().bottom"))
                        self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                        (pasta/f'{"edicao" if edicao else "criacao"}-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                        tab.evaluate("window.totalAntesReposicao=document.querySelector('[data-total-lista-selecionada]').textContent;window.btnRevisao=document.querySelector('[data-incluir-reposicao]');btnRevisao.click();")
                        if not iniciar:
                            self.assertFalse(tab.evaluate('reposicaoRevisar.hidden'))
                            self.assertTrue(tab.evaluate("document.querySelector('[data-iniciar-coleta]').getClientRects().length>0"))
                            self.assertEqual(tab.evaluate('document.querySelectorAll('+json.dumps(f'#mobileSugestaoProdutos [data-produto-id="{revisar.pk}"]')+').length'),0)
                            self.assertTrue(tab.evaluate("document.querySelector('[data-total-lista-selecionada]').textContent===totalAntesReposicao"))
                            self.assertEqual(tab.evaluate('reqsReposicao'),[])
                            continue
                        tab.wait('reposicaoRevisar.hidden')
                        seletor_revisar=json.dumps(f'#mobileSugestaoProdutos [data-produto-id="{revisar.pk}"]')
                        self.assertEqual(tab.evaluate('document.querySelectorAll('+seletor_revisar+').length'),1)
                        self.assertTrue(tab.evaluate("document.querySelector('[data-total-lista-selecionada]').textContent!==totalAntesReposicao"))
                        tab.evaluate('btnRevisao.click()')
                        self.assertEqual(tab.evaluate('document.querySelectorAll('+seletor_revisar+').length'),1)
                        # Manual inclusion remains available even above the inactivity limit.
                        tab.evaluate("btnToggleAdicionarProdutosMobile.click();produtoManualBuscaSugestao.value='Manual 41 dias';produtoManualBuscaSugestao.dispatchEvent(new Event('input',{bubbles:true}));")
                        seletor_manual=json.dumps(f'#produtoManualSugestoes [data-produto-id="{manual.pk}"]')
                        tab.wait('document.querySelector('+seletor_manual+')!==null')
                        tab.evaluate('document.querySelector('+seletor_manual+').click()')
                        self.assertTrue(tab.evaluate("Number(produtoManualQtd.value.replace(',','.'))===4"))
                        tab.evaluate("document.getElementById('btnAdicionarProdutoSugestao').click()")
                        self.assertEqual(tab.evaluate('document.querySelectorAll('+json.dumps(f'#mobileSugestaoProdutos [data-produto-id="{manual.pk}"]')+').length'),1,
                            tab.evaluate("({mensagem:msgAdicionarProdutoSugestao.textContent,selecionado:produtoManualSugestao.value,qtd:produtoManualQtd.value,botao:btnAdicionarProdutoSugestao.disabled,erros:errosReposicao})"))
                        self.assertEqual(tab.evaluate('reqsReposicao'),[])
                        self.assertEqual(tab.evaluate('enviosReposicao'),0)
                        self.assertEqual(tab.evaluate('errosReposicao'),[])
                        self.assertEqual(tab.evaluate('document.querySelectorAll("[data-abrir-calculadora]").length'),1)
            finally:chrome.stop()
        self.assertEqual(list(self.lista.itens.values()),antes)
        self.assertEqual(list(Produto.objects.values('id','quantidade','estoque_minimo')),saldos)

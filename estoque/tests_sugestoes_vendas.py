"""Integração de vendas: banco descartável e navegador com dados fictícios."""
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from .tests_relatorios import PostgreSQLIsoladoTests
from . import tests_recomendacoes_clientes as dados_recomendacoes


class AberturaVendasTests(PostgreSQLIsoladoTests, TestCase):
    nota = dados_recomendacoes.RecomendacoesClientesTests.nota

    def setUp(self):
        dados_recomendacoes.RecomendacoesClientesTests.setUp(self)
        admin=get_user_model().objects.create_user('vendas-admin',is_superuser=True,is_staff=True)
        self.client.force_login(admin)

    def test_abertura_sem_calcular_recomendacoes_e_desempenho(self):
        medidas=[]
        with patch('estoque.services.recomendacoes_clientes.recomendar_produtos_cliente') as recomendar:
            for _ in range(5):
                inicio=perf_counter()
                with CaptureQueriesContext(connection) as queries:
                    r=self.client.get(reverse('estoque:vendas'),{'cliente_id':31})
                self.assertEqual(r.status_code,200)
                medidas.append(dict(consultas=len(queries),ms=round((perf_counter()-inicio)*1000,2),bytes=len(r.content)))
            recomendar.assert_not_called()
        resumo=dict(consultas=[m['consultas'] for m in medidas],
                    mediana_ms=round(median(m['ms'] for m in medidas),2),bytes=medidas[-1]['bytes'])
        out=Path(__file__).resolve().parents[1]/'artifacts/sugestoes-vendas-20261202'
        out.mkdir(parents=True,exist_ok=True)
        fase=os.environ.get('SUGESTOES_VENDAS_MEDICAO','depois')
        (out/f'{fase}-abertura.json').write_text(json.dumps(resumo,indent=2),encoding='utf-8')
        if fase=='depois' and (out/'antes-abertura.json').exists():
            antes=json.loads((out/'antes-abertura.json').read_text())
            self.assertEqual(resumo['consultas'],antes['consultas'])
        print('ABERTURA_VENDAS',fase,resumo)

    def test_endpoint_reutiliza_servico_condicao_exclusoes_e_estoque(self):
        url=reverse('estoque:vendas')
        params=dict(sugestoes_produtos='1',cliente_id=31,tipo_pagamento='A prazo')
        r=self.client.get(url,params)
        self.assertEqual(r.status_code,200)
        s=r.json()['sugestoes'][0]
        self.assertEqual((s['unidade'],s['preco_valor']),('UN','10.00'))
        self.assertEqual(s['catalogo_atual']['estoque_base'],'3.000')
        r=self.client.get(url,{**params,'tipo_pagamento':'À vista'})
        self.assertEqual(r.json()['sugestoes'][0]['preco_valor'],'9.00')
        self.assertEqual(self.client.get(url,{**params,'produto_incluido':self.produto.pk}).json()['sugestoes'],[])
        self.produto.quantidade=0;self.produto.save()
        self.assertFalse(self.client.get(url,params).json()['sugestoes'][0]['pode_adicionar'])
        for dados in ({'cliente_id':'erro'},{'tipo_pagamento':'consumo_proprio'},{'tipo_pagamento':''}):
            self.assertEqual(self.client.get(url,{**params,**dados}).status_code,400)
        self.assertEqual(self.client.post(url+'?sugestoes_produtos=1',params).status_code,405)

    def test_comparacao_controlada_abertura_mesmo_banco_e_cenario(self):
        import subprocess
        from django.template import engines, loader
        nome='estoque/vendas_layout_teste.html'
        antes=subprocess.check_output(['git','show','HEAD:estoque/templates/'+nome]).decode('utf-8')
        templates={'antes':engines['django'].from_string(antes),'depois':loader.get_template(nome)}
        original=loader.get_template
        medidas={'antes':[],'depois':[]}
        contagens={'antes':[],'depois':[]}
        for ciclo in range(11):
            for fase in (('antes','depois') if ciclo%2 else ('depois','antes')):
                def obter(name,using=None):
                    return templates[fase] if name==nome else original(name,using=using)
                with patch('django.template.loader.get_template',side_effect=obter):
                    inicio=perf_counter()
                    with CaptureQueriesContext(connection) as queries:
                        r=self.client.get(reverse('estoque:vendas'),{'cliente_id':31})
                    tempo=(perf_counter()-inicio)*1000
                self.assertEqual(r.status_code,200)
                if ciclo:
                    medidas[fase].append(tempo)
                    contagens[fase].append(len(queries))
        self.assertEqual(contagens['antes'],contagens['depois'])
        resultado={fase:dict(mediana_ms=round(median(ms),2),consultas=contagens[fase]) for fase,ms in medidas.items()}
        print('ABERTURA_COMPARACAO_CONTROLADA',resultado)
        (Path(__file__).resolve().parents[1]/'artifacts/sugestoes-vendas-20261202/comparacao-controlada.json').write_text(json.dumps(resultado,indent=2),encoding='utf-8')

    def test_mesmas_permissoes_da_venda(self):
        from django.contrib.auth.models import Permission
        from django.db.models import Q
        url=reverse('estoque:vendas')+'?sugestoes_produtos=1&cliente_id=31&tipo_pagamento=Pix'
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,302)
        user=get_user_model().objects.create_user('funcionario-sugestoes')
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code,403)
        user.user_permissions.add(*Permission.objects.filter(content_type__app_label='estoque',
            codename__in=['view_venda','view_cliente','view_produto']))
        self.assertEqual(self.client.get(url).status_code,200)

    def test_finalizar_venda_independe_de_sugestoes_sem_pedido_intermediario(self):
        from .models import Pedido,Venda,ContaReceber
        dados=dict(cliente_id=31,data_venda=self.hoje.isoformat(),tipo_pagamento='A prazo',
            data_vencimento='2026-12-12',operador='Operador teste',total='20.00',
            itens=[dict(produto_id=self.produto.pk,produto_nome=self.produto.nome,
                quantidade='2',unidade='UN',preco_unitario='10.00',subtotal='20.00')])
        with patch('estoque.services.recomendacoes_clientes.recomendar_produtos_cliente',side_effect=RuntimeError('indisponível')) as recomendar:
            r=self.client.post(reverse('estoque:gravar_venda'),data=json.dumps(dados),content_type='application/json')
        self.assertEqual(r.status_code,200,r.content)
        recomendar.assert_not_called()
        nova=Venda.objects.exclude(pk=self.venda.pk).get()
        self.assertEqual(nova.itens.get().unidade,'UN')
        self.assertEqual(nova.total,20)
        self.assertEqual(ContaReceber.objects.get(venda=nova).valor_original,20)
        self.assertEqual(Pedido.objects.count(),0)


from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.conf import settings


class SugestoesVendasBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    reset_sequences = True  # O fixture usa cliente #31 e cria outro cliente automático.
    nota = dados_recomendacoes.RecomendacoesClientesTests.nota

    def setUp(self):
        dados_recomendacoes.RecomendacoesClientesTests.setUp(self)
        from .models import Produto,Cliente,Funcionario
        self.outro=Produto.objects.create(nome='Z produto manual',unidade_venda_1='UN',
            preco_compra=2,preco_vista=5,preco_prazo=6,preco_venda=5,quantidade=10)
        self.cliente2=Cliente.objects.create(nome='Cliente segundo')
        self.operador=Funcionario.objects.create(nome='Operador fictício',pode_operar_sistema=True)
        admin=get_user_model().objects.create_user('vendas-browser',is_superuser=True,is_staff=True)
        self.client.force_login(admin)

    def abrir(self,tab,width):
        tab.call('Page.addScriptToEvaluateOnNewDocument',dict(source="window.errosJS=[];addEventListener('error',e=>errosJS.push(e.message+' '+e.lineno))"))
        tab.call('Network.enable')
        tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
            value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=950,deviceScaleFactor=1,mobile=width<700))
        tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:vendas')+'?cliente_id=31'))
        tab.wait("document.readyState==='complete'")
        self.assertEqual(tab.evaluate('window.errosJS'),[])
        tab.wait("document.querySelector('#clienteId')?.value==='31'")
        tab.evaluate("(async()=>{await window.salesDraftReady;return true})()")
        tab.evaluate("(()=>{const o=document.querySelector('#operadorVenda');o.value=Array.from(o.options).find(v=>v.value).value;o.dispatchEvent(new Event('change'))})()")
        tab.evaluate("(()=>{const t=document.querySelector('#tipoVenda');t.value=Array.from(t.options).find(o=>/vista/i.test(o.value)).value;t.dispatchEvent(new Event('change'))})()")

    def lancar_manual(self,tab):
        tab.evaluate("(()=>{const p=document.querySelector('#produtoBusca');p.value='Z produto manual';p.dispatchEvent(new Event('input',{bubbles:true}))})()")
        tab.wait("document.querySelector('#produtoSugestoes .produto-sugestao-item')!==null")
        tab.evaluate("document.querySelector('#produtoSugestoes .produto-sugestao-item').dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true}));document.querySelector('#quantidade').value='1';document.querySelector('#preco').value='5.00';document.querySelector('#btnAdicionarItemVenda').click()")

    def itens(self,tab):
        return tab.evaluate("Array.from(document.querySelectorAll('#tabelaProdutos tr'),r=>({unidade:r.dataset.unidade||r.children[2].textContent.trim(),quantidade:r.dataset.quantidade||r.children[1].textContent.trim(),preco_unitario:r.dataset.precoUnitario||r.children[3].textContent.trim()}))")

    def test_desktop_mobile_lancamento_fechamento_e_preco_atual(self):
        import tempfile
        from offline.browser_support import Chrome
        for width in (1366,390,320):
            with self.subTest(width=width), tempfile.TemporaryDirectory(prefix='venda-sugestoes-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')||r.name.includes('sugestoes-venda.js')).length"),0)
                    self.lancar_manual(tab)
                    self.assertEqual(len(self.itens(tab)),1)
                    tab.evaluate("document.querySelector('#produtoBusca').value='Anotação em lançamento';document.querySelector('#btnSugestoesProdutosVenda').click()")
                    tab.wait("document.querySelector('#sugestoesProdutosVenda article')!==null")
                    self.assertFalse(tab.evaluate("document.querySelector('#sugestoesProdutosVenda').matches(':modal')"))
                    tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-fechar]').click()")
                    self.assertEqual(tab.evaluate("document.querySelector('#produtoBusca').value"),'Anotação em lançamento')
                    self.assertEqual(len(self.itens(tab)),1)
                    tab.evaluate("document.querySelector('#produtoBusca').value='';document.querySelector('#produtoBusca').dispatchEvent(new Event('input'));document.querySelector('#btnSugestoesProdutosVenda').click()")
                    tab.wait("document.querySelector('#sugestoesProdutosVenda article')!==null")
                    texto=tab.evaluate("document.querySelector('#sugestoesProdutosVenda').innerText")
                    self.assertIn('equivalente R$ 8,17',texto)
                    self.assertIn('avulso R$ 9,00',texto)
                    self.assertIn('A prazo: R$ 52,00',texto)
                    self.assertIn('equivalente R$ 8,67',texto)
                    self.assertIn('avulso R$ 10,00',texto)
                    self.assertEqual(tab.evaluate("document.querySelectorAll('article .sugestao-precos').length"),2)
                    self.assertEqual(tab.evaluate("document.querySelector('article .condicao-atual').classList.contains('preco-vista')"),True)
                    self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('article .preco-vista')).color"),'rgb(18, 99, 51)')
                    self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('article .preco-prazo')).color"),'rgb(22, 76, 186)')
                    self.assertNotIn('Histórico:',texto)
                    self.assertEqual(tab.evaluate("document.querySelector('article summary').textContent"),'Última compra')
                    if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                        import base64
                        out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT'])
                        out.mkdir(parents=True,exist_ok=True)
                        (out/f'{width}-sugestoes-venda.png').write_bytes(base64.b64decode(
                            tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    requests=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length")
                    tab.evaluate("document.querySelector('#sugestoesProdutosVenda input').value='999';document.querySelector('#sugestoesProdutosVenda input').dispatchEvent(new Event('input'))")
                    self.assertTrue(tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').disabled"))
                    self.assertIn('ESTOQUE INSUFICIENTE',tab.evaluate("document.querySelector('.sugestao-estoque-alerta').innerText"))
                    self.assertEqual(tab.evaluate("document.querySelector('.sugestao-aviso').textContent"),'')
                    self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.sugestao-estoque-alerta')).backgroundColor"),'rgb(254, 226, 226)')
                    self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.sugestao-estoque-alerta')).color"),'rgb(161, 15, 22)')
                    if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                        (out/f'{width}-estoque-insuficiente.png').write_bytes(base64.b64decode(
                            tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate("document.querySelector('#sugestoesProdutosVenda input').value='1';document.querySelector('#sugestoesProdutosVenda input').dispatchEvent(new Event('input'))")
                    self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length"),requests)
                    tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').focus()")
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13,text='\r'))
                    tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                    tab.wait("document.querySelectorAll('#tabelaProdutos tr').length===2")
                    itens=self.itens(tab)
                    self.assertEqual((itens[-1]['unidade'],itens[-1]['quantidade'],itens[-1]['preco_unitario']),('UN','1','9.00'))
                    if width>760:
                        self.assertTrue(tab.evaluate("document.querySelector('#tabelaProdutos tr:last-child td:nth-child(2)').getBoundingClientRect().right < document.querySelector('#sugestoesProdutosVenda').getBoundingClientRect().left"))
                    self.assertEqual(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article').length"),1)
                    self.assertEqual(tab.evaluate("document.querySelector('#sugestoesProdutosVenda .adicionado').textContent"),'Adicionado')
                    self.assertEqual(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda [data-retirar]').length"),1)
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Escape',code='Escape',windowsVirtualKeyCode=27))
                    tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Escape',code='Escape',windowsVirtualKeyCode=27))
                    self.assertFalse(tab.evaluate("document.querySelector('#sugestoesProdutosVenda').open"))
                    self.assertEqual(tab.evaluate('document.activeElement.id'),'btnSugestoesProdutosVenda')
                    self.assertEqual(len(self.itens(tab)),2)
                    self.assertFalse(tab.evaluate("document.querySelector('#btnGravarVenda').disabled"))
                    self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                finally:browser.stop()

    def test_resposta_antiga_falha_e_lancamento_manual_durante_carga(self):
        import tempfile
        from offline.browser_support import Chrome
        from .services.recomendacoes_clientes import recomendar_produtos_cliente
        payload=json.dumps(dict(sugestoes=recomendar_produtos_cliente(31,condicao='vista',contexto='venda')))
        with tempfile.TemporaryDirectory(prefix='venda-sugestoes-rede-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,1366)
                tab.evaluate("window.fetchOriginal=window.fetch;window.fetch=(url,opcoes)=>String(url).includes('sugestoes_produtos')?new Promise(resolve=>{window.resolverSugestoes=()=>resolve(new Response("+json.dumps(payload)+",{headers:{'Content-Type':'application/json'}}))}):fetchOriginal(url,opcoes);document.querySelector('#btnSugestoesProdutosVenda').click()")
                tab.wait("typeof window.resolverSugestoes==='function'")
                tab.evaluate("document.querySelector('#produtoBusca').focus()")
                self.assertTrue(tab.evaluate("document.activeElement===document.querySelector('#produtoBusca')"))
                self.lancar_manual(tab)
                self.assertEqual(len(self.itens(tab)),1)
                tab.evaluate("document.querySelector('#clienteId').value='"+str(self.cliente2.pk)+"';document.querySelector('#clienteId').dispatchEvent(new Event('change'));resolverSugestoes()")
                tab.wait("document.querySelector('.sugestoes-venda-status').textContent.includes('alterado')")
                self.assertEqual(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article').length"),0)
                tab.evaluate("window.fetch=(url,opcoes)=>String(url).includes('sugestoes_produtos')?Promise.reject(new Error('falha simulada')):fetchOriginal(url,opcoes);document.querySelector('#sugestoesProdutosVenda [data-atualizar]').click()")
                tab.wait("document.querySelector('.sugestoes-venda-status').textContent.includes('indisponíveis')")
                tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-fechar]').click()")
                self.assertEqual(len(self.itens(tab)),1)
                self.assertFalse(tab.evaluate("document.querySelector('#btnGravarVenda').disabled"))
            finally:browser.stop()

    def test_tela_aberta_estoque_preco_atual_e_troca_pagamento(self):
        import tempfile
        from offline.browser_support import Chrome
        with tempfile.TemporaryDirectory(prefix='venda-sugestoes-atual-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,1366)
                self.produto.quantidade=0;self.produto.save()
                tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                tab.wait("document.querySelector('#sugestoesProdutosVenda article')!==null")
                self.assertTrue(tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').disabled"))
                self.assertIn('SEM ESTOQUE',tab.evaluate("document.querySelector('.sugestao-estoque-alerta').innerText"))
                self.assertIn('0 UN',tab.evaluate("document.querySelector('.sugestao-estoque-alerta').innerText"))
                tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-fechar]').click()")
                self.produto.quantidade='0.250'
                self.produto.preco_vista_fracionado=11
                self.produto.preco_prazo_fracionado=12
                self.produto.save()
                tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                tab.wait("document.querySelector('#sugestoesProdutosVenda').innerText.includes('11,00')")
                self.assertTrue(tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').disabled"))
                tab.evaluate("(()=>{const t=document.querySelector('#tipoVenda');t.value='A prazo';t.dispatchEvent(new Event('change'))})()")
                tab.wait("document.querySelector('article .condicao-atual.preco-prazo')!==null")
                self.assertIn('12,00',tab.evaluate("document.querySelector('.sugestao-preco-atual').innerText"))
                tab.evaluate("document.querySelector('#sugestoesProdutosVenda input').value='1';document.querySelector('#sugestoesProdutosVenda input').dispatchEvent(new Event('input'));document.querySelector('.sugestoes-venda-adicionar').click()")
                tab.wait("document.querySelectorAll('#tabelaProdutos tr').length===1")
                self.assertEqual(self.itens(tab)[0]['preco_unitario'],'12.00')
                self.assertEqual(tab.evaluate("Array.from(document.querySelector('#produto').options).find(o=>o.dataset.produtoId==='"+str(self.produto.pk)+"').dataset.estoque"),'0.250')
            finally:browser.stop()

    def test_operador_obrigatorio_e_item_em_digitacao_preservados(self):
        import tempfile
        from offline.browser_support import Chrome
        with tempfile.TemporaryDirectory(prefix='venda-sugestoes-preservar-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,390)
                tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                tab.wait("document.querySelector('#sugestoesProdutosVenda article')!==null")
                tab.evaluate("document.querySelector('#operadorVenda').value='';document.querySelector('.sugestoes-venda-adicionar').click()")
                self.assertEqual(len(self.itens(tab)),0)
                self.assertIn('operador',tab.evaluate("document.querySelector('#sugestoesProdutosVenda').innerText"))
                tab.evaluate("(()=>{const o=document.querySelector('#operadorVenda');o.value=Array.from(o.options).find(v=>v.value).value;o.dispatchEvent(new Event('change'));document.querySelector('#produtoBusca').value='Item em digitação'})()")
                tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').click()")
                self.assertEqual(len(self.itens(tab)),1)
                self.assertEqual(tab.evaluate("document.querySelector('#produtoBusca').value"),'Item em digitação')
                self.assertIn('Adicionado',tab.evaluate("document.querySelector('#sugestoesProdutosVenda').innerText"))
            finally:browser.stop()

    def test_sugestao_adiciona_com_lancamento_manual_em_andamento(self):
        import tempfile
        from offline.browser_support import Chrome
        with tempfile.TemporaryDirectory(prefix='sugestao-bug-lancamento-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,390)
                tab.evaluate("document.querySelector('#produtoBusca').value='Item manual em digitação';document.querySelector('#btnSugestoesProdutosVenda').click()")
                tab.wait("document.querySelector('#sugestoesProdutosVenda article')!==null")
                tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').click()")
                self.assertEqual(len(self.itens(tab)),1,tab.evaluate("document.querySelector('#sugestoesProdutosVenda').innerText"))
                self.assertEqual(tab.evaluate("document.querySelector('#produtoBusca').value"),'Item manual em digitação')
            finally:browser.stop()

    def test_apresentacoes_contagem_retirada_e_sincronia_sem_novas_consultas(self):
        import tempfile
        from decimal import Decimal as D
        from offline.browser_support import Chrome
        from .models import Produto,ItemVenda
        casos=[('Unidade','UN','',1,False,'UN','1'),
               ('Pacote','PCT','UN',6,True,'PCT','1'),
               ('Caixa','CX','UN',12,True,'CX','1'),
               ('Avulso','PCT','UN',6,True,'UN','2'),
               ('Meio pacote','PCT','UN',6,True,'PCT','0.5'),
               ('Dúzia','DZ','UN',12,True,'DZ','0.5'),
               ('Sem estoque','UN','',1,False,'UN','1')]
        produtos={}
        for nome,base,sec,fator,fracionado,un,qtd in casos:
            p=Produto.objects.create(nome=nome,unidade_compra=base,unidade_venda_1=base,
                unidade_venda_2=sec,fator_conversao=fator,vende_fracionado=fracionado,
                preco_compra=20 if sec else 2,preco_vista=49 if sec else 5,
                preco_prazo=52 if sec else 6,preco_vista_fracionado=9,preco_prazo_fracionado=10,
                quantidade=0 if nome=='Sem estoque' else 10)
            produtos[nome]=p
            ItemVenda.objects.create(venda=self.venda,produto=p,quantidade=qtd,unidade=un,
                preco_unitario=5,valor_total=D(qtd)*5)
        for i in range(3):
            ItemVenda.objects.create(venda=self.venda,produto=self.outro if i==0 else
                Produto.objects.create(nome=f'Extra {i}',unidade_venda_1='UN',preco_compra=2,
                    preco_vista=5,preco_prazo=6,quantidade=10),quantidade=1,unidade='UN',preco_unitario=5,valor_total=5)
        # 1 produto da fixture + 7 apresentações + 3 extras = 11 sugestões.
        for width in (1366,390,320):
            with self.subTest(width=width), tempfile.TemporaryDirectory(prefix='sugestoes-apresentacoes-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    self.lancar_manual(tab)
                    tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                    tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===6")
                    self.assertEqual(tab.evaluate("document.querySelector('.sugestoes-venda-contagem').textContent"),'Exibindo 6 de 11 sugestões')
                    def captura(nome):
                        if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                            import base64
                            out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
                            (out/f'{width}-{nome}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    captura('inicial')
                    tab.evaluate("document.querySelector('#sugestoesProdutosVenda header [data-mais]').click()")
                    tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===11")
                    self.assertEqual(tab.evaluate("document.querySelector('.sugestoes-venda-contagem').textContent"),'Exibindo 11 de 11 sugestões')
                    manual=f"#sugestoesProdutosVenda article[data-sugestao-produto-id='{self.outro.pk}']"
                    self.assertEqual(tab.evaluate('document.querySelector('+json.dumps(manual+' .adicionado')+').textContent'),'Já na nota')
                    self.assertEqual(tab.evaluate('document.querySelectorAll('+json.dumps(manual+' [data-retirar]')+').length'),0)
                    req=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length")
                    total=D(5)
                    for nome,base,sec,fator,fracionado,un,qtd in casos:
                        card=f"#sugestoesProdutosVenda article[data-sugestao-produto-id='{produtos[nome].pk}']"
                        button=card+' .sugestoes-venda-adicionar'
                        if nome=='Sem estoque':
                            self.assertTrue(tab.evaluate('document.querySelector('+json.dumps(button)+').disabled'))
                            continue
                        tab.evaluate('document.querySelector('+json.dumps(button)+').click()')
                        tab.wait('document.querySelector('+json.dumps(card+' [data-retirar]')+')!==null')
                        total+=D(qtd)*(9 if un=='UN' and sec else 49 if sec else 5)
                        self.assertEqual(tab.evaluate("document.querySelector('#totalGeral').textContent"),f'R$ {total:.2f}')
                        self.assertEqual(tab.evaluate('document.querySelector('+json.dumps(card+' .adicionado')+').textContent'),'Adicionado')
                        if nome=='Pacote':
                            tab.evaluate('document.querySelector('+json.dumps(card)+').scrollIntoView({block:"nearest"})')
                            captura('adicionado')
                        if nome=='Caixa':
                            tab.evaluate("document.querySelector('#tabelaProdutos tr').click();document.querySelector('#quantidade').value='2'")
                        tab.evaluate('document.querySelector('+json.dumps(card+' [data-retirar]')+').click()')
                        tab.wait('document.querySelector('+json.dumps(button)+')!==null')
                        total=D(5)
                        self.assertEqual(len(self.itens(tab)),1)
                        self.assertEqual(tab.evaluate("document.querySelector('#totalGeral').textContent"),'R$ 5.00')
                        if nome=='Caixa':
                            self.assertEqual(tab.evaluate("document.querySelector('#quantidade').value"),'2')
                            tab.evaluate("document.querySelector('[aria-label=\"Cancelar linha em montagem\"]').click()")
                    # Reinclui, altera pela tabela e remove pelo Delete normal.
                    p=produtos['Pacote'];card=f"#sugestoesProdutosVenda article[data-sugestao-produto-id='{p.pk}']"
                    tab.evaluate('document.querySelector('+json.dumps(card+' .sugestoes-venda-adicionar')+').click()')
                    tab.wait("document.querySelectorAll('#tabelaProdutos tr').length===2")
                    linha=f"#tabelaProdutos tr[data-produto-id='{p.pk}']"
                    tab.evaluate('document.querySelector('+json.dumps(linha)+').click();document.querySelector("#quantidade").value="3";document.querySelector("#btnAdicionarItemVenda").click()')
                    tab.wait('document.querySelector('+json.dumps(card+' label')+').textContent.includes("3 PCT")')
                    self.assertEqual(tab.evaluate('document.querySelector('+json.dumps(card+' .sugestao-subtotal')+').textContent'),'Subtotal: R$ 147,00')
                    self.assertEqual(tab.evaluate("document.querySelector('#totalGeral').textContent"),'R$ 152.00')
                    tab.evaluate('document.querySelector('+json.dumps(linha)+').click()')
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Delete',code='Delete',windowsVirtualKeyCode=46))
                    tab.wait("document.querySelector('#btn-confirmar-excluir')!==null")
                    tab.evaluate("document.querySelector('#btn-confirmar-excluir').click()")
                    tab.wait('document.querySelector('+json.dumps(card+' .sugestoes-venda-adicionar')+')!==null')
                    self.assertEqual(len(self.itens(tab)),1)
                    self.assertEqual(tab.evaluate("document.querySelector('#totalGeral').textContent"),'R$ 5.00')
                    tab.wait("document.querySelector('.sugestoes-venda-status').textContent.includes('retirado pela tabela')")
                    # Uma nova inclusão manual não herda o botão de retirada da janela.
                    tab.evaluate("document.querySelector('#produtoBusca').value='Pacote';document.querySelector('#produtoBusca').dispatchEvent(new Event('input'))")
                    tab.wait("document.querySelector('#produtoSugestoes .produto-sugestao-item')!==null")
                    tab.evaluate("Array.from(document.querySelectorAll('#produtoSugestoes .produto-sugestao-item')).find(e=>e.querySelector('.nome-item-sugestao').textContent.trim()==='Pacote').dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true}));document.querySelector('#quantidade').value='1';document.querySelector('#preco').value='49.00';document.querySelector('#btnAdicionarItemVenda').click()")
                    tab.wait('document.querySelector('+json.dumps(card+' .adicionado')+').textContent==="Já na nota"')
                    self.assertEqual(tab.evaluate('document.querySelectorAll('+json.dumps(card+' [data-retirar]')+').length'),0)
                    self.assertEqual(len(self.itens(tab)),2)
                    self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length"),req)
                    self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                    if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                        import base64
                        out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
                        (out/f'{width}-refino.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                finally:browser.stop()

    def test_preco_abaixo_custo_mensagem_da_validacao_normal_e_rascunho(self):
        import tempfile
        from offline.browser_support import Chrome
        self.produto.preco_vista_fracionado=1
        self.produto.save()
        with tempfile.TemporaryDirectory(prefix='sugestao-validacao-preco-',ignore_cleanup_errors=True) as profile:
            browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=browser.tab();self.abrir(tab,390)
                tab.evaluate("document.querySelector('#produtoBusca').value='Rascunho preservado';document.querySelector('#btnSugestoesProdutosVenda').click()")
                tab.wait("document.querySelector('.sugestoes-venda-adicionar')!==null")
                tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').click()")
                self.assertEqual(len(self.itens(tab)),0)
                self.assertEqual(tab.evaluate('window.errosJS'),[])
                self.assertIn('abaixo do custo',tab.evaluate("document.querySelector('.sugestao-aviso').textContent"))
                self.assertEqual(tab.evaluate("document.querySelector('#produtoBusca').value"),'Rascunho preservado')
            finally:browser.stop()

    def test_ver_mais_posiciona_primeiro_novo_sem_selecionar_indisponivel(self):
        import tempfile
        from offline.browser_support import Chrome
        from .models import Produto,ItemVenda
        for i in range(10):
            p=Produto.objects.create(nome=f'Sugestao expansao {i}',unidade_venda_1='UN',
                preco_compra=2,preco_vista=5,preco_prazo=6,quantidade=0 if i==3 else 10)
            ItemVenda.objects.create(venda=self.venda,produto=p,quantidade=1,unidade='UN',preco_unitario=5,valor_total=5)
        for width in (1366,390,320):
            for local in ('header','footer'):
                with self.subTest(width=width,local=local), tempfile.TemporaryDirectory(prefix='sugestoes-mais-',ignore_cleanup_errors=True) as profile:
                    browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                    try:
                        tab=browser.tab();self.abrir(tab,width);self.lancar_manual(tab)
                        tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                        tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===6")
                        tab.evaluate("document.querySelector('#sugestoesProdutosVenda article .sugestoes-venda-adicionar').click()")
                        tab.wait("document.querySelector('#sugestoesProdutosVenda article [data-retirar]')!==null")
                        tab.evaluate("(()=>{const i=document.querySelectorAll('#sugestoesProdutosVenda article input')[1];i.focus({preventScroll:true});i.value='3';i.dispatchEvent(new Event('input'))})()")
                        estado="Array.from(document.querySelectorAll('#sugestoesProdutosVenda article')).slice(0,6).map(c=>({id:c.dataset.sugestaoProdutoId,classes:c.className,qtd:c.querySelector('input').value,adicionado:!!c.querySelector('[data-retirar]')}))"
                        antes=tab.evaluate(estado)
                        nota=self.itens(tab)
                        req=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length")
                        tab.evaluate("document.querySelector('#sugestoesProdutosVenda').scrollTop="+('0' if local=='header' else '99999'))
                        scrollPagina=tab.evaluate('scrollY')
                        seletor='#sugestoesProdutosVenda '+local+' [data-mais]'
                        pos=tab.evaluate('(()=>{const r=document.querySelector('+json.dumps(seletor)+').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()')
                        if width<700:
                            tab.call('Emulation.setTouchEmulationEnabled',dict(enabled=True))
                            tab.call('Input.dispatchTouchEvent',dict(type='touchStart',touchPoints=[pos]))
                            tab.call('Input.dispatchTouchEvent',dict(type='touchEnd',touchPoints=[]))
                        else:
                            tab.call('Input.dispatchMouseEvent',dict(type='mousePressed',button='left',clickCount=1,**pos))
                            tab.call('Input.dispatchMouseEvent',dict(type='mouseReleased',button='left',clickCount=1,**pos))
                        tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===11")
                        self.assertEqual(tab.evaluate("document.querySelector('.sugestoes-venda-contagem').textContent"),'Exibindo 11 de 11 sugestões')
                        self.assertTrue(tab.evaluate("document.activeElement===document.querySelectorAll('#sugestoesProdutosVenda article')[6].querySelector('h3')"))
                        self.assertFalse(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article')[6].classList.contains('em-foco')"))
                        self.assertTrue(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article')[6].querySelector('.sugestoes-venda-adicionar').disabled"))
                        self.assertLessEqual(abs(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article')[6].getBoundingClientRect().top-document.querySelector('#sugestoesProdutosVenda header').getBoundingClientRect().bottom-10")),2)
                        self.assertLessEqual(abs(tab.evaluate("document.querySelector('#sugestoesProdutosVenda header').getBoundingClientRect().top-document.querySelector('#sugestoesProdutosVenda').getBoundingClientRect().top-1")),2)
                        self.assertEqual(tab.evaluate('scrollY'),scrollPagina)
                        self.assertEqual(tab.evaluate(estado),antes)
                        self.assertEqual(self.itens(tab),nota)
                        self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length"),req)
                        self.assertEqual(tab.evaluate('window.errosJS'),[])
                        if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                            import base64
                            out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
                            (out/f'{width}-ver-mais-{local}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    finally:browser.stop()

    def test_sem_conversao_sem_estoque_foco_e_quantidade_da_nota(self):
        import tempfile
        from offline.browser_support import Chrome
        from .models import ItemVenda
        self.outro.unidade_venda_1='CX'
        self.outro.quantidade=0
        self.outro.fator_conversao=0
        self.outro.save()
        ItemVenda.objects.create(venda=self.venda,produto=self.outro,quantidade=1,
            unidade='CX',preco_unitario=5,valor_total=5)
        for width in (1366,1024,390,320):
            with self.subTest(width=width), tempfile.TemporaryDirectory(prefix='sugestoes-finais-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    larguraAntes=tab.evaluate('document.documentElement.scrollWidth')
                    tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                    tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===2")
                    zero=f"#sugestoesProdutosVenda article[data-sugestao-produto-id='{self.outro.pk}']"
                    coca=f"#sugestoesProdutosVenda article[data-sugestao-produto-id='{self.produto.pk}']"
                    self.assertIn('conversão não cadastrada',tab.evaluate('document.querySelector('+json.dumps(zero)+').innerText'))
                    tab.evaluate('document.querySelector('+json.dumps(zero+' input')+').focus({preventScroll:true})')
                    self.assertFalse(tab.evaluate('document.querySelector('+json.dumps(zero)+').classList.contains("em-foco")'))
                    self.assertTrue(tab.evaluate('document.querySelector('+json.dumps(zero+' .sugestoes-venda-adicionar')+').disabled'))
                    tab.evaluate('document.querySelector('+json.dumps(coca+' .sugestoes-venda-adicionar')+').click()')
                    tab.wait("document.querySelector('#tabelaProdutos tr')!==null")
                    tab.wait('document.querySelector('+json.dumps(coca+' [data-retirar]')+')!==null')
                    self.assertFalse(tab.evaluate('document.querySelector('+json.dumps(zero)+').contains(document.activeElement)'))
                    self.assertFalse(tab.evaluate('document.querySelector('+json.dumps(zero)+').classList.contains("em-foco")'))
                    self.assertEqual(tab.evaluate('getComputedStyle(document.querySelector('+json.dumps(coca)+')).backgroundColor'),'rgb(229, 245, 233)')
                    if width>760:
                        self.assertTrue(tab.evaluate("document.querySelector('#tabelaProdutos td:nth-child(2)').getBoundingClientRect().right < document.querySelector('#sugestoesProdutosVenda').getBoundingClientRect().left"))
                        self.assertGreater(tab.evaluate("document.querySelector('#tabelaProdutos td:first-child').getBoundingClientRect().width"),200)
                    self.assertLessEqual(tab.evaluate('document.documentElement.scrollWidth'),larguraAntes)
                    self.assertEqual(tab.evaluate('window.errosJS'),[])
                    if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                        import base64
                        out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
                        (out/f'{width}-finais-quantidade-e-estoque.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-fechar]').click()")
                    self.assertFalse(tab.evaluate("document.body.classList.contains('sugestoes-venda-abertas')"))
                finally:browser.stop()

    def test_quantidade_foco_cores_subtotal_e_rolagem_sem_consultas(self):
        import tempfile
        from offline.browser_support import Chrome
        from .models import Produto,ItemVenda
        ItemVenda.objects.create(venda=self.venda,produto=self.outro,quantidade=1,
            unidade='UN',preco_unitario=5,valor_total=5)
        pacote=Produto.objects.create(nome='Pacote fracionado',unidade_compra='PCT',
            unidade_venda_2='UN',vende_fracionado=True,fator_conversao=6,preco_compra=20,
            preco_vista=49,preco_prazo=52,preco_vista_fracionado=9,preco_prazo_fracionado=10,quantidade=2)
        ItemVenda.objects.create(venda=self.venda,produto=pacote,quantidade='0.5',
            unidade='PCT',preco_unitario=49,valor_total='24.50')
        for i in range(8):
            p=Produto.objects.create(nome=f'Produto controle {i}',unidade_venda_1='UN',
                preco_compra=2,preco_vista=5,preco_prazo=6,quantidade=10)
            ItemVenda.objects.create(venda=self.venda,produto=p,quantidade=1,unidade='UN',preco_unitario=5,valor_total=5)
        for width in (1366,390,320):
            with self.subTest(width=width), tempfile.TemporaryDirectory(prefix='sugestoes-controles-',ignore_cleanup_errors=True) as profile:
                browser=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    tab=browser.tab();self.abrir(tab,width)
                    self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length"),0)
                    tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click()")
                    tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===6")
                    tab.evaluate("document.querySelector('#sugestoesProdutosVenda header [data-mais]').click()")
                    tab.wait("document.querySelectorAll('#sugestoesProdutosVenda article').length===11")
                    coca=f"article[data-sugestao-produto-id='{self.produto.pk}']"
                    outro=f"article[data-sugestao-produto-id='{self.outro.pk}']"
                    fracao=f"article[data-sugestao-produto-id='{pacote.pk}']"
                    def avaliar(selector,expressao):
                        return tab.evaluate('(()=>{const c=document.querySelector('+json.dumps('#sugestoesProdutosVenda '+selector)+');return '+expressao+'})()')
                    def digitar(card,valor):
                        tab.evaluate('(()=>{const i=document.querySelector('+json.dumps('#sugestoesProdutosVenda '+card+' input')+');i.focus({preventScroll:true});i.value='+json.dumps(valor)+';i.dispatchEvent(new Event("input"))})()')
                    def clicar_botao(card,direcao):
                        selector='#sugestoesProdutosVenda '+card+f' [data-ajustar="{direcao}"]'
                        tab.evaluate('document.querySelector('+json.dumps(selector)+').scrollIntoView({block:"center"})')
                        antes=tab.evaluate("({topo:document.querySelector('#sugestoesProdutosVenda').scrollTop,y:scrollY})")
                        rect=tab.evaluate('(()=>{const r=document.querySelector('+json.dumps(selector)+').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()')
                        if width<700:
                            tab.call('Emulation.setTouchEmulationEnabled',dict(enabled=True))
                            tab.call('Input.dispatchTouchEvent',dict(type='touchStart',touchPoints=[rect]))
                            tab.call('Input.dispatchTouchEvent',dict(type='touchEnd',touchPoints=[]))
                        else:
                            tab.call('Input.dispatchMouseEvent',dict(type='mousePressed',button='left',clickCount=1,**rect))
                            tab.call('Input.dispatchMouseEvent',dict(type='mouseReleased',button='left',clickCount=1,**rect))
                        depois=tab.evaluate("({topo:document.querySelector('#sugestoesProdutosVenda').scrollTop,y:scrollY})")
                        self.assertEqual(antes,depois)
                        self.assertTrue(avaliar(card,'c.contains(document.activeElement)'))
                    req=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length")
                    self.assertEqual(avaliar(coca,'getComputedStyle(c).backgroundColor'),'rgb(255, 255, 255)')
                    digitar(coca,'2')
                    self.assertEqual(avaliar(coca,'getComputedStyle(c).backgroundColor'),'rgb(255, 255, 255)')
                    clicar_botao(coca,'1')
                    self.assertEqual(avaliar(coca,'getComputedStyle(c).borderColor'),'rgb(21, 88, 223)')
                    self.assertEqual(avaliar(coca,'c.querySelector("input").value'),'3')
                    self.assertEqual(avaliar(coca,'c.querySelector(".sugestao-subtotal").textContent'),'Subtotal: R$ 27,00')
                    clicar_botao(coca,'-1')
                    self.assertEqual(avaliar(coca,'c.querySelector("input").value'),'2')
                    self.assertEqual(avaliar(coca,'c.querySelector(".sugestao-subtotal").textContent'),'Subtotal: R$ 18,00')
                    # Limite de estoque e foco mantido no produto ao desabilitar +.
                    digitar(coca,'17');clicar_botao(coca,'1')
                    self.assertEqual(avaliar(coca,'c.querySelector("input").value'),'18')
                    self.assertTrue(avaliar(coca,'c.querySelector("[data-ajustar=\\"1\\"]").disabled'))
                    digitar(coca,'2')
                    tab.evaluate('document.querySelector('+json.dumps('#sugestoesProdutosVenda '+coca+' .sugestoes-venda-adicionar')+').click()')
                    tab.wait('!document.querySelector('+json.dumps('#sugestoesProdutosVenda '+coca)+')')
                    tab.wait("!!document.querySelector('#tabelaProdutos .origemVisita[data-oferta]')")
                    digitar(outro,'1')
                    self.assertEqual(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article.em-foco').length"),1)
                    self.assertEqual(avaliar(outro,'getComputedStyle(c).backgroundColor'),'rgb(255, 255, 255)')
                    self.assertEqual(tab.evaluate("Number(document.querySelector('#tabelaProdutos tr').dataset.valorTotal)"),18)
                    if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                        import base64
                        out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
                        (out/f'{width}-adicionado-e-foco.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate("document.querySelector('#tabelaProdutos .origemVisita[data-oferta]').closest('tr').click();true")
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Delete',code='Delete',windowsVirtualKeyCode=46))
                    tab.wait("!!document.querySelector('#btn-confirmar-excluir')")
                    tab.evaluate("document.querySelector('#btn-confirmar-excluir').click();true")
                    tab.wait("piloto.pacote().acoes.at(-1).tipo==='Retirado'")
                    self.assertFalse(avaliar(coca,'!!c'))
                    digitar(fracao,'0,5')
                    clicar_botao(fracao,'1')
                    self.assertEqual(avaliar(fracao,'c.querySelector("input").value'),'1,5')
                    self.assertEqual(avaliar(fracao,'c.querySelector(".sugestao-subtotal").textContent'),'Subtotal: R$ 73,50')
                    clicar_botao(fracao,'-1')
                    self.assertEqual(avaliar(fracao,'c.querySelector("input").value'),'0,5')
                    self.assertEqual(avaliar(fracao,'c.querySelector(".sugestao-subtotal").textContent'),'Subtotal: R$ 24,50')
                    self.assertTrue(avaliar(fracao,'c.querySelector("[data-ajustar=\\"-1\\"]").disabled'))
                    self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length"),req)
                    self.assertEqual(tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-atualizar]').textContent"),'Atualizar preços e estoque')
                    self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                    self.assertEqual(tab.evaluate('window.errosJS'),[])
                    if os.environ.get('SUGESTOES_VENDAS_VISUAL_OUT'):
                        import base64
                        out=Path(os.environ['SUGESTOES_VENDAS_VISUAL_OUT']);out.mkdir(parents=True,exist_ok=True)
                        tab.evaluate('document.querySelector('+json.dumps('#sugestoesProdutosVenda '+fracao)+').scrollIntoView({block:"center"})')
                        (out/f'{width}-quantidade-foco.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                finally:browser.stop()

"""Administração e painéis reais no navegador; banco exclusivo de automação."""
import base64,json
from pathlib import Path
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from .tests_associacoes_comerciais import Base,produto
from . import tests_motor_comercial_browser as suporte
from .tests_relatorios import PostgreSQLIsoladoTests
from .models import ProdutoDestaque as D
from .services import produtos_destaque as svc


class AdministracaoDestaquesBrowserTests(Base,StaticLiveServerTestCase):
    navegador=suporte.MotorComercialBrowserTests.navegador

    def setUp(self):
        super().setUp();svc.disponivel.cache_clear()
        self.incenso=produto('Incenso repelente de mosquitos (teste isolado)')

    def test_administracao_autocomplete_gravacao_ordem_cancelamento_erro_e_mobile(self):
        out=Path('artifacts/produtos-destaque-20261207');out.mkdir(parents=True,exist_ok=True)
        for largura in (1366,390,320):
            D.objects.all().delete()
            tab=self.navegador();tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
            url=self.live_server_url+reverse('estoque:produtos_destaque')
            tab.call('Page.navigate',dict(url=url));tab.wait("document.getElementById('salvarDestaques')!==null")
            tab.evaluate("document.getElementById('buscaDestaque').focus()")
            tab.call('Input.insertText',dict(text='Incenso'))
            tab.wait("document.querySelector('#opcoesDestaque button')!==null")
            tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='ArrowDown',code='ArrowDown',windowsVirtualKeyCode=40))
            tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='ArrowDown',code='ArrowDown',windowsVirtualKeyCode=40))
            tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13))
            tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13))
            self.assertFalse(D.objects.exists());self.assertFalse(tab.evaluate("document.getElementById('salvarDestaques').disabled"))
            # A segunda inclusão também passa pelo autocomplete real.
            tab.evaluate("document.getElementById('buscaDestaque').value='Bebida';document.getElementById('buscaDestaque').dispatchEvent(new Event('input'))")
            tab.wait("[...document.querySelectorAll('#opcoesDestaque button')].some(o=>o.value.includes('Bebida'))")
            tab.evaluate("[...document.querySelectorAll('#opcoesDestaque button')].find(o=>o.value.includes('Bebida')).click();document.getElementById('adicionarDestaque').click();document.querySelector('.linha .ordem button:last-child').click();document.querySelector('.linha .ativo input').click()")
            tab.evaluate("window.fetchBaseDestaques=fetch;window.postsDestaques=0;window.fetch=async(...args)=>{if(args[1]?.method==='POST'){window.postsDestaques++;await new Promise(r=>setTimeout(r,350));}return fetchBaseDestaques(...args)};document.getElementById('salvarDestaques').click()")
            self.assertEqual(tab.evaluate("document.getElementById('salvarDestaques').textContent"),'Salvando alterações...')
            self.assertTrue(tab.evaluate("document.getElementById('salvarDestaques').disabled"))
            tab.evaluate("document.getElementById('salvarDestaques').dispatchEvent(new Event('click'))")
            tab.wait("document.querySelector('#feedbackDestaques.sucesso')!==null")
            self.assertEqual(tab.evaluate('window.postsDestaques'),1)
            self.assertEqual(tab.evaluate("document.getElementById('buscaDestaqueStatus').textContent"),'')
            self.assertEqual(list(D.objects.values_list('produto_id','ativo')),[(self.p1.pk,False),(self.incenso.pk,True)])
            tab.evaluate('window.destaquesPaginaAnterior=true');tab.call('Page.reload')
            tab.wait("typeof window.destaquesPaginaAnterior==='undefined'&&document.readyState==='complete'&&!!document.getElementById('salvarDestaques')&&document.querySelectorAll('.linha').length===2")
            self.assertTrue(tab.evaluate("document.getElementById('salvarDestaques').disabled"))
            # Cancelar retorna ao persistido sem enviar requisição.
            tab.evaluate("document.querySelector('.linha .ativo input').click();document.getElementById('cancelarDestaques').click()")
            self.assertFalse(tab.evaluate("document.querySelector('.linha .ativo input').checked"))
            tab.evaluate("document.querySelector('.linha .retirar').click();document.getElementById('salvarDestaques').click()")
            tab.wait("document.querySelector('#feedbackDestaques.sucesso')!==null")
            self.assertEqual(list(D.objects.values_list('produto_id',flat=True)),[self.incenso.pk])
            tab.evaluate("window.fetchOriginal=fetch;window.fetch=(u,o)=>o?.method==='POST'?Promise.reject(TypeError('falha simulada')):fetchOriginal(u,o);document.querySelector('.linha .ativo input').click();document.getElementById('salvarDestaques').click()")
            tab.wait("document.querySelector('#feedbackDestaques.erro')!==null")
            self.assertFalse(tab.evaluate("document.querySelector('.linha .ativo input').checked"))
            self.assertTrue(D.objects.get().ativo);self.assertFalse(tab.evaluate("document.getElementById('salvarDestaques').disabled"))
            tab.evaluate("window.fetch=window.fetchOriginal;document.getElementById('cancelarDestaques').click()")
            self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
            (out/f'admin-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))


class PainelDestaquesBrowserTests(PostgreSQLIsoladoTests,StaticLiveServerTestCase):
    reset_sequences=True
    setUp=suporte.MotorComercialBrowserTests.setUp
    nota=suporte.MotorComercialBrowserTests.nota
    novo=suporte.MotorComercialBrowserTests.novo
    navegador=suporte.MotorComercialBrowserTests.navegador
    abrir=suporte.MotorComercialBrowserTests.abrir
    abrir_oportunidades=suporte.MotorComercialBrowserTests.abrir_oportunidades
    requisicoes=suporte.MotorComercialBrowserTests.requisicoes

    def test_unidades_principal_menor_precos_inclusao_e_mobile_sem_reconsultas(self):
        from decimal import Decimal
        from . import tests_sugestoes_vendas as sv
        svc.disponivel.cache_clear()
        sacola=self.novo('Sacola conversao isolada',unidade_compra='MIL',unidade_venda_1='MIL',
            unidade_venda_2='CT',fator_conversao=10,vende_fracionado=True,
            preco_vista=50,preco_prazo=60,preco_vista_fracionado=7,preco_prazo_fracionado=8)
        caixa=self.novo('Caixa conversao isolada',unidade_compra='CX',unidade_venda_1='CX',
            unidade_venda_2='UN',fator_conversao=12,vende_fracionado=True,
            preco_vista=50,preco_prazo=60,preco_vista_fracionado=7,preco_prazo_fracionado=8)
        D.objects.create(produto=sacola,ordem=1);D.objects.create(produto=caixa,ordem=2)
        out=Path('artifacts/produtos-destaque-20261207');out.mkdir(parents=True,exist_ok=True)
        for contexto in ('venda','pedido'):
            for largura in (1366,390,320):
                tab=self.navegador()
                if contexto=='venda':self.abrir(tab,largura);self.abrir_oportunidades(tab)
                else:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
                    tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
                    tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
                    tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
                    tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
                tab.evaluate("document.querySelector('.oc-destaques').open=true")
                req=self.requisicoes(tab)
                for n,(p,base,unidade) in enumerate(((sacola,'MIL','CT'),(caixa,'CX','UN')),1):
                    sel=f"#oportunidadesComerciais article[data-produto-id='{p.pk}']"
                    card='document.querySelector('+json.dumps(sel)+')'
                    self.assertEqual(tab.evaluate(card+".querySelector('select').value"),base)
                    self.assertEqual(tab.evaluate(card+".querySelector('input').value"),'1')
                    tab.evaluate(card+f".querySelector('select').value='{unidade}';"+card+".querySelector('select').dispatchEvent(new Event('change'))")
                    self.assertEqual(tab.evaluate(card+".querySelector('input').value"),'1')
                    self.assertIn('R$ 7,00',tab.evaluate(card+".querySelector('.oc-preco').textContent"))
                    tab.evaluate(card+".querySelector('.oc-quantidade button:last-of-type').click()")
                    self.assertIn('14,00',tab.evaluate(card+".querySelector('.oc-subtotal').textContent"))
                    self.assertTrue(tab.evaluate(card+".querySelector('select').getBoundingClientRect().right<innerWidth"))
                    (out/f'apresentacoes-{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate(card+".querySelector('[data-incluir]').click()")
                    if contexto=='pedido':
                        tab.wait("JSON.parse(document.getElementById('itens_json').value).length==="+str(n))
                        item=tab.evaluate("JSON.parse(document.getElementById('itens_json').value)["+str(n-1)+"]")
                    else:
                        tab.wait("document.querySelectorAll('#tabelaProdutos tr').length==="+str(n))
                        item=sv.SugestoesVendasBrowserTests.itens(self,tab)[n-1]
                    self.assertEqual(item['unidade'],unidade)
                    self.assertEqual(Decimal(str(item['quantidade']).replace(',','.')),2)
                    self.assertEqual(Decimal(str(item['preco_unitario']).replace(',','.')),7)
                self.assertEqual(self.requisicoes(tab),req)
                self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))

    def test_grupo_dourado_ordem_inclusao_sem_nova_consulta_em_vendas_e_pedidos(self):
        svc.disponivel.cache_clear()
        destacado=self.novo('Incenso repelente (teste isolado)')
        self.novo('Descartável geral',pk=560,categoria=self.desc.nome)
        D.objects.create(produto=destacado,ordem=1);D.objects.create(produto=self.sacola,ordem=2)
        out=Path('artifacts/produtos-destaque-20261207');out.mkdir(parents=True,exist_ok=True)
        for contexto in ('venda','pedido'):
            for largura in (1366,390,320):
                tab=self.navegador()
                if contexto=='venda':self.abrir(tab,largura);self.abrir_oportunidades(tab)
                else:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
                    tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
                    tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
                    tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
                    tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
                self.assertTrue(tab.evaluate("[...document.querySelectorAll('.oc-categoria')].every(d=>!d.open)"))
                nomes=tab.evaluate("[...document.querySelector('.oc-grupos').children].map(d=>d.dataset.categoria)")
                self.assertEqual(nomes[:3],['Sacos e sacolas','Produtos em destaque','Descartáveis'])
                req=self.requisicoes(tab)
                tab.evaluate("document.querySelector('.oc-destaques').open=true")
                self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.oc-destaques>summary')).color"),'rgb(180, 83, 9)')
                self.assertEqual(tab.evaluate("document.querySelector('.oc-destaques').querySelectorAll('article').length"),1)
                self.assertEqual(int(tab.evaluate("document.querySelector('.oc-destaques article').dataset.produtoId")),destacado.pk)
                (out/f'painel-{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                tab.evaluate("document.querySelector('.oc-destaques [data-incluir]').click()")
                tab.wait("document.querySelector('.oc-resumo').textContent.includes('1 incluídas')")
                self.assertFalse(tab.evaluate("!!document.querySelector('.oc-destaques')"))
                self.assertEqual(self.requisicoes(tab),req)
                self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")

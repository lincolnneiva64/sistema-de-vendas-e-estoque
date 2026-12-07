"""Navegador completo em Vendas/Pedidos, sem qualquer gravação no Neon."""
import base64,json
from pathlib import Path
from django.urls import reverse
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from . import tests_motor_comercial_browser as suporte
from .tests_relatorios import PostgreSQLIsoladoTests
from .models import Venda,Pedido


class PrioridadeSacosBrowserTests(PostgreSQLIsoladoTests,StaticLiveServerTestCase):
    reset_sequences=True
    setUp=suporte.MotorComercialBrowserTests.setUp
    nota=suporte.MotorComercialBrowserTests.nota
    novo=suporte.MotorComercialBrowserTests.novo
    navegador=suporte.MotorComercialBrowserTests.navegador
    abrir=suporte.MotorComercialBrowserTests.abrir
    abrir_oportunidades=suporte.MotorComercialBrowserTests.abrir_oportunidades
    requisicoes=suporte.MotorComercialBrowserTests.requisicoes
    def test_prioridade_recolhida_expansao_independente_inclusao_e_remocao(self):
        for pk in (135,137,138,139,140,494):self.novo('Sacola tamanho %d'%pk,pk=pk,categoria=self.desc.nome)
        for pk,nome in ((238,'Saco acondicionamento'),(553,'Saco lixo'),(560,'Descartável geral')):
            self.novo(nome,pk=pk,categoria=self.desc.nome)
        out=Path('artifacts/prioridade-sacos-20261207');out.mkdir(parents=True,exist_ok=True)
        vendas=Venda.objects.count();pedidos=Pedido.objects.count()
        for contexto in ('venda','pedido'):
            for largura in (1366,390,320):
                with self.subTest(contexto=contexto,largura=largura):
                    tab=self.navegador()
                    if contexto=='venda':self.abrir(tab,largura);self.abrir_oportunidades(tab)
                    else:
                        tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
                        tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
                        tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
                        tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
                        tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
                    self.assertTrue(tab.evaluate("[...document.querySelectorAll('.oc-categoria')].every(g=>!g.open)"))
                    titulos=tab.evaluate("[...document.querySelector('.oc-grupos').children].map(g=>g.querySelector(':scope>summary').textContent)")
                    self.assertTrue(titulos[0].startswith('Sacos e sacolas'));self.assertTrue(titulos[1].startswith('Descartáveis'))
                    (out/f'inicial-{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    req=self.requisicoes(tab)
                    tab.evaluate("document.querySelector('.oc-prioritaria').open=true;document.querySelector('.oc-categoria[data-categoria=\"Sacolas\"]').open=true")
                    self.assertFalse(tab.evaluate("document.querySelector('.oc-categoria[data-categoria=\"Sacos\"]').open"))
                    sel=".oc-categoria[data-categoria='Sacolas']"
                    self.assertEqual(tab.evaluate("document.querySelector("+json.dumps(sel)+").querySelectorAll('article').length"),5)
                    tab.evaluate("document.querySelector("+json.dumps(sel)+").querySelector('[data-mais]').click()")
                    tab.evaluate("document.querySelector("+json.dumps(sel)+").querySelector('[data-incluir]').click()")
                    tab.wait("document.querySelector('.oc-resumo').textContent.includes('1 incluídas')")
                    self.assertTrue(tab.evaluate("document.querySelector("+json.dumps(sel)+").open&&document.querySelector('.oc-prioritaria').open"))
                    self.assertTrue(tab.evaluate("document.querySelector('article.oc-foco')!==null"))
                    self.assertEqual(tab.evaluate("[...document.querySelectorAll('.oc-grupos article')].map(a=>a.dataset.produtoId).length"),
                        tab.evaluate("new Set([...document.querySelectorAll('.oc-grupos article')].map(a=>a.dataset.produtoId)).size"))
                    tab.evaluate("document.querySelector('.oc-categoria[data-categoria=\"Sacos\"]').open=true;document.querySelector('.oc-categoria[data-categoria=\"Sacos para lixo\"]').open=true")
                    tab.evaluate("document.querySelector('article[data-produto-id=\"553\"] [data-dispensar]').click()")
                    self.assertFalse(tab.evaluate("!!document.querySelector('.oc-categoria[data-categoria=\"Sacos para lixo\"]')"))
                    self.assertEqual(self.requisicoes(tab),req)
                    self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
                    self.assertTrue(tab.evaluate("(()=>{const p=document.querySelector('#oportunidadesComerciais');return p.scrollWidth<=p.clientWidth+1})()"))
                    (out/f'{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")
                    tab.evaluate("document.getElementById("+json.dumps('btnOportunidadesComerciaisVenda' if contexto=='venda' else 'btn-oportunidades-cliente')+").click()")
                    tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
                    self.assertTrue(tab.evaluate("[...document.querySelectorAll('.oc-categoria')].every(g=>!g.open)"))
                    tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")
        self.assertEqual(Venda.objects.count(),vendas);self.assertEqual(Pedido.objects.count(),pedidos)

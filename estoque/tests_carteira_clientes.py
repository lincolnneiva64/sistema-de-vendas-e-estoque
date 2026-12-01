"""Carteira conciliada, filtros e acesso, somente no PostgreSQL descartável."""
from datetime import date
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import Cliente, Venda, ContaReceber
from .services.analise_desempenho import desempenho_intervalo_localidades
from .services.localidades_comerciais import analisar_localidades
from .services.carteira_clientes import selecionar_carteira
from .tests_relatorios import PostgreSQLIsoladoTests

HOJE = date(2026, 12, 1)
FILTROS = dict(periodo='personalizado', data_inicial='2026-11-01', data_final='2026-11-30')


class DadosCarteira:
    def setUp(self):
        relogio = patch('django.utils.timezone.localdate', return_value=HOJE)
        relogio.start()
        self.addCleanup(relogio.stop)
        self.admin = get_user_model().objects.create_user('carteira-admin', is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.balcao = Cliente.objects.create(pk=1126, nome='Venda de Balcão')
        Venda.objects.bulk_create([Venda(cliente=self.balcao, data_venda=date(2026, mes, dia),
            total=0, tipo_pagamento='Pix') for mes, dias in ((10,31), (11,30)) for dia in range(1,dias+1)])
        self.a = Cliente.objects.create(nome='Ana Carteira', codigo_legado='A-17', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.b = Cliente.objects.create(nome='Bruno Carteira', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.c = Cliente.objects.create(nome='Carla Carteira', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.d = Cliente.objects.create(nome='Daniel Carteira', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.e = Cliente.objects.create(nome='Elisa sem movimento')
        for cliente, antes, atual in ((self.a,100,50),(self.b,80,None),(self.c,None,30),(self.d,20,60)):
            for mes, valor in ((10,antes),(11,atual)):
                if valor is not None:
                    Venda.objects.create(cliente=cliente,data_venda=date(2026,mes,5),total=valor,tipo_pagamento='Pix')
        for cliente,valor in ((self.a,30),(self.e,50)):
            ContaReceber.objects.create(cliente=cliente,data_emissao=date(2026,9,1),
                data_vencimento=date(2026,11,20),valor_original=valor,valor_em_aberto=valor)

    def get(self, **extras):
        return self.client.get(reverse('estoque:relatorios_clientes'), {**FILTROS, **extras})


class CarteiraClientesTests(DadosCarteira, PostgreSQLIsoladoTests, TestCase):
    def test_carteira_unica_sem_hierarquia_e_sem_recortes_geograficos_ocultos(self):
        r=self.get()
        ids={c['id'] for c in r.context['carteira']['pagina']}
        self.assertEqual(ids,{self.a.pk,self.b.pk,self.c.pk,self.d.pk,self.e.pk})
        self.assertContains(r,'data-cliente-id=',count=5)
        self.assertNotContains(r,'carteira-visoes')
        self.assertNotContains(r,'data-carteira-bairro')
        self.assertNotContains(r,'class="localidades-cidade"')
        self.assertContains(r,'relatorios-localidades.css')
        # URLs da apresentação descartada voltam à carteira, sem restringir
        # clientes silenciosamente e sem propagar parâmetros obsoletos.
        antigo=self.get(visao='localidades',secao='bairro',localidade='antiga')
        self.assertEqual(antigo.status_code,200)
        self.assertEqual({c['id'] for c in antigo.context['carteira']['pagina']},ids)
        for campo in ('visao=','secao=','localidade='):
            self.assertNotIn(campo,antigo.context['filtros_query'])

    def test_indicadores_conciliam_e_coletivos_consumo_canceladas_nao_entram(self):
        Venda.objects.create(cliente=self.a,data_venda=date(2026,11,5),total=900,tipo_pagamento='consumo_proprio')
        Venda.objects.create(cliente=self.a,data_venda=date(2026,11,5),total=800,tipo_pagamento='Pix',cancelada=True)
        r=self.get()
        self.assertEqual(r.status_code,200)
        c=r.context['carteira']
        self.assertEqual(c['totais'],dict(compradores=3,anterior=3,ambos=2,ausentes=1,somente_atual=1,saldo=D(80),vencido=D(80)))
        self.assertEqual(sum(x['atual'] for x in c['pagina']),D(140))
        self.assertNotIn(self.balcao.pk,[x['id'] for x in c['pagina']])
        self.assertEqual(c['origens'][0]['chave'],'balcao')
        self.assertEqual(c['data_financeira'],HOJE)
        self.assertContains(r,'não representam saldos históricos')
        self.assertNotContains(r,'href="#cliente')

    def test_filtros_rapidos_recortam_tabela_sem_mudar_cards(self):
        for grupo,ids in [('reducao',{self.a.pk,self.b.pk}),('ausentes',{self.b.pk}),
                          ('crescimento',{self.c.pk,self.d.pk}),('atraso',{self.a.pk,self.e.pk})]:
            with self.subTest(grupo=grupo):
                r=self.get(grupo=grupo)
                self.assertEqual({c['id'] for c in r.context['carteira']['pagina']},ids)
                self.assertEqual(r.context['carteira']['totais']['compradores'],3)

    def test_nome_codigo_id_e_localidades_filtram_cards(self):
        for q in ('Ana','A-17',f'#{self.a.pk}',str(self.a.pk)):
            with self.subTest(q=q):
                c=self.get(q=q).context['carteira']
                self.assertEqual([x['id'] for x in c['pagina']],[self.a.pk])
                self.assertEqual(c['totais']['saldo'],30)
        r=self.get(cidade='Mosqueiro',bairro='Furo da Marinha')
        self.assertEqual(r.context['carteira']['total_cadastros'],4)
        self.assertEqual(r.context['carteira']['totais']['saldo'],30)
        self.assertEqual(dict(r.context['ordem_campos'])['cidade'],'Mosqueiro')
        self.assertContains(r,'name="cidade" value="Mosqueiro"')

    def test_ordenacao_e_percentual_sem_base(self):
        for ordem,primeiro in [('nome',self.a.pk),('faturamento',self.d.pk),('reducao',self.b.pk),
                               ('crescimento',self.d.pk),('diferenca',self.d.pk),('impacto',self.b.pk),('vencido',self.e.pk)]:
            self.assertEqual(self.get(ordem=ordem).context['carteira']['pagina'][0]['id'],primeiro)
        c=self.get(q=f'#{self.c.pk}').context['carteira']['pagina'][0]
        self.assertIsNone(c['variacao_percentual'])

    def test_ordens_distinguem_magnitude_de_crescimento_e_nao_duplicam_opcoes(self):
        impacto=self.get(ordem='impacto')
        crescimento=self.get(ordem='crescimento')
        antigo=self.get(ordem='diferenca')
        self.assertEqual(impacto.context['carteira']['pagina'][0]['id'],self.b.pk)
        self.assertEqual(crescimento.context['carteira']['pagina'][0]['id'],self.d.pk)
        self.assertEqual([c['id'] for c in antigo.context['carteira']['pagina']],
                         [c['id'] for c in crescimento.context['carteira']['pagina']])
        self.assertEqual(antigo.context['form']['ordem'].value(),'crescimento')
        self.assertNotContains(impacto,'option value="diferenca"')
        self.assertEqual(impacto.context['carteira']['totais'],crescimento.context['carteira']['totais'])

    def test_incomparavel_preserva_saldos_sem_inventar_ausencias(self):
        Venda.objects.filter(cliente=self.balcao,data_venda=date(2026,10,1)).delete()
        r=self.get()
        c=r.context['carteira']
        self.assertFalse(c['comparavel'])
        self.assertIsNone(c['totais']['ambos'])
        self.assertEqual(c['totais']['compradores'],3)
        self.assertEqual(c['totais']['saldo'],80)
        self.assertTrue(all(x['diferenca'] is None and x['variacao_percentual'] is None for x in c['pagina']))
        self.assertContains(r,'Comparação indisponível')

    def test_permissoes_get_e_filtros_invalidos(self):
        self.assertEqual(self.client.post(reverse('estoque:relatorios_clientes'),FILTROS).status_code,405)
        for dados in ({'ordem':'invalida'},{'grupo':'invalido'},{'cidade':'inexistente'},{'data_inicial':'erro'}):
            r=self.get(**dados)
            self.assertNotIn('carteira',r.context)
        self.client.logout()
        self.assertEqual(self.get().status_code,302)
        comum=get_user_model().objects.create_user('carteira-comum')
        self.client.force_login(comum)
        self.assertEqual(self.get().status_code,403)

    def test_paginacao_frequencia_em_lote_e_sem_escrita(self):
        Cliente.objects.bulk_create([Cliente(nome=f'Cliente extra {i}') for i in range(35)])
        d=desempenho_intervalo_localidades(date(2026,11,1),date(2026,11,30),HOJE)
        with self.assertNumQueries(3):
            locais=analisar_localidades(d,hoje=HOJE,incluir_carteira=True)
        with CaptureQueriesContext(connection) as qs:
            c=selecionar_carteira(locais,dict(ordem='nome'),pagina=1)
        self.assertEqual(len(qs),1)
        self.assertTrue(qs[0]['sql'].lstrip().upper().startswith('SELECT'))
        self.assertEqual(len(c['pagina']),25)
        self.assertTrue(c['pagina'].has_next())
        ana=next(x for x in c['pagina'] if x['id']==self.a.pk)
        self.assertEqual(ana['ultima_compra'],date(2026,11,5))
        self.assertEqual(ana['dias_observados'],2)
        r=self.get(ordem='nome',q='Cliente extra',pagina=2)
        self.assertEqual(r.context['carteira']['pagina'].number,2)
        self.assertContains(r,'q=Cliente+extra')

    @override_settings(RELATORIOS_CLIENTES_COLETIVOS_CONFIRMADOS=(999,))
    def test_outros_coletivos_ficam_separados(self):
        coletivo=Cliente.objects.create(pk=999,nome='Coletivo confirmado')
        Venda.objects.create(cliente=coletivo,data_venda=date(2026,11,5),total=100,tipo_pagamento='Pix')
        c=self.get().context['carteira']
        self.assertNotIn(999,[x['id'] for x in c['pagina']])
        self.assertEqual(c['totais']['compradores'],3)
        self.assertTrue(any(o['chave']=='outros_coletivos' for o in c['origens']))



class CarteiraBrowserTests(DadosCarteira, PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    def test_cabecalho_fixo_alinhamento_e_destaques(self):
        from tempfile import TemporaryDirectory
        from urllib.parse import urlencode
        from django.conf import settings
        from offline.browser_support import Chrome
        Cliente.objects.bulk_create([Cliente(nome=f'Cliente rolagem {i}') for i in range(30)])
        with TemporaryDirectory(prefix='carteira-cabecalho-',ignore_cleanup_errors=True) as profile:
            browser=Chrome(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',profile).start()
            try:
                tab=browser.tab();tab.call('Network.enable')
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Emulation.setDeviceMetricsOverride',dict(width=1000,height=850,deviceScaleFactor=1,mobile=False))
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:relatorios_clientes')+'?'+urlencode(FILTROS)))
                tab.wait("document.readyState==='complete' && document.querySelectorAll('tr[data-cliente-id]').length===25")
                self.assertTrue(tab.evaluate("(()=>{const t=document.querySelector('.carteira-tabela');return t.scrollHeight>t.clientHeight})()"))
                tab.evaluate("(()=>{const t=document.querySelector('.carteira-tabela');t.scrollIntoView({block:'start'});t.scrollTop=250;t.scrollLeft=100})()")
                tab.wait("(()=>{const t=document.querySelector('.carteira-tabela'),h=t.querySelector('thead th');return Math.abs(h.getBoundingClientRect().top-t.getBoundingClientRect().top)<3})()")
                self.assertTrue(tab.evaluate("(()=>{const t=document.querySelector('.carteira-tabela');return [...t.querySelectorAll('thead th')].every((h,i)=>Math.abs(h.getBoundingClientRect().left-t.querySelectorAll('tbody tr:first-child>*')[i].getBoundingClientRect().left)<1)})()"))
                self.assertTrue(tab.evaluate("(()=>{const t=document.querySelector('.carteira-tabela');return getComputedStyle(t.querySelector('thead th:nth-child(6)')).textAlign===getComputedStyle(t.querySelector('tbody tr td:nth-child(6)')).textAlign})()"))
                for cid,sinal,cor in ((self.a.pk,'negativo','rgb(153, 48, 68)'),(self.d.pk,'positivo','rgb(35, 101, 55)')):
                    estilo=tab.evaluate(f"(()=>{{const r=document.querySelector('[data-cliente-id=\"{cid}\"]');return [r.children[3],r.children[4]].map(c=>({{color:getComputedStyle(c).color,weight:getComputedStyle(c).fontWeight}}))}})()")
                    self.assertTrue(all(s['color']==cor and int(s['weight'])>=700 for s in estilo))
                self.assertEqual(tab.evaluate(f"getComputedStyle(document.querySelector('[data-cliente-id=\"{self.a.pk}\"] td:last-child')).fontWeight"),'700')
                self.assertTrue(tab.evaluate("(()=>{const c=document.querySelector('.carteira-tabela tbody tr:last-child').children[3];return !c.classList.contains('localidades-negativo')&&!c.classList.contains('localidades-positivo')})()"))
                tab.evaluate("document.querySelector('.carteira-tabela').scrollTop=99999")
                self.assertTrue(tab.evaluate("(()=>{const t=document.querySelector('.carteira-tabela');return Math.abs(t.querySelector('thead th').getBoundingClientRect().top-t.getBoundingClientRect().top)<3})()"))
                self.assertEqual(tab.evaluate("document.querySelectorAll('.carteira-indicadores > div').length"),6)
            finally:
                browser.stop()

    def test_sistema_completo_responsivo_filtros_teclado_e_retorno(self):
        from tempfile import TemporaryDirectory
        from urllib.parse import urlencode
        from django.conf import settings
        from offline.browser_support import Chrome
        caminho=reverse('estoque:relatorios_clientes')+'?'+urlencode(FILTROS)
        with TemporaryDirectory(prefix='carteira-browser-',ignore_cleanup_errors=True) as profile:
            browser=Chrome(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',profile).start()
            try:
                tab=browser.tab()
                tab.call('Network.enable')
                # Sessão fictícia criada pelo próprio teste, nunca sessão operacional.
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                for width in (1366,1024,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=1000,deviceScaleFactor=1,mobile=width<768))
                    tab.call('Page.navigate',dict(url=self.live_server_url+caminho))
                    tab.wait("document.readyState==='complete' && !!document.querySelector('.carteira-tabela tbody tr[data-cliente-id]')")
                    self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth"),width)
                    self.assertEqual(tab.evaluate("document.querySelectorAll('.carteira-tabela thead th').length"),9)
                    self.assertEqual(tab.evaluate("document.querySelectorAll('.carteira-indicadores > div').length"),6)
                    if width==1366:
                        self.assertTrue(tab.evaluate("(()=>{const f=document.querySelector('.carteira-filtros'),cs=[...f.querySelectorAll('input:not([type=hidden]),select,button')];return f.offsetHeight<95 && Math.max(...cs.map(c=>c.getBoundingClientRect().bottom))-Math.min(...cs.map(c=>c.getBoundingClientRect().bottom))<2})()"))
                        self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.carteira-filtros button')).backgroundColor"),'rgb(8, 104, 201)')
                    if width==1024:
                        self.assertTrue(tab.evaluate("document.querySelector('.carteira-filtros').offsetHeight<180"))
                    self.assertTrue(tab.evaluate("(()=>{const f=document.querySelector('.carteira-filtros').getBoundingClientRect();return [...document.querySelectorAll('.carteira-filtros input:not([type=hidden]),.carteira-filtros select,.carteira-filtros button')].every(c=>c.getBoundingClientRect().left>=f.left && c.getBoundingClientRect().right<=f.right)})()"))
                    self.assertEqual(tab.evaluate("document.querySelectorAll('.localidades-cidade, [data-carteira-bairro], .carteira-visoes').length"),0)
                    if width==1366:
                        self.assertEqual(tab.evaluate("[...document.querySelectorAll('.carteira-tabela tbody tr')].slice(0,2).map(r=>getComputedStyle(r.querySelector('th')).backgroundColor)"),
                            ['rgb(255, 255, 255)','rgb(237, 243, 250)'])
                        self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.localidades-cliente-nome')).color"),'rgb(23, 76, 131)')
                    self.assertTrue(tab.evaluate("[...document.styleSheets].some(s=>s.href&&s.href.includes('carteira-clientes.css'))"))
                    # Evidência opcional em diretório privado, fora do pacote publicado.
                    import os
                    if os.environ.get('CARTEIRA_VISUAL_OUT'):
                        import base64
                        from pathlib import Path
                        out=Path(os.environ['CARTEIRA_VISUAL_OUT'])
                        out.mkdir(parents=True,exist_ok=True)
                        (out/f'{width}-carteira.png').write_bytes(base64.b64decode(
                            tab.call('Page.captureScreenshot',dict(format='png',captureBeyondViewport=True))['data']))
                    # Toda a tabela permanece acessível pela rolagem própria.
                    self.assertTrue(tab.evaluate("(()=>{const t=document.querySelector('.carteira-tabela');t.scrollLeft=t.scrollWidth;const c=t.querySelector('thead th:last-child').getBoundingClientRect();return c.right<=t.getBoundingClientRect().right+1})()"))
                    tab.evaluate("document.querySelector('.carteira-tabela').focus()")
                    self.assertTrue(tab.evaluate("document.activeElement.classList.contains('carteira-tabela')"))
                    tab.evaluate("document.querySelector('#id_grupo').value='ausentes';document.querySelector('.carteira-ordem').requestSubmit()")
                    tab.wait("document.readyState==='complete' && new URL(location.href).searchParams.get('grupo')==='ausentes' && document.querySelectorAll('tr[data-cliente-id]').length===1")
                    self.assertEqual(tab.evaluate("Number(document.querySelector('tr[data-cliente-id]').dataset.clienteId)"),self.b.pk)
                    tab.evaluate("history.back()")
                    tab.wait("document.readyState==='complete' && !new URL(location.href).searchParams.has('grupo') && document.querySelectorAll('tr[data-cliente-id]').length===5")
                    tab.evaluate("document.querySelector('#id_q').value='A-17';document.querySelector('#id_q').focus()")
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13,text='\r'))
                    tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                    tab.wait("document.readyState==='complete' && new URL(location.href).searchParams.get('q')==='A-17' && document.querySelectorAll('tr[data-cliente-id]').length===1")
                    self.assertEqual(tab.evaluate("Number(document.querySelector('tr[data-cliente-id]').dataset.clienteId)"),self.a.pk)
                    self.assertEqual(tab.evaluate("document.querySelector('#id_data_inicial').value"),'2026-11-01')
                    tab.evaluate("document.querySelector('#id_ordem').value='vencido';document.querySelector('.carteira-ordem').requestSubmit()")
                    tab.wait("document.readyState==='complete' && new URL(location.href).searchParams.get('ordem')==='vencido'")
                    self.assertEqual(tab.evaluate("document.querySelector('#id_q').value"),'A-17')
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:relatorios_inicio')))
                tab.wait("document.readyState==='complete' && !!document.querySelector('.relatorios-card-clientes')")
                self.assertEqual(tab.evaluate("document.querySelector('.relatorios-card-clientes').getAttribute('href')"),reverse('estoque:relatorios_clientes'))
                self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.relatorios-card-clientes')).borderTopWidth"),'5px')
            finally:
                browser.stop()

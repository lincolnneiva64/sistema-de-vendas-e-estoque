from datetime import datetime, timedelta
from types import SimpleNamespace
from django.utils import timezone
import tempfile, time
from unittest.mock import patch
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque import tests_atalho_conferencia as casos
from offline.browser_support import Chrome

class AtalhoConferenciaBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    setUp = casos.AtalhoConferenciaTests.setUp
    avisos = casos.AtalhoConferenciaTests.avisos

    def test_atalho(self):
        casos.Inventario.objects.create(criado_por=self.gestor, criterio="fornecedor",
            filtro={"fornecedor_id":str(self.garcia.pk)}, titulo="Garcia Distribuidora",
            finalizada_em=casos.datetime(2026,12,11,1,tzinfo=casos.timezone.utc))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile, patch("estoque.views.obter_avisos_visitas_fornecedores", self.avisos):
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                for width in (1366,390):
                    tab=chrome.tab()
                    tab.call('Network.enable')
                    tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                        value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=970,deviceScaleFactor=1,mobile=width<700))
                    tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:vendas')))
                    tab.wait("document.querySelectorAll('.vendas-pendencias-conferencia').length===4")
                    tab.evaluate("document.getElementById('btnVendasPendencias').click()")
                    tab.wait("!document.getElementById('vendasPendenciasPainel').hidden")
                    time.sleep(.4)
                    self.assertTrue(tab.evaluate("""[...document.querySelectorAll('.vendas-pendencias-conferencia')].every(txt=>{
                       const a=txt.previousElementSibling,b=txt.nextElementSibling;
                       const r=a.getBoundingClientRect(),s=b.getBoundingClientRect();
                       return a.innerText.includes('Preparar lista') && b.tagName==='A' && !b.target &&
                       r.x===s.x && r.width===s.width && r.height===s.height && s.y>=r.bottom &&
                       getComputedStyle(a).background===getComputedStyle(b).background && s.right<=innerWidth
                    })"""))
                    tab.evaluate("document.querySelector('.vendas-pendencias-sem-compra summary').click()")
                    tab.wait("!!document.querySelector('.vendas-pendencias-sem-compra[open]')")
                    tab.evaluate("document.querySelector('.vendas-pendencias-sem-compra summary').click()")
                    tab.evaluate("document.querySelector('.vendas-pendencias-conferencia + a').click()")
                    tab.wait("document.getElementById('nova-conferencia')?.open")
                    tab.wait("document.readyState==='complete'")
                    self.assertEqual(tab.evaluate("document.querySelector('[name=criterio]').value"),'fornecedor')
                    self.assertEqual(tab.evaluate("document.querySelector('[name=fornecedor]').value"),str(self.garcia.pk))
                    self.assertEqual(casos.Inventario.objects.count(),1)
            finally:
                chrome.stop()


class CoresVisitasBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    setUp = casos.AtalhoConferenciaTests.setUp

    def avisos(self, incluir_futuros=False):
        hoje = timezone.localdate()
        return [casos._montar_aviso(SimpleNamespace(id=100+d, nome=nome),hoje+timedelta(days=d),
            SimpleNamespace(id=88,status='aberta') if self.pronta else None,False,hoje)
            for d,nome in enumerate(['Garcia Distribuidora','Bebidas Amanhã','Fornecedor Hoje','Lista preparada','Distribuidora'])
            if d in self.dias and (d>1)==incluir_futuros]

    def test_cores(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile, patch("estoque.views.obter_avisos_visitas_fornecedores", self.avisos):
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                tab=chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.addScriptToEvaluateOnNewDocument',dict(source="""
                    const agendar=window.setTimeout;
                    window.setTimeout=(fn,ms,...args)=>{
                        if(fn.name==='retirarDestaqueHoje'){window.corte=fn;window.prazo=ms; return 0}
                        return agendar(fn,ms,...args)
                    }
                """))
                def abrir(dias, largura=1366, pronta=False):
                    self.dias=dias
                    self.pronta=pronta
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=1010,deviceScaleFactor=1,mobile=largura<700))
                    tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:vendas')))
                    tab.wait("document.querySelector('#vendasAvisosSecundarios')?.getAttribute('aria-busy')==='false' && document.querySelectorAll('[data-dias-visita]').length==="+str(len(dias)))
                def aba(cor):
                    self.assertEqual(tab.evaluate("[vendasPendenciasLateral.dataset.cor||'',getComputedStyle(btnVendasPendencias).animationName]"),[cor,"none"])
                agora=timezone.make_aware(datetime.combine(timezone.localdate(),datetime.min.time()).replace(hour=17,minute=59))
                with patch('django.utils.timezone.now',return_value=agora):
                    for largura in (1366,390):
                        abrir([0,1,2,3],largura)
                        self.assertEqual(tab.evaluate("[getComputedStyle(btnVendasPendencias).animationName,getComputedStyle(btnVendasPendencias).animationDuration,getComputedStyle(btnVendasPendencias).animationIterationCount,window.prazo]"),["vendasPendenciasCicloAlerta","315s","infinite",60000])
                        tab.evaluate('btnVendasPendencias.click()')
                        self.assertEqual(tab.evaluate("""[...document.querySelectorAll('[data-dias-visita]')].map(c=>{
                           const [a,b]=c.querySelectorAll('a.vendas-pendencias-item-acao');
                           if (a.offsetWidth!==b.offsetWidth||a.offsetHeight!==b.offsetHeight||getComputedStyle(a).background!==getComputedStyle(b).background) return false;
                           return getComputedStyle(a).borderTopColor
                        })"""),['rgb(220, 38, 38)','rgb(219, 39, 119)','rgb(212, 160, 0)','rgb(18, 97, 255)'])
                        tab.evaluate('btnFecharVendasPendencias.click();window.corte()')
                        aba("amanha")
                        self.assertEqual(tab.evaluate("document.querySelector('.vendas-pendencias-badge').textContent"),'1')
                        self.assertFalse(tab.evaluate("!!document.querySelector('[data-dias-visita=\"0\"]')"))
                    abrir([1],pronta=True)
                    aba("amanha")
                    abrir([2,3])
                    aba("amarelo")
                    abrir([3,4])
                    aba("futura")
            finally:
                chrome.stop()

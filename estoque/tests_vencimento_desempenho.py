"""Repeatable return benchmark; all writes use the guarded disposable cluster."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import urlencode
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from estoque import tests_localidades_comerciais as fixtures
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque.models import ContaReceber


class RetornoVencimentoMedicoes(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    host='127.0.0.1'
    setUp=fixtures.LocalidadesComerciaisTests.setUp
    nota=fixtures.LocalidadesComerciaisTests.nota
    conta=fixtures.LocalidadesComerciaisTests.conta

    def test_medicoes(self):
        from offline.browser_support import Chrome
        sale=self.nota(self.c,11,51)
        account=self.conta(self.c,saldo=51,venda=sale,data_vencimento=None)
        self.client.force_login(self.admin)
        report=reverse('estoque:relatorios_vendas')+'?'+urlencode(fixtures.FILTROS)
        editor=reverse('estoque:conta_corrigir_vencimento',args=[account.pk])+'?'+urlencode({'cliente_id':self.c.pk,'next':report})
        results={'server_save_ms':[],'browser':[]}
        for _ in range(3):
            page=self.client.get(editor);token=page.context['form']['confirmacao'].value()
            start=perf_counter();response=self.client.post(editor,{'confirmacao':token,'data_vencimento':'2026-11-10'})
            results['server_save_ms'].append(round((perf_counter()-start)*1000,2));self.assertEqual(response.status_code,302)
            ContaReceber.objects.filter(pk=account.pk).update(data_vencimento=None)
        with TemporaryDirectory(prefix='vencimento-speed-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=chrome.tab();tab.socket.settimeout(50)
                tab.call('Network.enable');tab.call('Network.setCacheDisabled',{'cacheDisabled':True})
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.timedRequests=[];const f=window.fetch.bind(window);window.fetch=async(url,opts)=>{const start=performance.now();const r=await f(url,opts);await r.clone().arrayBuffer();timedRequests.push({url:String(url),method:opts?.method||'GET',ms:performance.now()-start});return r};"})
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                for action in ('cancel','save'):
                    for attempt in range(3):
                        tab.call('Page.navigate',{'url':'about:blank'});tab.wait("location.href==='about:blank'")
                        tab.call('Page.navigate',{'url':self.live_server_url+report})
                        tab.wait("document.readyState==='complete'&&!!document.getElementById('desempenho-localidades')")
                        tab.evaluate("document.getElementById('desempenho-localidades').open=true")
                        tab.wait("!!document.querySelector('[data-localidade-abrir]')")
                        tab.evaluate("document.querySelector('[data-localidade-abrir]').click();document.querySelector('[data-localidades-dividas-url]').open=true")
                        tab.wait("!!document.querySelector('[data-localidades-vencimento]')")
                        tab.evaluate("document.querySelector('[data-localidades-vencimento]').scrollIntoView({block:'center'});document.querySelector('[data-localidades-vencimento]').click()")
                        tab.wait("document.readyState==='complete'&&!!document.getElementById('id_data_vencimento')")
                        inline=tab.evaluate("!!document.querySelector('.localidades-vencimento-dialog')")
                        tab.evaluate('timedRequests=[];performance.clearResourceTimings()')
                        start=perf_counter()
                        if action=='save':tab.evaluate("document.getElementById('id_data_vencimento').value='2026-11-10';document.querySelector('.relatorio-vencimento button[type=submit]').click()")
                        else:tab.evaluate("document.querySelector('[data-vencimento-cancelar]').click()")
                        tab.wait("!document.querySelector('.localidades-vencimento-dialog')&&!document.getElementById('id_data_vencimento')&&!!document.querySelector('[data-localidades-vencimento]')&&!document.querySelector('[data-localidades-corpo]').hasAttribute('aria-busy')",timeout=40)
                        elapsed=round((perf_counter()-start)*1000,2)
                        metrics=tab.evaluate("(()=>{const n=performance.getEntriesByType('navigation')[0];return {redirect_ms:n.redirectEnd-n.redirectStart,report_load_ms:n.responseEnd-n.fetchStart,restoration_ms:performance.now()-n.responseEnd,resources:performance.getEntriesByType('resource').filter(x=>x.name.includes('secao=localidades')).map(x=>({url:new URL(x.name).searchParams.get('secao'),ms:x.duration,server:x.serverTiming.map(s=>({name:s.name,ms:s.duration}))}))}})()")
                        if inline:
                            requests=tab.evaluate('timedRequests')
                            metrics.update(redirect_ms=0,report_load_ms=0,requests=requests,
                                restoration_ms=round(elapsed-sum(r['ms'] for r in requests if r['method']=='POST'),2))
                        results['browser'].append({'action':action,'attempt':attempt,'total_ms':elapsed,**metrics})
                        ContaReceber.objects.filter(pk=account.pk).update(data_vencimento=None)
            finally:chrome.stop()
        output=Path(settings.BASE_DIR)/'artifacts/vencimento-refino-20261130'
        output.mkdir(parents=True, exist_ok=True)
        target=output/('depois-isolado.json' if (output/'antes-isolado.json').exists() else 'antes-isolado.json')
        target.write_text(json.dumps(results,indent=2),encoding='utf-8')

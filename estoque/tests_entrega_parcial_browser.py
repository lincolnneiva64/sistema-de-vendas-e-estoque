import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.conf import settings
from django.urls import reverse
from estoque import models as m, views
from estoque.tests_pendencias_entrega_500 import PendenciasEntregaFixtures
from estoque import tests_pendencias_operacionais as anterior
from offline import tests_checklists_rua as rua
from offline.browser_support import Chrome


class QuantidadeOnlineBrowserTests(PendenciasEntregaFixtures, StaticLiveServerTestCase):
    navegador=anterior.PendenciasOperacionaisBrowserTests.navegador
    navegar=anterior.PendenciasOperacionaisBrowserTests.navegar

    def test_controle_parcial_confirmacao_e_rodape_desktop_mobile(self):
        b,c=self.criar(dias=2)
        c.item_venda.quantidade=4;c.item_venda.unidade='PCT';c.item_venda.valor_total=40;c.item_venda.save()
        with TemporaryDirectory(prefix='parcial-online-',ignore_cleanup_errors=True) as profile:
            chrome,tab=self.navegador(profile)
            try:
                self.navegar(tab,f'/entregas/{b.rota_id}/checklist/','#checklistForm')
                prefix=f'#bloco-{b.pk}-entrega '
                tab.call('Emulation.setDeviceMetricsOverride',dict(width=1366,height=950,deviceScaleFactor=1,mobile=False))
                tab.evaluate('window.confirm=()=>true;document.querySelector('+json.dumps(prefix+'[data-edit-block]')+').click();true')
                for width in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=950,deviceScaleFactor=1,mobile=width<500))
                    tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-abrir]')+').click();true')
                    self.assertEqual(tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-digitada]')+').value'),'4.000',
                        tab.evaluate('({width:innerWidth,helper:typeof window.ChecklistQuantidades,locked:document.querySelector('+json.dumps(prefix.strip())+').className,button:document.querySelector('+json.dumps(prefix+'[data-quantidade-abrir]')+').disabled,modal:document.querySelector("[data-reabrir-confirmar]")?.closest("[hidden]")?.outerHTML?.slice(0,200)})'))
                    tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-digitada]')+').value="3";document.querySelector('+json.dumps(prefix+'[data-quantidade-confirmar]')+').click();true')
                    self.assertTrue(tab.evaluate('document.querySelector('+json.dumps(prefix+'.check-row')+').classList.contains("is-parcial")'))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    path=Path('artifacts/entrega-parcial-20261211');path.mkdir(parents=True,exist_ok=True)
                    (path/f'{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png',captureBeyondViewport=True))['data']))
                    # Reabrir inicia com a quantidade já confirmada, sem perder a marcação.
                    if width!=320:tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-valor]')+').value="";true')
                tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-abrir]')+').click();document.querySelector('+json.dumps(prefix+'[data-quantidade-digitada]')+').value="5";document.querySelector('+json.dumps(prefix+'[data-save-button]')+').click();true')
                self.assertIn('entre zero',tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-erro]')+').textContent'))
                self.assertIsNone(views.listar_pendencias_entrega()[0]['quantidade_entregue'])
                tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-digitada]')+').value="3";document.querySelector('+json.dumps(prefix+'[data-save-button]')+').click();true')
                tab.wait('!!document.querySelector("[data-revisao-faltas]:not([hidden])")')
                tab.evaluate('window.fetchParcialOriginal=window.fetch;window.fetch=async()=>{throw Error("Falha ficticia de comunicacao");};document.querySelector("[data-revisao-faltas] button[type=submit]").click();true')
                tab.wait('document.querySelector('+json.dumps(prefix+'[data-save-feedback]')+').textContent.includes("Falha ficticia")')
                self.assertEqual(tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-valor]')+').value'),'3')
                self.assertIsNone(views.listar_pendencias_entrega()[0]['quantidade_entregue'])
                tab.evaluate('window.fetch=window.fetchParcialOriginal;true')
                tab.evaluate('document.querySelector("[data-revisao-faltas] button[type=submit]").click();true')
                try:tab.wait('document.readyState==="complete" && !document.querySelector("[data-revisao-faltas]") && document.querySelector('+json.dumps(prefix+'[data-quantidade-valor]')+').disabled')
                except AssertionError:
                    self.fail(str(tab.evaluate('({url:location.href,text:document.body.innerText.slice(-2200),form:document.querySelector("#checklistForm")?.dataset,invalid:[...document.querySelectorAll(":invalid")].map(i=>({name:i.name,value:i.value})),ack:document.querySelector('+json.dumps(prefix.strip())+')?.dataset})')))
                self.assertEqual(views.listar_pendencias_entrega()[0]['quantidade_entregue'],3)
                self.navegar(tab,reverse('estoque:entrega_rota_checklist_cliente',kwargs=dict(rota_id=b.rota_id,venda_id=b.venda_id)),'[data-parciais-cliente]')
                self.assertFalse(tab.evaluate('document.querySelector("[data-parciais-cliente]").hidden'))
                self.assertIn('3/4',tab.evaluate('document.querySelector("[data-quantidade-cliente]").textContent').replace(',000','').replace('.000',''))
            finally:chrome.stop()


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
    MIDDLEWARE=[*settings.MIDDLEWARE,'offline.tests_modo_rua.CapturarPedidosRua'])
class QuantidadeRuaBrowserTests(rua.prev.Fixtures, StaticLiveServerTestCase):
    open=rua.prev.ModoRuaBrowserTests.open
    loaded=rua.prev.ModoRuaBrowserTests.loaded
    navegar=rua.prev.ModoRuaIntegracaoBrowserTests.navegar
    save_phase=rua.ChecklistsRuaBrowserTests.save_phase

    def test_parcial_sem_rede_reabre_e_descarrega_uma_vez(self):
        from offline.rua_descarga import processar
        from offline.services import COMMAND_KEYS
        item=self.notas[0].itens.first();item.quantidade=4;item.valor_total=32;item.save()
        with TemporaryDirectory(prefix='parcial-rua-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(rua.prev.CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab)
                path=f'/entregas/{self.rota.pk}/checklist/'
                self.navegar(tab,path)
                for target in [tab,chrome.worker(self.live_server_url+'/service-worker.js')]:
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
                prefix=f'#bloco-{self.entrega.pk}-entrega '
                tab.evaluate('document.querySelector('+json.dumps(prefix+'[data-quantidade-abrir]')+').click();document.querySelector('+json.dumps(prefix+'[data-quantidade-digitada]')+').value="3";document.querySelector('+json.dumps(prefix+'[data-quantidade-confirmar]')+').click();true')
                self.save_phase(tab,'entrega')
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='conferencia_entrega_registrada').count(),0)
                self.navegar(tab,path)
                tab.wait('document.querySelector("[data-quantidade-valor]").value==="3"')
                op=tab.evaluate('(async()=>{const s=await import("/static/offline/rua-store.js");return (await (await s.repository()).all("operations")).find(o=>o.type==="modo_rua.checklist_entrega")})()')
                self.assertEqual(op['payload']['itens'][0]['quantidade_entregue'],'3')
                cmd={k:op[k] for k in COMMAND_KEYS}
                resposta,status=processar(cmd,self.user)
                self.assertEqual(status,200,resposta)
                self.assertEqual(processar(cmd,self.user),(resposta,status))
                p=next(p for p in views.listar_pendencias_entrega() if p['venda'].pk==item.venda_id)
                self.assertEqual(p['quantidade_entregue'],3);self.assertEqual(p['quantidade_faltante'],1)
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='conferencia_entrega_registrada').count(),1)
            finally:chrome.stop()

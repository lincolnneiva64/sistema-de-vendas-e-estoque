"""Rodapé e observações: somente fixtures e Chrome sem rede/servidor paralelo."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.template.loader import get_template
from django.test import TestCase, override_settings

from offline.browser_support import Chrome
from offline.test_checklist_history import DeliverySyncedHistoryTests


class ChecklistRodapeTests(TestCase):
    setUp=DeliverySyncedHistoryTests.setUp
    event=DeliverySyncedHistoryTests.event

    def test_aviso_restrito_a_pagina_online_e_outros_checklists_preservados(self):
        template=get_template('locacoes/includes/offline_checklist.html')
        comum=dict(offline_suspended=True,offline_indicator_present=True)
        online=template.render(dict(comum,modo_rua_entrega=True,rua_shell=False))
        self.assertIn('id="checklist-online-only" hidden',online)
        self.assertNotIn('Modo offline suspenso.',online)
        rua=template.render(dict(comum,modo_rua_entrega=True,rua_shell=True))
        self.assertNotIn('checklist-online-only',rua)
        self.assertNotIn('ainda não estão habilitadas',rua)
        outro=template.render(comum)
        self.assertIn('Modo offline suspenso.',outro)

    @override_settings(OFFLINE_SUSPENDED=True)
    def test_piloto_suspenso_sem_campos_mortos_historico_preservado(self):
        self.event('Portão lateral — observação preservada')
        response=self.client.get(self.url)
        self.assertContains(response,'Portão lateral — observação preservada')
        self.assertNotContains(response,'data-checklist-task=')
        self.assertNotContains(response,'Observações adicionais offline')
        self.assertNotContains(response,'Modo offline suspenso.')

    def test_navegador_historico_no_cliente_textos_menores_e_aviso_condicional(self):
        chrome_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not Path(chrome_path).is_file():self.skipTest('Chrome indisponível')
        self.event('Portão lateral: observação preservada')
        with override_settings(OFFLINE_SUSPENDED=True):html=self.client.get(self.url).content.decode()
        html=re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S)
        dom=(Path(settings.BASE_DIR)/'static/offline/rua-checklists-dom.js').read_text(encoding='utf-8')
        online=re.sub(r'^import .*?;\s*','',(Path(settings.BASE_DIR)/'static/offline/online-only.js').read_text(encoding='utf-8'),flags=re.M)
        config=dict(blocos=[dict(id=self.item.pk,itens=[],observacoes=dict(entrega='Observação local preservada',carregamento='Carregar com cuidado'),entrega_conferida=False,carregamento_conferido=False)])
        with TemporaryDirectory(prefix='checklist-rodape-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(chrome_path,profile).start()
            try:
                tab=chrome.tab();tab.call('Network.enable');tab.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
                frame=tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                self.assertEqual(tab.evaluate('document.querySelector("[data-synced-history]").closest(".check-stop").id'),f'bloco-{self.item.pk}-entrega')
                tab.evaluate("const cfg=document.createElement('script');cfg.id='rua-checklist';cfg.type='application/json';cfg.textContent="+json.dumps(json.dumps(config))+";document.body.append(cfg);")
                tab.evaluate(dom);tab.evaluate('prepararChecklistRua()')
                self.assertEqual(tab.evaluate("document.querySelector('[name=observacao_"+str(self.item.pk)+"_entrega]').value"),'Observação local preservada')
                for largura in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<500})
                    self.assertLessEqual(tab.evaluate('parseFloat(getComputedStyle(document.querySelector(".check-client-notes-label")).fontSize)'),16)
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                tab.evaluate("window.fetch=async()=>({ok:true,json:async()=>({ok:true,environment:document.getElementById('offline-global').dataset.environment,protocol_version:1})});")
                tab.evaluate('(async()=>{const setInterval=()=>0;'+online+';await probe();window.testConexaoChecklist=showConnection;return true;})()')
                self.assertTrue(tab.evaluate("document.getElementById('checklist-online-only').hidden"))
                tab.evaluate('testConexaoChecklist(false)')
                self.assertFalse(tab.evaluate("document.getElementById('checklist-online-only').hidden"))
                tab.evaluate('testConexaoChecklist(true)')
                self.assertTrue(tab.evaluate("document.getElementById('checklist-online-only').hidden"))
            finally:chrome.stop()

    def test_observacao_legada_integrada_sem_form_aninhado_e_sem_confirmar_entrega(self):
        chrome_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not Path(chrome_path).is_file():self.skipTest('Chrome indisponível')
        with override_settings(OFFLINE_SUSPENDED=False):html=self.client.get(self.url).content.decode()
        html=re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S)
        codigo=re.sub(r'^import .*?;\s*','',(Path(settings.BASE_DIR)/'static/offline/checklist.js').read_text(encoding='utf-8'),flags=re.M)
        with TemporaryDirectory(prefix='checklist-nota-legada-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(chrome_path,profile).start()
            try:
                tab=chrome.tab();tab.call('Network.enable');tab.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
                frame=tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                tab.evaluate('document.body.dataset.localChecklist="true";window.notasSalvas=[];window.enviosChecklist=0;document.getElementById("checklistForm").addEventListener("submit",e=>{e.preventDefault();enviosChecklist++;});')
                fixture='''const setInterval=()=>0; const openDB=async()=>({});
                const indicador=document.getElementById('offline-global');
                const snapshotFixture={actor:{id:indicador.dataset.actor},environment_id:indicador.dataset.environment,tasks:[{id:'''+json.dumps(str(self.item.pk))+''',kind:'entrega_venda'}]};
                class Repository {async get(){return {snapshot:snapshotFixture};} async all(){return [];} async create(s,t,text){notasSalvas.push({id:t.id,text});}}
                const operationTimes=()=>document.createElement('span');'''
                tab.evaluate('(async()=>{'+fixture+codigo+';return true;})()')
                self.assertEqual(tab.evaluate('document.querySelectorAll("form form").length'),0)
                self.assertEqual(tab.evaluate('document.querySelector("[data-local-note]").closest(".check-stop").id'),f'bloco-{self.item.pk}-entrega')
                self.assertFalse(tab.evaluate('document.querySelector("[data-local-note] textarea").disabled'))
                self.assertFalse(tab.evaluate('document.querySelector("[data-local-note] textarea").required'))
                tab.evaluate('document.querySelector("[data-local-note] textarea").value="Preservar observação";document.querySelector("[data-local-note] button").click();')
                tab.wait('notasSalvas.length===1')
                self.assertEqual(tab.evaluate('notasSalvas[0].text'),'Preservar observação')
                self.assertEqual(tab.evaluate('enviosChecklist'),0)
            finally:chrome.stop()

"""Interação real no navegador, com servidor e banco exclusivamente descartáveis."""
import base64,json
from pathlib import Path
from .tests_associacoes_salvamento_browser import SalvamentoCentralBrowserTests
from .models import RevisaoAssociacaoComercial as R
from .services import revisoes_comerciais as rev


class RevisoesBrowserTests(SalvamentoCentralBrowserTests):
    def test_revisoes_desktop_mobile_sem_alteracao_parcial_e_persistencia(self):
        rev.disponivel.cache_clear()
        tab=self.navegador()
        for largura in (1366,390,320):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
            grupo=self.abrir(tab,'apoio')
            if largura==1366:
                self.assertEqual(tab.evaluate(grupo+".querySelector('.estado-revisao').textContent"),'A revisar')
                self.assertEqual(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').textContent"),'Marcar como revisado')
                self.assertFalse(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').disabled"))
                self.salvar_no_navegador(tab,grupo)
            grupo=self.abrir(tab,'apoio')
            self.assertEqual(tab.evaluate(grupo+".querySelector('.estado-revisao').textContent"),'✓ Revisado')
            parent='document.querySelector(\'[data-chave="cat-'+str(self.desc.pk)+'"]\')'
            self.assertEqual(tab.evaluate(parent+".querySelector(':scope>summary .estado-revisao').textContent"),'A revisar')
            self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
            # Salvamento parcial seguido de nenhum marcado, sem perder status/foco.
            for ids in ([514,509],[]):
                grupo=self.abrir(tab,'apoio');self.marcar(tab,grupo,ids);self.salvar_no_navegador(tab,grupo)
                grupo=self.conferir(tab,'apoio',ids,recarregar=True)
                self.assertEqual(tab.evaluate(grupo+".querySelector('.estado-revisao').textContent"),'✓ Revisado')
                self.assertTrue(tab.evaluate(grupo+'.open'))
            pasta=Path('artifacts/revisoes-comerciais-20261206');pasta.mkdir(exist_ok=True,parents=True)
            tab.evaluate(grupo+".querySelector(':scope>summary').scrollIntoView({block:'start'})")
            self.assertEqual(tab.evaluate("getComputedStyle("+grupo+".querySelector('.estado-revisao')).backgroundColor"),'rgb(220, 252, 231)')
            clip=tab.evaluate("(()=>{const r="+grupo+".getBoundingClientRect();return {x:Math.max(0,r.left+scrollX),y:r.top+scrollY,width:r.width,height:Math.min(650,r.height),scale:1};})()")
            (pasta/f'revisao-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':True,'clip':clip})['data']))
        self.assertEqual(R.objects.filter(segmento=self.bar,categoria=self.desc,familia='apoio').count(),1)

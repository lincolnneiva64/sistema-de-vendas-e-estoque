"""Fluxo real de navegador, sem gravações no Neon."""
import base64,json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from offline.browser_support import Chrome
from .tests_associacoes_salvamento_browser import SalvamentoCentralBrowserTests
from .models import RevisaoAssociacaoComercial as R,ContextoAssociacoesUsuario as Contexto
from .services import contexto_associacoes as ctx,revisoes_comerciais as rev,associacoes_comerciais as svc


class ContinuidadeBrowserTests(SalvamentoCentralBrowserTests):
    def setUp(self):
        super().setUp();ctx.disponivel.cache_clear();rev.disponivel.cache_clear()

    def ready(self,tab,segmento=None):
        tab.wait("document.readyState==='complete'&&document.getElementById('gruposComerciais')?.dataset.navegacaoPronta==='1'"+
            ("&&document.getElementById('gruposComerciais').dataset.segmento==="+json.dumps(str(segmento)) if segmento else ''),timeout=30)
        tab.wait("document.getElementById('gruposComerciais').dataset.contextoPendente!=='1'",timeout=15)

    def observar_quick(self,tab,falhar=False,demora=300):
        tab.evaluate("(()=>{window.fetchContinuidadeBase ||= window.fetch;const original=window.fetchContinuidadeBase;window.fetch=async(...args)=>{if(args[1]?.method==='POST'&&args[1].body?.get('operacao')==='vinculos'){sessionStorage.setItem('quick-recibo',args[1].body.get('recibo_vinculos'));sessionStorage.setItem('quick-posts',String(Number(sessionStorage.getItem('quick-posts')||0)+1));await new Promise(r=>setTimeout(r,"+str(demora)+"));"+
            ("throw TypeError('falha simulada');" if falhar else '')+
            "}else if(String(args[0]).includes('fragmento'))sessionStorage.setItem('quick-gets',String(Number(sessionStorage.getItem('quick-gets')||0)+1));return original(...args);};})()")

    def rapido(self,tab,familia):
        self.ready(tab)
        grupo='document.querySelector('+json.dumps(self.selecionar(familia))+')'
        self.observar_quick(tab)
        tab.evaluate(grupo+".querySelector(':scope>summary [data-revisar-grupo]').click()")
        self.assertEqual(tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').textContent"),'Salvando alterações...')
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').disabled"))
        tab.wait("document.getElementById('gruposComerciais')?.dataset.recibo===sessionStorage.getItem('quick-recibo')",timeout=30)
        self.ready(tab)
        return grupo

    def test_familias_cabecalho_rapido_progresso_foco_e_categoria_completa(self):
        tab=self.navegador();self.ready(tab)
        antes=svc.estado(self.bar.pk)
        for largura in (1366,390,320):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
            if largura!=1366:
                R.objects.all().delete();tab.call('Page.navigate',{'url':self.url_pagina});self.ready(tab)
            cat='document.querySelector(\'[data-chave="cat-'+str(self.desc.pk)+'"]\')'
            tab.evaluate(cat+'.open=true')
            for i,(familia,seguinte) in enumerate((('apoio','potes'),('potes','revisar'),('revisar',None)),1):
                grupo=self.rapido(tab,familia)
                self.assertFalse(tab.evaluate(grupo+'.open'))
                self.assertEqual(tab.evaluate(grupo+".dataset.revisado"),'1')
                self.assertEqual(tab.evaluate("getComputedStyle("+grupo+").backgroundColor"),'rgb(240, 253, 244)')
                self.assertEqual(tab.evaluate(cat+".querySelector('.progresso-familias').textContent"),str(i)+' de 3 famílias revisadas')
                self.assertTrue(tab.evaluate(grupo+".querySelector('.estado-revisao').classList.contains('revisao-pulsando')"))
                if seguinte:
                    prox='document.querySelector('+json.dumps(self.selecionar(seguinte))+')'
                    self.assertTrue(tab.evaluate(cat+'.open'));self.assertFalse(tab.evaluate(prox+'.open'))
                    self.assertTrue(tab.evaluate('document.activeElement==='+prox+".querySelector(':scope>summary')"))
                else:
                    self.assertFalse(tab.evaluate(cat+'.open'));self.assertEqual(tab.evaluate(cat+'.dataset.revisado'),'1')
                    bebida='document.querySelector(\'[data-chave="cat-'+str(self.beb.pk)+'"]\')'
                    self.assertTrue(tab.evaluate('document.activeElement==='+bebida+".querySelector(':scope>summary')"));self.assertFalse(tab.evaluate(bebida+'.open'))
                if i==1:
                    pasta=Path('artifacts/continuidade-revisoes-20261207');pasta.mkdir(parents=True,exist_ok=True)
                    clip=tab.evaluate("(()=>{let r="+cat+".getBoundingClientRect();return{x:r.left+scrollX,y:r.top+scrollY,width:r.width,height:r.height,scale:1};})()")
                    (pasta/f'familias-progresso-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png','clip':clip,'captureBeyondViewport':True})['data']))
            self.assertEqual(svc.estado(self.bar.pk),antes)
            self.assertEqual(int(tab.evaluate("sessionStorage.getItem('quick-gets')||0")),0)
            self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
            pasta=Path('artifacts/continuidade-revisoes-20261207');pasta.mkdir(parents=True,exist_ok=True)
            clip=tab.evaluate("(()=>{let r="+cat+".getBoundingClientRect();return{x:r.left+scrollX,y:r.top+scrollY,width:r.width,height:r.height,scale:1};})()")
            (pasta/f'categoria-concluida-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png','clip':clip,'captureBeyondViewport':True})['data']))
        tab.wait("!document.querySelector('.revisao-pulsando')",timeout=5)
        self.assertEqual(R.objects.filter(segmento=self.bar,categoria=self.desc).count(),4)

    def test_falha_quick_nao_fecha_nao_confirma_e_permite_tentar_novamente(self):
        tab=self.navegador();self.ready(tab)
        grupo='document.querySelector('+json.dumps(self.selecionar('apoio'))+')'
        self.observar_quick(tab,falhar=True)
        tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').click()")
        tab.wait(grupo+".querySelector('.erro-salvamento')!==null",timeout=15)
        self.assertFalse(R.objects.exists());self.assertEqual(tab.evaluate(grupo+'.dataset.revisado'),'0')
        self.assertTrue(tab.evaluate(grupo+".querySelector('.erro-salvamento').getBoundingClientRect().height>0"))
        self.assertFalse(tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').disabled"))
        self.assertFalse(tab.evaluate("!!document.querySelector('.revisao-pulsando')"))
        self.rapido(tab,'apoio');self.assertEqual(R.objects.filter(familia='apoio').count(),1)

    def novo_browser(self,perfil,cliente=None,url=None):
        chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start();self.addCleanup(chrome.stop)
        tab=chrome.tab();tab.call('Network.setCacheDisabled',{'cacheDisabled':True})
        cliente=cliente or self.client
        tab.call('Network.setCookie',{'name':'sessionid','value':cliente.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':url or self.live_server_url+self.url});self.ready(tab)
        return chrome,tab

    def test_reabrir_nova_sessao_e_outro_computador_retoma_segmento_do_usuario(self):
        with TemporaryDirectory(prefix='retomada-usuario-',ignore_cleanup_errors=True) as perfil:
            chrome,tab=self.novo_browser(perfil,url=self.live_server_url+self.url+'?segmento='+str(self.sorv.pk))
            tab.wait("document.getElementById('gruposComerciais').dataset.contextoSalvo?.startsWith('"+str(self.sorv.pk)+":')",timeout=15)
            grupo=Contexto.objects.get(usuario=self.user).grupo
            chrome.stop();novo=Client();novo.force_login(self.user)
            chrome,tab=self.novo_browser(perfil,cliente=novo,url=self.live_server_url+self.url+'?segmento='+str(self.sorv.pk)+'&retorno=produtos');self.ready(tab,self.sorv.pk)
            self.assertTrue(tab.evaluate('document.activeElement===document.querySelector(\'[data-chave="'+grupo+'"]>summary\')'))
            chrome.stop()
        with TemporaryDirectory(prefix='outro-computador-',ignore_cleanup_errors=True) as perfil:
            chrome,tab=self.novo_browser(perfil,cliente=novo);self.ready(tab,self.sorv.pk);chrome.stop()
        self.assertFalse(R.objects.exists())

    def test_sem_0144_reabertura_no_mesmo_navegador_usa_memoria_por_usuario(self):
        with patch.object(ctx,'disponivel',return_value=False),TemporaryDirectory(prefix='retomada-local-',ignore_cleanup_errors=True) as perfil:
            chrome,tab=self.novo_browser(perfil,url=self.live_server_url+self.url+'?segmento='+str(self.sorv.pk))
            tab.wait("JSON.parse(localStorage.getItem('associacoes-retomada-u"+str(self.user.pk)+"')||'{}').segmento==='"+str(self.sorv.pk)+"'",timeout=10)
            chrome.stop();novo=Client();novo.force_login(self.user)
            chrome,tab=self.novo_browser(perfil,cliente=novo);self.ready(tab,self.sorv.pk);chrome.stop()
        self.assertFalse(Contexto.objects.exists());self.assertFalse(R.objects.exists())

    def test_primeiro_uso_da_persistencia_compartilhada_aproveita_contexto_local_do_proprio_usuario(self):
        with TemporaryDirectory(prefix='retomada-ativacao-',ignore_cleanup_errors=True) as perfil:
            with patch.object(ctx,'disponivel',return_value=False):
                chrome,tab=self.novo_browser(perfil,url=self.live_server_url+self.url+'?segmento='+str(self.sorv.pk))
                tab.wait("JSON.parse(localStorage.getItem('associacoes-retomada-u"+str(self.user.pk)+"')||'{}').segmento==='"+str(self.sorv.pk)+"'",timeout=10)
                chrome.stop()
            self.assertFalse(Contexto.objects.exists())
            chrome,tab=self.novo_browser(perfil);self.ready(tab,self.sorv.pk)
            tab.wait("document.getElementById('gruposComerciais').dataset.contextoPendente!=='1'",timeout=15)
            self.assertEqual(Contexto.objects.get(usuario=self.user).segmento,self.sorv);chrome.stop()
        self.assertFalse(R.objects.exists())

    def test_pendencias_impedem_atalho_e_navegacao_manual_durante_gravacao_e_respeitada(self):
        tab=self.navegador();grupo=self.abrir(tab,'apoio')
        tab.evaluate(grupo+".querySelector('.vinculo-produto').click()")
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').disabled"))
        self.assertFalse(R.objects.exists())
        tab.evaluate(grupo+".querySelector('[data-cancelar-vinculos]').click()")
        outro=self.abrir(tab,'potes')
        self.observar_quick(tab,demora=700)
        tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').click();"+outro+".querySelector('.produto-familia').scrollIntoView({block:'start',behavior:'instant'});window.dispatchEvent(new WheelEvent('wheel',{deltaY:100}));")
        top=tab.evaluate(outro+".querySelector('.produto-familia').getBoundingClientRect().top")
        tab.wait("document.getElementById('gruposComerciais')?.dataset.recibo===sessionStorage.getItem('quick-recibo')",timeout=30);self.ready(tab)
        tab.wait(outro+".dataset.loaded==='1'&&"+outro+".dataset.loading==='0'",timeout=15)
        self.assertEqual(R.objects.filter(familia='apoio').count(),1)
        self.assertFalse(tab.evaluate("!!document.querySelector('.revisao-proximo')"))
        self.assertTrue(tab.evaluate(outro+'.open'))
        self.assertLess(abs(tab.evaluate(outro+".querySelector('.produto-familia').getBoundingClientRect().top")-top),45)

    def test_salvar_vinculos_fecha_somente_a_familia_e_avanca_sem_abrir_a_proxima(self):
        tab=self.navegador();grupo=self.abrir(tab,'apoio')
        self.marcar(tab,grupo,[514,509]);self.observar_quick(tab)
        tab.evaluate(grupo+".querySelector('.grupo-produtos-form').requestSubmit()")
        tab.wait("document.getElementById('gruposComerciais')?.dataset.recibo===sessionStorage.getItem('quick-recibo')",timeout=30);self.ready(tab)
        self.assertFalse(tab.evaluate(grupo+'.open'));self.assertEqual(tab.evaluate(grupo+'.dataset.revisado'),'1')
        proximo='document.querySelector('+json.dumps(self.selecionar('potes'))+')'
        self.assertFalse(tab.evaluate(proximo+'.open'));self.assertTrue(tab.evaluate('document.activeElement==='+proximo+".querySelector(':scope>summary')"))
        self.assertEqual(set(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[p.pk for p in self.apoio]).values_list('pk',flat=True)),{514,509})
        self.assertEqual(R.objects.count(),1)

    def test_rascunhos_do_navegador_isolados_entre_usuarios_e_preservados_ao_voltar(self):
        from django.contrib.auth import get_user_model
        tab=self.navegador();grupo=self.abrir(tab,'apoio');antes=svc.estado(self.bar.pk)
        tab.evaluate(grupo+".querySelector('.vinculo-produto[value=\"514\"]').click()")
        self.assertTrue(tab.evaluate(grupo+".querySelector('.vinculo-produto[value=\"514\"]').checked"))
        outro=get_user_model().objects.create_superuser('outro-browser');cliente=Client();cliente.force_login(outro)
        tab.call('Network.setCookie',{'name':'sessionid','value':cliente.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':self.url_pagina});self.ready(tab)
        grupo=self.abrir(tab,'apoio')
        self.assertFalse(tab.evaluate(grupo+".querySelector('.vinculo-produto[value=\"514\"]').checked"))
        self.assertIn('0 alterações pendentes',tab.evaluate(grupo+".querySelector('.grupo-selecionados').textContent"))
        Contexto.objects.filter(usuario=self.user).update(segmento=self.sorv)
        tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':self.url_pagina});self.ready(tab)
        grupo=self.abrir(tab,'apoio')
        self.assertTrue(tab.evaluate(grupo+".querySelector('.vinculo-produto[value=\"514\"]').checked"))
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-revisar-grupo]').disabled"))
        self.assertEqual(Contexto.objects.get(usuario=self.user).segmento,self.bar)
        self.assertEqual(svc.estado(self.bar.pk),antes);self.assertFalse(R.objects.exists())

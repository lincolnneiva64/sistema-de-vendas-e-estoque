"""Interações HTTP reais; servidor temporário e PostgreSQL exclusivamente descartáveis."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.admin.models import LogEntry
from django.db import connection
from offline.browser_support import Chrome
from .tests_associacoes_comerciais import Base,produto
from .models import ExcecaoProdutoSegmento as E
from .services import associacoes_comerciais as svc


class SalvamentoCentralBrowserTests(Base,StaticLiveServerTestCase):
    reset_sequences=True

    def setUp(self):
        super().setUp()
        self.assertEqual(connection.vendor,'postgresql')
        self.assertEqual(connection.settings_dict['USER'],'inventario_fixture')
        self.apoio=[produto(nome,categoria=self.desc.nome,pk=pk) for pk,nome in (
            (514,'Fio Paltico Rolo Peq'),(509,'Fio Plastico Rolo'),(526,'Canudo teste'),
            (442,'Espeto teste'),(510,'Fita teste'),(883,'Papel teste'))]
        self.potes=[produto('Pote teste %d'%i,categoria=self.desc.nome,pk=pk)
                    for i,pk in enumerate((512,513,520,532,525,528))]
        self.salvar(afinidades={self.desc.pk:'principal',self.beb.pk:'complementar'})
        self.salvar(produto_ids=[p.pk for p in self.apoio],acao='excluir')
        self.key='associacoes-grupos-u'+str(self.user.pk)+'-'+str(self.bar.pk)
        self.url_pagina=self.live_server_url+self.url+'?segmento='+str(self.bar.pk)

    def selecionar(self,familia):return '[data-chave="familia-%s-%s"]'%(self.desc.pk,familia)

    def abrir(self,tab,familia):
        sel=json.dumps(self.selecionar(familia))
        tab.wait("document.readyState==='complete'&&document.getElementById('gruposComerciais')?.dataset.navegacaoPronta==='1'",timeout=30)
        tab.evaluate("(()=>{let d=document.querySelector("+sel+");while(d){if(d.tagName==='DETAILS')d.open=true;d=d.parentElement;}})()")
        tab.wait("!!document.querySelector("+sel+"+' .vinculo-produto')",timeout=30)
        return 'document.querySelector('+sel+')'

    def observar(self,tab,*,falhar=False):
        tab.evaluate("(()=>{window.fetchTesteBase ||= window.fetch;const original=window.fetchTesteBase;window.fetch=async(...args)=>{if(args[1]?.method==='POST'&&args[1].body?.get('operacao')==='vinculos'){sessionStorage.setItem('teste-posts',String(Number(sessionStorage.getItem('teste-posts')||0)+1));sessionStorage.setItem('teste-recibo',args[1].body.get('recibo_vinculos'));await new Promise(r=>setTimeout(r,400));"+
            ("throw TypeError('falha de rede simulada');" if falhar else '')+
            "const response=await original(...args);sessionStorage.setItem('teste-http',String(response.status));return response;}return original(...args);};})()")

    def marcar(self,tab,grupo,ids):
        tab.evaluate("(()=>{const ids=new Set("+json.dumps([str(pk) for pk in ids])+");"+
            grupo+".querySelectorAll('.vinculo-produto').forEach(c=>{if(c.checked!==ids.has(c.value))c.click();});})()")

    def salvar_no_navegador(self,tab,grupo):
        antes=int(tab.evaluate("sessionStorage.getItem('teste-posts')||'0'"))
        self.observar(tab)
        tab.evaluate(grupo+".querySelector('.grupo-produtos-form').requestSubmit()")
        self.assertEqual(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').textContent"),'Salvando alterações...')
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').disabled"))
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').classList.contains('salvando')"))
        # Segundo submit programático deve ser bloqueado também.
        tab.evaluate(grupo+".querySelector('.grupo-produtos-form').requestSubmit()")
        tab.wait("Number(sessionStorage.getItem('teste-posts'))>"+str(antes)+"&&document.readyState==='complete'&&!!document.getElementById('confirmacaoAssociacoes')&&document.getElementById('gruposComerciais')?.dataset.recibo===sessionStorage.getItem('teste-recibo')",timeout=40)
        # A navegação pode concluir antes de carregar os grupos sob demanda.
        tab.wait("!!document.getElementById('gruposComerciais')&&document.getElementById('gruposComerciais').dataset.versaoSalva===document.getElementById('gruposComerciais').dataset.versao",timeout=40)
        self.assertEqual(int(tab.evaluate("sessionStorage.getItem('teste-posts')")),antes+1)
        self.assertEqual(tab.evaluate("sessionStorage.getItem('teste-http')"),'200')

    def conferir(self,tab,familia,ids,*,recarregar=False):
        if recarregar:
            self.recarregar(tab)
        grupo=self.abrir(tab,familia)
        esperado={int(pk) for pk in ids}
        tab.wait(grupo+".querySelector('.grupo-selecionados')?.textContent.includes('0 alterações pendentes')",timeout=30)
        self.assertEqual({int(v) for v in tab.evaluate("[..."+grupo+".querySelectorAll('.vinculo-produto:checked')].map(c=>c.value)")},esperado)
        produtos=self.apoio if familia=='apoio' else self.potes
        efetivos=set(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[p.pk for p in produtos]).values_list('pk',flat=True))
        self.assertEqual(efetivos,esperado)
        self.assertIn(str(len(ids))+' de 6 vinculados',tab.evaluate(grupo+".querySelector(':scope>summary').textContent"))
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').disabled"))
        self.assertTrue(tab.evaluate("!!document.getElementById('confirmacaoAssociacoes')&&!document.getElementById('confirmacaoAssociacoes').hidden"))
        self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
        return grupo

    def recarregar(self,tab):
        tab.evaluate('window.paginaAnteriorDoTeste=true')
        tab.call('Page.reload')
        tab.wait("typeof window.paginaAnteriorDoTeste==='undefined'&&document.readyState==='complete'&&!!document.getElementById('gruposComerciais')",timeout=30)

    def navegador(self):
        perfil=TemporaryDirectory(prefix='associacoes-http-real-',ignore_cleanup_errors=True)
        chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil.name).start()
        self.addCleanup(perfil.cleanup);self.addCleanup(chrome.stop)
        tab=chrome.tab();tab.call('Network.setCacheDisabled',{'cacheDisabled':True})
        tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':self.url_pagina})
        return tab

    def test_matriz_real_vincular_desvincular_consecutivos_filtro_recarregar(self):
        tab=self.navegador()
        for largura in (1366,390,320):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
            grupo=self.abrir(tab,'apoio')
            # Começar sem vínculos; depois parcial, todos, misto, nenhum e parcial.
            atual=set(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[p.pk for p in self.apoio]).values_list('pk',flat=True))
            for ids in ([514,509],[p.pk for p in self.apoio],[514,526,510],[509,510],[],[514,509]):
                if set(ids)==atual:continue
                grupo=self.abrir(tab,'apoio')
                # Pesquisa ativa, sem descartar os outros produtos da família.
                tab.evaluate(grupo+".querySelector('.busca-grupo [name=q]').value='Fio';"+grupo+".querySelector('.busca-grupo').requestSubmit()")
                tab.wait(grupo+".dataset.loading==='0'&&"+grupo+".querySelectorAll('.vinculo-produto').length===2",timeout=30)
                tab.evaluate(grupo+".querySelector('.busca-grupo [name=q]').value='';"+grupo+".querySelector('.busca-grupo').requestSubmit()")
                tab.wait(grupo+".dataset.loading==='0'&&"+grupo+".querySelectorAll('.vinculo-produto').length===6",timeout=30)
                self.marcar(tab,grupo,ids);self.salvar_no_navegador(tab,grupo)
                grupo=self.conferir(tab,'apoio',ids,recarregar=True);atual=set(ids)
            pasta=Path('artifacts/associacoes-fluxo-central-20261205');pasta.mkdir(parents=True,exist_ok=True)
            (pasta/f'fluxo-http-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
            # Outra família e outra categoria conservam seu estado.
            potes=self.abrir(tab,'potes')
            self.assertEqual(tab.evaluate(potes+".querySelectorAll('.vinculo-produto:checked').length"),6)
            beb='document.querySelector(\'[data-chave="cat-'+str(self.beb.pk)+'"]\')'
            tab.evaluate(beb+'.open=true')
            tab.wait(beb+".querySelector('.vinculo-produto')!==null",timeout=30)
            self.assertTrue(tab.evaluate(beb+".querySelector('.vinculo-produto').checked"))
        self.assertEqual(E.objects.filter(segmento=self.bar,produto_id__in=[p.pk for p in self.apoio]).count(),4)

    def test_versao_global_antiga_nao_bloqueia_familia_recem_carregada(self):
        tab=self.navegador();grupo=self.abrir(tab,'apoio')
        # Reproduz cache global anterior, com marcações de uma família atual.
        tab.evaluate("(()=>{const memory={versao:'versao-global-antiga',itens:{}};"+grupo+".querySelectorAll('.vinculo-produto').forEach(c=>{if(['509','514'].includes(c.value))memory.itens[c.value]={salvo:false,herda:true,excecao:'excluir',categoria:c.dataset.categoria,familia:'apoio',grupo:'familia-"+str(self.desc.pk)+"-apoio',escolha:true,baseVersion:document.getElementById('gruposComerciais').dataset.versao};});sessionStorage.setItem("+json.dumps(self.key+'-vinculos')+",JSON.stringify(memory));})()")
        self.recarregar(tab);grupo=self.abrir(tab,'apoio')
        tab.wait(grupo+".querySelectorAll('.vinculo-produto:checked').length===2",timeout=30)
        tab.evaluate(grupo+".querySelector('.busca-grupo [name=q]').value='Fio';"+grupo+".querySelector('.busca-grupo').requestSubmit()")
        tab.wait(grupo+".dataset.loading==='0'&&"+grupo+".querySelectorAll('.vinculo-produto').length===2",timeout=30)
        self.salvar_no_navegador(tab,grupo);self.conferir(tab,'apoio',[509,514],recarregar=True)
        self.assertEqual(tab.evaluate(grupo+".querySelector('.busca-grupo [name=q]').value"),'Fio')

    def test_falha_de_rede_preserva_marcacoes_e_permite_nova_tentativa(self):
        tab=self.navegador();grupo=self.abrir(tab,'apoio')
        self.marcar(tab,grupo,[509,514]);self.observar(tab,falhar=True)
        tab.evaluate(grupo+".querySelector('.grupo-produtos-form').requestSubmit()")
        tab.wait(grupo+".querySelector(':scope>.erro-salvamento')?.hidden===false",timeout=30)
        self.assertEqual(tab.evaluate(grupo+".querySelectorAll('.vinculo-produto:checked').length"),2)
        self.assertFalse(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').disabled"))
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[509,514]).count(),0)
        # Nova tentativa na mesma página confere o estado sem descartar marcas.
        self.salvar_no_navegador(tab,grupo);self.conferir(tab,'apoio',[509,514])

    def test_conflito_backend_visivel_e_nova_tentativa_sem_perder_marcacoes(self):
        tab=self.navegador();grupo=self.abrir(tab,'apoio')
        self.marcar(tab,grupo,[509,514])
        # Outra operação altera a versão global após carregar esta família.
        self.salvar(afinidades={self.beb.pk:'sem'})
        self.observar(tab)
        tab.evaluate(grupo+".querySelector('.grupo-produtos-form').requestSubmit()")
        tab.wait(grupo+".querySelector(':scope>.erro-salvamento')?.hidden===false",timeout=30)
        self.assertEqual(tab.evaluate("sessionStorage.getItem('teste-http')"),'409')
        self.assertIn('outro operador',tab.evaluate(grupo+".querySelector(':scope>.erro-salvamento').textContent"))
        self.assertEqual(tab.evaluate(grupo+".querySelectorAll('.vinculo-produto:checked').length"),2)
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[509,514]).count(),0)
        self.salvar_no_navegador(tab,grupo);self.conferir(tab,'apoio',[509,514])

    def test_salvar_grupos_distintos_preserva_pendencias_e_outras_categorias(self):
        tab=self.navegador()
        apoio=self.abrir(tab,'apoio');self.marcar(tab,apoio,[509,514])
        potes=self.abrir(tab,'potes');ids_potes=[p.pk for p in self.potes[:3]]
        self.marcar(tab,potes,ids_potes);self.salvar_no_navegador(tab,potes)
        self.conferir(tab,'potes',ids_potes)
        apoio=self.abrir(tab,'apoio')
        self.assertEqual(tab.evaluate(apoio+".querySelectorAll('.vinculo-produto:checked').length"),2)
        self.assertFalse(tab.evaluate(apoio+".querySelector('[data-salvar-vinculos]').disabled"))
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[509,514]).count(),0)
        self.salvar_no_navegador(tab,apoio);self.conferir(tab,'apoio',[509,514])
        self.conferir(tab,'potes',ids_potes)
        bebidas='document.querySelector(\'[data-chave="cat-'+str(self.beb.pk)+'"]\')'
        tab.evaluate(bebidas+'.open=true')
        tab.wait(bebidas+".querySelector('.vinculo-produto')!==null",timeout=30)
        tab.evaluate(bebidas+".querySelector('.vinculo-produto').click()")
        self.salvar_no_navegador(tab,bebidas)
        self.recarregar(tab)
        tab.evaluate(bebidas+'.open=true')
        tab.wait(bebidas+".querySelector('.vinculo-produto')!==null",timeout=30)
        self.assertFalse(tab.evaluate(bebidas+".querySelector('.vinculo-produto').checked"))
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.p1.pk).exists())
        self.conferir(tab,'apoio',[509,514]);self.conferir(tab,'potes',ids_potes)

    def test_pesquisa_ativa_salva_sem_desvincular_ocultos(self):
        self.salvar(produto_ids=[p.pk for p in self.apoio],acao='restaurar')
        tab=self.navegador();grupo=self.abrir(tab,'apoio')
        tab.evaluate(grupo+".querySelector('.busca-grupo [name=q]').value='Fio';"+grupo+".querySelector('.busca-grupo').requestSubmit()")
        tab.wait(grupo+".dataset.loading==='0'&&"+grupo+".querySelectorAll('.vinculo-produto').length===2",timeout=30)
        self.marcar(tab,grupo,[]);self.salvar_no_navegador(tab,grupo)
        self.recarregar(tab);grupo=self.abrir(tab,'apoio')
        tab.wait(grupo+".querySelectorAll('.vinculo-produto').length===2",timeout=30)
        self.assertEqual(tab.evaluate(grupo+".querySelectorAll('.vinculo-produto:checked').length"),0)
        self.assertIn('4 de 6 vinculados',tab.evaluate(grupo+".querySelector(':scope>summary').textContent"))
        outros={p.pk for p in self.apoio}-{509,514}
        self.assertEqual(set(svc.produtos_efetivos([self.bar.pk]).filter(pk__in=[p.pk for p in self.apoio]).values_list('pk',flat=True)),outros)
        self.assertEqual(tab.evaluate(grupo+".querySelector('.busca-grupo [name=q]').value"),'Fio')
        self.assertTrue(tab.evaluate(grupo+".querySelector('[data-salvar-vinculos]').disabled"))
        self.assertIn('0 alterações pendentes',tab.evaluate(grupo+".querySelector('.grupo-selecionados').textContent"))

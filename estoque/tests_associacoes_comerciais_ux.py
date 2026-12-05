"""Apresentação/fluxo administrativos; gravações somente no fixture descartável."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.admin.models import LogEntry
from offline.browser_support import Chrome

from .tests_associacoes_comerciais import Base, produto
from .models import Categoria, AssociacaoCategoriaSegmento as A, ExcecaoProdutoSegmento as E


class AssociacoesUXTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.hig=Categoria.objects.create(nome='Higiene Pessoal')
        self.var=Categoria.objects.create(nome='Variedades')
        self.p4=produto('Higiene',categoria=self.hig.nome)
        self.p5=produto('Outro',categoria=self.var.nome)
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'complementar',self.hig.pk:'individual'})
        self.salvar(produto_ids=[self.p3.pk],acao='excluir')
        self.salvar(produto_ids=[self.p4.pk,self.p5.pk],acao='incluir')

    def test_resumo_persistido_contagens_e_regras_das_excecoes(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        faixas={f['valor']:f for f in r.context['resumo_afinidades']}
        self.assertEqual(r.context['total_efetivo'],4)
        self.assertEqual({k:v['quantidade_categorias'] for k,v in faixas.items()},dict(principal=1,complementar=1,sem=2))
        self.assertEqual({k:v['quantidade_produtos'] for k,v in faixas.items()},dict(principal=1,complementar=1,sem=0))
        self.assertEqual(r.context['especificos_ativos'],2)
        self.assertNotContains(r,'name="produto_ids" value="'+str(self.p3.pk)+'"')
        linhas={l['produto'].pk:l for l in r.context['linhas']}
        self.assertEqual(linhas[self.p4.pk]['afinidade'],'sem')
        self.assertEqual(linhas[self.p5.pk]['afinidade'],'sem')
        self.assertEqual(linhas[self.p5.pk]['excecao'],'incluir')

    def test_salvar_mantem_segmento_aberto_confirma_e_recalcula_lista(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        r=self.client.post(self.url,{'segmento':self.bar.pk,'versao':r.context['versao'],
            'operacao':'categorias','cat_'+str(self.beb.pk):'sem'},follow=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.context['segmento'],self.bar)
        self.assertFalse(r.context['abrir_categorias'])
        self.assertContains(r,'Associações de Bar salvas.')
        self.assertContains(r,'id="confirmacaoAssociacoes"')
        self.assertEqual(r.context['total_efetivo'],3)
        self.assertNotIn(self.p1.pk,{l['produto'].pk for l in r.context['linhas']})

    def test_sem_alteracao_informa_sem_criar_auditoria_falsa(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        antes=LogEntry.objects.count()
        r=self.client.post(self.url,{'segmento':self.bar.pk,'versao':r.context['versao'],
            'operacao':'categorias','cat_'+str(self.beb.pk):'principal'},follow=True)
        self.assertContains(r,'já estava salva')
        self.assertEqual(LogEntry.objects.count(),antes)

    def test_filtros_categoria_afinidade_catalogo_excecoes_e_paginacao(self):
        for afinidade,pks in [('principal',[self.p1.pk]),('complementar',[self.p2.pk]),('individual',[self.p4.pk,self.p5.pk]),('sem',[self.p4.pk,self.p5.pk])]:
            r=self.client.get(self.url,{'segmento':self.bar.pk,'afinidade':afinidade})
            self.assertEqual({l['produto'].pk for l in r.context['linhas']},set(pks))
            self.assertEqual(r.context['pagina'].paginator.count,len(pks))
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'excecoes','categoria':self.desc.pk,'afinidade':'complementar'})
        self.assertEqual(r.context['linhas'][0]['excecao'],'excluir')
        for i in range(28):produto('Lote %02d'%i)
        r=self.client.get(self.url,{'segmento':self.bar.pk,'categoria':self.beb.pk,'afinidade':'principal'})
        self.assertEqual(r.context['pagina'].paginator.count,29)
        self.assertIn('categoria='+str(self.beb.pk),r.context['paginacao_parametros'])
        self.assertIn('afinidade=principal',r.context['paginacao_parametros'])
        r=self.client.get(self.url,{'segmento':self.bar.pk,'categoria':self.beb.pk,'afinidade':'principal','pagina':2})
        self.assertEqual(len(r.context['linhas']),4)

    def test_gets_nao_modificam_configuracoes_e_filtro_invalido_nao_salva(self):
        antes=(list(A.objects.order_by('pk').values()),list(E.objects.order_by('pk').values()))
        for params in ({'segmento':self.bar.pk},{'segmento':self.sorv.pk},{'segmento':self.bar.pk,'categoria':99999},
                       {'segmento':self.bar.pk,'afinidade':'inventada'}):
            r=self.client.get(self.url,params)
            self.assertIn(r.status_code,(200,400))
        self.assertEqual(antes,(list(A.objects.order_by('pk').values()),list(E.objects.order_by('pk').values())))


class AssociacoesUXBrowserTests(Base,StaticLiveServerTestCase):
    def test_cores_legenda_segmento_automatico_salvamento_e_filtros(self):
        dados=json.loads((Path(__file__).parent/'dados/associacoes_comerciais_iniciais.json').read_text(encoding='utf8'))
        for nome in dados['segmentos'][0]['categorias']:
            Categoria.objects.get_or_create(nome=nome)
        higiene=Categoria.objects.get(nome='Higiene Pessoal')
        limpeza=Categoria.objects.get(nome='Limpeza')
        pasta=Path('artifacts/associacoes-ux-20261205');pasta.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(prefix='associacoes-ux-',ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=chrome.tab()
                tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                for largura in (1366,390,320):
                    with self.subTest(largura=largura):
                        A.objects.all().delete();E.objects.all().delete()
                        self.salvar(afinidades={self.beb.pk:'principal'})
                        self.salvar(self.sorv,afinidades={self.desc.pk:'principal'})
                        tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=844,deviceScaleFactor=1,mobile=largura<700))
                        tab.call('Page.navigate',{'url':self.live_server_url+self.url+'?segmento='+str(self.bar.pk)})
                        tab.wait("document.readyState==='complete'&&!!document.getElementById('resumoSalvo')")
                        # Trocar o seletor deve carregar os formulários do novo segmento.
                        tab.evaluate("segmento.value='"+str(self.sorv.pk)+"';segmento.dispatchEvent(new Event('change',{bubbles:true}))")
                        tab.wait("document.readyState==='complete'&&document.querySelector('#categoriasForm [name=segmento]')?.value==='"+str(self.sorv.pk)+"'")
                        tab.evaluate("window.chamadasUX=[];window.fetch=(...args)=>{chamadasUX.push('fetch');return Promise.reject(Error('consulta inesperada'))};const send=XMLHttpRequest.prototype.send;XMLHttpRequest.prototype.send=function(...args){chamadasUX.push('XHR');return send.apply(this,args)};editarCategorias.click()")
                        for cid,afin in [(self.beb.pk,'principal'),(self.desc.pk,'sem'),(higiene.pk,'sem'),(limpeza.pk,'complementar')]:
                            tab.evaluate("(()=>{const c=document.querySelector('[name=cat_"+str(cid)+"]');c.value='"+afin+"';c.dispatchEvent(new Event('change',{bubbles:true}))})()")
                        self.assertFalse(tab.evaluate('alteracoesPendentes.hidden'))
                        self.assertEqual(tab.evaluate('chamadasUX'),[])
                        cores=tab.evaluate("[...new Set([...document.querySelectorAll('#categoriasForm select')].map(c=>getComputedStyle(c).backgroundColor))]")
                        self.assertEqual(len(cores),3)
                        self.assertEqual(tab.evaluate("document.querySelector('[data-contagem-categorias=principal]').textContent"),'1')
                        self.assertIn('2 efetivamente',tab.evaluate('totalEfetivo.textContent'))
                        # Cancelar a saída mantém o segmento carregado e o rascunho local.
                        tab.evaluate("window.confirm=()=>false;segmento.value='"+str(self.bar.pk)+"';segmento.dispatchEvent(new Event('change',{bubbles:true}))")
                        self.assertEqual(tab.evaluate('segmento.value'),str(self.sorv.pk))
                        tab.evaluate("categoriasForm.requestSubmit()")
                        tab.wait("document.readyState==='complete'&&!!document.getElementById('confirmacaoAssociacoes')&&document.getElementById('totalEfetivo')?.textContent.includes('1 efetivamente')")
                        self.assertFalse(tab.evaluate('categorias.open'))
                        self.assertTrue(tab.evaluate('camposCategorias.disabled'))
                        self.assertTrue(tab.evaluate('alteracoesPendentes.hidden'))
                        self.assertIn('Sorveteria salvas',tab.evaluate('confirmacaoAssociacoes.textContent'))
                        self.assertTrue(tab.evaluate('confirmacaoAssociacoes.getBoundingClientRect().top>=0&&confirmacaoAssociacoes.getBoundingClientRect().top<innerHeight'))
                        self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                        self.assertEqual(A.objects.get(segmento=self.bar,categoria=self.beb).afinidade,'principal')
                        (pasta/('salvamento-'+str(largura)+'.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                        tab.call('Page.navigate',{'url':self.live_server_url+self.url+'?segmento='+str(self.sorv.pk)+'&afinidade=principal'})
                        tab.wait("document.readyState==='complete'&&new URLSearchParams(location.search).get('afinidade')==='principal'")
                        self.assertEqual(tab.evaluate('document.querySelectorAll("[name=produto_ids]").length'),1)
                        self.assertIn('Bebidas',tab.evaluate('resumoSalvo.textContent'))
                        self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
            finally:chrome.stop()

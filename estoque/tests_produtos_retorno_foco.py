"""Retorno de operações reais de navegador em PostgreSQL descartável."""
from tempfile import TemporaryDirectory
from urllib.parse import urlencode,parse_qs,urlsplit
from django.test import TestCase
from django.urls import reverse
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline.browser_support import Chrome
from .tests_associacoes_comerciais import Base,produto
from .models import Produto
from .views import _url_produtos_com_foco


class RetornoProdutoTests(Base,TestCase):
    def test_foco_novo_substitui_todas_referencias_antigas(self):
        url='/?q=Foco&pagina=3&ordem=nome&produto_destacado=1&foco_produto=2#produto-2'
        for pk in (30,90,10):
            url=_url_produtos_com_foco(url,pk)
            self.assertEqual(parse_qs(urlsplit(url).query),dict(q=['Foco'],pagina=['3'],ordem=['nome'],foco_produto=[str(pk)]))
            self.assertEqual(urlsplit(url).fragment,'produto-'+str(pk))
        limpo=_url_produtos_com_foco(url,'')
        self.assertNotIn('foco_produto',limpo);self.assertNotIn('produto-',limpo)

    def test_editar_preserva_contexto_e_destaca_o_proprio_produto(self):
        retorno='/?q=Bebida&f=todos&pagina=3&ordem=nome&produto_destacado=999#produto-999'
        dados=dict(nome=self.p1.nome,categoria='Bebidas',preco_compra='5',preco_vista='8',preco_prazo='9',
                   unidade_compra='UN',unidade_venda_1='UN',quantidade='10',estoque_minimo='0',
                   vende_fracionado='False',next=retorno)
        r=self.client.post(reverse('estoque:produto_editar',args=[self.p1.pk]),dados)
        self.assertEqual(r.status_code,302,r.content[:800])
        self.assertEqual(r.url,_url_produtos_com_foco(retorno,self.p1.pk))
        self.assertEqual(Produto.objects.get(pk=self.p1.pk).quantidade,10)


class RetornoProdutoBrowserTests(Base,StaticLiveServerTestCase):
    def setUp(self):
        super().setUp()
        self.produtos=[produto('Foco %02d'%i) for i in range(36)]
        self.antigo=produto('Conhaque S Joao Barra')
        self.home='/?pagina=3&ordem=nome&extra=1&produto_destacado='+str(self.antigo.pk)

    def navegador(self,width):
        perfil=TemporaryDirectory(prefix='produtos-foco-',ignore_cleanup_errors=True)
        chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil.name).start()
        self.addCleanup(perfil.cleanup);self.addCleanup(chrome.stop)
        tab=chrome.tab()
        tab.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=900,deviceScaleFactor=1,mobile=width<700))
        tab.call('Page.navigate',dict(url=self.live_server_url+self.home))
        tab.wait("document.readyState==='complete'&&!!document.getElementById('buscarProduto')")
        return tab

    def pronto(self,tab):
        tab.wait("typeof window.operacaoAnterior==='undefined'&&document.readyState==='complete'&&!!document.getElementById('buscarProduto')",timeout=30)
        tab.evaluate("new Promise(r=>setTimeout(r,300))")

    def test_desativacoes_distantes_consecutivas_proximo_anterior_filtros_e_scroll(self):
        for width in (1366,390):
            # Restaurar apenas o fixture isolado para repetir a interação no celular.
            Produto.objects.filter(pk__in=[p.pk for p in self.produtos]).update(ativo=True)
            tab=self.navegador(width)
            tab.evaluate("buscarProduto.value='Foco';buscarProduto.dispatchEvent(new Event('keyup'));filtroCategoriaProduto.value='Bebidas';filtroCategoriaProdutoMobile.value='Bebidas';filtroCategoriaProduto.dispatchEvent(new Event('input'))")
            for indice,alvo in ((3,4),(28,29),(35,34),(12,13)):
                pk=self.produtos[indice].pk;esperado=self.produtos[alvo].pk
                row='document.getElementById("produto-%s")'%pk
                tab.evaluate(row+".scrollIntoView({block:'center',behavior:'instant'})")
                topo=tab.evaluate(row+'.getBoundingClientRect().top')
                tab.evaluate("window.operacaoAnterior=true;window.confirm=()=>true;window.addEventListener('beforeunload',()=>sessionStorage.setItem('teste-contexto',sessionStorage.getItem('produtos-retorno-operacao')));"+row+".querySelector('.produto-status-form').requestSubmit()")
                self.pronto(tab)
                self.assertEqual(tab.evaluate("document.querySelector('.linha-selecionada')?.dataset.produtoId"),str(esperado))
                self.assertFalse(Produto.objects.get(pk=pk).ativo)
                self.assertEqual(tab.evaluate('buscarProduto.value'),'Foco')
                self.assertEqual(tab.evaluate('filtroCategoriaProduto.value'),'Bebidas')
                self.assertEqual(tab.evaluate("new URL(location.href).searchParams.get('pagina')"),'3')
                self.assertFalse(tab.evaluate("/produto_destacado|foco_produto|#produto-/.test(location.href)"))
                self.assertIsNone(tab.evaluate("sessionStorage.getItem('produtos-retorno-operacao')"))
                atual=tab.evaluate('document.getElementById("produto-%s").getBoundingClientRect().top'%esperado)
                self.assertLess(abs(atual-topo),100,str(dict(width=width,indice=indice,topo=topo,atual=atual,
                    contexto=tab.evaluate("sessionStorage.getItem('teste-contexto')"),y=tab.evaluate('scrollY'))))
                self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))

    def test_edicao_salvar_cancelar_e_reativacao_sem_foco_antigo(self):
        from django.urls import reverse
        tab=self.navegador(1366);p=self.produtos[20]
        tab.evaluate('document.getElementById("produto-%s").querySelector(".btn-editar-produto").click()'%p.pk)
        tab.wait("document.readyState==='complete'&&!!document.getElementById('id_nome')",timeout=30)
        self.assertNotIn('produto_destacado',tab.evaluate("document.querySelector('[name=next]').value"))
        tab.evaluate("window.operacaoAnterior=true;document.querySelector('.btn-cancelar').click()")
        self.pronto(tab)
        self.assertEqual(tab.evaluate("document.querySelector('.linha-selecionada')?.dataset.produtoId"),str(p.pk))
        tab.evaluate('document.getElementById("produto-%s").querySelector(".btn-editar-produto").click()'%p.pk)
        tab.wait("document.readyState==='complete'&&!!document.getElementById('id_nome')",timeout=30)
        tab.evaluate("window.operacaoAnterior=true;document.getElementById('id_nome').form.requestSubmit()")
        self.pronto(tab)
        self.assertEqual(tab.evaluate("document.querySelector('.linha-selecionada')?.dataset.produtoId"),str(p.pk))
        # Reativação preserva a aba de inativos e usa seu próximo vizinho.
        Produto.objects.filter(pk__in=[self.produtos[8].pk,self.produtos[9].pk]).update(ativo=False)
        tab.call('Page.navigate',dict(url=self.live_server_url+'/?ativos=0&pagina=3'))
        tab.wait("document.readyState==='complete'&&!!document.querySelector('.btn-reativar-produto')")
        tab.evaluate('window.operacaoAnterior=true;window.confirm=()=>true;document.getElementById("produto-%s").querySelector("form.produto-status-form").requestSubmit()'%self.produtos[8].pk)
        self.pronto(tab)
        self.assertTrue(Produto.objects.get(pk=self.produtos[8].pk).ativo)
        self.assertEqual(tab.evaluate("new URL(location.href).searchParams.get('ativos')"),'0')
        self.assertEqual(tab.evaluate("document.querySelector('.linha-selecionada')?.dataset.produtoId"),str(self.produtos[9].pk))

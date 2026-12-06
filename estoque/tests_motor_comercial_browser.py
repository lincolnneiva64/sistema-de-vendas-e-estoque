"""Fluxos operacionais reais, com servidor de automação e banco exclusivamente descartáveis."""
import base64,json
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import timedelta
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from django.conf import settings
from .tests_relatorios import PostgreSQLIsoladoTests
from . import tests_sugestoes_vendas as suporte
from .models import Produto,Categoria,SegmentoComercial,AssociacaoCategoriaSegmento as A,ItemVenda,Pedido
from .services import recomendacoes_clientes as svc
from offline.browser_support import Chrome


class MotorComercialBrowserTests(PostgreSQLIsoladoTests,StaticLiveServerTestCase):
    reset_sequences=True  # O fixture histórico usa cliente #31 explicitamente.
    nota=suporte.SugestoesVendasBrowserTests.nota
    abrir=suporte.SugestoesVendasBrowserTests.abrir
    lancar_manual=suporte.SugestoesVendasBrowserTests.lancar_manual

    def setUp(self):
        suporte.SugestoesVendasBrowserTests.setUp(self)
        self.cat=Categoria.objects.create(nome='Bebidas')
        self.desc=Categoria.objects.create(nome='Descartáveis')
        segmentos=[SegmentoComercial.objects.create(nome=n) for n in ('Bar','Lanchonete')]
        self.cliente.segmentos_comerciais.add(*segmentos)
        for seg in segmentos:
            A.objects.create(segmento=seg,categoria=self.cat,afinidade='principal')
            A.objects.create(segmento=seg,categoria=self.desc,afinidade='complementar')
        self.recentes={self.produto.pk}
        for i in range(9):
            p=self.novo('Compra recente %02d'%i)
            self.nota(p,'UN',1,8,dias=i+1);self.recentes.add(p.pk)
        for i in range(22):self.novo('Mix %02d'%i)
        self.sacola=self.novo('Sacola oportunidade',pk=132,categoria=self.desc.nome)
        recente=self.novo('Sacola recente',pk=133,categoria=self.desc.nome)
        ItemVenda.objects.create(venda=self.venda,produto=recente,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
        self.recentes.add(recente.pk)
        self.recuperar=self.novo('Recuperar observado')
        for dias in (60,50,40):self.nota(self.recuperar,'UN',1,8,dias=dias)

    def novo(self,nome,**kw):
        dados=dict(nome=nome,categoria=self.cat.nome,quantidade=10,unidade_compra='UN',preco_compra=4,preco_vista=8,preco_prazo=9)
        dados.update(kw);return Produto.objects.create(**dados)

    def navegador(self):
        perfil=TemporaryDirectory(prefix='motor-comercial-',ignore_cleanup_errors=True)
        chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil.name).start()
        self.addCleanup(perfil.cleanup);self.addCleanup(chrome.stop)
        tab=chrome.tab();tab.call('Network.setCacheDisabled',dict(cacheDisabled=True))
        tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
        return tab

    def conferir_ids(self,tab,seletor):
        ids=tab.evaluate('[...document.querySelectorAll('+json.dumps(seletor)+')].map(e=>Number(e.dataset.sugestaoProdutoId))')
        self.assertFalse(set(ids)&self.recentes)
        self.assertEqual(len(ids),len(set(ids)))
        return ids

    def abrir_oportunidades(self,tab):
        tab.evaluate("document.getElementById('btnOportunidadesComerciaisVenda').click()")
        tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")

    def requisicoes(self,tab):
        return tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('oportunidades=1')).length")

    def test_quantidades_fracionadas_iniciais_inclusao_e_expansao_sem_novas_consultas(self):
        from decimal import Decimal
        # Todas as 14 quantidades auditadas, mais o caso de meia dúzia omitido.
        saldos=['.5','.9','.5','.8','.6','.2','.2','.7','.3','.2','.2','.8','.9','.8']
        produtos=[]
        for n,saldo in enumerate(saldos):
            u='KG' if n==10 else 'MIL'
            produtos.append(self.novo('Fracao visivel %02d'%n,unidade_compra=u,quantidade=Decimal(saldo)))
        produtos.append(self.novo('Meia duzia vendavel',unidade_compra='DZ',quantidade=Decimal('.5')))
        esperado={p.pk:format(p.quantidade.normalize(),'f') for p in produtos}
        for contexto in ('venda','pedido'):
            for largura in (1366,390,320):
                tab=self.navegador()
                if contexto=='venda':self.abrir(tab,largura);self.abrir_oportunidades(tab)
                else:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
                    tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
                    tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
                    tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
                    tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
                req=self.requisicoes(tab)
                tab.evaluate("document.querySelectorAll('#oportunidadesComerciais .oc-categoria').forEach(e=>e.open=true)")
                while tab.evaluate("document.querySelector('#oportunidadesComerciais [data-mais]')!==null"):
                    tab.evaluate("document.querySelector('#oportunidadesComerciais [data-mais]').click()")
                for p in produtos:
                    sel=f"#oportunidadesComerciais article[data-produto-id='{p.pk}']"
                    with self.subTest(contexto=contexto,largura=largura,produto=p.pk):
                        valor=tab.evaluate('document.querySelector('+json.dumps(sel)+').querySelector("input").value')
                        self.assertEqual(Decimal(valor.replace(',','.')),Decimal(esperado[p.pk]))
                        self.assertFalse(tab.evaluate('document.querySelector('+json.dumps(sel)+').querySelector("[data-incluir]").disabled'))
                # Inclui MIL, KG e meia dúzia pelo fluxo normal, sem gravar operações.
                for n,alvo in enumerate((produtos[0],produtos[10],produtos[-1]),1):
                    tab.evaluate(f"document.querySelector('#oportunidadesComerciais [data-incluir=\"{alvo.pk}\"]').click()")
                    if contexto=='pedido':
                        tab.wait("JSON.parse(document.getElementById('itens_json').value).length==="+str(n))
                        valor=tab.evaluate("JSON.parse(document.getElementById('itens_json').value)["+str(n-1)+"].quantidade")
                    else:
                        tab.wait("document.querySelectorAll('#tabelaProdutos tr').length==="+str(n))
                        valor=suporte.SugestoesVendasBrowserTests.itens(self,tab)[n-1]['quantidade']
                    self.assertEqual(Decimal(str(valor).replace(',','.')),alvo.quantidade)
                self.assertEqual(self.requisicoes(tab),req)
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")

    def conferir_painel(self,tab):
        ids=tab.evaluate("[...document.querySelectorAll('#oportunidadesComerciais article')].map(e=>Number(e.dataset.produtoId))")
        self.assertFalse(set(ids)&self.recentes)
        self.assertEqual(len(ids),len(set(ids)))
        return ids

    def test_grupos_produtos_singular_plural_e_acoes_direita_sem_cortes(self):
        for largura in (1366,390,320):
            tab=self.navegador();self.abrir(tab,largura);self.abrir_oportunidades(tab)
            consultas=self.requisicoes(tab)
            self.assertTrue(tab.evaluate("[...document.querySelectorAll('.oc-categoria')].every(g=>getComputedStyle(g).borderTopWidth==='1px')"))
            self.assertTrue(tab.evaluate("[...document.querySelectorAll('#oportunidadesComerciais article')].every(c=>{const a=c.querySelector('.oc-acoes').getBoundingClientRect(),q=c.querySelector('.oc-quantidade').getBoundingClientRect(),r=c.getBoundingClientRect();return Math.abs(a.right-(r.right-10))<=2&&q.left>=r.left&&a.left>=r.left&&a.right<=r.right&&q.right<=r.right})"))
            self.assertIn('1 produto',tab.evaluate("document.querySelectorAll('.oc-categoria>summary')[1].textContent"))
            tab.evaluate("(()=>{let g=document.querySelector('.oc-categoria');while(!g.querySelector('summary').textContent.endsWith(' 5 produtos')){g.querySelector('[data-dispensar]').click();g=document.querySelector('.oc-categoria');}})()")
            self.assertTrue(tab.evaluate("document.querySelector('.oc-categoria>summary').textContent.endsWith(' 5 produtos')"))
            titulos=[tab.evaluate("document.querySelector('.oc-categoria>summary').textContent")]
            for _ in range(4):
                tab.evaluate("document.querySelector('.oc-categoria [data-dispensar]').click()")
                titulos.append(tab.evaluate("document.querySelector('.oc-categoria>summary').textContent"))
            self.assertTrue(tab.evaluate("document.querySelector('.oc-categoria>summary').textContent.endsWith('1 produto')"),dict(largura=largura,titulos=titulos))
            tab.evaluate("document.querySelector('.oc-categoria [data-dispensar]').click()")
            self.assertTrue(tab.evaluate("document.querySelector('.oc-categoria>summary').textContent.endsWith('0 produtos')"))
            self.assertFalse(tab.evaluate("document.querySelector('.oc-categoria').open"))
            self.assertTrue(tab.evaluate("document.querySelectorAll('.oc-categoria')[1].open"))
            self.assertEqual(self.requisicoes(tab),consultas)

    def test_operador_pedido_foca_habituais_sem_consulta_e_permite_pular(self):
        for largura in (1366,390,320):
            tab=self.navegador()
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
            tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
            tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
            consultas=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_cliente_id')).length")
            if largura==1366:
                tab.evaluate("document.getElementById('operador').value='"+str(self.operador.pk)+"';document.getElementById('operador').focus()")
                tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13))
            else:
                tab.evaluate("document.getElementById('operador-mobile-trigger').click()")
                tab.wait("document.querySelector('#modal-operador-mobile.visivel')!==null")
                tab.evaluate("document.querySelector('[data-valor-operador=\""+str(self.operador.pk)+"\"]').click()")
            tab.wait("document.activeElement.matches('#sugestoes-cliente-tbody [data-suggestion-quantity]')")
            self.assertTrue(tab.evaluate("(()=>{const r=document.activeElement.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight})()"))
            self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_cliente_id')).length"),consultas)
            self.assertEqual(self.requisicoes(tab),0)
            # Pular direto para o manual continua livre e nao ha retorno tardio do foco.
            tab.evaluate("document.getElementById('produto-busca').focus();document.getElementById('produto-busca').click();window.aguardarAte=performance.now()+180")
            tab.wait('performance.now()>=aguardarAte')
            self.assertTrue(tab.evaluate("document.activeElement.id==='produto-busca'"))
            # Sem sugestoes abertas, Enter no operador deve manter o atalho ao manual.
            tab.evaluate("document.getElementById('btn-sugestoes-sem').click()")
            tab.wait("document.getElementById('modal-generico-confirmar').offsetParent!==null")
            tab.evaluate("document.getElementById('modal-generico-confirmar').click();document.getElementById('operador').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))")
            tab.wait("document.activeElement.id==='produto-busca'")

    def test_barra_desktop_linha_unica_painel_compacto_e_quantidade_visivel(self):
        controles=['btnAdicionarItemVenda','btnLimparItens','btnGravarVenda','btnVisualizarVenda',
            'btnConsultarVendas','btnSugestoesProdutosVenda','btnOportunidadesComerciaisVenda',
            'responsavelSeparacaoVendaGravada','btnWhatsappSeparacaoVendaGravada','btnFilaDepositoVendaGravada']
        for largura in (1920,1366,1280,1024):
            tab=self.navegador();self.abrir(tab,largura)
            caixas=tab.evaluate(json.dumps(controles)+".map(id=>{const e=document.getElementById(id),r=e.getBoundingClientRect();return {id,top:r.top,left:r.left,right:r.right,height:r.height,fonte:parseFloat(getComputedStyle(e).fontSize)}})")
            self.assertLessEqual(max(c['top'] for c in caixas)-min(c['top'] for c in caixas),2,caixas)
            self.assertTrue(all(c['height']>=30 and c['fonte']>=12 for c in caixas),caixas)
            self.assertTrue(all(c['right']<=largura and c['left']>=0 for c in caixas),caixas)
            self.assertTrue(tab.evaluate("(()=>{const b=document.querySelector('.barra-acoes-venda');return b.scrollWidth<=b.clientWidth+1})()"))
            self.assertEqual(tab.evaluate("document.getElementById('btnSugestoesProdutosVenda').title"),'Sugestões de produtos')
            pasta=Path('artifacts/motor-comercial-20261206')
            (pasta/f'barra-fechada-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
            self.lancar_manual(tab)
            self.abrir_oportunidades(tab)  # Sem abrir sugestões antes: reposicionamento compartilhado.
            self.assertLessEqual(tab.evaluate("document.getElementById('oportunidadesComerciais').getBoundingClientRect().width"),620)
            self.assertGreaterEqual(tab.evaluate("parseFloat(getComputedStyle(document.querySelector('#oportunidadesComerciais h3')).fontSize)"),16)
            self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('#oportunidadesComerciais article')).borderTopWidth"),'2px')
            self.assertTrue(tab.evaluate("document.querySelector('#tabelaProdutos tr td:nth-child(2)').getBoundingClientRect().right<document.getElementById('oportunidadesComerciais').getBoundingClientRect().left"))
            pasta=Path('artifacts/motor-comercial-20261206')
            (pasta/f'barra-final-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
            tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")
            self.assertFalse(tab.evaluate("document.body.classList.contains('sugestoes-venda-abertas')"))

    def test_pedido_quantidade_sem_cortes_e_retorno_temporario_sem_desfazer_interacao(self):
        for largura in (1366,390,320):
            tab=self.navegador()
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
            tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
            tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
            self.assertTrue(tab.evaluate("[...document.querySelectorAll('#sugestoes-cliente-tbody .sugestoes-col-qtd-pedido')].every(td=>{const r=td.getBoundingClientRect();return [...td.querySelectorAll('button,input')].every(e=>{const a=e.getBoundingClientRect();return a.left>=r.left&&a.right<=r.right})})"))
            self.assertLessEqual(tab.evaluate("document.querySelector('#sugestoes-cliente-tbody input').getBoundingClientRect().width"),48)
            tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
            tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
            tab.evaluate("window.scrollTo({top:180,behavior:'instant'})")
            inicio=tab.evaluate('scrollY');requisicoes=self.requisicoes(tab)
            tab.evaluate("document.querySelector('#oportunidadesComerciais [data-incluir]').click()")
            tab.wait("JSON.parse(document.getElementById('itens_json').value).length===1")
            foco=tab.evaluate("document.querySelector('article.oc-foco').dataset.produtoId")
            tab.evaluate('window.previewEstavel=performance.now()+350')
            tab.wait('performance.now()>=previewEstavel')
            inicio=tab.evaluate('scrollY')
            if largura==390:
                tab.evaluate("document.querySelector('article.oc-foco .oc-quantidade button:last-child').click();window.scrollTo({top:250,behavior:'instant'})")
                inicio=tab.evaluate('scrollY')
            tab.evaluate('window.fimEspera=performance.now()+4300')
            tab.wait('performance.now()>=fimEspera',timeout=8)
            self.assertLessEqual(abs(tab.evaluate('scrollY')-inicio),2,dict(largura=largura,inicio=inicio,atual=tab.evaluate('scrollY')))
            self.assertEqual(tab.evaluate("document.querySelector('article.oc-foco').dataset.produtoId"),foco)
            self.assertTrue(tab.evaluate("document.querySelector('.oc-categoria').open"))
            if largura==390:self.assertEqual(tab.evaluate("document.querySelector('article.oc-foco input').value"),'2')
            self.assertEqual(self.requisicoes(tab),requisicoes)
            self.assertTrue(tab.evaluate("document.getElementById('oportunidadesComerciais').open"))

    def test_pedido_acompanha_item_incluido_sem_mover_painel_nem_foco(self):
        for largura in (1366,390,320):
            for quantidadeAnterior in (0,12):
                tab=self.navegador()
                tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
                tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
                if quantidadeAnterior:
                    tab.evaluate("itens=produtos.filter(p=>p.id!=='"+str(self.recuperar.pk)+"').slice(0,12).map(p=>({produto_id:p.id,produto_nome:p.nome,quantidade:'1.000',unidade:p.unidade,preco_unitario:'8.00',valor_total:'8.00',estoque_no_momento:p.estoque,observacao:''}));atualizarTabela()")
                tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
                tab.wait("document.querySelectorAll('#oportunidadesComerciais article').length>=4")
                consultas=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_cliente_id')).length")
                tab.evaluate("document.getElementById('oportunidadesComerciais').scrollTop=120")
                candidato=tab.evaluate("document.querySelectorAll('#oportunidadesComerciais article')[2].dataset.produtoId")
                seguinte=tab.evaluate("document.querySelectorAll('#oportunidadesComerciais article')[3].dataset.produtoId")
                tab.evaluate("document.querySelectorAll('#oportunidadesComerciais article')[2].querySelector('[data-incluir]').click()")
                tab.wait('JSON.parse(document.getElementById("itens_json").value).length==='+str(quantidadeAnterior+1))
                tab.wait("(()=>{const l=document.querySelector('#tbody-itens tr:last-child'),e=l.querySelector('.item-produto'),r=e.getBoundingClientRect(),x=Math.min(r.right-1,r.left+10),y=r.top+r.height/2;return r.top>=0&&r.bottom<=innerHeight&&document.elementFromPoint(x,y)?.closest('#tbody-itens tr')===l})()")
                self.assertTrue(tab.evaluate("document.querySelector('#tbody-itens tr:last-child').classList.contains('item-recem-incluido')"))
                self.assertEqual(tab.evaluate("document.querySelectorAll('#tbody-itens .item-recem-incluido').length"),1)
                self.assertEqual(tab.evaluate("document.querySelector('article.oc-foco').dataset.produtoId"),seguinte)
                self.assertFalse(tab.evaluate("document.querySelector('#oportunidadesComerciais article[data-produto-id=\""+candidato+"\"]')!==null"))
                self.assertTrue(tab.evaluate("document.querySelector('.oc-categoria').open&&document.getElementById('oportunidadesComerciais').open"))
                self.assertGreater(tab.evaluate("document.getElementById('oportunidadesComerciais').scrollTop"),0)
                antes=tab.evaluate("({scroll:document.getElementById('oportunidadesComerciais').scrollTop,foco:document.activeElement.closest('article')?.dataset.produtoId})")
                pasta=Path('artifacts/motor-comercial-20261206')
                (pasta/f'pedido-acompanhar-{largura}-{quantidadeAnterior}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                if quantidadeAnterior:
                    tab.evaluate('window.previewEstavel=performance.now()+350')
                    tab.wait('performance.now()>=previewEstavel')
                    principal=tab.evaluate("({pagina:scrollY,lista:document.getElementById('tabela-wrap').scrollTop})")
                    tab.evaluate('window.fimDestaque=performance.now()+4300')
                    tab.wait('performance.now()>=fimDestaque',timeout=8)
                    self.assertFalse(tab.evaluate("document.querySelector('#tbody-itens .item-recem-incluido')!==null"))
                    depois=tab.evaluate("({scroll:document.getElementById('oportunidadesComerciais').scrollTop,foco:document.activeElement.closest('article')?.dataset.produtoId})")
                    self.assertEqual(antes,depois)
                    self.assertEqual(principal,tab.evaluate("({pagina:scrollY,lista:document.getElementById('tabela-wrap').scrollTop})"))
                self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_cliente_id')).length"),consultas)

    def test_novo_pedido_inclusoes_sucessivas_sem_retorno_e_com_rolagem_manual(self):
        for largura in (1366,390,320):
            tab=self.navegador()
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
            tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
            tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
            tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
            tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
            consultas=tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_cliente_id')).length")
            for n in (1,2):
                tab.evaluate("document.querySelector('#oportunidadesComerciais article.oc-foco [data-incluir]').click()")
                tab.wait('JSON.parse(document.getElementById("itens_json").value).length==='+str(n))
                tab.wait("(()=>{const l=document.querySelector('#tbody-itens tr:last-child'),r=l.querySelector('.item-produto').getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&document.elementFromPoint(r.left+5,r.top+r.height/2)?.closest('tr')===l})()")
                self.assertEqual(tab.evaluate("document.querySelectorAll('#tbody-itens .item-recem-incluido').length"),1)
            tab.evaluate("window.dispatchEvent(new WheelEvent('wheel',{deltaY:-60}));window.scrollBy({top:-50,behavior:'instant'});window.terminoDestaque=performance.now()+4300")
            esperado=tab.evaluate("({pagina:scrollY,lista:document.getElementById('tabela-wrap').scrollTop,painel:document.getElementById('oportunidadesComerciais').scrollTop,foco:document.activeElement.closest('article')?.dataset.produtoId})")
            tab.wait('performance.now()>=terminoDestaque',timeout=8)
            self.assertEqual(esperado,tab.evaluate("({pagina:scrollY,lista:document.getElementById('tabela-wrap').scrollTop,painel:document.getElementById('oportunidadesComerciais').scrollTop,foco:document.activeElement.closest('article')?.dataset.produtoId})"))
            self.assertFalse(tab.evaluate("document.querySelector('#tbody-itens .item-recem-incluido')!==null"))
            self.assertTrue(tab.evaluate("document.getElementById('oportunidadesComerciais').open&&document.querySelector('.oc-categoria').open"))
            self.assertEqual(tab.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_cliente_id')).length"),consultas)

    def test_cabecalho_fixo_nao_encobre_categoria_ou_foco(self):
        for largura in (1366,390,320):
            tab=self.navegador();self.abrir(tab,largura);self.abrir_oportunidades(tab)
            tab.evaluate("document.querySelector('.oc-categoria [data-mais]').click()")
            tab.evaluate("(()=>{const p=document.getElementById('oportunidadesComerciais');p.scrollTop=p.scrollHeight;document.querySelector('.oc-categoria input').focus({preventScroll:true})})()")
            self.assertTrue(tab.evaluate("(()=>{const p=document.getElementById('oportunidadesComerciais'),h=p.querySelector('header').getBoundingClientRect(),c=p.querySelector('article.oc-foco').getBoundingClientRect(),s=p.querySelector('.oc-categoria>summary').getBoundingClientRect();return c.top>=h.bottom&&s.top>=h.bottom&&Math.abs(h.top-p.getBoundingClientRect().top)<=2})()"))

    def test_vendas_desktop_celular_categorias_acoes_contadores_e_nova_compra(self):
        for largura in (1366,390,320):
            tab=self.navegador();self.abrir(tab,largura)
            larguraInicial=tab.evaluate('document.documentElement.scrollWidth')
            self.assertEqual(self.requisicoes(tab),0)
            self.assertEqual(tab.evaluate("getComputedStyle(document.getElementById('btnOportunidadesComerciaisVenda')).backgroundColor"),'rgb(120, 62, 176)')
            self.lancar_manual(tab)
            tab.evaluate("btnSugestoesProdutosVenda.click()")
            tab.wait("document.querySelector('#sugestoesProdutosVenda article')!==null")
            self.assertEqual(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda article').length"),6)
            self.assertEqual(tab.evaluate("document.querySelectorAll('#sugestoesProdutosVenda [data-modo]').length"),0)
            tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-ajustar=\"1\"]').click()")
            self.assertEqual(tab.evaluate("document.querySelector('#sugestoesProdutosVenda input').value"),'2')
            tab.evaluate("document.querySelector('#sugestoesProdutosVenda [data-ajustar=\"-1\"]').click()")
            self.assertEqual(tab.evaluate("document.querySelector('#sugestoesProdutosVenda input').value"),'1')
            self.abrir_oportunidades(tab)
            self.assertFalse(tab.evaluate("document.getElementById('sugestoesProdutosVenda').open"))
            grupos=tab.evaluate("[...document.querySelectorAll('.oc-categoria')].map(g=>({categoria:g.dataset.categoria,aberta:g.open,cards:g.querySelectorAll('article').length}))")
            self.assertTrue(grupos[0]['aberta']);self.assertEqual(grupos[0]['cards'],5)
            self.assertTrue(all(g['cards']<=5 for g in grupos))
            ids=self.conferir_painel(tab);self.assertIn(self.recuperar.pk,ids)
            req=self.requisicoes(tab)
            tab.evaluate("document.querySelector('.oc-categoria [data-mais]').click()")
            self.assertEqual(tab.evaluate("document.querySelector('.oc-categoria').querySelectorAll('article').length"),10)
            self.conferir_painel(tab)
            # Detalhes e quantidades operam inteiramente no navegador.
            tab.evaluate("document.querySelector('.oc-detalhes').open=true;document.querySelector('.oc-quantidade button:last-child').click()")
            self.assertEqual(tab.evaluate("document.querySelector('.oc-quantidade input').value"),'2')
            tab.evaluate("document.querySelector('.oc-quantidade button:first-child').click()")
            self.assertEqual(tab.evaluate("document.querySelector('.oc-quantidade input').value"),'1')
            primeiro=tab.evaluate("document.querySelector('#oportunidadesComerciais article').dataset.produtoId")
            tab.evaluate("document.querySelector('#oportunidadesComerciais [data-incluir]').click()")
            tab.wait("document.querySelectorAll('#tabelaProdutos tr').length===2")
            self.assertNotIn(int(primeiro),self.conferir_painel(tab))
            self.assertIn('1 inclu',tab.evaluate("document.querySelector('.oc-resumo').textContent"))
            self.assertIn('R$ 8,00',tab.evaluate("document.querySelector('.oc-resumo').textContent"))
            self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('article.oc-foco')).borderTopColor"),'rgb(120, 62, 176)')
            tab.evaluate("document.querySelector('#oportunidadesComerciais [data-dispensar]').click()")
            tab.evaluate("document.querySelector('#oportunidadesComerciais .oc-quantidade button:first-child').click()")
            self.assertIn('2 dispensadas',tab.evaluate("document.querySelector('.oc-resumo').textContent"))
            # Permite digitar 0,5 sem dispensar durante a digitacao do primeiro zero.
            tab.evaluate("(()=>{const i=document.querySelector('#oportunidadesComerciais input');i.value='0';i.dispatchEvent(new Event('input'));i.value='0,5';i.dispatchEvent(new Event('input'));})()")
            self.assertEqual(tab.evaluate("document.querySelector('#oportunidadesComerciais input').value"),'0,5')
            tab.evaluate("(()=>{const i=document.querySelector('#oportunidadesComerciais input');i.value='0';i.dispatchEvent(new Event('change'));})()")
            self.assertIn('3 dispensadas',tab.evaluate("document.querySelector('.oc-resumo').textContent"))
            # Concluir uma categoria abre a proxima, sem requisicao adicional.
            tab.evaluate("(()=>{let g=document.querySelector('.oc-categoria');while(g.querySelector('[data-dispensar]')){g.querySelector('[data-dispensar]').click();g=document.querySelector('.oc-categoria');}})()")
            self.assertFalse(tab.evaluate("document.querySelector('.oc-categoria').open"))
            self.assertTrue(tab.evaluate("document.querySelectorAll('.oc-categoria')[1].open"))
            self.assertEqual(self.requisicoes(tab),req)
            self.assertLessEqual(tab.evaluate('document.documentElement.scrollWidth'),larguraInicial)
            self.assertTrue(tab.evaluate("(()=>{const r=document.getElementById('oportunidadesComerciais').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth})()"))
            self.assertEqual(tab.evaluate('window.errosJS'),[])
            pasta=Path('artifacts/motor-comercial-20261206')
            (pasta/f'compacto-vendas-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
            tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")
            self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),2)
            # Nova compra valida exclui mesmo ao reabrir/expandir todas as categorias.
            nova=self.nota(self.sacola,'UN',1,8,dias=0)
            tab.evaluate("document.getElementById('btnOportunidadesComerciaisVenda').click()")
            tab.wait("document.querySelector('#oportunidadesComerciais [role=status]').textContent.includes('oferecer')")
            self.assertNotIn(self.sacola.pk,self.conferir_painel(tab))
            nova.delete()

    def test_pedidos_criacao_edicao_acoes_habituais_e_oportunidades(self):
        tab=self.navegador();pedido=Pedido.objects.create(cliente=self.cliente,data_pedido=self.hoje,total=0)
        for largura in (1366,390,320):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
            for path in (reverse('estoque:pedido_criar')+'?cliente_id=31',reverse('estoque:pedido_editar',args=[pedido.pk])):
                tab.call('Page.navigate',dict(url=self.live_server_url+path))
                tab.wait("document.readyState==='complete'&&!!document.getElementById('btn-oportunidades-cliente')")
                tab.wait("document.querySelector('#sugestoes-cliente-tbody [data-suggestion-quantity]')!==null")
                valor=tab.evaluate("document.querySelector('#sugestoes-cliente-tbody input').value")
                tab.evaluate("document.querySelector('[data-sugestao-passo=\"1\"]').click()")
                self.assertEqual(float(tab.evaluate("document.querySelector('#sugestoes-cliente-tbody input').value").replace(',','.')),float(valor.replace(',','.'))+1)
                tab.evaluate("document.querySelector('[data-sugestao-passo=\"-1\"]').click()")
                self.assertEqual(tab.evaluate("document.querySelector('#sugestoes-cliente-tbody input').value"),valor)
                self.assertEqual(self.requisicoes(tab),0)
                tab.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
                tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
                self.conferir_painel(tab);req=self.requisicoes(tab)
                tab.evaluate("document.querySelector('#oportunidadesComerciais .oc-quantidade button:last-child').click();document.querySelector('#oportunidadesComerciais [data-incluir]').click()")
                tab.wait("JSON.parse(document.getElementById('itens_json').value).length===1")
                self.assertIn('R$ 16,00',tab.evaluate("document.querySelector('.oc-resumo').textContent"))
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-dispensar]').click()")
                self.assertEqual(self.requisicoes(tab),req)
                self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
                self.assertEqual(tab.evaluate('window.errosJS||[]'),[])
                pasta=Path('artifacts/motor-comercial-20261206')
                (pasta/f'compacto-pedido-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))

    def test_falha_resposta_antiga_pagamento_sincronizacao_sem_interferir_na_nota(self):
        tab=self.navegador();self.abrir(tab,390);self.lancar_manual(tab)
        tab.call('Network.setBlockedURLs',dict(urls=['*oportunidades=1*']))
        tab.evaluate("document.getElementById('btnOportunidadesComerciaisVenda').click()")
        tab.wait("document.querySelector('#oportunidadesComerciais [role=status]')?.textContent.includes('indispon')")
        self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),1)

        tab.call('Network.setBlockedURLs',dict(urls=[]))
        tab.evaluate("document.querySelector('#oportunidadesComerciais [data-atualizar]').click()")
        tab.wait("document.querySelector('#oportunidadesComerciais article')!==null")
        tab.evaluate("document.querySelector('#oportunidadesComerciais [data-incluir]').click()")
        tab.wait("document.querySelectorAll('#tabelaProdutos tr').length===2")
        tab.evaluate("document.querySelector('#tabelaProdutos tr:last-child').dataset.quantidade='3';document.querySelector('#tabelaProdutos tr:last-child').dataset.valorTotal='24.00'")
        tab.wait("document.querySelector('.oc-resumo').textContent.includes('R$ 24,00')")
        tab.evaluate("document.querySelector('#tabelaProdutos tr:last-child').remove()")
        tab.wait("document.querySelector('.oc-resumo').textContent.includes('0 inclu')")
        # Mudanca de pagamento refaz apenas a consulta necessaria com preco vigente.
        tab.evaluate("tipoVenda.value=Array.from(tipoVenda.options).find(o=>/prazo/i.test(o.value)).value;tipoVenda.dispatchEvent(new Event('change',{bubbles:true}))")
        tab.wait("document.querySelector('.oc-preco')?.textContent.includes('9,00')")
        tab.evaluate("(()=>{const original=fetch;window.fetch=(...a)=>a[0].toString().includes('oportunidades=1')?new Promise(r=>setTimeout(r,500)).then(()=>original(...a)):original(...a)})();document.querySelector('#oportunidadesComerciais [data-atualizar]').click();clienteId.value='"+str(self.cliente2.pk)+"';clienteId.dispatchEvent(new Event('change',{bubbles:true}));")
        tab.evaluate('new Promise(r=>setTimeout(r,900))')
        self.assertEqual(tab.evaluate("document.querySelectorAll('#oportunidadesComerciais article').length"),0)
        self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),1)

    def test_ultimo_atalho_escolhido_prevalece_ao_carregar_scripts(self):
        tab=self.navegador();self.abrir(tab,390)
        # Retem o onload habitual para simular chegada dos scripts fora de ordem.
        tab.evaluate("(()=>{const append=document.head.appendChild.bind(document.head);document.head.appendChild=e=>{if(e.tagName==='SCRIPT'&&e.src.includes('sugestoes-venda.js')){const fim=e.onload;e.onload=()=>{window.liberarHabitual=fim;};}return append(e);};})();btnSugestoesProdutosVenda.click()")
        tab.wait("typeof window.liberarHabitual==='function'")
        self.abrir_oportunidades(tab)
        tab.evaluate('window.liberarHabitual()')
        self.assertTrue(tab.evaluate("document.getElementById('oportunidadesComerciais').open"))
        self.assertFalse(tab.evaluate("document.getElementById('sugestoesProdutosVenda').open"))
        self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),0)

    def test_pedido_erro_de_rede_e_tempo_excedido_preservam_itens_e_permitem_nova_consulta(self):
        tab=self.navegador()
        tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
        tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
        tab.evaluate("document.querySelector('#sugestoes-cliente-tbody [data-suggestion-add]').click()")
        tab.wait("JSON.parse(document.getElementById('itens_json').value).length===1")
        itensAntes=tab.evaluate("document.getElementById('itens_json').value")
        tab.evaluate("(()=>{const f=fetch;window.fetchOriginal=f;window.fetch=(u,o)=>String(u).includes('sugestoes_cliente_id')?Promise.reject(new DOMException('simulado','AbortError')):f(u,o);})();document.getElementById('btn-sugestoes-usar').click()")
        tab.wait("document.getElementById('sugestoes-cliente-vazio').textContent.includes('excedeu o tempo')")
        self.assertEqual(tab.evaluate("document.getElementById('itens_json').value"),itensAntes)
        tab.evaluate("window.fetch=(u,o)=>String(u).includes('sugestoes_cliente_id')?Promise.resolve(new Response('<html>erro</html>',{headers:{'Content-Type':'text/html'}})):window.fetchOriginal(u,o);document.getElementById('btn-sugestoes-usar').click()")
        tab.wait("document.getElementById('sugestoes-cliente-vazio').textContent.includes('dados v')")
        tab.evaluate("window.fetch=window.fetchOriginal;document.getElementById('btn-sugestoes-usar').click()")
        tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
        self.assertEqual(tab.evaluate("document.getElementById('itens_json').value"),itensAntes)

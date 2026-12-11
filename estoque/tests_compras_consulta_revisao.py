"""Consulta e modal reais, somente em banco descartável e com produtos fictícios."""
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from offline.browser_support import Chrome
from .models import Compra, ItemCompra, Produto, Fornecedor, MovimentoFinanceiro, MovimentacaoEstoqueManual
from .tests_revisao_precos_posterior import RevisaoPrecosPosteriorTests
from .tests_precos_seletivos import SeletivosFixture

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


class ConsultaFixture:
    novo_item = RevisaoPrecosPosteriorTests.novo_item
    payload = RevisaoPrecosPosteriorTests.payload
    precos = RevisaoPrecosPosteriorTests.precos

    def setUp(self):
        RevisaoPrecosPosteriorTests.setUp(self)
        self.fornecedor = Fornecedor.objects.create(nome='Fornecedor fictício da revisão')
        self.compra.fornecedor = self.fornecedor
        self.compra.total = 18
        self.compra.save(update_fields=['fornecedor', 'total'])
        self.segundo = Produto.objects.create(nome='Segundo fictício', preco_compra=9,
            preco_vista=12, preco_prazo=14, preco_venda=12, quantidade=10)
        self.item_segundo = ItemCompra.objects.create(compra=self.compra, produto=self.segundo,
            quantidade=1, preco_unitario=9, preco_compra_anterior=8, valor_total=9)
        self.outra = Compra.objects.create(data_compra=timezone.localdate(), fornecedor=self.fornecedor,
            total=9, status='finalizada', revisao_precos_pendente=True, estoque_entrada_realizada=True)
        self.item_outra = ItemCompra.objects.create(compra=self.outra, produto=self.produto,
            quantidade=1, preco_unitario=9, preco_compra_anterior=7, valor_total=9)
        self.lista = reverse('estoque:compras_lista')

    def protegido(self):
        return (list(Produto.objects.order_by('pk').values()),
            list(MovimentoFinanceiro.objects.values()), list(MovimentacaoEstoqueManual.objects.values()))


class ConsultaRevisaoTests(ConsultaFixture, TestCase):
    def test_mesmos_precos_marcados_confirmam_sem_alterar_cadastro_ou_outros_dados(self):
        Produto.objects.filter(pk=self.produto.pk).update(preco_vista=Decimal('12.50'),preco_venda=Decimal('12.50'),preco_prazo=12)
        antes=self.protegido()
        dados=self.payload(**self.precos(['preco_vista','preco_prazo'],['12,50','12,00']))
        response=self.client.post(self.url,dados)
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()['pendentes_compra'],1)
        self.item.refresh_from_db();self.assertTrue(self.item.revisao_preco_concluida)
        self.compra.refresh_from_db();self.assertTrue(self.compra.revisao_precos_pendente)
        self.assertEqual(self.protegido(),antes)

    def test_sem_precos_marcados_nao_confirma_implicitamente(self):
        antes=self.protegido()
        dados=self.payload()
        dados['decisao_precos']='alterar'
        response=self.client.post(self.url,dados)
        self.assertEqual(response.status_code,400)
        self.item.refresh_from_db();self.assertFalse(self.item.revisao_preco_concluida)
        self.assertEqual(self.protegido(),antes)

    def test_confirmar_mesmo_preco_invalido_continua_bloqueado(self):
        Produto.objects.filter(pk=self.produto.pk).update(preco_compra=13,preco_compra_fracionado=Decimal('6.50'))
        ItemCompra.objects.filter(pk=self.item.pk).update(preco_unitario=13)
        antes=self.protegido()
        response=self.client.post(self.url,self.payload(**self.precos(['preco_vista'],['12,00'])))
        self.assertEqual(response.status_code,400)
        self.item.refresh_from_db();self.assertFalse(self.item.revisao_preco_concluida)
        self.assertEqual(self.protegido(),antes)

    def test_contadores_totais_e_avisos_desktop_mobile_sem_gravar(self):
        antes = self.protegido()
        response = self.client.get(self.lista)
        self.assertEqual(response.status_code, 200)
        compras = {c.pk:c for c in response.context['compras']}
        self.assertEqual(compras[self.compra.pk].revisao_precos_pendentes_qtd, 2)
        self.assertEqual(compras[self.compra.pk].total_lista, 18)
        self.assertEqual(compras[self.outra.pk].revisao_precos_pendentes_qtd, 1)
        self.assertContains(response, f'data-revisar-precos-compra="{self.compra.pk}"', count=2)
        self.assertContains(response, 'id="revisaoPrecosPosterior"', count=1)
        self.assertEqual(self.protegido(), antes)

    def test_filtro_backend_restrito_e_fila_geral_preservada(self):
        dados = self.client.get(self.consulta, {'compra_id':self.compra.pk}).json()
        self.assertEqual((dados['produtos'],dados['compras']), (2,1))
        self.assertEqual({i['compra_id'] for i in dados['itens']}, {self.compra.pk})
        geral = self.client.get(self.consulta).json()
        self.assertEqual((geral['produtos'],geral['compras']), (3,2))
        for valor in ('', 'abc', '-1', '0'):
            self.assertEqual(self.client.get(self.consulta, {'compra_id':valor}).status_code, 400)

    def test_manter_conclui_so_item_contador_confirmado_sem_mudar_preco_estoque_financeiro(self):
        antes = self.protegido()
        response = self.client.post(self.url, self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()['compra_id'],response.json()['pendentes_compra']), (self.compra.pk,1))
        self.assertEqual(self.protegido(), antes)
        self.compra.refresh_from_db(); self.outra.refresh_from_db()
        self.assertTrue(self.compra.revisao_precos_pendente)
        self.assertTrue(self.outra.revisao_precos_pendente)
        self.assertEqual(self.compra.status,'finalizada')
        dados = self.payload(item_id=self.item_segundo.pk,produto_id=self.segundo.pk)
        from .services.decisoes_precos_compra import preparar_posterior
        dados['previa_decisao_precos'] = preparar_posterior(self.compra,self.operador)[f'p:{self.segundo.pk}']
        self.assertEqual(self.client.post(self.url,dados).json()['pendentes_compra'],0)
        self.assertNotContains(self.client.get(self.lista),f'data-revisar-precos-compra="{self.compra.pk}"')
        self.assertContains(self.client.get(self.lista),f'data-revisar-precos-compra="{self.outra.pk}"',count=2)
        self.assertEqual(self.protegido(),antes)

    def test_compra_posterior_e_previa_desatualizada_continuam_protegidas(self):
        dados = self.payload(**self.precos(['preco_vista'],['15']))
        Produto.objects.filter(pk=self.produto.pk).update(preco_compra=10)
        antes = self.protegido()
        atual=self.client.get(self.consulta,{'compra_id':self.compra.pk}).json()['itens'][0]
        self.assertTrue(atual['custo_desatualizado'])
        self.assertEqual(atual['custo_cadastro_atual'],'10.00')
        self.assertEqual(self.client.post(self.url,dados).status_code,400)
        self.item.refresh_from_db();self.assertFalse(self.item.revisao_preco_concluida)
        self.assertEqual(self.protegido(),antes)
        # Uma prévia nova também não autoriza reajustar a compra antiga sobre outro custo.
        dados=self.payload(**self.precos(['preco_vista'],['15']))
        self.assertEqual(self.client.post(self.url,dados).status_code,400)
        self.assertEqual(self.protegido(),antes)

    def test_listagem_nao_adiciona_consultas_por_compra(self):
        def medir():
            self.client.get(self.lista)
            with CaptureQueriesContext(connection) as queries:
                response=self.client.get(self.lista)
            self.assertEqual(response.status_code,200)
            return len(queries)
        pequeno=medir()
        for _ in range(18):
            c=Compra.objects.create(data_compra=timezone.localdate(),status='finalizada',revisao_precos_pendente=True)
            ItemCompra.objects.create(compra=c,produto=self.produto,quantidade=1,preco_unitario=9,
                preco_compra_anterior=8,valor_total=9)
        grande=medir()
        self.assertEqual(grande,pequeno)
        print(f'Consulta fictícia: 2 compras={pequeno} SQL; 20 compras={grande} SQL.')


class ConsultaRevisaoVinculadosTests(SeletivosFixture, TestCase):
    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Permission
        self.operador.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='estoque',codename__in=('view_compra','view_produto')))

    def test_uma_decisao_do_grupo_resolve_so_a_compra_e_conta_todos_produtos(self):
        compra,itens=self.compra((0,1))
        outra,_=self.compra((0,))
        url=reverse('estoque:revisao_precos_posterior_pendentes')
        response=self.client.get(url,{'compra_id':compra.pk})
        self.assertEqual(response.status_code,200,response.content)
        dados=response.json()
        self.assertEqual(dados['produtos'],2)
        self.assertEqual(len(dados['itens']),1)
        item=dados['itens'][0]
        self.assertEqual(set(item['grupo_precos']['comprados']),{p.pk for p in self.produtos[:2]})
        antes=self.estado()
        manter=dict(compra_id=compra.pk,item_id=itens[0].pk,produto_id=itens[0].produto_id,
            previa_decisao_precos=item['previa_decisao_precos'],decisao_precos='manter')
        response=self.client.post(reverse('estoque:revisao_precos_posterior_salvar'),manter)
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()['pendentes_compra'],0)
        self.assertEqual(self.estado(),antes)
        outra.refresh_from_db();self.assertTrue(outra.revisao_precos_pendente)
        self.assertFalse(compra.itens.filter(revisao_preco_concluida=False).exists())

    def test_confirmar_mesmo_preco_vinculado_nao_propaga_nem_altera_versao_do_grupo(self):
        compra,itens=self.compra((0,1))
        item=self.client.get(reverse('estoque:revisao_precos_posterior_pendentes'),{'compra_id':compra.pk}).json()['itens'][0]
        antes=self.estado()
        grupo_antes=type(self.grupo).objects.values().get(pk=self.grupo.pk)
        dados=dict(compra_id=compra.pk,item_id=itens[0].pk,produto_id=itens[0].produto_id,
            previa_decisao_precos=item['previa_decisao_precos'],decisao_precos='alterar',
            **{'atualizar_preco_venda_produto_ids[]':[str(itens[0].produto_id)],
               'atualizar_preco_venda_nomes[]':['preco_vista'],
               'atualizar_preco_venda_valores[]':[item['produto']['preco_vista']]})
        response=self.client.post(reverse('estoque:revisao_precos_posterior_salvar'),dados)
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()['pendentes_compra'],0)
        self.assertFalse(compra.itens.filter(revisao_preco_concluida=False).exists())
        self.assertEqual(self.estado(),antes)
        self.assertEqual(type(self.grupo).objects.values().get(pk=self.grupo.pk),grupo_antes)

    def test_previa_do_grupo_fica_invalida_apos_alteracao_posterior(self):
        compra,itens=self.compra((0,1))
        response=self.client.get(reverse('estoque:revisao_precos_posterior_pendentes'),{'compra_id':compra.pk})
        self.assertEqual(response.status_code,200,response.content)
        dados=response.json()['itens'][0]
        manter=dict(compra_id=compra.pk,item_id=itens[0].pk,produto_id=itens[0].produto_id,
            previa_decisao_precos=dados['previa_decisao_precos'],decisao_precos='manter')
        self.alterar()
        antes=self.estado()
        response=self.client.post(reverse('estoque:revisao_precos_posterior_salvar'),manter)
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.estado(),antes)
        self.assertTrue(compra.itens.filter(revisao_preco_concluida=False).exists())


@skipUnless(Path(CHROME).is_file(),'Chrome indisponível')
class ConsultaRevisaoBrowserTests(ConsultaFixture, StaticLiveServerTestCase):
    def navegador(self):
        profile=TemporaryDirectory(prefix='compras-revisao-consulta-',ignore_cleanup_errors=True)
        self.addCleanup(profile.cleanup)
        chrome=Chrome(CHROME,profile.name).start();self.addCleanup(chrome.stop)
        tab=chrome.tab();tab.call('Network.enable')
        tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
        self.pagina=self.live_server_url+self.lista+'?compra='+str(self.compra.pk)+'&fornecedor=Fornecedor&data_inicio='+str(timezone.localdate())
        tab.call('Page.navigate',{'url':self.pagina})
        tab.wait('!!document.querySelector("[data-revisar-precos-compra]")')
        return tab

    def abrir(self,tab):
        tab.evaluate("[...document.querySelectorAll('[data-revisar-precos-compra]')].find(b=>b.offsetParent!==null).click()")
        tab.wait('!document.getElementById("rpManter").hidden && !document.getElementById("rpManter").disabled')

    def test_responsivo_escopo_filtros_erro_manter_e_contadores_confirmados(self):
        tab=self.navegador()
        for largura in (1366,390,320):
            tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<600})
            self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            self.assertTrue(tab.evaluate("[...document.querySelectorAll('[data-revisar-precos-compra]')].some(b=>b.offsetParent!==null)"))
            estilo=tab.evaluate("(()=>{const e=[...document.querySelectorAll('.compras-lista-fornecedor')].find(e=>e.offsetParent!==null);const s=getComputedStyle(e);return {tamanho:s.fontSize,peso:s.fontWeight,cor:s.color}})()")
            self.assertEqual(estilo,dict(tamanho='18px',peso='800',cor='rgb(23, 59, 99)'))
        prefixo='revisao-precos-posterior:incerta:v1:'+str(self.operador.pk)+':'
        chave=prefixo+f'{self.outra.pk}:{self.item_outra.pk}:{self.produto.pk}'
        marcador=dict(compra_id=str(self.outra.pk),item_id=str(self.item_outra.pk),produto_id=str(self.produto.pk))
        tab.evaluate('sessionStorage.setItem('+json.dumps(chave)+','+json.dumps(json.dumps(marcador))+')')
        tab.evaluate("window.fetchRevisao=fetch;window.postRevisao=0;window.primeiraFalha=true;window.urlsRevisao=[];window.fetch=async(u,o)=>{urlsRevisao.push(String(u));if(o?.method==='POST'){postRevisao++;if(primeiraFalha){primeiraFalha=false;return new Response(JSON.stringify({erro:'Falha fictícia: valores preservados'}),{status:400,headers:{'Content-Type':'application/json'}});}}return fetchRevisao(u,o)}")
        self.abrir(tab)
        self.assertEqual(tab.evaluate('location.href'),self.pagina)
        self.assertTrue(tab.evaluate('sessionStorage.getItem('+json.dumps(chave)+')!==null'))
        self.assertTrue(all('compra_id='+str(self.compra.pk) in u for u in tab.evaluate('urlsRevisao') if 'pendentes' in u))
        tab.evaluate('document.getElementById("rpManter").click()')
        tab.wait('document.getElementById("rpErro").textContent.includes("Falha fictícia")')
        self.assertEqual(tab.evaluate("document.querySelector('[data-revisao-compra-quantidade]').textContent"),'2')
        self.abrir_estado_e_manter(tab)
        tab.wait("document.querySelector('[data-revisao-compra-quantidade]').textContent==='1'")
        tab.wait('!document.getElementById("rpDepois").disabled')
        tab.evaluate('document.getElementById("rpDepois").click()')
        self.assertFalse(tab.evaluate('document.getElementById("revisaoPrecosPosterior").classList.contains("visivel")'))
        self.assertEqual(tab.evaluate('location.href'),self.pagina)
        self.assertEqual(tab.evaluate('document.getElementById("buscaCompraNumero").value') if tab.evaluate('!!document.getElementById("buscaCompraNumero")') else tab.evaluate('document.querySelector("[name=compra]").value'),str(self.compra.pk))
        self.abrir(tab)
        self.abrir_estado_e_manter(tab)
        tab.wait('document.querySelectorAll("[data-revisar-precos-compra]").length===0')
        self.assertEqual(tab.evaluate('location.href'),self.pagina)
        self.assertTrue(tab.evaluate('sessionStorage.getItem('+json.dumps(chave)+')!==null'))
        self.assertEqual(tab.evaluate('postRevisao'),3)
        self.assertEqual(self.client.get(self.consulta).json()['compras'],1)
        self.outra.refresh_from_db();self.assertTrue(self.outra.revisao_precos_pendente)

    def abrir_estado_e_manter(self,tab):
        tab.wait('!document.getElementById("rpManter").disabled')
        tab.evaluate('document.getElementById("rpManter").click();document.getElementById("rpManter").click()')

    def test_resposta_perdida_preserva_aviso_e_consulta_estado_sem_reenviar(self):
        tab=self.navegador();self.abrir(tab)
        tab.evaluate("window.fetchRevisao=fetch;window.postsPerdidos=0;window.fetch=async(u,o)=>{const r=await fetchRevisao(u,o);if(o?.method==='POST'){postsPerdidos++;throw new Error('Resposta fictícia perdida');}return r;}")
        tab.evaluate('document.getElementById("rpManter").click()')
        tab.wait('!document.getElementById("rpVerificar").hidden')
        self.assertEqual(tab.evaluate("document.querySelector('[data-revisao-compra-quantidade]').textContent"),'2')
        tab.evaluate('document.getElementById("rpVerificar").click()')
        tab.wait("document.querySelector('[data-revisao-compra-quantidade]').textContent==='1'")
        self.assertEqual(tab.evaluate('postsPerdidos'),1)
        self.assertEqual(tab.evaluate('location.href'),self.pagina)

    def test_custo_posterior_avisa_bloqueia_reajuste_e_permite_manter_precos_validos(self):
        Produto.objects.filter(pk=self.produto.pk).update(preco_compra=10,preco_compra_fracionado=5)
        antes=self.protegido()
        tab=self.navegador();self.abrir(tab)
        self.assertIn('foi alterado após esta compra',tab.evaluate('document.getElementById("rpLista").textContent'))
        self.assertTrue(tab.evaluate('document.getElementById("rpSalvar").disabled'))
        self.assertFalse(tab.evaluate('document.getElementById("rpManter").disabled'))
        tab.evaluate('document.getElementById("rpManter").click()')
        tab.wait("document.querySelector('[data-revisao-compra-quantidade]').textContent==='1'")
        self.assertEqual(self.protegido(),antes)

    def confirmar_campos_iguais(self,largura,usar_enter=False):
        Produto.objects.filter(pk=self.produto.pk).update(preco_vista=Decimal('12.50'),preco_venda=Decimal('12.50'),preco_prazo=12)
        antes=self.protegido()
        tab=self.navegador()
        tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<600})
        self.abrir(tab)
        atuais={k:str(v) for k,v in antes[0][0].items() if k in ('preco_vista','preco_prazo','preco_vista_fracionado','preco_prazo_fracionado')}
        tab.evaluate("window.precoAtualFicticio="+json.dumps(atuais)+";document.querySelectorAll('#rpLista .rp-compras-preco-simulador[data-campo-preco]').forEach(s=>{const input=s.querySelector('.campoNovoPrecoVendaCompra');input.value=precoAtualFicticio[s.dataset.campoPreco].replace('.',',');s.querySelector('.marcarAtualizarVendaCompra').checked=true;input.dispatchEvent(new Event('input',{bubbles:true}));});")
        if usar_enter:
            tab.evaluate("[...document.querySelectorAll('#rpLista input[type=text]')].at(-1).focus()")
            def enter():
                for tipo in ('keyDown','keyUp'):
                    tab.call('Input.dispatchKeyEvent',{'type':tipo,'key':'Enter','code':'Enter','windowsVirtualKeyCode':13,**({'text':'\r'} if tipo=='keyDown' else {})})
            enter()
            self.assertTrue(tab.evaluate('document.activeElement===document.getElementById("rpSalvar")'))
            enter()
        else:
            tab.evaluate('document.getElementById("rpSalvar").click()')
        tab.wait("document.querySelector('[data-revisao-compra-quantidade]').textContent==='1'")
        tab.wait('!document.getElementById("rpDepois").disabled')
        self.assertEqual(self.protegido(),antes)
        self.item.refresh_from_db();self.assertTrue(self.item.revisao_preco_concluida)
        self.assertIn(self.segundo.nome,tab.evaluate('document.getElementById("rpLista").textContent'))
        self.assertNotIn('escolha Manter',tab.evaluate('document.getElementById("rpErro").textContent'))

    def test_botao_confirma_precos_iguais_marcados_e_avanca_desktop(self):
        self.confirmar_campos_iguais(1366)

    def test_enter_confirma_precos_iguais_marcados_e_avanca_mobile(self):
        self.confirmar_campos_iguais(390,usar_enter=True)

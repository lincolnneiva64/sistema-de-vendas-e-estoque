"""Jornada de listas com dados sintéticos, sem servidor operacional."""
import base64
import os
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from uuid import uuid4

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from estoque import models as m
from . import tests_compras_rua as compras
from . import tests_modo_rua as rua
from .rua_descarga import processar

EDITOR='/compras/sugestao-fornecedor/'


class Olinda(compras.Compras):
    def setUp(self):
        super().setUp()
        self.a.itens.all().delete()
        self.a.fornecedor.nome='Olinda'
        self.a.fornecedor.save()
        self.a.total_lista=Decimal('97.90')
        self.a.total_sugerido_original=Decimal('71.20')
        self.a.save()
        self.cores=[]
        for cor,q in zip(('Amarelo','Marrom','Verde','Vermelho'),(5,5,5,7)):
            p=m.Produto.objects.create(preco_vista=8,preco_prazo=9,preco_venda=8,nome='Sazon '+cor,quantidade=0,estoque_minimo=4,
                unidade_compra='PCT',unidade_venda_1='PCT',preco_compra='4.45')
            self.cores.append(p)
            m.ProdutoFornecedor.objects.create(produto=p,fornecedor=self.b.fornecedor)
            m.ItemListaCompraFornecedor.objects.create(lista=self.a,produto=p,estoque_atual=9,unidade='PCT',
                quantidade_sugerida=4,quantidade_final=q,preco_compra='4.45',total=Decimal('4.45')*q)
        self.extra=[m.Produto.objects.create(preco_vista=8,preco_prazo=9,preco_venda=8,nome='Extra '+str(n),unidade_compra='KG',preco_compra=2) for n in range(2)]

    def efeitos(self):
        return (list(m.Produto.objects.order_by('pk').values_list('pk','quantidade','preco_compra')),
                m.Compra.objects.count(),m.ContaPagar.objects.count(),m.MovimentoFinanceiro.objects.count())


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ListasTests(Olinda,TransactionTestCase):
    def comando(self):
        d=self.carga()
        data=d['listas_rua']
        model=data['bases'][str(self.a.pk)]
        for item in model['itens']:
            item['assinatura']=data['produtos'][str(item['produto'])]['assinatura']
        model.update(total='97.90',carga=d['carga_id'],selo=data['selo'])
        return dict(operation_id=str(uuid4()),aggregate_id=str(uuid4()),device_id=d['device_id'],
            actor_id=str(self.user.pk),environment_id=d['environment_id'],type='modo_rua.lista',
            payload=model,schema_version=1,created_at=timezone.now().isoformat(),sequence=1)

    def test_isolamento(self):
        cmd=self.comando()
        cmd['device_id']=str(uuid4())
        self.assertEqual(processar(cmd,self.user)[1],409)
        self.assertEqual(self.a.itens.count(),4)

    def test_concorrencia(self):
        cmd=self.comando()
        item=self.a.itens.first()
        for campo,valor in [('preco_compra',6),('quantidade_final',8),('conferido',True)]:
            m.ItemListaCompraFornecedor.objects.filter(pk=item.pk).update(**{campo:valor})
            self.assertEqual(processar(cmd,self.user)[1],409)
            m.ItemListaCompraFornecedor.objects.filter(pk=item.pk).update(**{campo:getattr(item,campo)})
        for campo,valor in [('coleta_mobile',{'versao':1}),('status','cancelada'),('status','finalizada'),('observacao','Roseli')]:
            m.ListaCompraFornecedor.objects.filter(pk=self.a.pk).update(**{campo:valor})
            self.assertEqual(processar(cmd,self.user)[1],409)
            m.ListaCompraFornecedor.objects.filter(pk=self.a.pk).update(**{campo:getattr(self.a,campo)})
        p=self.cores[0]
        for campo,valor in [('ativo',False),('excluido',True),('unidade_compra','CX'),('fator_conversao',17)]:
            m.Produto.objects.filter(pk=p.pk).update(**{campo:valor})
            self.assertEqual(processar(cmd,self.user)[1],409)
            m.Produto.objects.filter(pk=p.pk).update(**{campo:getattr(p,campo)})
        compra=m.Compra.objects.create(lista_fornecedor=self.a,data_compra=self.dia)
        self.assertEqual(processar(cmd,self.user)[1],409)
        m.Compra.objects.filter(pk=compra.pk).update(cancelada=True)
        m.Produto.objects.filter(pk=p.pk).update(quantidade=1)
        result,status=processar(cmd,self.user)
        self.assertEqual(status,200,result)
        self.assertEqual(processar(cmd,self.user),(result,200))

    def test_cinquenta(self):
        m.Produto.objects.bulk_create([m.Produto(nome='Lote '+str(i),unidade_compra='KG',preco_compra=2) for i in range(50)])
        d=self.carga()['listas_rua']
        cmd=self.comando()
        rows=[dict(id=None,produto=int(pk),qtd='1.125',preco='2.00',estado='pendente',unidade='KG',
             estoque=0,minimo=0,vendido=0,pedidos=0,sugestao=0,assinatura=p['assinatura'])
             for pk,p in d['produtos'].items() if p['nome'].startswith('Lote ')]
        cmd['payload'].update(id=None,itens=rows,total='112.50',dia=d['hoje'])
        result,status=processar(cmd,self.user)
        self.assertEqual(status,200,result)
        self.assertEqual(m.ItemListaCompraFornecedor.objects.filter(lista_id=result['record_id']).count(),50)


@skipUnless(Path(rua.CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ListasBrowser(Olinda,StaticLiveServerTestCase):
    open=compras.ComprasBrowser.open
    loaded=compras.ComprasBrowser.loaded

    def foto(self,t,nome,selector):
        t.evaluate(f'document.querySelector("{selector}").scrollIntoView({{behavior:"instant",block:"start"}});true')
        self.assertTrue(t.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
        if os.environ.get('RUA_FOTOS'):
            path=Path(os.environ['RUA_FOTOS'])
            path.mkdir(exist_ok=True,parents=True)
            (path/(nome+'.png')).write_bytes(base64.b64decode(t.call('Page.captureScreenshot',{'format':'png'})['data']))

    def test_cinquenta_no_celular(self):
        produtos=m.Produto.objects.bulk_create([m.Produto(nome=f'Pacote {i}',unidade_compra='KG',
            preco_compra=2,quantidade=0,estoque_minimo=1) for i in range(50)])
        m.ItemListaCompraFornecedor.objects.bulk_create([m.ItemListaCompraFornecedor(
            lista=self.b,produto=p,unidade='KG',quantidade_final='1.125',preco_compra=2,total='2.25') for p in produtos])
        with TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            c=rua.Chrome(rua.CHROME,profile).start()
            try:
                t=self.open(c)
                self.loaded(t)
                t.call('Emulation.setDeviceMetricsOverride',dict(width=360,height=800,mobile=True,deviceScaleFactor=1))
                t.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=-1,uploadThroughput=-1))
                t.call('Page.navigate',dict(url=self.live_server_url+EDITOR+'#'+str(self.b.pk)))
                t.wait('document.querySelectorAll(".lr-card").length===51')
                self.assertTrue(t.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                t.evaluate('document.querySelector(".lr-card:last-child .lr-actions button:nth-child(2)").click();true')
                t.wait('document.querySelector("#lr-status").textContent.includes("Rascunho salvo")')
                t.call('Page.reload')
                t.wait('!!document.querySelector(".lr-card:last-child.lr-pego")')
            finally:
                c.stop()

    def test_rascunho_e_conflito(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            c=rua.Chrome(rua.CHROME,profile).start()
            try:
                t=self.open(c)
                self.loaded(t)
                url=self.live_server_url+EDITOR+'#'+str(self.a.pk)
                t.call('Page.navigate',dict(url=url))
                t.wait('!!document.querySelector(".lr-card input")')
                t.evaluate('document.querySelector(".lr-card .lr-actions button:nth-child(2)").click();true')
                t.wait('document.querySelector("#lr-status").innerText.includes("Rascunho salvo")')
                unload='(async()=>await (await import("/static/offline/rua-descarga.js")).unload())()'
                self.assertEqual(t.evaluate(unload)['pendentes'],1)
                t.call('Page.reload')
                t.wait('!!document.querySelector(".lr-pego")')
                t.evaluate('document.querySelector("#lr-salvar").click();true')
                t.wait('document.querySelector("#lr-status").innerText.includes("para descarga")')
                m.ListaCompraFornecedor.objects.filter(pk=self.a.pk).update(observacao='Roseli')
                result=t.evaluate(unload)
                self.assertEqual(result['pendentes'],1,result)
                t.call('Page.reload')
                t.wait('document.querySelector("#lr-copia")?.hidden===false')
                self.assertTrue(t.evaluate('document.querySelector("#lista-rua fieldset").disabled'))
                t.evaluate('window.confirm=()=>true;document.querySelector("#lr-copia").click();true')
                t.wait('!!document.querySelector(".lr-pego")&&!document.querySelector("#lista-rua fieldset").disabled')
                self.a.refresh_from_db()
                self.assertEqual(self.a.observacao,'Roseli')
                self.assertEqual(m.ListaCompraFornecedor.objects.count(),2)
            finally:
                c.stop()

    def test_jornada(self):
        before=self.efeitos()
        with TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            c=rua.Chrome(rua.CHROME,profile).start()
            try:
                t=self.open(c)
                t.call('Emulation.setDeviceMetricsOverride',dict(width=390,height=844,mobile=True,deviceScaleFactor=1))
                t.call('Page.navigate',dict(url=self.live_server_url+compras.INDEX+str(self.a.pk)+'/editar/'))
                t.wait('document.querySelectorAll(".sugestao-mobile-card").length>=4 && !!window.coletaLista')
                self.foto(t,'online','#mobileSugestaoProdutos .sugestao-mobile-card')
                t.call('Page.navigate',dict(url=self.live_server_url+'/modo-rua/'))
                t.wait('!!document.querySelector("#rua-load") && !document.querySelector("#rua-load").disabled')
                self.loaded(t)
                def rede(offline):
                    for alvo in (t,c.worker(self.live_server_url+'/service-worker.js')):
                        alvo.call('Network.enable')
                        alvo.call('Network.emulateNetworkConditions',dict(offline=offline,latency=0,downloadThroughput=-1,uploadThroughput=-1))
                def ir(url,ready):
                    t.call('Page.navigate',dict(url=self.live_server_url+url))
                    try:t.wait(ready)
                    except AssertionError:
                        self.fail(t.evaluate('document.body.innerText.slice(0,600)'))
                def clicar(s):
                    t.evaluate(f'document.querySelector("{s}").click();true')
                def digitar(s,val):
                    t.evaluate(f'{{let e=document.querySelector("{s}");e.value="{val}";e.dispatchEvent(new Event("input",{{bubbles:true}}));}}true')
                def salvar():
                    clicar('#lr-salvar')
                    t.wait('document.querySelector("#lr-status").textContent.includes("para descarga")')
                rede(True)
                ir(self.ver,'!!document.querySelector(".lista-ver-mobile-item")')
                self.foto(t,'consulta','.lista-ver-mobile-item')
                ir(EDITOR+'#'+str(self.a.pk),'document.querySelectorAll(".lr-card").length===4')
                for width in (320,360,390):
                    t.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=844,mobile=True,deviceScaleFactor=1))
                    self.assertTrue(t.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                self.foto(t,'topo','.sugestao-header')
                self.assertTrue(t.evaluate('document.querySelector("#lr-voltar").getBoundingClientRect().bottom<document.querySelector("#fornecedorBuscaSugestao").getBoundingClientRect().top'))
                self.foto(t,'edicao','.lr-card')
                clicar('.lr-card [data-historico-toggle]')
                t.wait('!document.querySelector(".lr-card [data-historico-card]").hidden')
                clicar('.lr-card .lr-actions button:first-child')
                digitar('.lr-card input[name=qtd]','6')
                digitar('.lr-card input[name=preco]','4,50')
                clicar('#lr-voltar')
                t.wait('!!document.querySelector(".lista-ver-mobile-item")')
                ir(EDITOR+'#'+str(self.a.pk),'document.querySelector(".lr-card input[name=qtd]")?.value==="6"')
                self.assertEqual(t.evaluate('document.querySelector(".lr-card input[name=preco]").value'),'4,50')
                clicar('.lr-card .lr-actions button:nth-child(2)')
                self.foto(t,'confirmada','#itensListaMobile')
                clicar('#botao-voltar-topo')
                if t.evaluate('scrollY>0'):clicar('#botao-voltar-topo')
                t.wait('scrollY===0')
                clicar('.lr-pego .sugestao-devolver-lista-mobile')
                clicar('#lr-itens .lr-actions button:nth-child(2)')
                clicar('#lr-itens .lr-card:first-child .lr-actions button:last-child')
                for p in self.extra:
                    clicar('#btnToggleAdicionarProdutosMobile')
                    digitar('#produtoManualBuscaSugestao',p.nome)
                    clicar('#produtoManualSugestoes button')
                    self.foto(t,'inclusao','#btnToggleAdicionarProdutosMobile')
                    if p==self.extra[0]:
                        clicar('#lr-voltar')
                        t.wait('!!document.querySelector(".lista-ver-mobile-item")')
                        ir(EDITOR+'#'+str(self.a.pk),'document.querySelector("#produtoManualBuscaSugestao")?.value==="Extra 0"')
                    clicar('#btnAdicionarProdutoSugestao')
                clicar('.lr-card .lr-actions button:first-child')
                digitar('.lr-card input[name=qtd]','1,125')
                salvar()
                clicar('#lista-rua .sugestao-topo-mobile-only')
                t.wait('!location.hash&&document.querySelector("#lr-fornecedor")?.options.length>1&&!document.querySelector(".lr-card")')
                digitar('#fornecedorBuscaSugestao',self.b.fornecedor.nome)
                clicar('#fornecedorSugestoes button')
                t.evaluate('{let e=document.querySelector("#lr-chegada");e.value="2027-01-02";e.dispatchEvent(new Event("change"));}true')
                for p in self.cores:
                    if t.evaluate('document.querySelector("#btnToggleAdicionarProdutosMobile").getAttribute("aria-expanded")==="false"'):
                        clicar('#btnToggleAdicionarProdutosMobile')
                    digitar('#produtoManualBuscaSugestao',p.nome)
                    if t.evaluate('!document.querySelector("#produtoManualSugestoes button").disabled'):
                        clicar('#produtoManualSugestoes button')
                        clicar('#btnAdicionarProdutoSugestao')
                digitar('#lr-busca input','')
                self.foto(t,'nova','.sugestao-header')
                self.foto(t,'criacao','.lr-card')
                salvar()
                local=t.evaluate('location.hash')
                clicar('.lr-card .lr-actions button:first-child')
                digitar('.lr-card input[name=qtd]','3')
                salvar()
                clicar('#lr-voltar')
                t.wait('!!document.querySelector("#listas-celular a")')
                c.stop()
                c=rua.Chrome(rua.CHROME,profile).start()
                t=c.tab()
                t.call('Network.enable')
                t.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
                t.call('ServiceWorker.enable')
                t.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
                rede(True)
                t.call('Page.addScriptToEvaluateOnNewDocument',dict(source='const real=Date.now;Date.now=()=>real()+21600000'))
                ir(EDITOR+local,'document.querySelector(".lr-card input")?.value==="3"')
                rede(False)
                ir('/modo-rua/','!!document.querySelector("#rua-unload")')
                t.evaluate("""window.realFetch=fetch;window.fetch=async(...args)=>{const r=await realFetch(...args);
                    if(String(args[0]).includes('/descarga/')){window.fetch=realFetch;throw Error('Resposta perdida');}return r};true""")
                unload='(async()=>await (await import("/static/offline/rua-descarga.js")).unload())()'
                first=t.evaluate(unload)
                self.assertEqual(first['pendentes'],2,first)
                final=t.evaluate(unload)
                self.assertEqual(final['confirmadas'],2,final)
                self.assertEqual(final['por_tipo']['listas'],2)
                self.assertEqual(len(set(final['listas'])),2)
                self.assertEqual(m.ListaCompraFornecedor.objects.count(),3)
                self.a.refresh_from_db()
                self.assertEqual(self.a.total_sugerido_original,Decimal('71.20'))
                self.assertEqual(self.a.total_lista,Decimal('84.65'))
                self.assertEqual(self.a.itens.count(),5)
                self.assertEqual(self.a.itens.get(produto=self.cores[0]).preco_compra,Decimal('4.50'))
                self.assertFalse(self.a.itens.filter(produto=self.cores[1]).exists())
                self.assertEqual(self.a.itens.get(produto=self.extra[1]).quantidade_final,Decimal('1.125'))
                nova=m.ListaCompraFornecedor.objects.exclude(pk__in=[self.a.pk,self.b.pk]).get()
                self.assertEqual(nova.fornecedor_id,self.b.fornecedor_id)
                self.assertEqual(nova.data_chegada_prevista.isoformat(),'2027-01-02')
                self.assertEqual(nova.itens.count(),4)
                self.assertEqual(nova.total_lista,Decimal('66.75'))
                self.assertEqual(self.a.coleta_mobile['itens'][str(self.cores[0].pk)],'pego')
                self.assertEqual(before,self.efeitos())
            finally:
                c.stop()

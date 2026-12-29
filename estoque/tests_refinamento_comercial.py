from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import SimpleTestCase
from . import tests_lembrete as fluxo


class Refinamento(StaticLiveServerTestCase):
    reset_sequences = True
    nota = fluxo.Telas.nota
    abrir = fluxo.Telas.abrir
    pedido = fluxo.Telas.pedido
    lancar_manual = fluxo.Telas.lancar_manual

    def setUp(self):
        fluxo.Telas.setUp(self)

    def test_pedido_demora_e_recuperacao(self):
        tab=self.chrome.tab()
        self.abrir(tab,1366)
        tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
        tab.wait('!!window.piloto')
        tab.evaluate("""const rede=window.fetch;
            window.modo='sondagem';window.tentativas=0;
            window.fetch=async(u,o)=>{
                const url=String(u);
                if(!url.includes('sugestoes_cliente_id'))return rede(u,o);
                if(modo==='sondagem'||(modo==='manual'&&!url.includes('oportunidades')&&++tentativas===1))
                    return new Promise((resolve,reject)=>o.signal.addEventListener('abort',()=>reject(o.signal.reason)));
                if(modo==='manual'&&!url.includes('oportunidades'))return new Response('',{status:503});
                return rede(u,o);
            };
            window.medida=()=>{const r=document.querySelector('#painelSugestoesPedido').getBoundingClientRect();
                return [r.x,r.y,r.width,r.height]};
            true""")
        fluxo.montar(tab,self.cliente,self.operador,self.outro)
        tab.wait("document.querySelector('#lembreteComercial').open")
        self.assertFalse(fluxo.m.Pedido.objects.exists())
        self.assertTrue(tab.evaluate("!!document.querySelector('#lembreteComercial [value=seguir]:enabled')"))
        tab.evaluate("modo='manual';document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
        tab.wait("tentativas===1")
        tamanho=tab.evaluate('medida()')
        fluxo.foto(tab,'carregando')
        tab.evaluate("document.querySelector('#btn-oportunidades-cliente').click();true")
        tab.wait("!!document.querySelector('.oc-grupos article')")
        tab.evaluate("document.querySelector('.oportunidades-painel [data-fechar]').click();true")
        tab.wait("!!document.querySelector('#sugestoes-cliente-vazio button')")
        self.assertEqual(tab.evaluate('tentativas'),2)
        self.assertEqual(tamanho,tab.evaluate('medida()'))
        fluxo.foto(tab,'indisponivel')
        tab.evaluate("modo='normal';document.querySelector('#sugestoes-cliente-vazio button').click();true")
        tab.wait("!!document.querySelector('[data-suggestion-card]')")
        self.assertEqual(tamanho,tab.evaluate('medida()'))
        fluxo.foto(tab,'recuperado')
        self.assertEqual(tab.evaluate("document.querySelectorAll('tr[data-visita-item]').length"),1)
        self.assertEqual(tab.evaluate("piloto.pacote().acoes.filter(e=>e.tipo==='Adesão').length"),1)
        self.assertFalse(fluxo.m.Pedido.objects.exists())
        tab.evaluate("document.querySelector('#btn-salvar').click();true")
        tab.wait("location.pathname!='/pedidos/criar/' || document.body.innerText.includes('sucesso')")
        self.assertEqual(fluxo.m.Pedido.objects.count(),1)

    def test_oportunidades_163(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from time import perf_counter
        from statistics import median
        m = fluxo.m
        for n in range(18,163):
            p=m.Produto.objects.create(nome=f'Destaque {n:03}',unidade_venda_1='UN',unidade_compra='UN',
                preco_compra=2,preco_vista=5,preco_prazo=6,preco_venda=5,quantidade=40)
            m.ProdutoDestaque.objects.create(produto=p,ordem=n)
        for caminho,params in [('/pedidos/criar/',dict(sugestoes_cliente_id=self.cliente.pk,condicao='vista')),
                               ('/vendas/',dict(sugestoes_produtos=1,cliente_id=self.cliente.pk,tipo_pagamento='vista'))]:
            tempos=[[],[]]
            for rep in range(5):
                for consulta in (rep%2,1-rep%2):
                    with CaptureQueriesContext(connection) as sql:
                        inicio=perf_counter()
                        r=self.client.get(caminho,dict(params,oportunidades=1,completo=1,sondagem=consulta))
                        tempos[consulta].append(round((perf_counter()-inicio)*1000,1))
                    dados=r.json()
                    ids=dados['disponiveis'] if consulta else [s['produto_id'] for s in dados['sugestoes']]
                    self.assertEqual(len(ids),163)
                    if rep==4:
                        print('SONDAGEM',caminho,consulta,median(tempos[consulta]),len(sql),len(r.content))
                        if not consulta: manual=set(ids)
                        else: self.assertEqual(set(ids),manual)
        tab=self.chrome.tab()
        self.abrir(tab,390)
        tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
        tab.wait("!!window.piloto && !!document.querySelector('#btn-sugestoes-usar')")
        tab.evaluate("""const rede=window.fetch;
            window.fetch=async(u,o)=>{
                if(String(u).includes('sondagem=1')){
                    window.inicioSondagem=performance.now();
                    await new Promise(r=>setTimeout(r,3400));
                }
                return rede(u,o)
            };true""")
        fluxo.montar(tab,self.cliente,self.operador,self.outro)
        tab.wait("document.querySelector('#lembreteComercial').open")
        self.assertLess(tab.evaluate("performance.now()-inicioSondagem"),2500)
        self.assertTrue(tab.evaluate("document.querySelector('#lembreteComercial [value=outras]').disabled"))
        tab.wait("document.querySelectorAll('#lembreteComercial button:enabled:not([hidden])').length===3")
        fluxo.foto(tab,'lembrete-163')
        tab.evaluate("document.querySelector('#lembreteComercial [value=outras]').click();true")
        tab.wait("!!document.querySelector('.oc-destaques article')")
        self.assertEqual(tab.evaluate("piloto.pacote().acoes.filter(e=>e.tipo==='Adesão').length"),1)

    def test_venda_repete_apenas_sondagem_com_falha(self):
        tab=self.chrome.tab()
        self.abrir(tab,1366)
        tab.evaluate("""const rede=window.fetch;
            window.chamadas=[0,0];
            window.fetch=async(u,o)=>{
                if(String(u).includes('sugestoes_produtos')){
                    const i=Number(String(u).includes('sondagem=1'));
                    chamadas[i]++;
                    if(i && chamadas[i]===1)return new Response('',{status:503});
                }
                return rede(u,o)
            };true""")
        self.lancar_manual(tab)
        tab.wait("chamadas[1]===1 && performance.getEntriesByType('resource').some(r=>r.name.includes('sugestoes_produtos'))")
        tab.evaluate("document.querySelector('#btnGravarVenda').click();true")
        tab.wait("document.querySelectorAll('#lembreteComercial[open] button:enabled:not([hidden])').length===3")
        self.assertEqual(tab.evaluate("chamadas"),[1,2])
        fluxo.foto(tab,'lembrete-venda-retentativa')

    def test_espaco(self):
        for w in (1366, 390):
            tab = self.chrome.tab()
            self.abrir(tab, w)
            tab.evaluate("document.querySelector('#produtoBusca').focus({preventScroll:true});true")
            tab.wait("document.querySelector('#clienteSugestoesBox')?.offsetHeight===0 || !document.querySelector('#clienteSugestoesBox')")
            medidas = tab.evaluate("""(()=>{
                const r=s=>document.querySelector(s).getBoundingClientRect();
                const cab=r('.linha-cabecalho-venda'),produto=r('#produtoBusca');
                return [cab.bottom,r('#clienteBusca').bottom,r('.titulo-lancamento-venda').top,
                    produto.top,r('.bloco-itens-scroll').height];
            })()""")
            print('MEDIDAS', w, medidas)
            self.assertLessEqual(medidas[3]-medidas[0],60 if w==390 else 44)
            fluxo.foto(tab,'compacto-'+str(w))

    def test_acoes_opcionais(self):
        for pagina in ('vendas','pedidos/criar'):
            tab = self.chrome.tab()
            self.abrir(tab,390)
            if pagina!='vendas':
                tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
                tab.wait("!!window.piloto && !!document.querySelector('#btn-sugestoes-usar')")
            tab.wait("!!document.querySelector('#visitaBar summary')")
            self.assertEqual(tab.evaluate("""Array.from(document.querySelectorAll('[data-aba]'))
                .filter(b=>b.offsetHeight).map(b=>b.textContent)"""),[])
            self.assertFalse(tab.evaluate("document.body.innerText.includes('recusa presumida')"))
            tab.evaluate("document.querySelector('#visitaBar summary').scrollIntoView({block:'center',behavior:'instant'});true")
            fluxo.foto(tab,pagina.split('/')[0]+'-acoes')
            tab.evaluate("document.querySelector('#visitaBar summary').click();true")
            tab.wait("Array.from(document.querySelectorAll('#visitaBar [data-aba]')).filter(b=>b.offsetHeight).length===2")
            self.assertFalse(tab.evaluate("!!piloto.pacote()?.acoes.some(e=>e.tipo==='Sem pedido')"))

    def test_lista_lenta_com_falha_parcial(self):
        tab = self.chrome.tab()
        self.abrir(tab,390)
        tab.evaluate("""const original=window.fetch;
            window.fetch=async(u,o)=>{
                if(!String(u).includes('sugestoes_produtos'))return original(u,o);
                if(String(u).includes('oportunidades'))throw Error('offline');
                await new Promise(r=>setTimeout(r,1100));
                return new Response(JSON.stringify({sugestoes:[{produto_id:99999,estoque:1,preco_valor:5}]}));
            };true""")
        self.lancar_manual(tab)
        tab.evaluate("document.querySelector('#btnGravarVenda').click();true")
        tab.wait("document.querySelector('#lembreteComercial').open")
        fluxo.foto(tab,'lembrete-parcial')
        self.assertTrue(tab.evaluate("!!document.querySelector('#lembreteComercial [value=outras]:enabled:not([hidden])')"))
        self.assertIn('Tentar',tab.evaluate("document.querySelector('#lembreteComercial [value=outras]').textContent"))


class Conferencia(SimpleTestCase):
    def test_edicao_com_e_sem_mudanca_nos_itens(self):
        from decimal import Decimal
        from types import SimpleNamespace
        from .piloto_relatorio import linhas_pedido, saldos
        item = SimpleNamespace(pk=1, produto_id=2, unidade='UN',
                               quantidade=Decimal('2'), preco_unitario=Decimal('5.00'))
        pedido = SimpleNamespace(status='aberto', linhas_relatorio=[item])
        visita = SimpleNamespace(pedido=pedido, linhas=saldos.fotografia([item]))
        eventos = [dict(acao='Editar', antes=visita.linhas)]
        linha, = linhas_pedido(visita,eventos)
        self.assertFalse(linha['revisao'])
        self.assertEqual(linha['faturada'],0)
        item.preco_unitario = Decimal('6.00')
        self.assertTrue(next(linhas_pedido(visita,eventos))['revisao'])
        item.preco_unitario = Decimal('5.00')
        eventos.append(dict(acao='Editar'))
        self.assertTrue(next(linhas_pedido(visita,eventos))['revisao'])

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from . import tests_lembrete as fluxo


class LancamentoManual(StaticLiveServerTestCase):
    reset_sequences = True
    nota = fluxo.Telas.nota
    abrir = fluxo.Telas.abrir

    def conferir_aviso(self, tab, tela, largura):
        tab.wait("!document.getElementById('aviso-lancamento').hidden")
        fluxo.foto(tab, f'{tela}-{largura}')
        self.assertTrue(tab.evaluate("""(()=>{
            const aviso=document.getElementById('aviso-lancamento');
            const produto=document.querySelector('#produto-busca, #produtoBusca');
            const antes=produto.getBoundingClientRect(), pos=scrollY;
            const r=aviso.getBoundingClientRect();
            aviso.hidden=true;
            const depois=produto.getBoundingClientRect();
            aviso.hidden=false;
            return r.top >= 0 && r.bottom <= antes.top && r.left >= 0 && r.right <= innerWidth &&
                antes.top===depois.top && antes.left===depois.left && scrollY===pos;
        })()"""))

    def setUp(self):
        fluxo.Telas.setUp(self)
        for nome, unidade, preco, fator in [('Lata teste', 'PCT', 48, 15), ('Ultra teste', 'DZ', 44, 12)]:
            produto = fluxo.m.Produto.objects.create(
                nome=nome, unidade_compra=unidade, unidade_venda_1=unidade, unidade_venda_2='UN',
                vende_fracionado=True, fator_conversao=fator, preco_compra=2, preco_venda=preco,
                preco_venda_1=preco, preco_venda_2=4, preco_vista=preco, preco_prazo=preco, quantidade=50)
            if unidade == 'DZ':
                self.duzia = produto

    def test_pedido(self):
        tab = self.chrome.tab()
        self.abrir(tab, 390)
        tab.call('Page.navigate', dict(url=self.live_server_url+'/pedidos/criar/'))
        tab.wait("document.readyState==='complete' && !!document.querySelector('#produto-busca')")
        tab.evaluate("document.querySelector('.lancamento-card').scrollIntoView({behavior:'instant'});window.scrollBy({top:-100,behavior:'instant'});true")
        tab.evaluate("""window.lancarTeste=(nome,qtd,opcao,preco)=>{
            produtoBusca.value=nome;
            produtoBusca.dispatchEvent(new Event('input',{bubbles:true}));
            itemQuantidade.value=qtd;
            if(opcao){
                if(itemUnidade.value) return 'unidade presumida';
                btnAdicionar.click();
                if(!modalUnidadeMobile.classList.contains('visivel')) return 'sem escolha';
                btnModalUnidadeFechar.click();
                if(itemUnidade.value || modalUnidadeMobile.classList.contains('visivel')) return 'cancelamento';
                itemUnidadeMobileTrigger.click();
                [...unidadeMobileLista.children].find(b=>b.textContent.startsWith(opcao+' ')).click();
            }
            if(preco) itemPreco.value=preco;
            btnAdicionar.click();
            return itens.length;
        };true""")
        for i in range(15):
            self.assertEqual(tab.evaluate(f"lancarTeste('Produto {i:02}','1')"), i+1)
            if i in (0, 9):
                fluxo.foto(tab, f'pedido{i+1}')
        self.assertEqual(tab.evaluate("lancarTeste('Lata teste','2','PCT','46,50')"), 16)
        self.assertEqual(tab.evaluate("lancarTeste('Ultra teste','1','DZ')"), 17)
        tab.wait("document.activeElement===produtoBusca && produtoBusca.getBoundingClientRect().top>0")
        self.assertEqual(tab.evaluate("itens.slice(-2).map(i=>[i.unidade,i.valor_total])"), [['PCT','93.00'],['DZ','44.00']])
        self.assertIn('44,00', tab.evaluate("document.getElementById('aviso-lancamento').textContent"))
        fluxo.foto(tab, 'pedido17')
        tab.wait("document.getElementById('aviso-lancamento').hidden")
        self.assertTrue(tab.evaluate("""document.activeElement===produtoBusca &&
            produtoBusca.getBoundingClientRect().top>=0 && produtoBusca.getBoundingClientRect().bottom<innerHeight"""))
        self.assertIn('212,00',tab.evaluate("document.getElementById('resumo-total').textContent"))
        self.assertTrue(tab.evaluate("""(()=>{
            const campo=tbodyItens.querySelector('[data-index="15"] input[data-campo-item="unidade"]');
            campo.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));
            campo.focus();
            if(modalUnidadeMobile.classList.contains('visivel'))return false;
            campo.click();
            if(!modalUnidadeMobile.classList.contains('visivel'))return false;
            btnModalUnidadeFechar.click();
            campo.focus();
            return !modalUnidadeMobile.classList.contains('visivel') && itens[15].preco_unitario==='46.50';
        })()"""))
        tab.evaluate("""tbodyItens.querySelector('[data-index="15"] input[data-campo-item="unidade"]').click();
            [...unidadeMobileLista.children].find(b=>b.textContent.startsWith('UN ')).click();
            const fracao=tbodyItens.querySelector('[data-index="15"] input[data-campo-item="quantidade"]');
            fracao.value='1,5';fracao.dispatchEvent(new Event('change',{bubbles:true}));true""")
        self.assertEqual(tab.evaluate("[itens[15].unidade,itens[15].valor_total]"), ['UN','6.00'])
        self.assertEqual(tab.evaluate("lancarTeste('Produto 00','2')"),17)
        tab.evaluate("removerItem(15);true")
        self.assertEqual(tab.evaluate("itens.length"),16)
        self.assertEqual(tab.evaluate("window.errosJS"),[])

    def test_venda(self):
        tab = self.chrome.tab()
        self.abrir(tab, 390)
        for i in range(15):
            nome = f'Produto {i:02}'
            tab.evaluate(f"""document.querySelector('#produtoBusca').value='{nome}';
                document.querySelector('#produtoBusca').dispatchEvent(new Event('input',{{bubbles:true}}));true""")
            tab.wait("!!document.querySelector('#produtoSugestoes .produto-sugestao-item')")
            tab.evaluate("""document.querySelector('#produtoSugestoes .produto-sugestao-item').dispatchEvent(
                    new MouseEvent('mousedown',{bubbles:true,cancelable:true}));
                document.querySelector('#quantidade').value='2';
                document.querySelector('#preco').value='5,50';
                document.querySelector('#btnAdicionarItemVenda').click();true""")
            self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),i+1)
        tab.wait("document.activeElement.id==='produtoBusca' && !document.activeElement.value")
        self.assertIn('11,00',tab.evaluate("document.getElementById('aviso-lancamento').textContent"))
        fluxo.foto(tab, 'venda15')
        tab.wait("document.getElementById('aviso-lancamento').hidden")
        self.assertEqual(tab.evaluate("document.activeElement.id"),'produtoBusca')
        self.assertEqual(tab.evaluate("window.errosJS"),[])

    def test_edicao_pedido_e_venda(self):
        p = fluxo.m.Pedido.objects.create(cliente=self.cliente, data_pedido=fluxo.sp.hoje(), total=42)
        fluxo.m.ItemPedido.objects.create(pedido=p, produto=self.duzia,
                                         quantidade=1, unidade='DZ', preco_unitario=42, valor_total=42)
        for largura in (390, 1366):
            tab = self.chrome.tab()
            self.abrir(tab, largura)
            tab.call('Page.navigate', dict(url=self.live_server_url+f'/pedidos/{p.pk}/editar/'))
            tab.wait("document.querySelector('#tbody-itens tr')!==null")
            tab.wait("document.readyState==='complete'")
            tab.evaluate("""document.querySelector('#tbody-itens input[data-campo-item=unidade]').focus();
                document.querySelector('.lancamento-card').scrollIntoView({behavior:'instant'});
                window.scrollBy({top:-100,behavior:'instant'});
                produtoBusca.focus({preventScroll:true});
                produtoBusca.value='Produto 01';produtoBusca.dispatchEvent(new Event('input'));
                itemQuantidade.value='1,5';itemPreco.value='4,50';btnAdicionar.click();true""")
            self.assertEqual(tab.evaluate("itens.map(i=>[i.unidade,Number(i.valor_total)])"),[['DZ',42],['UN',6.75]])
            self.conferir_aviso(tab, 'pedido', largura)
            self.assertFalse(tab.evaluate("modalUnidadeMobile.classList.contains('visivel')"))
            self.assertEqual(tab.evaluate("window.errosJS"),[])
            tab = self.chrome.tab()
            self.abrir(tab, largura)
            tab.call('Page.navigate', dict(url=self.live_server_url+f'/vendas/?editar={self.venda.pk}'))
            tab.wait("!!document.querySelector('#tabelaProdutos tr[data-item-id]')")
            antes = tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length")
            fluxo.Telas.lancar_manual(self, tab)
            self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"), antes+1)
            self.conferir_aviso(tab, 'venda', largura)
            self.assertEqual(tab.evaluate("window.errosJS"),[])

    def test_digitacao_com_area_visivel_reduzida(self):
        for tela, seletor in [('pedido', '#produto-busca'), ('venda', '#produtoBusca')]:
            tab = self.chrome.tab()
            self.abrir(tab, 390)
            if tela == 'pedido':
                tab.call('Page.navigate', dict(url=self.live_server_url+'/pedidos/criar/'))
                tab.wait("document.readyState==='complete' && !!document.querySelector('#produto-busca')")
            tab.call('Emulation.setDeviceMetricsOverride', dict(width=390, height=420, deviceScaleFactor=1, mobile=True))
            tab.evaluate(f"""window.buscaTeste=document.querySelector('{seletor}');
                buscaTeste.focus({{preventScroll:true}});
                buscaTeste.scrollIntoView({{block:'center',behavior:'instant'}});true""")
            tab.evaluate("""window.posicaoInicial=scrollY;
                confirmarLancamento(buscaTeste, {produto_nome:'Ultra teste', quantidade:1,
                    unidade:'DZ',valor_total:44}, 'ao pedido', true);true""".replace('ao pedido', 'à venda' if tela=='venda' else 'ao pedido'))
            tab.call('Input.insertText', dict(text='Prod'))
            self.assertTrue(tab.evaluate("""document.activeElement===buscaTeste && buscaTeste.value==='Prod'
                && scrollY===posicaoInicial && buscaTeste.getBoundingClientRect().bottom<innerHeight"""))
            self.conferir_aviso(tab, tela+'-reduzido', 390)
            if tela == 'venda':
                tab.wait("document.querySelector('#produtoSugestoes .produto-sugestao-item')!==null")
                self.assertTrue(tab.evaluate("""(()=>{
                    const lista=document.querySelector('#produtoSugestoes').getBoundingClientRect();
                    const aviso=document.querySelector('#aviso-lancamento').getBoundingClientRect();
                    return lista.height>0 && (lista.bottom<=aviso.top || lista.top>=aviso.bottom);
                })()"""))

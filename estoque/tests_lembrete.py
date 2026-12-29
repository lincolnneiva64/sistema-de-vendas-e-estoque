from base64 import b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
import os

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from offline.browser_support import Chrome
from . import models as m
from .tests_saldos_pedido import Cenario, sp
from . import tests_sugestoes_vendas as sug
from . import tests_efetividade as met
from .fixtures_testes_comerciais import acao
from .piloto import registrar
from .piloto_relatorio import resumo


class Regras(Cenario, TestCase):
    pacote = met.Metricas.pacote

    def test_permissao(self):
        f=m.Funcionario.objects.create(nome='Atendente')
        url='/funcionarios/'
        dados=dict(funcionario_id=f.pk,nome=f.nome,ativo='on',lembrete_comercial='on')
        self.assertFalse(f.lembrete_comercial)
        self.assertEqual(self.client.post(url,dados).status_code,302)
        f.refresh_from_db()
        self.assertTrue(f.lembrete_comercial)
        dados.pop('lembrete_comercial')
        self.client.force_login(get_user_model().objects.create_user('sem-acesso',is_staff=True))
        self.assertEqual(self.client.post(url,dados).status_code,403)
        f.refresh_from_db()
        self.assertTrue(f.lembrete_comercial)
        self.client.force_login(self.u)
        self.assertEqual(self.client.post(url,dados).status_code,302)
        f.refresh_from_db()
        self.assertFalse(f.lembrete_comercial)

    def test_parcial_e_historico(self):
        f=m.Funcionario.objects.create(nome='Atendente',lembrete_comercial=True)
        i=self.item('Oferta',10,20)
        j=self.item('Manual',2,20)
        ev=[acao('Adesão',estado='exibido',ativo=True,vendedor=f.nome,funcionario=str(f.pk)),
            acao('Consulta',origem='Sugestões',base=[]),
            acao('Lista',origem='Sugestões',elegiveis=[i.produto_id],jaIncluidos=[]),
            acao('Aceitou',origem='Sugestões',produto=i.produto_id,qtd='10',preco='10',unidade='UN',presumida=True)]
        registrar(self.u,self.pacote(ev),documento=self.p)
        f.lembrete_comercial=False
        f.save()
        self.u=get_user_model().objects.create_superuser('outro')
        self.vender((i,4),(j,2))
        from .adesao import consolidar_adesao
        for valor in (40,100):
            r=resumo(dict(inicio=sp.hoje(),fim=sp.hoje(),adesao=True,compacto=True))
            c=consolidar_adesao(r['registros'],'',False)['total']
            self.assertEqual((c['avisos'],c['habilitado'],c['apos'],c['trabalhados'],c['aceitos'],c['faturados'],c['receita']),(1,1,1,1,1,1,valor))
            self.assertEqual(r['geral']['faturado'],valor+20)
            if valor==40:self.vender((i,6))
        self.assertContains(self.client.get('/relatorios/atendimentos/?detalhe=adesao&periodo=meses'),'Consultou após o lembrete')


def foto(tab,nome):
    path=os.environ.get('LEMBRETE_FOTOS')
    if path:
        (Path(path)/(nome+'.png')).write_bytes(b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))


class Telas(StaticLiveServerTestCase):
    reset_sequences=True
    nota=sug.SugestoesVendasBrowserTests.nota
    abrir=sug.SugestoesVendasBrowserTests.abrir
    lancar_manual=sug.SugestoesVendasBrowserTests.lancar_manual
    def setUp(self):
        sug.SugestoesVendasBrowserTests.setUp(self)
        self.operador.lembrete_comercial=True
        self.operador.save()
        for n in range(26):
            prod=m.Produto.objects.create(nome=f'Produto {n:02}',unidade_venda_1='UN',unidade_compra='UN',
                preco_compra=2,preco_vista=5,preco_prazo=6,preco_venda=5,quantidade=50)
            m.ItemVenda.objects.create(venda=self.venda,produto=prod,unidade='UN',quantidade=1,preco_unitario=5,valor_total=5)
        self.venda.total=sum(x.valor_total for x in self.venda.itens.all())
        self.venda.save(update_fields=['total'])
        destaques=[m.Produto.objects.create(nome=f'Destaque {n:02}',categoria='Ofertas',unidade_venda_1='UN',
            unidade_compra='UN',preco_compra=2,preco_vista=5,preco_prazo=6,preco_venda=5,quantidade=40) for n in range(18)]
        m.ProdutoDestaque.objects.bulk_create([m.ProdutoDestaque(produto=p,ordem=n) for n,p in enumerate(destaques)])
        perfil=self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True))
        self.chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
        self.addCleanup(self.chrome.stop)

    def test_pedidos_independentes_e_legado(self):
        # A mesma conta, cliente e navegador, inclusive com outra aba aberta.
        primeira=self.pedido()
        primeira.wait("document.querySelector('#lembreteComercial').open")
        primeira.evaluate("document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
        primeira.wait("!!document.querySelector('[data-suggestion-remove]')")
        primeira.evaluate("""document.querySelector('[data-suggestion-remove]').click();
            const antigo=structuredClone(piloto.pacote());
            antigo.inicio=new Date(Date.now()-4*3600000).toISOString();
            const chaveAntiga='piloto2712:'+antigo.usuario+':web:'+antigo.cliente;
            localStorage.setItem(chaveAntiga,JSON.stringify(antigo));true""")
        inicial=primeira.evaluate("piloto.pacote().id")
        ids={inicial}
        for n in range(2):
            tab=self.pedido()
            tab.wait("document.querySelector('#lembreteComercial').open")
            ids.add(tab.evaluate("piloto.pacote().id"))
            self.assertEqual(tab.evaluate("piloto.estado().size"),0)
            tab.evaluate("document.querySelector('#lembreteComercial [value=seguir]').click();true")
            tab.wait("location.pathname!='/pedidos/criar/' || document.body.innerText.includes('sucesso')")
            self.assertEqual(m.Pedido.objects.count(),n+1)
        venda=self.chrome.tab()
        self.abrir(venda,1366)
        self.lancar_manual(venda)
        ids.add(venda.evaluate('piloto.pacote().id'))
        self.assertEqual(len(ids),4)
        self.assertEqual(venda.evaluate('piloto.estado().size'),0)
        primeira.evaluate("document.querySelector('[data-aba=tratados]').click();true")
        primeira.wait("document.querySelectorAll('[data-recuperar] [data-suggestion-card]').length===1")
        self.assertTrue(primeira.evaluate('localStorage.getItem(chaveAntiga)===JSON.stringify(antigo)'))
        self.assertEqual(primeira.evaluate('piloto.pacote().id'),inicial)
        self.assertEqual(m.Atendimento.objects.filter(pedido__isnull=False).count(),2)
        self.assertFalse(m.AcaoComercial.objects.filter(dados__tipo='Sem pedido').exists())

    @override_settings(OFFLINE_SUSPENDED=False)
    def test_rascunho_comercial_reaberto(self):
        from offline.tests_sales_drafts_browser import SalesDraftBrowserTests as Draft
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=Draft.open_sales(self,chrome)
                Draft.select_customer(self,tab,'Márcio')
                tab.evaluate("""for(const id of ['operadorVenda','tipoVenda']){
                    const el=document.getElementById(id);
                    el.value=Array.from(el.options).find(o=>id==='tipoVenda'?/vista/i.test(o.value):o.value).value;
                    el.dispatchEvent(new Event('change',{bubbles:true}))
                }true""")
                self.lancar_manual(tab)
                tab.evaluate("document.querySelector('#btnGravarVenda').click();true")
                tab.wait("document.querySelector('#lembreteComercial').open")
                tab.evaluate("document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
                tab.wait("!!document.querySelector('.recusarSugestao')")
                tab.evaluate("document.querySelector('.recusarSugestao').click();true")
                tab.wait("piloto.estado().size===1")
                tab.evaluate('await salesDraftUI.flush();true')
                antes=tab.evaluate('piloto.pacote()')
            finally:
                chrome.stop()
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=Draft.open_sales(self,chrome)
                self.assertIsNone(tab.evaluate('piloto.pacote()'))
                Draft.recover_available_draft(self,tab)
                self.assertEqual(tab.evaluate('piloto.pacote()'),antes)
                self.assertTrue(tab.evaluate('await piloto.confirmar()'))
                tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click();true")
                tab.wait("!!document.querySelector('.recusarSugestao')")
                tab.evaluate("document.querySelector('[data-aba=tratados]').click();true")
                tab.wait("document.querySelectorAll('[data-recuperar] article').length===1")
                self.assertEqual(tab.evaluate("piloto.pacote().acoes.filter(e=>e.tipo==='Adesão').length"),1)
            finally:
                chrome.stop()

    def test_nova_venda_na_mesma_aba(self):
        tab=self.chrome.tab()
        self.abrir(tab,1366)
        self.lancar_manual(tab)
        tab.evaluate("document.getElementById('btnSugestoesProdutosVenda').click();true")
        tab.wait("!!document.querySelector('.recusarSugestao')")
        tab.evaluate("""document.querySelector('.recusarSugestao').click();
            const inicial=piloto.pacote(), primeiro=document.getElementById("clienteId").value;
            document.querySelector('.sugestoes-venda [data-fechar]').click();true""")
        self.assertEqual(tab.evaluate('piloto.estado().size'),1)
        tab.evaluate("""document.getElementById('clienteId').value='%d';
            piloto.iniciar();true"""%self.cliente2.pk)
        self.assertTrue(tab.evaluate("piloto.pacote().id!==inicial.id && piloto.estado().size===0"))
        tab.evaluate("document.getElementById('clienteId').value=primeiro;true")
        self.assertEqual(tab.evaluate('piloto.estado().size'),1)
        tab.evaluate("""document.getElementById('btnNovaVenda').click();
            document.getElementById('btnConfirmarConfirmacaoVenda').click();true""")
        tab.wait("!document.getElementById('clienteId').value && !document.querySelector('#tabelaProdutos tr')")
        tab.evaluate("""const busca=document.getElementById('clienteBusca');
            busca.value='Márcio';busca.dispatchEvent(new Event('input',{bubbles:true}));true""")
        tab.wait("!!document.querySelector('.cliente-sugestao-item')")
        tab.evaluate("""document.querySelector('.cliente-sugestao-item').click();
            const op=document.getElementById('operadorVenda'),tipo=document.getElementById('tipoVenda');
            op.value=%r;op.dispatchEvent(new Event('change'));
            tipo.value=Array.from(tipo.options).find(o=>/vista/i.test(o.value)).value;
            tipo.dispatchEvent(new Event('change'));true"""%self.operador.nome)
        tab.wait("document.getElementById('clienteId').value===primeiro")
        self.lancar_manual(tab)
        self.assertTrue(tab.evaluate("piloto.pacote().id!==inicial.id && piloto.estado().size===0"))
        tab.evaluate("piloto.encerrar(inicial);document.querySelector('#btnGravarVenda').click();true")
        tab.wait("document.querySelector('#lembreteComercial').open")
        self.assertEqual(tab.evaluate("piloto.pacote().acoes.filter(e=>e.tipo==='Adesão').length"),1)
        self.assertFalse(m.AcaoComercial.objects.filter(dados__tipo='Sem pedido').exists())

    def test_recuperacao_unidade(self):
        tab=self.chrome.tab()
        self.abrir(tab,1366)
        tab.evaluate("document.querySelector('#btnSugestoesProdutosVenda').click();true")
        tab.wait("!!document.querySelector('.recusarSugestao')")
        tab.evaluate("for(let i=0;i<5;i++)document.querySelector('[data-mais]:not([hidden])')?.click();true")
        tab.wait("!!document.querySelector('.sugestoes-venda article select')")
        for width,height in [(1366,768),(390,844)]:
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=width<700))
            tab.evaluate("document.querySelector('.sugestoes-venda').scrollTop=0;true")
            foto(tab,'lista-'+str(width))
        tab.evaluate("document.querySelector('.sugestoes-venda article select').closest('article').querySelector('.recusarSugestao').click();true")
        tab.evaluate("document.querySelector('.sugestoes-venda [data-aba=tratados]').click();true")
        tab.wait("!!document.querySelector('[data-recuperar] article select')")
        tab.evaluate('''(()=>{const c=document.querySelector('[data-recuperar] article');
            const u=c.querySelector('select'),q=c.querySelector('input');
            u.value='PCT';u.dispatchEvent(new Event('change'));
            q.value='2';q.dispatchEvent(new Event('input'));return true})()''')
        self.assertIn('98,00',tab.evaluate("document.querySelector('[data-recuperar] article').innerText"))
        for width,height in [(390,844),(1366,768)]:
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=width<700))
            foto(tab,'unidade-'+str(width))
        tab.evaluate("document.querySelector('.sugestoes-venda-adicionar').click();true")
        tab.wait("document.querySelector('[data-recuperar]').innerText.includes('Nenhum produto removido neste atendimento.')")
        self.assertEqual(tab.evaluate("document.querySelector('#tabelaProdutos tr').dataset.unidade"),'PCT')
        self.assertEqual(tab.evaluate("piloto.pacote().acoes.filter(a=>a.produto).map(a=>a.tipo)"),['Recusou','Aceitou'])
        verificar_aviso(tab,'confirmacao')

    def test_venda(self):
        for width in (1366,390):
            tab=self.chrome.tab()
            self.abrir(tab,width)
            self.lancar_manual(tab)
            tab.wait("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length>=2")
            tab.evaluate("document.querySelector('#btnGravarVenda').click();document.querySelector('#btnGravarVenda').click();true")
            tab.wait("document.querySelector('#lembreteComercial').open")
            foto(tab,'lembrete-'+str(width))
            self.assertEqual(tab.evaluate("piloto.pacote().acoes.filter(a=>a.tipo==='Adesão').length"),1)
            if width==1366:
                tab.evaluate("document.querySelector('#lembreteComercial [value=seguir]').click();true")
                tab.wait("piloto.pacote().acoes.at(-1).tipo==='Finalizar direto'")
                tab.evaluate("piloto.encerrar(piloto.pacote());true")
                continue
            tab.evaluate("document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
            tab.wait("!!document.querySelector('.sugestoes-venda-adicionar')")
            self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),1)
            tab.evaluate("document.querySelector('[data-mais]').click();true")
            for k in range(10):
                idx=(k%3)*2
                botao='.recusarSugestao' if k%2 else '.sugestoes-venda-adicionar'
                d=tab.evaluate("""(async()=>{const cards=()=>document.querySelectorAll('#sugestoesProdutosVenda article');
                const c=cards()[%d];c.scrollIntoView({block:'center',behavior:'instant'});
                const antes=c.getBoundingClientRect().top, y=scrollY;c.querySelector('%s').click();
                await new Promise(r=>setTimeout(r,100));
                return [c.isConnected,Math.abs(cards()[%d].getBoundingClientRect().top-antes),Math.abs(scrollY-y)]})()"""%(idx,botao,idx))
                if k==0: verificar_aviso(tab,'sugestoes-venda')
                print('POSICAO',k,d)
                self.assertFalse(d[0])
                self.assertLessEqual(max(d[1:]),3)
            conferir_tratados(tab,'.sugestoes-venda','Sugestões')
            self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),6)
            self.assertTrue(tab.evaluate('(async()=>await piloto.confirmar())()'))
            self.assertEqual(tab.evaluate('window.errosJS'),[])

    def test_consulta_espontanea_e_sem_tratamento(self):
        tab=self.chrome.tab()
        self.abrir(tab,390)
        self.lancar_manual(tab)
        tab.evaluate("document.getElementById('btnSugestoesProdutosVenda').click();true")
        tab.wait("!!document.querySelector('.sugestoes-venda article')")
        tab.evaluate("document.querySelector('.sugestoes-venda [data-fechar]').click();document.getElementById('btnGravarVenda').click();true")
        tab.wait("!!document.getElementById('btnConfirmarFechamentoVenda').offsetHeight")
        self.assertFalse(tab.evaluate("document.querySelector('#lembreteComercial').open"))
        self.assertEqual(tab.evaluate("piloto.pacote().acoes.find(a=>a.tipo==='Adesão').estado"),'consulta')

    def test_cancelar_e_sem_pedido(self):
        tab=self.chrome.tab()
        self.abrir(tab,390)
        self.lancar_manual(tab)
        tab.evaluate("window.confirm=()=>true;document.querySelector('[data-aba=sem]').click();Array.from(document.querySelectorAll('[data-motivo]')).find(b=>b.dataset.motivo==='Cancelar atendimento').click();true")
        tab.wait("!piloto.pacote()")
        self.assertFalse(tab.evaluate("document.querySelector('#lembreteComercial').open"))
        self.assertFalse(m.AcaoComercial.objects.filter(dados__tipo='Adesão').exists())

    def test_venda_oportunidades(self):
        tab=self.chrome.tab()
        self.abrir(tab,390)
        self.lancar_manual(tab)
        tab.wait("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length>=2")
        tab.evaluate("window.inicioAviso=performance.now();document.getElementById('btnGravarVenda').click();true")
        tab.wait("document.querySelector('#lembreteComercial').open")
        print('Aviso ms com espera CDP',tab.evaluate("performance.now()-inicioAviso"))
        tab.evaluate("document.querySelector('#lembreteComercial [value=outras]').click();true")
        testar_ofertas(self,tab)
        self.assertEqual(tab.evaluate("document.querySelectorAll('#tabelaProdutos tr').length"),7)

    def test_sem_lista_e_falha(self):
        for modo in ['vazio','falha']:
            tab=self.chrome.tab()
            self.abrir(tab,390)
            tab.evaluate("""window.realFetch=fetch;window.fetch=async(u,o)=>{
              if(!String(u).includes('sugestoes_produtos'))return realFetch(u,o);
              if('%s'==='falha')throw Error('indisponível');
              return new Response(JSON.stringify({sugestoes:[]}))};true"""%modo)
            self.lancar_manual(tab)
            tab.evaluate("document.getElementById('btnGravarVenda').click();true")
            estado='exibido' if modo=='falha' else 'vazio'
            tab.wait("piloto.pacote()?.acoes.some(a=>a.estado==='%s')"%estado)
            self.assertEqual(tab.evaluate("document.getElementById('lembreteComercial').open"),modo=='falha')
            if modo=='falha':
                tab.evaluate("document.querySelector('#lembreteComercial [value=seguir]').click();true")
                tab.wait("piloto.pacote().acoes.at(-1).tipo==='Finalizar direto'")
            tab.evaluate('piloto.encerrar(piloto.pacote());true')

    def test_venda_finalizada(self):
        tab=self.chrome.tab()
        self.abrir(tab,1366)
        self.lancar_manual(tab)
        tab.wait("performance.getEntriesByType('resource').filter(r=>r.name.includes('sugestoes_produtos')).length>=2")
        tab.evaluate("document.getElementById('btnGravarVenda').click();true")
        tab.wait("document.querySelector('#lembreteComercial').open")
        self.assertEqual(m.Venda.objects.count(),1)
        tab.evaluate("document.querySelector('#lembreteComercial [value=seguir]').click();true")
        tab.wait("!!document.getElementById('btnConfirmarFechamentoVenda').offsetHeight")
        tab.evaluate("""document.getElementById('vendaOrigemBanco').value='0,00';
            document.getElementById('vendaOrigemCaixa').value='5,00';
            document.getElementById('btnConfirmarFechamentoVenda').click();
            document.getElementById('btnConfirmarFechamentoVenda').click();true""")
        from time import sleep
        for _ in range(60):
            if m.Atendimento.objects.filter(venda__isnull=False).exists():break
            sleep(.2)
        self.assertEqual(m.Venda.objects.count(),2,tab.evaluate('document.body.innerText.slice(-450)'))
        self.assertEqual(m.Atendimento.objects.get().acoes.filter(dados__tipo='Finalizar direto').count(),1)

    def test_cadastro(self):
        from django.utils import timezone
        from uuid import uuid4
        usuario=get_user_model().objects.get(username='vendas-browser')
        ev=[acao('Adesão',estado='exibido',ativo=True,funcionario=str(self.operador.pk),vendedor=self.operador.nome),
            acao('Consulta',origem='Sugestões',base=[]),
            acao('Lista',origem='Sugestões',elegiveis=[self.produto.pk],jaIncluidos=[]),
            acao('Aceitou',origem='Sugestões',produto=self.produto.pk,qtd='2',preco='8.50',unidade='UN',presumida=True)]
        registrar(usuario,dict(versao=2,id=str(uuid4()),usuario=usuario.pk,cliente=self.cliente.pk,
            inicio=timezone.now().isoformat(),canal='Balcão',acoes=ev),documento=self.venda)
        tab=self.chrome.tab()
        self.abrir(tab,1366)
        tab.call('Page.navigate',dict(url=self.live_server_url+'/funcionarios/?funcionario='+str(self.operador.pk)))
        tab.wait("!!document.getElementById('id_lembrete_comercial')?.checked")
        tab.evaluate("document.getElementById('id_lembrete_comercial').scrollIntoView({block:'center'});true")
        foto(tab,'funcionario')
        tab.call('Page.navigate',dict(url=self.live_server_url+'/relatorios/atendimentos/?detalhe=adesao#adesao'))
        tab.wait("!!document.getElementById('adesao')")
        tab.evaluate("document.getElementById('adesao').scrollIntoView();true")
        for width in (1366,390):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=1000,deviceScaleFactor=1,mobile=width<700))
            tab.evaluate("document.querySelector('#adesao').scrollIntoView({behavior:'instant'});true")
            self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
            self.assertTrue(tab.evaluate("document.querySelector('#adesao').innerText.includes('17,00')"))
            foto(tab,'uso-'+str(width))
            tab.evaluate("window.scrollTo({top:0,behavior:'instant'});true")
            foto(tab,'periodos-'+str(width))
        tab.evaluate("document.querySelector('.piloto-grid .atalhos11 a').click();true")
        tab.wait("document.querySelector('.piloto-grid [aria-current]')?.textContent==='Hoje'")
        foto(tab,'hoje-390')
        tab.evaluate("document.querySelector('#adesao .atalhos11 a:last-child').click();true")
        tab.wait("location.search.includes('operador=') && !!document.querySelector('#adesao .atalhos11 a:last-child[aria-current]')")
        tab.evaluate("document.getElementById('evolucao-uso').open=true;document.querySelector('#evolucao-uso a:last-child').click();true")
        tab.wait("location.search.includes('periodo=meses') && document.querySelector('#evolucao-uso')?.open")
        self.assertTrue(tab.evaluate("(()=>{let count=0;document.addEventListener('submit',e=>{if(!e.defaultPrevented)count++;e.preventDefault()});const btn=document.querySelector('.piloto-grid button');btn.click();btn.click();return count===1&&!document.querySelector('#consulta11').hidden})()"))
        tab.evaluate("window.dispatchEvent(new Event('offline'));true")
        self.assertTrue(tab.evaluate("document.querySelector('#consulta11').hidden"))
        tab.call('Page.navigate',dict(url=self.live_server_url+'/relatorios/atendimentos/?detalhe=adesao&cliente=Inexistente'))
        tab.wait("document.querySelector('#adesao')?.innerText.includes('Nenhum atendimento')")
        self.assertFalse(tab.evaluate("!!document.querySelector('#adesao table,#adesao .uso-grade')"))




    def pedido(self):
        tab=self.chrome.tab()
        self.abrir(tab,390)
        tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
        tab.wait("!!window.piloto")
        self.assertFalse(tab.evaluate("!!document.querySelector('[data-suggestion-card]')"))
        montar(tab,self.cliente,self.operador,self.outro)
        return tab

    def test_pedido(self):
        tab=self.pedido()
        tab.wait("document.querySelector('#lembreteComercial').open")
        self.assertFalse(m.Pedido.objects.exists())
        foto(tab,'pedido')
        tab.evaluate("document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
        tab.wait("!!document.querySelector('[data-suggestion-card]')")
        if os.environ.get('LEMBRETE_FOTOS'):
            for width,height in [(1366,768),(390,844)]:
                tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=width<700))
                tab.evaluate("document.querySelector('.sugestoes-lista-controles').scrollIntoView({block:'start',behavior:'instant'});true")
                foto(tab,'pedido-lista-'+str(width))
        self.continuidade(tab)
        tab.evaluate("document.getElementById('btn-salvar').click();document.getElementById('btn-salvar').click();true")
        tab.wait("location.pathname!='/pedidos/criar/' || document.body.innerText.includes('sucesso')")
        self.assertEqual(m.Pedido.objects.count(),1)
        self.assertEqual(m.Atendimento.objects.get().acoes.filter(dados__tipo='Adesão').count(),1)

    def continuidade(self,tab):
        tab.evaluate("document.querySelector('#btn-sugestoes-toggle').click();true")
        for k in range(10):
            idx=(k%3)*3
            acao='remove' if k%2 else 'add'
            d=tab.evaluate("""(async()=>{const cards=()=>document.querySelectorAll('[data-suggestion-card]');
              const c=cards()[%d];c.scrollIntoView({block:'center',behavior:'instant'});
              const antes=c.getBoundingClientRect().top;c.querySelector('[data-suggestion-%s]').click();
              await new Promise(r=>setTimeout(r,160));return [c.isConnected,Math.abs(cards()[%d].getBoundingClientRect().top-antes)]})()"""%(idx,acao,idx))
            if k==0: verificar_aviso(tab,'sugestoes-pedido')
            print('PEDIDO',k,d)
            self.assertFalse(d[0])
            self.assertLessEqual(d[1],3)
        conferir_tratados(tab,'.sugestoes-lista-controles','Sugestões')
        self.assertEqual(tab.evaluate("document.querySelectorAll('tr[data-visita-item]').length"),6)
        self.assertEqual(tab.evaluate("document.getElementById('resumo-qtd-itens').textContent"),'6')
        self.assertTrue(tab.evaluate("document.getElementById('resumo-total').textContent.includes(',')"))

    def test_oportunidades(self):
        tab=self.pedido()
        tab.wait("document.querySelector('#lembreteComercial').open")
        tab.evaluate("document.querySelector('#lembreteComercial [value=outras]').click();true")
        testar_ofertas(self,tab)
        self.assertFalse(m.Pedido.objects.exists())

    def test_sem_aviso(self):
        self.operador.lembrete_comercial=False
        self.operador.save()
        tab=self.pedido()
        tab.wait("location.pathname!='/pedidos/criar/' || document.body.innerText.includes('sucesso')")
        self.assertEqual(m.Atendimento.objects.get().acoes.get(dados__tipo='Adesão').dados['estado'],'desativado')


def montar(tab,cliente,operador,produto):
    import json
    tab.evaluate("""(()=>{const el=id=>document.getElementById(id);
        for(const [key,v] of Object.entries(%s)){el(key).value=v;el(key).dispatchEvent(new Event('change',{bubbles:true}))}
        el('produto-busca').value=%s;el('item-quantidade').value='1';el('item-unidade').value='UN';el('item-preco').value='5';
        el('btn-adicionar-item').click();return true})()"""%(json.dumps(dict(cliente_id=str(cliente.pk),operador=str(operador.pk))),json.dumps(produto.nome)))
    tab.wait("!!document.querySelector('tr[data-visita-item]')")
    tab.evaluate("document.getElementById('btn-salvar').click();true")


def testar_ofertas(t,tab):
    tab.wait("!!document.querySelector('.oc-grupos details')")
    t.assertTrue(tab.evaluate("document.querySelector('.oc-grupos details').classList.contains('oc-destaques')"))
    tab.evaluate("document.querySelectorAll('.oc-destaques details,.oc-destaques').forEach(d=>d.open=true);true")
    tab.wait("!!document.querySelector('.oc-destaques article')?.offsetHeight")
    sequencia(t,tab,'.oc-destaques article')


def conferir_tratados(tab,painel,origem):
    seletor = painel+' [data-aba=tratados]'
    tab.wait(f"!!document.querySelector('{seletor}')?.offsetHeight")
    tab.evaluate(f"document.querySelector('{seletor}').click();true")
    cards='[data-recuperar] article, [data-recuperar] [data-suggestion-card]'
    tab.wait(f"!!document.querySelector('{cards}')")
    ids=tab.evaluate(f"Array.from(document.querySelectorAll('{cards}'),c=>+(c.dataset.produtoId||c.dataset.sugestaoProdutoId))")
    esperados=tab.evaluate("Array.from(piloto.estado().values()).filter(e=>piloto.removido(e,document.querySelector('[data-recuperar] [data-aba=tratados]').dataset.origem)).map(e=>e.produto)")
    assert sorted(ids)==sorted(esperados) and len(ids)>=5, (ids,esperados)
    foto(tab,'recuperar-'+painel[1:]+'-'+str(tab.evaluate('innerWidth')))
    if origem!='Sugestões':
        tab.evaluate("document.querySelector('[data-recuperar] [data-incluir]:not(:disabled)').click();true")
        tab.wait(f"document.querySelectorAll('{cards}').length==={len(ids)-1}")
        verificar_aviso(tab,'recuperado')
    tab.evaluate(f"document.querySelector('{seletor}').click();true")
    tab.wait(f"!!document.querySelector('{seletor}').offsetHeight")


def verificar_aviso(tab,nome):
    tab.wait("""Array.from(document.querySelectorAll('.aviso-recomendacao')).some(a=>
        a.offsetHeight && a.textContent.includes('adicionado') && a.textContent.includes('R$') &&
        a.getBoundingClientRect().top>=0 && a.getBoundingClientRect().bottom<=innerHeight)""")
    foto(tab,nome+'-'+str(tab.evaluate('innerWidth')))


def sequencia(t,tab,seletor):
    for k in range(10):
        idx=k%3
        acao='dispensar' if k%2 else 'incluir'
        resultado=tab.evaluate("""(async()=>{const cards=()=>document.querySelectorAll('%s');
          const c=cards()[%d];c.scrollIntoView({block:'center',behavior:'instant'});
          const antes=c.getBoundingClientRect().top, y=scrollY;c.querySelector('[data-%s]').click();
          await new Promise(r=>setTimeout(r,150));const p=cards()[%d];
          return [c.isConnected,p.offsetHeight,Math.abs(p.getBoundingClientRect().top-antes),Math.abs(scrollY-y)]})()"""%(seletor,idx,acao,idx))
        print('OFERTAS',k,resultado)
        if k==0:
            verificar_aviso(tab,'oportunidades-'+tab.evaluate("document.querySelector('#btnGravarVenda')?'venda':'pedido'"))
        t.assertFalse(resultado[0])
        t.assertGreater(resultado[1],0)
        t.assertLessEqual(max(resultado[2:]),3)
    conferir_tratados(tab,'.oportunidades-painel','Destaques' if seletor.startswith('.oc-destaques') else 'Oportunidades')


from offline import tests_descarga_rua as rua


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class Rua(rua.Common,StaticLiveServerTestCase):
    open=rua.DescargaRuaBrowserTests.open
    loaded=rua.DescargaRuaBrowserTests.loaded

    def test_continuidade_sem_rede(self):
        self.operador.lembrete_comercial=True
        self.operador.save()
        from .tests_associacoes_comerciais import produto
        manual=produto('Manual externo',categoria='Outra',unidade_venda_1='UN')
        for n in range(22):
            p=produto(f'Sugestao {n}',unidade_venda_1='UN')
            m.ItemVenda.objects.create(venda=self.notas[0],produto=p,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
        self.notas[0].total=184
        self.notas[0].save(update_fields=['total'])
        for n in range(18):
            m.ProdutoDestaque.objects.create(produto=produto(f'Destaque {n}',unidade_venda_1='UN'),ordem=n)
            produto(f'Oferta {n}',categoria='Descartáveis',unidade_venda_1='UN')
        perfil=self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True))
        chrome=Chrome(rua.prev.CHROME,perfil).start()
        self.addCleanup(chrome.stop)
        tab=self.open(chrome)
        self.loaded(tab)
        worker=chrome.worker(self.live_server_url+'/service-worker.js')
        worker.call('Network.enable')
        for alvo in (tab,worker):
            alvo.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
        tab.call('Emulation.setDeviceMetricsOverride',dict(width=390,height=850,deviceScaleFactor=1,mobile=True))
        tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
        tab.wait("!!window.ModoRua?.ativo && !!window.piloto")
        montar(tab,self.cliente,self.operador,manual)
        tab.wait("document.querySelector('#lembreteComercial').open")
        tab.evaluate("document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
        tab.wait("!!document.querySelector('[data-suggestion-card]')")
        Telas.continuidade(self,tab)
        tab.evaluate("document.getElementById('btn-oportunidades-cliente').click();true")
        testar_ofertas(self,tab)
        tab.evaluate("document.querySelectorAll('.oc-grupos details').forEach(d=>d.open=true);true")
        tab.wait("!!document.querySelector('.oc-grupos > details:not(.oc-destaques) article')?.offsetHeight")
        sequencia(self,tab,'.oc-grupos > details:not(.oc-destaques) article')
        self.assertEqual(tab.evaluate("document.getElementById('resumo-qtd-itens').textContent"),'18')

    def test_aviso_descarga(self):
        self.descarga(False)

    def test_descarga_recuperado(self):
        self.descarga(True)

    def descarga(self,recuperar):
        self.operador.lembrete_comercial=True
        self.operador.save()
        manual=m.Produto.objects.create(nome='Item manual',unidade_venda_1='UN',unidade_compra='UN',
              preco_compra=2,preco_vista=5,preco_prazo=6,quantidade=30)
        perfil=self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True))
        chrome=Chrome(rua.prev.CHROME,perfil).start()
        self.addCleanup(chrome.stop)
        tab=self.open(chrome)
        self.loaded(tab)
        worker=chrome.worker(self.live_server_url+'/service-worker.js')
        worker.call('Network.enable')
        for alvo in (tab,worker):
            alvo.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
        tab.call('Page.navigate',dict(url=self.live_server_url+'/pedidos/criar/'))
        tab.wait("!!window.ModoRua?.ativo && !!window.piloto")
        montar(tab,self.cliente,self.operador,manual)
        tab.wait("document.querySelector('#lembreteComercial').open")
        if recuperar:
            tab.evaluate("document.querySelector('#lembreteComercial [value=sugestoes]').click();true")
            tab.wait("!!document.querySelector('[data-suggestion-remove]')")
            tab.evaluate('''document.querySelector('[data-suggestion-remove]').click();
                document.querySelector('.sugestoes-lista-controles [data-aba=tratados]').click();
                document.querySelector('[data-recuperar] [data-sugestao-passo="1"]').click();
                document.querySelector('[data-recuperar] [data-suggestion-add]').click();true''')
            tab.wait("document.querySelector('#contagem-oportunidades-pedido').textContent===piloto.vazio")
            self.assertEqual(tab.evaluate("document.querySelectorAll('tr[data-visita-item]').length"),2)
            tab.evaluate("document.getElementById('btn-salvar').click();true")
        else:
            tab.evaluate("document.querySelector('#lembreteComercial [value=seguir]').click();true")
        tab.wait("location.pathname.includes('/pedidos/local/') && !!document.getElementById('rua-pedido-confirmado')",timeout=20)
        tab.call('Page.navigate',dict(url=self.live_server_url+'/modo-rua/'))
        tab.wait("document.getElementById('rua-count-pending')?.textContent==='2'")
        for alvo in (tab,worker):
            alvo.call('Network.emulateNetworkConditions',dict(offline=False,latency=0,downloadThroughput=-1,uploadThroughput=-1))
        result=tab.evaluate("""(async()=>{const m=await import('/static/offline/rua-descarga.js'),original=window.fetch;
          window.fetch=async(u,o)=>{const r=await original(u,o);if(String(u)==='/api/modo-rua/descarga/')throw Error('resposta perdida');return r};
          await m.unload();window.fetch=original;return await m.unload()})()""")
        self.assertEqual(result['confirmadas'],2,result)
        visita=m.Atendimento.objects.get(rua=True)
        if recuperar:
            self.assertEqual(visita.acoes.filter(dados__tipo='Recusou').count(),1)
            self.assertEqual(visita.acoes.filter(dados__tipo='Aceitou',dados__origem='Sugestões').count(),1)
            self.assertEqual(visita.pedido.itens.count(),2)
        else:
            self.assertEqual(visita.acoes.filter(dados__tipo='Finalizar direto').count(),1)


class Medicao(TestCase):
    def test_documentos(self):
        from . import tests_servico_vendas as sv
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from django.utils import timezone
        from uuid import uuid4
        from statistics import median
        from time import perf_counter
        import json
        sv.ContratoGravarVendaTests.setUp(self)
        self.usuario.is_superuser=True
        self.usuario.save()
        m.Produto.objects.filter(pk=self.produto.pk).update(quantidade=200)
        f=m.Funcionario.objects.create(nome='Teste',pode_operar_sistema=True,lembrete_comercial=True)
        for tipo in ('pedido','venda'):
            medidas=[[],[]]
            for rep in range(9):
                for ativo in (rep%2,1-rep%2):
                    ev=[acao('Início')]
                    if ativo:
                        ev.extend([acao('Adesão',ativo=True,vendedor=f.nome,funcionario=str(f.pk),estado='exibido'),
                                   acao('Finalizar direto')])
                    pacote=dict(versao=2,id=str(uuid4()),usuario=self.usuario.pk,cliente=self.cliente.pk,
                                inicio=timezone.now().isoformat(),canal='Balcão',acoes=ev)
                    with CaptureQueriesContext(connection) as sql:
                        t=perf_counter()
                        if tipo=='venda':
                            r=sv.ContratoGravarVendaTests.postar(self,dict(self.dados,piloto=pacote))
                        else:
                            r=self.client.post('/pedidos/criar/',dict(cliente_id=self.cliente.pk,
                                data_pedido=str(sp.hoje()),operador=str(f.pk),piloto=json.dumps(pacote),
                                itens_json=json.dumps([dict(produto_id=self.produto.pk,quantidade='2',
                                    unidade='UN',preco_unitario='10',valor_total='20')])),secure=True)
                        tempo=(perf_counter()-t)*1000
                    self.assertEqual(r.status_code,200)
                    if tipo=='pedido':self.assertTrue(r.json()['sucesso'],r.content[:180])
                    if rep:medidas[ativo].append((tempo,len(sql)))
            print('TEMPO10',tipo,[(round(median(t),2),median(q)) for t,q in map(lambda x:zip(*x),medidas)])
        self.assertEqual(m.Atendimento.objects.filter(fim__isnull=False).count(),36)
        self.assertEqual(m.AcaoComercial.objects.filter(dados__tipo='Finalizar direto').count(),18)


class Adesao(TestCase):
    def test_estados(self):
        from types import SimpleNamespace as Objeto
        from .adesao import projetar_adesao
        def verificar(chave,estado,abriu=False,tratou=False,direto=False):
            marco=dict(tipo='Adesão',ativo=estado!='desativado',vendedor='Teste',estado=estado)
            lista=dict(tipo='Lista',origem='Sugestões',elegiveis=[1])
            recusa=dict(tipo='Recusou',produto=1,origem='Sugestões',presumida=True)
            eventos=([marco] if estado!='consulta' else [])+([lista] if abriu else [])
            if tratou:eventos.append(recusa)
            if estado=='consulta':eventos.append(marco)
            if direto:eventos.append(dict(tipo='Finalizar direto'))
            a=Objeto(resultado='Pedido',fim=True,eventos_relatorio=[Objeto(dados=e) for e in eventos],
                     ferramentas=[dict(nome='Sugestões',aberturas=int(abriu),elegiveis=int(abriu),
                                     trabalhados=int(tratou),estado='Parcial')],ofertas={},detalhes=[])
            n=projetar_adesao(a,'')[1]
            self.assertEqual(n[chave],1,n)
            if estado=='falha': self.assertEqual(n['sem_consulta'],0)
            self.assertEqual(n['aceitos'],0)
            self.assertEqual(n['receita'],0)
            a.resultado='Sem compra'
            self.assertIsNone(projetar_adesao(a,''))
        verificar('espontanea','consulta',True,True)
        verificar('consulta_espontanea','consulta',True)
        verificar('consulta_apos','exibido',True)
        verificar('apos','exibido',True,True)
        verificar('fechado','exibido')
        verificar('direto','exibido',direto=True)
        for e in ('desativado','falha','vazio'):verificar(e,e)

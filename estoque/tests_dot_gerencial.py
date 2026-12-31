import csv
from datetime import date, timedelta
from io import BytesIO, StringIO
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from django.utils import timezone

from . import models as m
from .forms_relatorios import BELEM
from .services.dot import limites
from .services.dot.pacote import celula


def linhas(zipado, nome):
    return list(csv.DictReader(StringIO(zipado.read(nome+'.csv').decode('utf-8-sig')),delimiter=';'))


class Dot(TransactionTestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser('pessoa','','teste')
        self.client.force_login(self.usuario)
        self.url = reverse('estoque:relatorios_dot')
        self.hoje = timezone.localdate(timezone=BELEM)
        self.cliente = m.Cliente.objects.create(nome='=Cliente Teste',apelido_nome_conhecido='Mercado',
            cpf_cnpj='123.456.789-10', whatsapp='91981234567',logradouro='Rua privada')
        self.prod = m.Produto.objects.create(nome='Bebida 269 ml',preco_compra=2,preco_vista=4,preco_prazo=5,quantidade=10)
        for dias,tipo,cancelada in [(0,'A prazo',False),(3,'Consumo próprio',False),
                                    (1,'A vista',True),(90,'A vista',False)]:
            v = m.Venda.objects.create(data_venda=self.hoje-timedelta(days=dias),cliente=self.cliente,
                                       tipo_pagamento=tipo,total=12,cancelada=cancelada)
            m.ItemVenda.objects.create(venda=v,produto=self.prod,unidade='UN',quantidade=3,preco_unitario=4,valor_total=12)

    def baixar(self,modulo='todos',periodo='padrao',**extras):
        r = self.client.get(self.url,dict(modulo=modulo,periodo=periodo,**extras))
        self.assertEqual(r.status_code,200)
        self.assertIn('no-store',r['Cache-Control'])
        z = ZipFile(BytesIO(b''.join(r.streaming_content)))
        self.assertIsNone(z.testzip())
        self.assertIn('GUIA.txt',z.namelist())
        return z

    def test_exportacao(self):
        z = self.baixar()
        self.assertEqual(len(linhas(z,'vendas_itens')),1)
        self.assertEqual(len(linhas(z,'consumo_proprio')),1)
        self.assertEqual(linhas(z,'clientes')[0]['nome'],"'=Cliente Teste")
        self.assertEqual(linhas(z,'clientes')[0]['nome_fantasia'],'')
        self.assertEqual(sum(int(r['registros']) for r in linhas(z,'vendas_mensal')),2)
        self.assertEqual(linhas(z,'margens')[0]['cmv_validado'],'')
        self.assertEqual(linhas(z,'resultado_mensal')[-1]['resultado'],'')
        conteudo = b''.join(z.read(n) for n in z.namelist())
        for segredo in (b'123.456.789-10',b'91981234567',b'Rua privada',b'cpf_cnpj',b'whatsapp'):
            self.assertNotIn(segredo,conteudo)
        self.assertEqual(celula('  +abc'),"'  +abc")

    def test_listas_integrais_vinculos_coleta_e_privacidade(self):
        dia = self.hoje - timedelta(days=400)
        fornecedor = m.Fornecedor.objects.create(nome='Mercado 91981234567')
        def lista(status, coleta=None):
            return m.ListaCompraFornecedor.objects.create(fornecedor=fornecedor, data_lista=dia,
                data_inicio_periodo=dia, data_fim_periodo=dia, status=status, coleta_mobile=coleta,
                observacao='Rua privada', checklist_externa_token_hash='token-privado', total_lista='17.33')
        ativa = lista('aberta', {})
        cancelada = lista('cancelada')
        antiga = lista('enviada')
        encerrada = lista('finalizada')
        vinculada = lista('aberta', {'iniciada': True, 'itens': {str(self.prod.pk): 'pego'}})
        for l in (ativa, cancelada, antiga, encerrada, vinculada):
            m.ItemListaCompraFornecedor.objects.create(lista=l, produto=self.prod, unidade='CX',
                preco_compra='9.00', preco_unitario='0.75', quantidade_final=2, total='17.33',
                quantidade_recebida=1, status_conferencia='faltou', observacao_conferencia='Rua privada')
        def nota(**kwargs):
            return m.Compra.objects.create(data_compra=dia, fornecedor=fornecedor, **kwargs)
        nota(lista_fornecedor=ativa, status='cancelada', cancelada=True)
        real = nota(lista_fornecedor=vinculada, status='finalizada')
        historica = nota(observacao=f'Gerada a partir da Lista de Compras #{antiga.pk}', status='finalizada')
        rascunho = lista('aberta', {'iniciada':True,'itens':{str(self.prod.pk):'pendente'}})
        incompleta = nota(lista_fornecedor=rascunho, status='rascunho')
        m.ItemListaCompraFornecedor.objects.create(lista=rascunho,produto=self.prod,quantidade_final=1)
        for compra in (real, incompleta):
            m.ItemCompra.objects.create(compra=compra,produto=self.prod,quantidade=3,unidade='CX',
                                        preco_unitario=8,valor_total=24)
        m.ItemCompra.objects.create(compra=real,produto=None,quantidade=1,unidade='UN',preco_unitario=1,valor_total=1)
        z = self.baixar('listas_compras','completo')
        self.assertEqual(set(z.namelist()),{'GUIA.txt','listas_compras.csv','listas_compras_itens.csv',
                                             'listas_compras_realizadas.csv'})
        completo = self.baixar()
        for nome in ('listas_compras','listas_compras_itens','listas_compras_realizadas'):
            def dados(arquivo):
                return [{k:v for k,v in r.items() if k!='gerado_em'} for r in linhas(arquivo,nome)]
            self.assertEqual(dados(z),dados(completo))
        guia = z.read('GUIA.txt').decode()
        for frase in ('mais recente','substitua somente','Nunca some listas','data e hora','despesa realizada',
                      'canceladas e convertidas','não significam produto pendente'):
            self.assertIn(frase,guia)
        for segredo in (b'Rua privada',b'91981234567',b'token-privado'):
            self.assertNotIn(segredo,b''.join(z.read(n) for n in z.namelist()))
        cab = {int(r['lista_id']):r for r in linhas(z,'listas_compras')}
        self.assertEqual(len(cab),6)
        self.assertIn(cab[ativa.pk]['gerado_em'],guia)
        self.assertEqual(cab[ativa.pk]['situacao_operacional'],'ativa')
        self.assertEqual(cab[ativa.pk]['compra_id'],'')
        self.assertEqual(cab[antiga.pk]['compra_id'],str(historica.pk))
        self.assertEqual(cab[encerrada.pk]['situacao_operacional'],'finalizada')
        self.assertEqual(cab[cancelada.pk]['situacao_operacional'],'cancelada')
        self.assertEqual(cab[vinculada.pk]['situacao_operacional'],'convertida')
        self.assertEqual(cab[vinculada.pk]['status_cadastral'],'aberta')
        self.assertEqual(cab[rascunho.pk]['status_compra'],'rascunho')
        plano = {int(r['lista_id']):r for r in linhas(z,'listas_compras_itens')}
        self.assertEqual([plano[l.pk]['situacao_coleta'] for l in (ativa,antiga,vinculada,rascunho)],
                         ['nao_iniciada','sem_controle','pego','pendente'])
        self.assertEqual(plano[vinculada.pk]['subtotal'],'17.33')
        self.assertEqual(plano[vinculada.pk]['quantidade_recebida'],'1.000')
        self.assertEqual(plano[vinculada.pk]['produto_nome'],self.prod.nome)
        itens = linhas(z,'listas_compras_realizadas')
        self.assertEqual(len(itens),2)
        self.assertEqual({r['compra_id'] for r in itens},{str(real.pk)})
        self.assertEqual(itens[0]['quantidade'],'3.000')
        self.assertNotIn('listas_compras.csv', self.baixar('compras').namelist())

    def test_filtros(self):
        self.assertEqual(limites(date(2026,1,2),'padrao')[2],date(2025,2,1))
        self.assertEqual(self.client.get(self.url,{'modulo':'todos','periodo':'escolhido'}).status_code,400)
        self.assertEqual(self.client.get(self.url,{'modulo':'outro','periodo':'padrao'}).status_code,400)
        z = self.baixar('vendas','escolhido',inicio=self.hoje,fim=self.hoje)
        self.assertEqual(len(linhas(z,'vendas_mensal')),1)
        self.assertNotIn('contas_pagar.csv',z.namelist())
        self.assertEqual(len(linhas(self.baixar('vendas','completo'),'vendas')),2)

    def test_caixa(self):
        for n in (-1,0,1,7,8):
            m.ContaReceber.objects.create(cliente=self.cliente,data_emissao=self.hoje,
                data_vencimento=self.hoje+timedelta(days=n),valor_original=30,valor_em_aberto=20,status='parcial')
        f = m.Fornecedor.objects.create(nome='Distribuidor')
        m.ContaPagar.objects.create(fornecedor=f,data_emissao=self.hoje,data_vencimento=self.hoje,
                                   valor_original=25,valor_em_aberto=25,status='aberta')
        for nome in ('Caixa em espécie','Sangria / Reserva em mãos','Banco/Pix'):
            m.ContaFinanceira.objects.create(nome=nome,tipo='caixa',saldo_inicial=10)
        r = linhas(self.baixar('caixa'),'projecao_caixa_7d')
        self.assertEqual(len(r),8)
        self.assertEqual(float(r[-1]['saldo_projetado']),65)

    def test_permissao(self):
        self.assertContains(self.client.get(reverse('estoque:relatorios_inicio')),self.url)
        self.assertContains(self.client.get(self.url),'Exportar para a Dot')
        self.assertEqual(self.client.post(self.url).status_code,405)
        self.usuario.is_superuser=False
        self.usuario.save()
        self.assertEqual(self.client.get(self.url,{'modulo':'todos','periodo':'padrao'}).status_code,403)
        self.assertNotIn(b'class="atalho-dot"',self.client.get(reverse('estoque:vendas')).content)

    def test_pedido(self):
        p=m.Pedido.objects.create(cliente=self.cliente,data_pedido=self.hoje-timedelta(days=100),status='parcial')
        i=m.ItemPedido.objects.create(pedido=p,produto=self.prod,unidade='UN',quantidade='0.008',preco_unitario=4,valor_total='0.03')
        self.assertEqual(linhas(self.baixar('pedidos'),'pedidos_itens')[0]['quantidade_pendente'],'0.008')
        i.refresh_from_db()
        self.assertEqual(str(i.quantidade),'0.008')



class Tela(StaticLiveServerTestCase):
    def test_download_pelo_botao(self):
        import time
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from .tests_compra_mobile_total_browser import Chrome, CHROME
        self.client.force_login(get_user_model().objects.create_superuser('teste-dot','','teste'))
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = Chrome(CHROME,perfil).start()
            try:
                for largura in (390,1366):
                    tab = chrome.tab()
                    tab.call('Network.enable')
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=844,deviceScaleFactor=1,mobile=largura<800))
                    tab.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
                    tab.call('Page.setDownloadBehavior',{'behavior':'allow','downloadPath':perfil})
                    tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:relatorios_inicio')))
                    tab.wait("document.querySelectorAll('a[href$=\"/relatorios/dot/\"]').length===1")
                    tab.evaluate("document.querySelector('a[href$=\"/relatorios/dot/\"]').click();true")
                    tab.wait("document.readyState==='complete' && !!document.querySelector('#dot')")
                    self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                    self.assertTrue(tab.evaluate('''(() => {
                        const f=document.querySelector('#dot');
                        return f.elements.modulo.value==='todos' && f.elements.periodo.value==='completo'
                          && document.querySelector('#dot-periodo').innerText.includes('todo o histórico');
                    })()'''))
                    self.assertTrue(tab.evaluate("""(() => {
                        const f=document.querySelector('#dot');
                        f.elements.modulo.value='listas_compras';f.elements.modulo.dispatchEvent(new Event('change'));
                        const ok=f.elements.periodo.parentElement.hidden && new FormData(f).get('modulo')==='listas_compras';
                        f.elements.modulo.value='todos';f.elements.modulo.dispatchEvent(new Event('change'));
                        return ok && !f.elements.periodo.parentElement.hidden;
                    })()"""))
                    for destino in ('vendas','home'):
                        self.assertTrue(tab.evaluate(f'''!!document.querySelector('a[href="{reverse("estoque:"+destino)}"]')'''))
                    tab.evaluate('''window.originalFetch=fetch;window.envios=0;
                        window.fetch=()=>new Promise(resolve=>{envios++;window.falhar=()=>resolve(new Response('',{status:503}))});
                        document.querySelector('#dot button').click();document.querySelector('#dot').requestSubmit();true''')
                    self.assertTrue(tab.evaluate('''envios===1 && document.querySelector('#dot button').disabled &&
                        document.querySelector('#dot-status strong').innerText==='PREPARANDO ARQUIVO...' ''' ))
                    tab.evaluate("window.fetch=originalFetch;falhar();true")
                    tab.wait("document.querySelector('#dot-status').dataset.estado==='erro' && !document.querySelector('#dot button').disabled")
                    if largura == 390:
                        tab.evaluate("document.querySelector('#id_periodo').value='padrao';document.querySelector('#id_periodo').dispatchEvent(new Event('change'));true")
                        self.assertIn('89 dias',tab.evaluate("document.querySelector('#dot-periodo').innerText"))
                        tab.evaluate('''const f=document.querySelector('#dot');f.elements.periodo.value='escolhido';
                            f.elements.periodo.dispatchEvent(new Event('change'));
                            f.elements.inicio.value='2026-01-01';f.elements.fim.value='2026-01-02';
                            f.elements.modulo.value='vendas';true''')
                        self.assertTrue(tab.evaluate("document.querySelector('#id_inicio').offsetWidth>0"))
                    tab.evaluate("document.querySelector('#dot button').click();true")
                    tab.wait("document.querySelector('#dot-status').innerText.includes('ARQUIVO GERADO COM SUCESSO!')",timeout=25)
                    for _ in range(100):
                        arquivos = list(Path(perfil).glob('*.zip'))
                        if arquivos:
                            break
                        time.sleep(.1)
                    self.assertEqual(len(arquivos),1)
                    info=tab.evaluate("document.querySelector('#dot-status small').innerText")
                    self.assertIn(arquivos[0].name,info)
                    self.assertIn('bytes',info)
                    with ZipFile(arquivos[0]) as z:
                        self.assertIsNone(z.testzip())
                        self.assertEqual('caixa.csv' in z.namelist(), largura>800)
                        self.assertIn('vendas_itens.csv',z.namelist())
                    arquivos[0].unlink()
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:vendas')))
                tab.wait("document.readyState==='complete' && !!document.querySelector('.atalho-dot')")
                time.sleep(.6)
                for width in (1366,1024,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=844,deviceScaleFactor=1,mobile=width<800))
                    for hidden in (True,False):
                        tab.evaluate('''document.querySelector('[data-entregas-texto]').textContent='2 pendências de entrega · 1 programada(s)';
                            document.querySelector('#avisoPendenciasEntrega').hidden='''+str(hidden).lower()+';true')
                        rects=tab.evaluate('''Array.from(document.querySelectorAll('.topo-venda h2,.atalho-dot,#avisoPendenciasEntrega,[data-auth-session]'))
                            .map(e=>e.getBoundingClientRect()).filter(r=>r.width).map(r=>[r.left,r.top,r.right,r.bottom])''')
                        self.assertEqual(len(rects),3 if hidden else 4,rects)
                        for i,(l,t,r,b) in enumerate(rects):
                            self.assertTrue(0<=l<r<=width+1,(width,rects))
                            for x,y,u,v in rects[:i]:
                                self.assertTrue(r<=x or l>=u or b<=y or t>=v,(width,rects))
                anteriores = {t['targetId'] for t in chrome.browser.call('Target.getTargets')['targetInfos']}
                tab.call('Page.bringToFront')
                ponto = tab.evaluate('''(() => {
                    document.querySelector('#clienteBusca').value='Cliente em andamento';
                    const a=document.querySelector('.atalho-dot');
                    a.scrollIntoView({block:'center'});
                    const r=a.getBoundingClientRect();
                    return {x:r.left+r.width/2,y:r.top+r.height/2};
                })()''')
                for evento in ('mousePressed','mouseReleased'):
                    tab.call('Input.dispatchMouseEvent',dict(type=evento,button='left',clickCount=1,**ponto))
                for _ in range(50):
                    if any(t['targetId'] not in anteriores and t['url']==self.live_server_url+reverse('estoque:relatorios_dot')
                           for t in chrome.browser.call('Target.getTargets')['targetInfos']):
                        break
                    time.sleep(.1)
                else:
                    self.fail(str([t['url'] for t in chrome.browser.call('Target.getTargets')['targetInfos']]))
                self.assertEqual(tab.evaluate("document.querySelector('#clienteBusca').value"),'Cliente em andamento')
            finally:
                chrome.stop()

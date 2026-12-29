from base64 import b64decode
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .fixtures_testes_comerciais import popular,exemplo,acao
from offline.browser_support import Chrome
from . import models as m
from .tests_saldos_pedido import Cenario,sp
from .piloto import registrar
from .piloto_relatorio import resumo


class Metricas(Cenario,TestCase):
    def setUp(self):
        super().setUp()
        self.produtos=[self.item('Item '+str(n),1,30).produto for n in range(20)]

    def resultado(self,**f):
        return resumo(dict(inicio=sp.hoje(),fim=sp.hoje(),**f))

    def test_periodo_inteiro(self):
        for i in range(3):
            a=exemplo(self.u,self.c,self.produtos)
            a.inicio-=timezone.timedelta(hours=1)
            a.save(update_fields=['inicio'])
        agora=timezone.now()
        m.Atendimento.objects.bulk_create([m.Atendimento(id=uuid4(),usuario=self.u,cliente=self.c,
            responsavel='Outro',inicio=agora,fim=agora,resultado='Sem compra') for _ in range(508)])
        with CaptureQueriesContext(connection) as sql:
            t=perf_counter()
            r=resumo(dict(inicio=sp.hoje()-timezone.timedelta(days=1),fim=sp.hoje(),compacto=True))
        print('PERIODO',len(sql),round(1000*(perf_counter()-t),1))
        self.assertLess(len(sql),25)
        self.assertEqual(len(r['registros']),511)
        self.assertEqual(r['geral']['clientes'],1)
        self.assertEqual(r['geral']['por_ferramenta'][1]['utilizadas'],3)
        self.assertEqual(r['geral']['por_ferramenta'][1]['base_uso'],3)
        self.assertContains(self.client.get('/relatorios/atendimentos/?pag_sem=2'),'Anterior')
        self.assertEqual(r['geral']['sem_compra'],508)
        self.assertEqual(r['geral']['faturado_participacao'],'40,00%')
        for chave in ('vendedores','meses','semanas'):
            self.assertEqual(sum(g['faturado'] for _,g in r[chave]),600)
            self.assertEqual(sum(g['visitas'] for _,g in r[chave]),511)
        self.assertContains(self.client.get('/relatorios/atendimentos/?pessoa=Outro&conta='+str(self.c.pk)+'&pg=2'),'Página 2')

    def test_exemplo(self):
        for pedido in (True,False):
            exemplo(self.u,self.c,self.produtos,pedido=pedido)
        g=self.resultado()['geral']
        self.assertEqual(g['pedido'],200)
        nota=m.Atendimento.objects.get(pedido__isnull=True)
        self.assertContains(self.client.get('/relatorios/atendimentos/',{'atendimento':nota.venda_id,'visita':nota.pk}), 'Detalhes técnicos')
        self.assertContains(self.client.get('/relatorios/atendimentos/',{'origem':'Destaques'}),'R$ 20,00')
        self.assertEqual(g['faturado'],200)
        self.assertEqual(g['pendente'],200)
        for k in ('pedido','faturado'):
            self.assertEqual(g[k+'_ferramentas'],80)
            self.assertEqual(g[k+'_participacao'],'40,00%')
            self.assertEqual(g[k+'_acrescimo'],'66,67%')
        self.assertEqual([r[2] for r in g['origens'][:4]],['60,00%','17,50%','12,50%','10,00%'])
        self.assertEqual([r[4] for r in g['origens'][:4]],['60,00%','17,50%','12,50%','10,00%'])
        self.assertEqual(self.resultado(atendimento=m.Atendimento.objects.get(pedido__isnull=True).pk)['geral']['faturado_acrescimo'],'66,67%')
        self.assertContains(self.client.get('/relatorios/atendimentos/?detalhe=ferramentas'),'17,50%')
        self.assertEqual(self.resultado(produto='Item 0',classe='')['geral']['faturado'],120)
        self.assertEqual(self.resultado(ambiente='rua')['registros'],[])

    def pacote(self,eventos):
        return dict(versao=2,id=str(uuid4()),usuario=self.u.pk,cliente=self.c.pk,
                    inicio=timezone.now().isoformat(),canal='Balcão',acoes=eventos)

    def test_cobertura(self):
        ids=[p.pk for p in self.produtos]
        ev=[acao('Consulta',origem='Sugestões',base=[])]
        for _ in range(2):
            ev.append(acao('Lista',origem='Sugestões',elegiveis=ids,jaIncluidos=[]))
        ev.append(acao('Recusou',origem='Sugestões',produto=ids[0],qtd='1',unidade='UN'))
        ev.extend(acao('Aceitou' if i<6 else 'Recusou',origem='Sugestões',produto=pk,qtd='1',unidade='UN') for i,pk in enumerate(ids[:14]))
        ev.append(acao('Sem pedido',motivo='Cliente abastecido'))
        registrar(self.u,self.pacote(ev))
        g=self.resultado()['geral']
        indicadores=self.resultado()['indicadores']
        self.assertEqual(indicadores['Recusas'],8)
        self.assertEqual(indicadores['Aceitas'],6)
        self.assertEqual(g['trabalhados'],14)
        self.assertEqual(g['cobertura'],'70,00%')
        self.assertEqual(g['aceitacao'],'42,86%')
        self.assertEqual(g['faturado_acrescimo'],'SEM BASE')

    def test_multiplas_notas(self):
        i=self.item('Lote',10,20)
        ev=[acao('Consulta',origem='Sugestões',base=[]),
            acao('Lista',origem='Sugestões',elegiveis=[i.produto_id],jaIncluidos=[]),
            acao('Aceitou',origem='Sugestões',produto=i.produto_id,qtd='10',preco='10',unidade='UN')]
        registrar(self.u,self.pacote(ev),documento=self.p)
        self.u=get_user_model().objects.create_superuser('Segundo',password='teste')
        self.vender((i,4))
        g=self.resultado()['geral']
        self.assertEqual(g['faturado_ferramentas'],40)
        self.assertEqual((g['parciais'],g['integrais']),(1,0))
        self.assertEqual(g['pendente'],260)
        self.vender((i,6))
        r=self.resultado()
        self.assertEqual(r['geral']['faturado_ferramentas'],100)
        self.assertEqual(r['vendedores'][0][0],'gestora')
        self.assertEqual(r['geral']['vendidos'],1)
        self.assertEqual((r['geral']['parciais'],r['geral']['integrais']),(0,1))

    def test_acrescimo_manual(self):
        a=exemplo(self.u,self.c,self.produtos,extras=1)
        linha=a.venda.itens.get(produto=self.produtos[1])
        linha.quantidade=3
        linha.valor_total=105
        linha.save()
        a.venda.total=225
        a.venda.save()
        g=self.resultado()['geral']
        self.assertEqual(g['faturado_ferramentas'],35)
        self.assertEqual(g['faturado_espontaneo'],190)

    def test_preco_e_desconto(self):
        a=exemplo(self.u,self.c,self.produtos,extras=1)
        i=a.venda.itens.get(produto=self.produtos[1])
        for valor,associado in [(50,50),(28,28)]:
            i.preco_unitario=i.valor_total=valor
            i.save()
            a.venda.total=120+valor
            a.venda.save()
            g=self.resultado()['geral']
            self.assertEqual(g['faturado_ferramentas'],associado)
            self.assertEqual(g['faturado_espontaneo'],120)
        i.delete()
        a.venda.total=120
        a.venda.save()
        self.assertEqual(self.resultado()['geral']['faturado_ferramentas'],0)

    def test_alteracao_posterior(self):
        a=exemplo(self.u,self.c,self.produtos,pedido=True)
        linha=a.pedido.itens.first()
        linha.quantidade=3
        linha.save(update_fields=['quantidade'])
        g=self.resultado()['geral']
        self.assertGreater(g['incompletos'],0)
        self.assertEqual(g['faturado'],0)
        self.assertEqual(g['pendente'],80)

    def test_grupos_e_cancelamento(self):
        ids=[p.pk for p in self.produtos]
        eventos=[acao('Consulta',origem='Oportunidades',base=[]),
            acao('Lista',origem='Oportunidades',elegiveis=ids,jaIncluidos=[],grupos={'A':ids[:5],'B':ids[5:]}),
            acao('Lista',origem='Destaques',elegiveis=ids,jaIncluidos=[]),
            acao('Classe',origem='Oportunidades',classe='A'),
            acao('Aceitou',origem='Oportunidades',produto=ids[0],qtd='1',unidade='UN')]
        p=self.pacote(eventos)
        registrar(self.u,p)
        self.assertEqual(self.resultado()['geral']['trabalhados'],0)
        eventos.append(acao('Sem pedido',motivo='Cliente desistiu após aceitar'))
        registrar(self.u,p)
        registrar(self.u,p)
        g=self.resultado()['geral']
        self.assertEqual((g['cobertura'],g['cobertura_classes'],g['desistencias']),('5,00%','20,00%',1))
        self.assertEqual(g['por_ferramenta'][2]['elegiveis'],0)
        self.assertEqual(g['media'],'1,00')
        self.assertIsNone(self.resultado()['total'])
        registrar(self.u,self.pacote([acao('Sem pedido',motivo='Cliente abastecido')]))
        registrar(self.u,self.pacote([acao('Sem pedido',motivo='Cancelar atendimento')]))
        g=self.resultado()['geral']
        self.assertEqual((g['media'],g['media_uso'],g['visitas']),('0,50','1,00',2))

    def test_abertura_em_curso(self):
        exemplo(self.u,self.c,self.produtos)
        i=self.produtos[0].pk
        registrar(self.u,self.pacote([acao('Consulta',origem='Oportunidades'),
            acao('Lista',origem='Oportunidades',elegiveis=[i],jaIncluidos=[]),
            acao('Lista',origem='Destaques',elegiveis=[i],jaIncluidos=[])]))
        sug,op,dest=self.resultado()['geral']['por_ferramenta']
        self.assertEqual((op['aberturas'],op['utilizadas'],op['base_uso'],op['em_curso']),(1,1,1,1))
        self.assertEqual((dest['aberturas'],dest['em_curso'],dest['com_lista']),(1,0,1))

    def test_sobreposicao(self):
        prod=self.produtos[0].pk
        ev=[]
        for o in ('Sugestões','Destaques','Oportunidades'):
            ev.extend([acao('Consulta',origem=o),acao('Lista',origem=o,elegiveis=[prod],jaIncluidos=[])])
        ev.append(acao('Recusou',origem='Destaques',produto=prod))
        p=self.pacote(ev)
        registrar(self.u,p)
        self.assertEqual(self.resultado()['geral']['trabalhados'],0)
        self.assertEqual(self.resultado()['registros'][0].valores['trabalhados'],1)
        ev.append(acao('Desfazer',origem='Destaques',produto=prod))
        ev.append(acao('Sem pedido',motivo='Cliente abastecido'))
        registrar(self.u,p)
        self.assertEqual(self.resultado()['geral']['trabalhados'],0)
        self.assertEqual(self.resultado()['geral']['elegiveis'],1)


@override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class Navegacao(StaticLiveServerTestCase):
    def test_avaliacao(self):
        usuarios=[get_user_model().objects.create_superuser(n,password='teste') for n in ['Lincoln','Rose']]
        self.client.force_login(usuarios[0])
        cliente=m.Cliente.objects.create(nome='Ireno Piloto',vende_a_prazo=True)
        for u in usuarios:
            m.Funcionario.objects.create(nome=u.username,pode_operar_sistema=True)
        produtos=popular(cliente,usuarios)
        with CaptureQueriesContext(connection) as sql:
            start=perf_counter()
            resumo(dict(inicio=sp.hoje()-timezone.timedelta(days=120),fim=sp.hoje()))
        print('RELATORIO',len(sql),round((perf_counter()-start)*1000,1))
        pasta=Path(self.enterContext(TemporaryDirectory()))
        pasta.mkdir(exist_ok=True)
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                for largura in (360,390,1366,1920):
                    corte=timezone.now()-timezone.timedelta(seconds=10)
                    tab=chrome.tab()
                    tab.call('Network.enable')
                    tab.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<800))
                    tab.call('Page.addScriptToEvaluateOnNewDocument',dict(source="window.erros=[];addEventListener('error',e=>erros.push(e.message+' '+e.lineno))"))
                    def foto(nome):
                        (pasta/f'{nome}-{largura}.png').write_bytes(b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    def navegar(url):
                        tab.call('Page.navigate',dict(url=self.live_server_url+url))
                        tab.wait("document.readyState==='complete' && !!document.querySelector('#visitaBar,.piloto-grid')")
                    navegar('/relatorios/atendimentos/')
                    tab.wait("!!document.querySelector('.vendedor')")
                    self.assertTrue(tab.evaluate("document.querySelector('.ef').innerText.includes('50,00%')"))
                    foto('empresa')
                    navegar('/relatorios/atendimentos/?detalhe=ferramentas')
                    tab.wait("!!document.querySelector('.ferr')")
                    tab.evaluate("const oc=document.querySelectorAll('.ferr')[1];oc.parentElement.open=true;oc.open=true;oc.scrollIntoView({behavior:'instant'});true")
                    tab.wait("!!document.querySelector('.quadros')")
                    foto('ferramenta')
                    if largura<800:
                        tab.evaluate("oc.querySelectorAll('table')[2].scrollIntoView({behavior:'instant',block:'center'});true")
                        foto('efetividade')
                    self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                    for link,tela in [('.vendedor','vendedor'),('.conta','cliente'),('.visita-link','visita')]:
                        self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                        if tela=='cliente':
                            tab.evaluate("document.querySelector('.conta').closest('details').open=true;true")
                        tab.evaluate("document.querySelector('"+link+"').click();true")
                        tab.wait("document.readyState==='complete' && !!document.getElementById('"+tela+"')")
                        foto(tela)
                        if tela=='vendedor':
                            tab.evaluate("document.querySelector('a.meses').click();true")
                            tab.wait("!!document.querySelector('#meses details[open]')")
                            foto('mensal')
                    self.assertTrue(tab.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
                    navegar('/relatorios/atendimentos/?cliente=Exemplo&inicio='+str(sp.hoje())+'&fim='+str(sp.hoje()))
                    tab.wait("!!document.querySelector('.ef')")
                    self.assertTrue(tab.evaluate("document.querySelector('.ef').textContent.includes('40,00%')"))
                    tab.evaluate("document.querySelector('.ef').scrollIntoView({behavior:'instant'});true")
                    foto('financeiro')
                    tab.evaluate("document.querySelector('.vendedor').click();true")
                    tab.wait("!!document.querySelector('.conta')")
                    tab.evaluate("document.querySelector('.conta').click();true")
                    tab.wait("!!document.querySelector('.visita-link')")
                    tab.evaluate("document.querySelector('.visita-link').click();true")
                    tab.wait("!!document.querySelector('#visita')")
                    self.assertTrue(tab.evaluate("document.querySelector('#visita').innerText.includes('Rose')"))
                    tab.evaluate("document.getElementById('visita').scrollIntoView({behavior:'instant'});true")
                    foto('exemplo')
                    navegar('/pedidos/criar/')
                    tab.evaluate(f"const c=document.querySelector('#cliente_id');c.value='{cliente.pk}';c.dispatchEvent(new Event('change'));true")
                    self.assertFalse(tab.evaluate("!!window.piloto.pacote()"))
                    self.assertEqual(tab.evaluate("document.querySelectorAll('[data-suggestion-card]').length"),0)
                    tab.evaluate("document.getElementById('btn-sugestoes-usar').click();true")
                    tab.wait("!!document.querySelector('[data-suggestion-card]')")
                    tab.evaluate("document.querySelector('[data-suggestion-card]').scrollIntoView({block:'center'});true")
                    foto('sugestoes')
                    primeiro=tab.evaluate("document.querySelector('[data-suggestion-card]').dataset.sugestaoProdutoId")
                    tab.evaluate("document.querySelector('[data-suggestion-remove]').click();true")
                    self.assertNotEqual(primeiro,tab.evaluate("document.querySelector('[data-suggestion-card]').dataset.sugestaoProdutoId"))
                    tab.evaluate("document.querySelector('#btn-sugestoes-limpar').click();document.querySelector('#btn-sugestoes-usar').click();true")
                    tab.wait("!!document.querySelector('[data-suggestion-card]')")
                    self.assertNotEqual(primeiro,tab.evaluate("document.querySelector('[data-suggestion-card]').dataset.sugestaoProdutoId"))
                    tab.evaluate("document.querySelector('[data-aba=tratados]').click();true")
                    tab.wait("document.querySelector('[data-suggestion-card]').dataset.sugestaoProdutoId==='"+primeiro+"'")
                    tab.evaluate("document.querySelector('[data-suggestion-add]').click();true")
                    tab.wait("!!document.querySelector('#tbody-itens .origemVisita[data-oferta]')")
                    tab.evaluate("document.getElementById('btn-oportunidades-cliente').click();true")
                    tab.wait("!!document.querySelector('.oc-categoria')",timeout=20)
                    self.assertTrue(tab.evaluate("document.querySelector('.oc-categoria').classList.contains('oc-destaques')"))
                    self.assertFalse(tab.evaluate("piloto.pacote().acoes.some(e=>e.tipo==='Consulta'&&e.origem==='Destaques')"))
                    foto('ordem')
                    self.assertFalse(tab.evaluate("!!document.querySelector('.oc-categoria[open]')"))
                    tab.evaluate("Array.from(document.querySelectorAll('.oc-categoria summary')).find(el=>el.textContent.includes('Bebidas')).click();true")
                    tab.wait("document.querySelector('.oc-categoria[open] [data-dispensar]')?.offsetWidth>0")
                    tab.evaluate("document.querySelector('.oc-categoria[open] summary').scrollIntoView({behavior:'instant',block:'center'});true")
                    foto('oportunidades')
                    tab.evaluate("document.querySelector('.oc-categoria[open] [data-dispensar]').scrollIntoView({block:'center',behavior:'instant'});true")
                    antes=tab.evaluate("document.querySelector('.oc-categoria[open] [data-dispensar]').getBoundingClientRect().top")
                    tab.evaluate("document.querySelector('.oc-categoria[open] [data-dispensar]').click();true")
                    depois=tab.evaluate("document.querySelector('.oc-categoria[open] [data-dispensar]').getBoundingClientRect().top")
                    self.assertLessEqual(abs(antes-depois),3,(antes,depois))
                    print('LISTA',largura,tab.evaluate("""(()=>{
                     const antes=piloto.pacote().acoes.find(e=>e.tipo==='Lista'&&e.origem==='Oportunidades');
                     const inicio=performance.now();
                     for(let i=0;i<8;i++)document.querySelector('.oc-categoria[open] [data-dispensar]').click();
                     return [antes.elegiveis.length,(performance.now()-inicio)/8]})()"""))
                    self.assertEqual(tab.evaluate("window.erros"),[])
                    tab.evaluate("document.querySelector('.oc-destaques summary').click();true")
                    tab.wait("piloto.pacote().acoes.some(e=>e.tipo==='Consulta'&&e.origem==='Destaques')")
                    tab.evaluate("document.querySelector('.oc-destaques [data-incluir]').click();true")
                    tab.wait("piloto.pacote().acoes.some(e=>e.tipo==='Aceitou'&&e.origem==='Destaques')")
                    tab.evaluate("document.querySelector('.oportunidades-painel').close();document.querySelector('[data-aba=sem]').click();document.querySelector('#motivosVisita button').click();true")
                    tab.wait("!document.querySelector('#visitaDlg').open")
                    # As interações desta largura não fazem parte do cenário inicial da próxima captura.
                    m.Atendimento.objects.filter(cliente=cliente,inicio__gte=corte).update(inicio=corte-timezone.timedelta(days=180))
            finally:
                chrome.stop()

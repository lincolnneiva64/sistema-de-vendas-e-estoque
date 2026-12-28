from base64 import b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from . import models as m
from .piloto import registrar
from .piloto_relatorio import resumo
from .tests_saldos_pedido import Cenario, D, sp


class Piloto(Cenario, TestCase):
    def pacote(self,*eventos):
        return dict(id=str(uuid4()),usuario=self.u.pk,cliente=self.c.pk,canal='Presencial',
                    inicio=timezone.now().isoformat(),acoes=[dict(id=str(uuid4()),**e) for e in eventos])

    def rel(self):
        with CaptureQueriesContext(connection) as sql:
            inicio=perf_counter()
            r=resumo(dict(inicio=sp.hoje(),fim=sp.hoje()))
        print('Consulta',len(sql),'SQL',round((perf_counter()-inicio)*1000,1),'ms')
        return r

    def test_visitas(self):
        for motivo in ('Cliente abastecido','Estabelecimento fechado'):
            p=self.pacote(dict(tipo='Sem pedido',motivo=motivo))
            for _ in range(2):
                self.assertEqual(self.client.post('/atendimento/sincronizar/',p,content_type='application/json').status_code,200)
            p['acoes'][0]['motivo']='Outro motivo'
            self.assertEqual(self.client.post('/atendimento/sincronizar/',p,content_type='application/json').status_code,409)
        self.assertEqual(m.Atendimento.objects.count(),2)
        self.assertEqual(self.rel()['indicadores']['Clientes atendidos'],1)
        self.assertContains(self.client.get('/relatorios/atendimentos/?detalhe=indicadores'),'Cliente abastecido')

    def test_saldo(self):
        i=self.item('Café',10,18)
        registrar(self.u,self.pacote(),documento=self.p)
        self.vender((i,4))
        def saldo():
            x=self.rel()['registros'][0].demandas[0]
            return tuple(x[k] for k in ('solicitada','faturada','pendente','perdida'))
        self.assertEqual(saldo(),(10,4,6,0))
        self.vender((i,3))
        self.post(acao='encerrar',item=i.pk,motivo='Desistência',confirmar='sim',perda_comercial='sim')
        self.assertEqual(saldo(),(10,7,0,3))
        self.assertEqual(self.rel()['total'],30)
        self.assertEqual(m.Atendimento.objects.count(),1)

    def test_perda(self):
        i=self.item('Café',1,18)
        p=self.pacote(dict(produto=i.produto_id,tipo='Perda confirmada',qtd='0.125',preco='8',
                           unidade='KG',motivo='Preço elevado'))
        registrar(self.u,p)
        registrar(self.u,p)
        self.assertIsNone(self.rel()['total'])
        p['acoes']+=self.pacote(dict(tipo='Sem pedido',motivo='Preço elevado'))['acoes']
        registrar(self.u,p)
        self.assertEqual(self.rel()['total'],1)
        i.produto.refresh_from_db()
        self.assertEqual(i.produto.quantidade,18)
        self.assertFalse(m.Venda.objects.exists())
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_ofertas(self):
        i=self.item('Arroz',1,18)
        j=self.item('Feijão',1,10)
        def evento(l,t,o='Sugestões'):
            return dict(produto=l.produto_id,tipo=t,origem=o)
        p=self.pacote(dict(tipo='Consulta',origem='Sugestões'),dict(tipo='Consulta',origem='Destaques'),evento(i,'Ofereci'),evento(i,'Recusou','Destaques'),evento(j,'Recusou'))
        registrar(self.u,p,rua=True)
        self.assertEqual(self.rel()['indicadores']['Ofertas únicas'],0)
        self.assertEqual(len(self.rel()['registros'][0].ofertas),2)
        p['acoes']+=self.pacote(evento(j,'Desfazer'),evento(j,'Pulei'),dict(tipo='Sem pedido',motivo='Cliente abastecido'))['acoes']
        registrar(self.u,p,rua=True)
        self.assertEqual(self.rel()['indicadores']['Ofertas únicas'],1)
        self.assertEqual(self.rel()['indicadores']['Pulados'],1)

    def test_misto(self):
        i=self.item('Feijão',3,18)
        p=self.pacote(dict(produto=i.produto_id,tipo='Aceitou',origem='Sugestões',unidade='UN',qtd='1',total='3'))
        venda=m.Venda.objects.create(cliente=self.c,data_venda=sp.hoje(),total=30)
        m.ItemVenda.objects.create(venda=venda,produto=i.produto,quantidade=3,preco_unitario=10,valor_total=30,unidade='UN')
        registrar(self.u,p,documento=venda)
        self.assertEqual(self.rel()['registros'][0].parcelas,[(i.produto_id,2,1,'UN',10)])
        venda.cancelada=True
        venda.save()
        self.assertEqual(self.rel()['indicadores']['Vendidos com vínculo'],0)

    def test_vinculo(self):
        i=self.item('Café',3,18)
        a=registrar(self.u,self.pacote(dict(produto=i.produto_id,tipo='Procura',
            qtd='3',unidade='UN',motivo='Falta de estoque')))
        registrar(self.u,self.pacote(),documento=self.p)
        for _ in range(2):
            self.client.post('/atendimento/vincular/',dict(acao=a.acoes.get().pk,linha=i.pk))
        self.assertEqual(a.acoes.get().linha_vinculada,i.pk)
        self.assertEqual(sum(len(a.demandas) for a in self.rel()['registros']),1)

    def test_substituicao(self):
        i=self.item('Café',1,12)
        j=self.item('Café alternativo',1,10)
        registrar(self.u,self.pacote(dict(tipo='Substituição',produto=i.produto_id,substituto=j.produto_id,
            qtd='1',unidade='UN',motivo='Marca não aceita')))
        self.assertIsNone(self.rel()['total'])
        self.assertFalse(m.Venda.objects.exists())

    def test_pedido_e_conversao_por_outro_usuario(self):
        import json
        from django.contrib.auth import get_user_model
        produto=self.item('Arroz',1,12).produto
        p=self.pacote(dict(tipo='Aceitou',produto=produto.pk,origem='Destaques',qtd='10',unidade='UN'))
        registrar(self.u,p)
        r=self.client.post('/pedidos/criar/',dict(cliente_id=self.c.pk,data_pedido=sp.hoje().isoformat(),
            piloto=json.dumps(p),itens_json=json.dumps([dict(produto_id=produto.pk,unidade='UN',
            quantidade='10',preco_unitario='10',valor_total='100')])))
        self.assertTrue(r.json()['sucesso'],r.content)
        self.p=m.Pedido.objects.get(pk=r.json()['pedido_id'])
        i=self.p.itens.get()
        self.u=get_user_model().objects.create_superuser('deposito',password='teste')
        self.vender((i,4))
        self.vender((i,6))
        self.assertEqual(m.Atendimento.objects.get().responsavel,'gestora')
        self.assertEqual(self.rel()['indicadores']['Vendidos com vínculo'],1)
        self.assertEqual(len(self.rel()['registros'][0].notas),2)

    def test_revogacao_e_reenvio_rua(self):
        from offline.tests_descarga_rua import Common
        from django.test import override_settings
        p=self.pacote(dict(tipo='Sem pedido',motivo='Responsável ausente'))
        self.user=self.u
        cmd=Common.command(self,p,'modo_rua.atendimento',p['id'])
        with override_settings(OFFLINE_SUSPENDED=True):
            self.u.is_superuser=False
            self.u.save()
            self.assertEqual(Common.send(self,cmd).status_code,403)
            self.assertFalse(m.Atendimento.objects.exists())
            self.u.is_superuser=True
            self.u.save()
            for _ in range(2):
                r=Common.send(self,cmd)
                self.assertEqual(r.status_code,200,r.content)
            self.assertEqual(m.Atendimento.objects.count(),1)

    def test_acesso(self):
        self.u.is_superuser=False
        self.u.save()
        self.assertEqual(self.client.get('/relatorios/atendimentos/').status_code,403)
        self.assertEqual(self.client.post('/atendimento/sincronizar/',{},content_type='application/json').status_code,403)


class Telas(Cenario,StaticLiveServerTestCase):
    def test_telas(self):
        from . import tests_compra_mobile_total_browser as mobile
        self.item('Arroz',10,18)
        pasta=Path(self.enterContext(TemporaryDirectory()))
        pasta.mkdir(exist_ok=True)
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome=mobile.Chrome(mobile.CHROME,perfil).start()
            try:
                for largura in (360,390,1280,1366):
                    tab=chrome.tab()
                    tab.call('Network.enable')
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=844,deviceScaleFactor=1,mobile=largura<800))
                    tab.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
                    for pagina in ('pedido_criar','vendas','piloto_consulta'):
                        tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:'+pagina)))
                        tab.wait("document.readyState==='complete' && !!document.querySelector('#visitaBar,.piloto-grid')")
                        if pagina!='piloto_consulta':
                            self.assertTrue(tab.evaluate("document.querySelector('#visitaBar').getBoundingClientRect().width>0"))
                            tab.evaluate("document.querySelector('#visitaBar').scrollIntoView({block:'center',behavior:'instant'});true")
                            (pasta/f'barra-{pagina}-{largura}.png').write_bytes(b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                            tab.evaluate(f"document.querySelector('#cliente_id,#clienteId').value='{self.c.pk}';document.querySelector('[data-aba=sem]').click();true")
                            tab.wait("document.querySelector('#visitaDlg').open")
                            self.assertTrue(tab.evaluate("document.querySelector('#visitaDlg').scrollWidth<=document.querySelector('#visitaDlg').clientWidth+1"))
                        (pasta/f'{pagina}-{largura}.png').write_bytes(b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                        if pagina=='pedido_criar':
                            tab.evaluate("document.getElementById('fecharVisita').click();true")
                            tab.evaluate("document.querySelector('[data-aba=sem]').click();true")
                            tab.evaluate("document.querySelector('#motivosVisita button').click();true")
                            tab.wait("!document.querySelector('#visitaDlg').open")
            finally:
                chrome.stop()
        self.assertEqual(m.Atendimento.objects.count(),4)

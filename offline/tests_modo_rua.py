"""Modo Rua: gravações de fixtures somente no PostgreSQL descartável habitual."""
import hashlib
import json
from datetime import timedelta, time
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from estoque import models as m
from estoque.tests_associacoes_comerciais import Base
from estoque.services import recomendacoes_clientes as motor
from . import rua
from .rua_comercial import PreparacaoComercial
from .browser_support import Chrome
from .tests_sales_browser import CHROME
from .models import OperacaoSincronizacao

REQUISICOES_RUA=[]
DETALHES_RUA=[]
class CapturarPedidosRua:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        REQUISICOES_RUA.append((request.method,request.path))
        DETALHES_RUA.append(dict(method=request.method,path=request.path,mode=request.headers.get('Sec-Fetch-Mode'),dest=request.headers.get('Sec-Fetch-Dest'),referer=request.headers.get('Referer'),xhr=request.headers.get('X-Requested-With')))
        return self.get_response(request)


class Fixtures(Base):
    def setUp(self):
        # StaticLiveServer serve fontes pelos finders. Esse cenário é DEBUG;
        # os testes de produção usam ManifestStorage e collectstatic próprios.
        if settings.STORAGES['staticfiles']['BACKEND']=='django.contrib.staticfiles.storage.StaticFilesStorage':
            self.enterContext(override_settings(DEBUG=True))
        super().setUp()
        self.cliente=m.Cliente.objects.create(nome='Cliente Rua',vende_a_prazo=True)
        self.cliente.segmentos_comerciais.add(self.bar,self.sorv)
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'principal'})
        self.hoje=timezone.localdate()
        self.notas=[]
        for i in range(12):
            v=m.Venda.objects.create(cliente=self.cliente,data_venda=self.hoje-timedelta(days=i),total=8,tipo_pagamento='Pix')
            m.ItemVenda.objects.create(venda=v,produto=self.p1,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
            self.notas.append(v)
        m.ContaReceber.objects.create(cliente=self.cliente,venda=self.notas[-1],data_emissao=self.hoje-timedelta(days=800),
            data_vencimento=self.hoje-timedelta(days=790),valor_original=8,valor_em_aberto=4,status='parcial')
        self.pedido=m.Pedido.objects.create(cliente=self.cliente,data_pedido=self.hoje,total=8,operador='Operador Rua')
        m.ItemPedido.objects.create(pedido=self.pedido,produto=self.p1,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
        self.operador=m.Funcionario.objects.create(nome='Operador Rua',ativo=True,pode_operar_sistema=True)
        self.rota=m.EntregaRota.objects.create(data=self.hoje,tipo='rota')
        self.entrega=m.EntregaRotaItem.objects.create(rota=self.rota,venda=self.notas[0])
        m.EntregaChecklistItem.objects.create(rota_item=self.entrega,item_venda=self.notas[0].itens.first())
        from locacoes.models import FaixaPrecoLocacao,Locacao,ItemLocacao,TarefaOperacionalLocacao
        faixa,_=FaixaPrecoLocacao.objects.get_or_create(codigo='centro_perto',defaults={'nome':'Teste Rua','preco_jogo_diaria':'10'})
        self.locacao=Locacao.objects.create(tipo_pessoa='cliente',cliente=self.cliente,endereco_entrega='Teste',
            data_entrega=self.hoje,horario_entrega=time(10),data_evento=self.hoje,horario_evento=time(12),
            data_prevista_devolucao=self.hoje,faixa_preco=faixa,faixa_preco_nome_snapshot=faixa.nome)
        ItemLocacao.objects.create(locacao=self.locacao,tipo='jogo',quantidade=2,preco_diaria_snapshot=10,diarias=1,valor_total=20)
        self.tarefa=TarefaOperacionalLocacao.objects.create(locacao=self.locacao,tipo='entrega',data_agendada=self.hoje)

    def historico_locacao(self):
        from locacoes.models import (Locacao, ItemLocacao, TarefaOperacionalLocacao,
            ConferenciaEntregaLocacao, ConferenciaRecolhimentoLocacao, PagamentoLocacao, EventoLocacao)
        # Fotografia histórica de leitura, sem acionar baixas ou lançamentos.
        loc = Locacao.objects.get(pk=self.locacao.pk)
        loc.pk = None
        loc.status = 'entregue'
        loc.total = 20
        loc.saldo_devedor = 15
        Locacao.objects.bulk_create([loc])
        ItemLocacao.objects.bulk_create([ItemLocacao(locacao=loc, tipo='jogo', quantidade=2,
            preco_diaria_snapshot=10, diarias=1, valor_total=20)])
        PagamentoLocacao.objects.bulk_create([PagamentoLocacao(locacao=loc, valor=5,
            forma_pagamento='pix', responsavel='Teste')])
        EventoLocacao.objects.create(locacao=loc, tipo='pagamento', descricao='Pagamento de teste')
        entrega, recolhimento = [TarefaOperacionalLocacao.objects.create(locacao=loc, tipo=tipo,
            status='confirmada', data_agendada=self.hoje) for tipo in ('entrega', 'recolhimento')]
        ConferenciaEntregaLocacao.objects.bulk_create([
            ConferenciaEntregaLocacao(locacao=loc, tarefa=entrega if n == 2 else None,
                previsto_mesas=2, previsto_cadeiras=8, entregue_mesas=1, entregue_cadeiras=4,
                acumulado_mesas=n, acumulado_cadeiras=4*n, pendente_mesas=2-n, pendente_cadeiras=4*(2-n),
                situacao='parcial' if n == 1 else 'completa', responsavel='Teste') for n in (1, 2)])
        registros = ConferenciaRecolhimentoLocacao.objects.bulk_create([
            ConferenciaRecolhimentoLocacao(locacao=loc, tarefa=recolhimento,
                previsto_mesas=2, previsto_cadeiras=8, boa_mesas=1, boa_cadeiras=4,
                acumulado_boa_mesas=n, acumulado_boa_cadeiras=4*n,
                pendente_mesas=2-n, pendente_cadeiras=4*(2-n), responsavel='Teste',
                situacao='parcial' if n == 1 else 'completa', observacao=f'Retirada teste {n}')
            for n in (1, 2)])
        return loc, registros


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ModoRuaTests(Fixtures,TransactionTestCase):
    def test_no_sql_bloqueia_consulta_implicita_na_renderizacao(self):
        from unittest.mock import patch
        from . import rua

        class TemplateComConsulta:
            def render(self, contexto):
                m.Produto.objects.exists()
                return '<html></html>'

        with patch('offline.rua_paginas.get_template', return_value=TemplateComConsulta()):
            with self.assertRaisesRegex(RuntimeError, 'Consulta SQL implícita ao preparar'):
                rua.preparar(self.user, 'testserver', uuid4(), agrupar=True)

    def test_calendario_belem_reuso_historico_e_referencia_independente(self):
        from datetime import datetime
        from types import SimpleNamespace
        from unittest.mock import patch
        from .rua_incremental import BELEM
        from .rua_compartilhados import LeitorPaginas
        from django.core import signing
        url='/api/modo-rua/carga/?paginas=blocos1&incremental=1&device_id='+str(uuid4())
        inicio=datetime(2025,12,29,7,tzinfo=BELEM)
        m.ContaReceber.objects.filter(cliente=self.cliente).update(data_vencimento=inicio.date())
        def load(instant,token=''):
            with patch('django.utils.timezone.now',return_value=instant),patch.object(
                    signing,'time',SimpleNamespace(time=instant.timestamp)):
                return self.client.post(url,data=token,content_type='text/plain').json()
        base=load(inicio)
        relatorio = reverse('estoque:piloto_consulta')
        self.assertFalse(any(url.startswith(relatorio) for url in base['paginas']))
        self.assertNotIn(relatorio.encode(), LeitorPaginas(base).ler(base['paginas']['/']))
        token=base['incremental']['indice']
        nota=reverse('estoque:venda_detalhe',args=[self.notas[-1].pk])
        for days in (1,2,3,7,15):
            with self.subTest(days=days):
                instant=inicio+timedelta(days=days)
                new=load(instant,token)
                self.assertTrue(new['paginas'][nota]['reuso'])
                self.assertEqual(new['incremental']['dia'],instant.date().isoformat())
                self.assertNotIn('reuso',new['paginas']['/contas-a-receber/'])
                self.assertNotIn('reuso',new['paginas']['/pedidos/criar/'])
                self.assertTrue(all('/vendas/' in k or '/pedidos/' in k
                                    for k,p in new['paginas'].items() if p.get('reuso')))
        ref=load(instant)
        self.assertEqual(new['clientes_interface'],ref['clientes_interface'])
        self.assertEqual(set(new['paginas']),set(ref['paginas']))
        for path,page in new['paginas'].items():
            if page.get('reuso'):
                self.assertEqual(LeitorPaginas(base).ler(base['paginas'][path]),
                                 LeitorPaginas(ref).ler(ref['paginas'][path]))
        m.ItemVenda.objects.filter(venda=self.notas[-1]).update(quantidade=3)
        self.assertNotIn('reuso',load(instant,token)['paginas'][nota])
        self.assertEqual(load(instant,token+'!')['incremental']['reutilizadas'],0)

    def test_sexta_a_segunda_e_virada_durante_preparacao(self):
        from datetime import datetime
        from unittest.mock import patch
        from .rua_incremental import BELEM
        url='/api/modo-rua/carga/?paginas=blocos1&incremental=1&device_id='+str(uuid4())
        sexta=datetime(2026,1,30,7,tzinfo=BELEM)
        with patch('django.utils.timezone.now',return_value=sexta):
            token=self.client.post(url).json()['incremental']['indice']
        with patch('django.utils.timezone.now',return_value=sexta+timedelta(days=3)):
            d=self.client.post(url,data=token,content_type='text/plain').json()
            self.assertEqual(d['incremental']['dia'],'2026-02-02')
            self.assertGreater(d['incremental']['reutilizadas'],0)
        now=datetime(2025,12,31,23,59,tzinfo=BELEM)
        original=rua.preparar
        with patch('django.utils.timezone.now',return_value=now) as clock:
            def crossing(*args,**kwargs):
                result=original(*args,**kwargs)
                clock.return_value=now+timedelta(minutes=2)
                return result
            with patch.object(rua,'preparar',side_effect=crossing):
                r=self.client.post(url)
            self.assertEqual((r.status_code,r.json()['code']),(409,'virada_dia'))
            self.assertEqual(self.client.post(url).json()['incremental']['dia'],'2026-01-01')

    def test_incremental_versoes_indiretas_remocao_e_escopo(self):
        from .rua_compartilhados import LeitorPaginas
        device=uuid4()
        def carregar(token='', aparelho=device):
            response=self.client.post('/api/modo-rua/carga/?paginas=blocos1&incremental=1&device_id='+str(aparelho),
                                      data=token,content_type='text/plain')
            self.assertEqual(response.status_code,200)
            return response.json()
        base=carregar()
        token=base['incremental']['indice']
        self.assertTrue(token)
        self.assertEqual(base['incremental']['reutilizadas'],0)
        nota=reverse('estoque:venda_detalhe',args=[self.notas[-1].pk])
        pedido=reverse('estoque:pedido_detalhe',args=[self.pedido.pk])
        igual=carregar(token)
        self.assertTrue(igual['paginas'][nota]['reuso'])
        self.assertTrue(igual['paginas'][pedido]['reuso'])
        self.assertNotIn('partes',igual['paginas'][nota])
        self.assertEqual(igual['medicoes']['consultas'],base['medicoes']['consultas'])
        m.Cliente.objects.filter(pk=self.cliente.pk).update(nome='Mudou sem tocar na venda')
        m.ItemPedido.objects.filter(pedido=self.pedido).delete()
        atual=carregar(token)
        for url in (nota,pedido):
            self.assertNotIn('reuso',atual['paginas'][url])
        self.assertIn(b'Mudou sem tocar na venda',LeitorPaginas(atual).ler(atual['paginas'][nota]))
        m.Pedido.objects.filter(pk=self.pedido.pk).update(status='cancelado')
        self.assertNotIn(pedido,carregar(token)['paginas'])
        self.assertEqual(carregar(token+'x')['incremental']['reutilizadas'],0)
        self.assertEqual(carregar(token,uuid4())['incremental']['reutilizadas'],0)
        with override_settings(MODO_RUA_EMPRESA_ID='outra'):
            self.assertEqual(carregar(token)['incremental']['reutilizadas'],0)

    def test_incremental_revogacao_remove_dados_e_paginas_de_venda(self):
        url='/api/modo-rua/carga/?paginas=blocos1&incremental=1&device_id='+str(uuid4())
        token=self.client.post(url).json()['incremental']['indice']
        self.user.is_superuser=False
        self.user.save(update_fields=['is_superuser'])
        self.user.groups.clear()
        self.user.user_permissions.clear()
        for name in rua.REQUIRED:
            app,code=name.split('.')
            self.user.user_permissions.add(Permission.objects.get(content_type__app_label=app,codename=code))
        data=self.client.post(url,data=token,content_type='text/plain').json()
        self.assertEqual(data['incremental']['reutilizadas'],0)
        self.assertEqual(data['notas'],[])
        self.assertEqual(data['itens_notas'],[])
        self.assertFalse(any(url.startswith('/vendas/') for url in data['paginas']))

    def test_historica_sem_conferencia_mantem_campos_sem_criar_pendencia(self):
        from datetime import date
        from .rua_entregas import preparar
        rota = m.EntregaRota.objects.create(data=date(2026, 10, 1), tipo='rota')
        bloco = m.EntregaRotaItem.objects.create(rota=rota, venda=self.notas[1])
        dados = {'entregas': []}
        paginas = {}
        preparar(dados, lambda url, template, **ctx: paginas.update({url: ctx}))
        atual = paginas[f'/entregas/{rota.pk}/checklist/']['rota']
        self.assertEqual(atual.pendencias_cards, [])
        self.assertEqual(atual.historicas_sem_conferencia, 1)
        item = dados['checklists_operacionais'][str(rota.pk)]['blocos'][0]['itens'][0]
        self.assertIsNone(item['id'])
        self.assertFalse(item['entregue'])
        self.assertFalse(bloco.checklist_itens.exists())

    def test_carga_nota_alterada_depois_da_conferencia_fora_das_cinco(self):
        from .rua_compartilhados import LeitorPaginas
        from .rua_entregas import preparar

        def concluir(venda, dias):
            rota = m.EntregaRota.objects.create(data=self.hoje-timedelta(days=dias), tipo='rota', status='concluida')
            bloco = m.EntregaRotaItem.objects.create(rota=rota, venda=venda, conferido_cliente=True,
                entrega_concluida=True, observacao='[checklist_entrega_salva]')
            for linha in venda.itens.all():
                m.EntregaChecklistItem.objects.create(rota_item=bloco, item_venda=linha, carregado=True, entregue=True)
            bloco.checklist_itens.update(atualizado_em=timezone.now()-timedelta(days=dias))
            return bloco

        venda = self.notas[-1]
        def acrescentar():
            return m.ItemVenda.objects.create(venda=venda, produto=self.p2, quantidade=1,
                unidade='UN', preco_unitario=8, valor_total=8)

        acrescentar()
        acrescentar()
        antigo = concluir(venda, 90)
        novo = acrescentar()
        m.EventoVenda.objects.create(venda=venda, tipo_evento='item_adicionado_na_nota')
        recentes = [concluir(self.notas[n], n).rota_id for n in range(1, 8)]
        loc, registros = self.historico_locacao()
        paginas = {}
        with self.assertNumQueries(6):
            preparar({'entregas': []}, lambda url, template, **ctx: paginas.update({url: ctx}))
        rota = paginas[f'/entregas/{antigo.rota_id}/checklist/']['rota']
        self.assertEqual([p['bloco'].pk for p in rota.pendencias_cards], [antigo.pk])
        antes = list(m.EntregaChecklistItem.objects.order_by('pk').values())
        with TemporaryDirectory() as pasta, override_settings(MODO_RUA_PREPARACOES_DIR=pasta):
            url = f'/api/modo-rua/carga/?paginas=blocos1&device_id={uuid4()}'
            for _ in range(2):
                with CaptureQueriesContext(connection) as consultas:
                    resposta = self.client.post(url, HTTP_X_MODO_RUA_TENTATIVA=str(uuid4()))
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta['X-Carga-SHA256'], hashlib.sha256(resposta.content).hexdigest())
                self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))
                                     for q in consultas))
                dados = resposta.json()
                self.assertEqual(dados['retencao_checklists']['ids_concluidos'], recentes[:5])
                itens = dados['checklists_operacionais'][str(antigo.rota_id)]['blocos'][0]['itens']
                self.assertEqual(sum(i['entregue'] for i in itens), 3)
                faltas = [i for i in itens if not i['entregue']]
                self.assertEqual([i['item_venda_id'] for i in faltas], [novo.pk])
                self.assertEqual(faltas[0]['campo'], f'local_{novo.pk}')
                self.assertIsNone(faltas[0]['id'])
                self.assertIsNone(faltas[0]['atualizado_em'])
                leitor = LeitorPaginas(dados)
                detalhe = reverse('locacoes:detalhe', args=[loc.pk])
                html = leitor.ler(dados['paginas'][detalhe]).decode()
                self.assertIn('Pagamento de teste', html)
                self.assertNotIn('?conferencia=', html)
                for registro in registros:
                    destino = reverse('locacoes:checklist_recolhimento_cliente', args=[registro.pk])
                    self.assertIn(f'href="{destino}"', html)
                    self.assertIn(registro.observacao, leitor.ler(dados['paginas'][destino]).decode())
                pagina = f'/entregas/{antigo.rota_id}/checklist/item/{antigo.pk}/'
                self.assertIn(self.p2.nome, leitor.ler(dados['paginas'][pagina]).decode())
                self.assertNotIn(f'/entregas/{recentes[5]}/checklist/', dados['paginas'])
                self.assertEqual(antes, list(m.EntregaChecklistItem.objects.order_by('pk').values()))

    def test_detalhe_online_preserva_selecao_da_conferencia_e_permissoes_da_carga(self):
        loc, registros = self.historico_locacao()
        resposta = self.client.get(reverse('locacoes:detalhe', args=[loc.pk]))
        for registro in registros:
            tarefa = reverse('locacoes:conferencia_recolhimento', args=[registro.tarefa_id])
            self.assertContains(resposta, f'{tarefa}?conferencia={registro.pk}')
            self.assertContains(resposta, reverse('locacoes:checklist_recolhimento_cliente', args=[registro.pk]))
        leitor = get_user_model().objects.create_user('semConsultaLocacao')
        for permissao in rua.REQUIRED:
            app, codigo = permissao.split('.')
            if permissao != 'locacoes.view_locacao':
                leitor.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codigo))
        self.client.force_login(leitor)
        self.assertEqual(self.client.get('/api/modo-rua/carga/', {'device_id': str(uuid4())}).status_code, 403)

    def test_historicos_sem_consultas_por_locacao_e_integridade_dos_destinos(self):
        from .rua_compartilhados import LeitorPaginas
        from .rua_recursos import validar_links
        def carregar():
            with CaptureQueriesContext(connection) as sql:
                dados = rua.preparar(self.user, 'testserver', uuid4(), agrupar=True)
            leitor = LeitorPaginas(dados)
            textos = {url: leitor.ler(p).decode() for url, p in dados['paginas'].items()}
            validar_links(dados, textos.values())
            return len(sql), dados, textos

        loc, registros = self.historico_locacao()
        registro = registros[0]
        tarefa = registro.tarefa
        tarefa.status = 'parcial'
        tarefa.save(update_fields=['status'])
        type(registro).objects.filter(pk=registro.pk).update(tarefa=None)
        carregar()  # Aquecer permissões e templates antes de comparar.
        antes, _, _ = carregar()
        for _ in range(4):
            self.historico_locacao()
        depois, dados, textos = carregar()
        self.assertEqual(antes, depois)
        detalhe = reverse('locacoes:detalhe', args=[loc.pk])
        url = reverse('locacoes:checklist_recolhimento_cliente', args=[registro.pk])
        self.assertIn(url, textos[detalhe])
        operacional = reverse('locacoes:conferencia_recolhimento', args=[tarefa.pk])
        self.assertIn(operacional, textos)
        self.assertIn(reverse('locacoes:checklist_entrega_cliente',
            args=[loc.conferencias_entrega.get(tarefa=None).pk]), textos[detalhe])
        with self.assertRaisesRegex(ValueError, 'conferência individual'):
            validar_links(dados, [f'<a href="{operacional}?conferencia={registro.pk}">Histórico</a>'])
        for destino in (url, operacional, detalhe):
            incompleto = dict(dados, paginas=dict(dados['paginas']))
            del incompleto['paginas'][destino]
            with self.assertRaisesRegex(ValueError, 'Destino de consulta ausente'):
                validar_links(incompleto, [f'<a href="{destino}">Consulta</a>'])
        type(registro).objects.filter(pk=registro.pk).update(tarefa=self.tarefa)
        with self.assertRaisesRegex(ValueError, 'Tarefa da conferência ausente'):
            carregar()

    def test_empacotamento_preserva_integralmente_paginas_e_dados_da_versao_publicada(self):
        import subprocess
        from types import ModuleType
        from unittest.mock import patch
        from . import rua_paginas
        from .rua_compartilhados import LeitorPaginas
        original=ModuleType('offline.paginas_publicadas');original.__package__='offline'
        exec(subprocess.check_output(['git','show','c5289f7f08137b229f93dc2ea5c6c9dd90bcce14:offline/rua_paginas.py']),original.__dict__)
        instante=timezone.now()
        with patch('django.utils.timezone.now',return_value=instante):
            with patch.object(rua_paginas,'preparar_paginas',original.preparar_paginas):
                antes=rua.preparar(self.user,'testserver',uuid4())
            # Comparar primeiro a mesma cobertura da versão histórica, byte a byte.
            with patch('offline.rua_compras.preparar_compras',return_value=False):
                depois=rua.preparar(self.user,'testserver',uuid4(),agrupar=True)
            atual=rua.preparar(self.user,'testserver',uuid4())
            agrupada=rua.preparar(self.user,'testserver',uuid4(),agrupar=True)
        pendentes='/recebimentos/recibos-pendentes/'
        self.assertEqual(set(atual['paginas']),set(antes['paginas'])|{'/compras/listas-fornecedor/','/compras/sugestao-fornecedor/',pendentes})
        self.assertEqual(set(atual['paginas']),set(agrupada['paginas']))
        normal=LeitorPaginas(atual);blocos=LeitorPaginas(agrupada)
        for url in atual['paginas']:
            self.assertEqual(normal.ler(atual['paginas'][url]),blocos.ler(agrupada['paginas'][url]),url)
        self.assertEqual(set(antes['paginas'])|{pendentes},set(depois['paginas']))
        leitor_antes=LeitorPaginas(antes);leitor_depois=LeitorPaginas(depois)
        anterior=b'<script type="module" src="/static/offline/rua-pedidos-ui.js"></script>'
        comprovantes=b'<script type="module" src="/static/offline/rua-comprovantes.js"></script>'
        nova=leitor_depois.ler(depois['paginas'][pendentes])
        self.assertEqual(nova,normal.ler(atual['paginas'][pendentes]))
        self.assertEqual(nova.count(comprovantes),1)
        self.assertIn(anterior+comprovantes,nova)
        self.assertIn(b'id="recibosPendentesLista"',nova)
        self.assertIn(b'id="recibosFiltros"',nova)
        com_envio={'/','/receber-cliente/',f'/contas-a-receber/cliente/{self.cliente.pk}/receber/',
                   f'/entregas/{self.rota.pk}/checklist/'}
        self.assertTrue(com_envio.issubset(antes['paginas']))
        for url in antes['paginas']:
            esperado=leitor_antes.ler(antes['paginas'][url])
            if url in com_envio:
                self.assertEqual(esperado.count(anterior),1,url)
                esperado=esperado.replace(anterior,anterior+comprovantes,1)
            self.assertEqual(esperado,leitor_depois.ler(depois['paginas'][url]),url)
        for field in ('clientes','produtos','comerciais','comercial_itens','contas','pedidos','itens_pedido','entregas','itens_notas','checklists','tarefas','preferencias','destaques'):
            self.assertEqual(antes[field],depois[field],field)
    def test_retencao_todos_pendentes_antigos_e_cinco_concluidos_por_conferencia(self):
        from .rua_entregas import preparar
        completas=[]
        for n in range(8):
            rota=m.EntregaRota.objects.create(data=self.hoje-timedelta(days=40-n),tipo='unitaria')
            item=m.EntregaRotaItem.objects.create(rota=rota,venda=self.notas[0],entrega_concluida=True,conferido_cliente=True)
            ck=m.EntregaChecklistItem.objects.create(rota_item=item,item_venda=self.notas[0].itens.first(),carregado=True,entregue=True)
            m.EntregaChecklistItem.objects.filter(pk=ck.pk).update(atualizado_em=timezone.now()-timedelta(days=n))
            completas.append(rota)
        antiga=m.EntregaRota.objects.create(data=self.hoje-timedelta(days=900),tipo='rota',status='concluida')
        parcial=m.EntregaRotaItem.objects.create(rota=antiga,venda=self.notas[1],status='parcial',observacao='[checklist_entrega_salva]')
        m.EntregaChecklistItem.objects.create(rota_item=parcial,item_venda=self.notas[1].itens.first(),entregue=False)
        # Uma rota mista continua integralmente disponível, mesmo com bloco antigo concluído.
        misto=m.EntregaRotaItem.objects.create(rota=antiga,venda=self.notas[2],entrega_concluida=True)
        m.EntregaChecklistItem.objects.create(rota_item=misto,item_venda=self.notas[2].itens.first(),entregue=True)
        before=list(m.EntregaRotaItem.objects.order_by('pk').values())
        data={'entregas':[]};paginas={}
        with self.assertNumQueries(6):
            preparar(data,lambda url,template,**ctx:paginas.__setitem__(url,ctx))
        self.assertEqual(data['retencao_checklists']['ids_concluidos'],[r.pk for r in completas[:5]])
        self.assertEqual(data['retencao_checklists']['concluidos'],5)
        self.assertIn('/entregas/%s/checklist/'%antiga.pk,paginas)
        self.assertIn('/entregas/%s/checklist/item/%s/'%(antiga.pk,misto.pk),paginas)
        for r in completas[5:]:
            self.assertNotIn('/entregas/%s/checklist/'%r.pk,paginas)
        self.assertEqual(before,list(m.EntregaRotaItem.objects.order_by('pk').values()))

    def test_carga_preserva_divida_antiga_de_rota_concluida_fora_dos_cinco(self):
        import gzip,base64
        antigas=[]
        for n in range(7):
            dia=self.hoje-timedelta(days=600+n)
            venda=m.Venda.objects.create(cliente=self.cliente,data_venda=dia,total=9,tipo_pagamento='A prazo')
            iv=m.ItemVenda.objects.create(venda=venda,produto=self.p1,quantidade=1,unidade='UN',preco_unitario=9,valor_total=9)
            rota=m.EntregaRota.objects.create(data=dia,tipo='unitaria')
            item=m.EntregaRotaItem.objects.create(rota=rota,venda=venda,entrega_concluida=True)
            ck=m.EntregaChecklistItem.objects.create(rota_item=item,item_venda=iv,entregue=True)
            m.EntregaChecklistItem.objects.filter(pk=ck.pk).update(atualizado_em=timezone.now()-timedelta(days=n))
            antigas.append((venda,rota))
        venda,excluida=antigas[-1]
        conta=m.ContaReceber.objects.create(cliente=self.cliente,venda=venda,data_emissao=venda.data_venda,
            data_vencimento=venda.data_venda,valor_original=9,valor_em_aberto=9,status='aberta')
        response=self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())})
        self.assertEqual(response.status_code,200)
        data=response.json()
        self.assertIn(conta.pk,[c['id'] for c in data['contas']])
        self.assertIn('/vendas/%s/'%venda.pk,data['paginas'])
        self.assertNotIn('/entregas/%s/checklist/'%excluida.pk,data['paginas'])
        for p in data['paginas'].values():
            from .rua_compartilhados import LeitorPaginas
            html=LeitorPaginas(data).ler(p).decode()
            self.assertNotIn('href="/entregas/%s/checklist/'%excluida.pk,html)

    def test_checklist_pendencia_respeita_origem_sem_releituras_por_bloco(self):
        from .rua_entregas import preparar
        from estoque.views import checklists_validos_rota_item
        outra=m.EntregaRota.objects.create(data=self.hoje,tipo='rota')
        segunda=m.EntregaRotaItem.objects.create(rota=outra,venda=self.notas[0],is_pendencia=True,origem_pendencia=self.entrega)
        iv=self.notas[0].itens.first()
        m.EntregaChecklistItem.objects.create(rota_item=segunda,item_venda=iv)
        rota_final=m.EntregaRota.objects.create(data=self.hoje,tipo='rota')
        terceira=m.EntregaRotaItem.objects.create(rota=rota_final,venda=self.notas[0],is_pendencia=True,origem_pendencia=segunda,ordem_entrega=2)
        valido=m.EntregaChecklistItem.objects.create(rota_item=terceira,item_venda=iv)
        indevido=m.ItemVenda.objects.create(venda=self.notas[0],produto=self.p2,quantidade=2,unidade='UN',preco_unitario=8,valor_total=16)
        m.EntregaChecklistItem.objects.create(rota_item=terceira,item_venda=indevido)
        esperado=[c.pk for c in checklists_validos_rota_item(terceira)]
        paginas={}
        preparar({'entregas':[]},lambda url,template,**ctx:paginas.__setitem__(url,ctx))
        item=next(i for i in paginas['/entregas/%s/checklist/'%rota_final.pk]['itens_entrega'] if i.pk==terceira.pk)
        self.assertEqual([c.pk for c in item.checklists_ordenados],esperado)
        self.assertEqual(esperado,[valido.pk])

    def test_integridade_links_detecta_checklist_ausente_e_aceita_alias_do_painel(self):
        from .rua_recursos import validar_links
        data={'paginas':{'/':{},'/entregas/':{}},'permissions':[]}
        html='<a href="/estoque/">Painel</a><a href="/entregas/219/checklist/">Checklist</a>'
        with self.assertRaisesMessage(ValueError,'/entregas/219/checklist/'):
            validar_links(data,[html,''])
        data['paginas']['/entregas/219/checklist/']={}
        with self.assertNumQueries(0):validar_links(data,[html,'',''])
        self.assertEqual(data['navegacao_integridade']['destinos_consulta_verificados'],2)

    def test_checklist_concluido_preserva_itens_estados_e_consulta_original(self):
        from .rua_entregas import preparar
        self.entrega.entrega_concluida=True;self.entrega.conferido_cliente=True
        self.entrega.save(update_fields=['entrega_concluida','conferido_cliente'])
        m.EntregaChecklistItem.objects.filter(rota_item=self.entrega).update(carregado=True,entregue=True)
        antes=list(m.EntregaChecklistItem.objects.order_by('pk').values())
        data={'entregas':[],'notas':[]};paginas={}
        preparar(data,lambda url,template,**ctx:paginas.__setitem__(url,(template,ctx)))
        path='/entregas/%s/checklist/'%self.rota.pk
        self.assertEqual(paginas[path][0],'estoque/entrega_checklist.html')
        item=paginas[path][1]['itens_entrega_conferidos'][0]
        self.assertEqual(item.pk,self.entrega.pk)
        self.assertTrue(item.carregamento_conferido);self.assertTrue(item.entrega_conferida)
        self.assertEqual(len(item.checklists_ordenados),1)
        self.assertEqual(item.checklists_ordenados[0].item_venda.produto_id,self.p1.pk)
        self.assertTrue(item.checklists_ordenados[0].entregue)
        online=self.client.get(path).context['itens_entrega_conferidos'][0]
        self.assertEqual([(c.item_venda_id,c.carregado,c.entregue) for c in item.checklists_ordenados],
                         [(c.item_venda_id,c.carregado,c.entregue) for c in online.checklists_ordenados])
        individual=paginas[item.checklist_url][1]
        self.assertIn('Entrega concluída',individual['final_statuses'])
        self.assertEqual(individual['itens'][0]['quantidade'],self.notas[0].itens.first().quantidade)
        self.assertEqual(antes,list(m.EntregaChecklistItem.objects.order_by('pk').values()))

    def test_entregas_dia_mesmos_criterios_online_inclusive_concluidas_e_notas_antigas(self):
        from .rua_entregas import preparar
        anterior=self.hoje-timedelta(days=1)
        rota=m.EntregaRota.objects.create(data=anterior,tipo='rota')
        m.EntregaRotaItem.objects.create(rota=rota,venda=self.notas[1])
        concluida=m.EntregaRota.objects.create(data=self.hoje,tipo='rota',status='concluida')
        m.EntregaRotaItem.objects.create(rota=concluida,venda=self.notas[2],status='entregue',entrega_concluida=True)
        sem_rota=m.Venda.objects.create(cliente=self.cliente,data_venda=self.hoje,total=7,tipo_pagamento='Pix')
        data={'entregas':[{'rota__data':rota.data}],'notas':[]};contextos={}
        with self.assertNumQueries(6):
            preparar(data,lambda url,template,**ctx:contextos.__setitem__(url,ctx))
        for dia in (self.hoje,anterior):
            online=self.client.get('/entregas/',{'data':str(dia)}).context
            local=contextos['/entregas/?data='+str(dia)]
            self.assertEqual([v.pk for v in local['vendas']],[v.pk for v in online['vendas']])
            self.assertEqual([r.pk for r in local['rotas']],[r.pk for r in online['rotas']])
            self.assertEqual([(v.tem_entrega_criada,v.entrega_status_texto) for v in local['vendas']],[(v.tem_entrega_criada,v.entrega_status_texto) for v in online['vendas']])
        atual=contextos['/entregas/?data='+str(self.hoje)]
        self.assertIn(sem_rota.pk,[v.pk for v in atual['vendas']])
        self.assertNotIn(self.notas[2].pk,[v.pk for v in atual['vendas']])
        self.assertIn(concluida.pk,[r.pk for r in atual['rotas']])
        self.assertIn(self.notas[2].pk,[i.venda_id for r in atual['rotas'] for i in r.itens_entrega])

    def test_snapshot_completo_readonly_precos_contas_antigas_e_hash(self):
        before={model.__name__:list(model.objects.order_by('pk').values()) for model in
                (m.Cliente,m.Produto,m.Venda,m.ContaReceber,m.MovimentoFinanceiro,OperacaoSincronizacao)}
        r=self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())})
        self.assertEqual(r.status_code,200,r.content[:200]);data=r.json()
        self.assertEqual(r['X-Carga-SHA256'],hashlib.sha256(r.content).hexdigest())
        self.assertIn('no-store',r['Cache-Control'])
        self.assertEqual(data['contas'][0]['valor_em_aberto'],'4.00')
        self.assertLess(data['contas'][0]['data_emissao'],str(self.hoje-timedelta(days=700)))
        for cond in ('vista','prazo'):
            oportunidades=data['comerciais'][str(self.cliente.pk)][cond]['oportunidades']
            self.assertEqual(oportunidades['notas_consideradas'],10)
            self.assertNotIn(self.p1.pk,{data['comercial_itens'][i]['produto_id'] for i in oportunidades['sugestoes']})
            ref=data['comerciais'][str(self.cliente.pk)][cond]['sugestoes'][0]
            self.assertEqual(data['comercial_itens'][ref]['produto_id'],self.p1.pk)
        self.assertEqual(before,{model.__name__:list(model.objects.order_by('pk').values()) for model in
                (m.Cliente,m.Produto,m.Venda,m.ContaReceber,m.MovimentoFinanceiro,OperacaoSincronizacao)})
        self.assertGreater(len(data['recursos']),5)
        self.assertIn('/',data['paginas'])
        self.assertIn('/pedidos/criar/',data['paginas'])
        self.assertGreater(data['navegacao_integridade']['destinos_consulta_verificados'],0)
        shell=self.client.get('/modo-rua/shell/').content.decode()
        self.assertNotIn(self.cliente.nome,shell);self.assertNotIn('administrador',shell)

    def test_preparacao_paridade_sem_sql_por_cliente_e_preferencias(self):
        self.salvar(self.sorv,produto_ids=[self.p2.pk],acao='excluir')
        m.PreferenciaComercialCliente.objects.create(cliente=self.cliente,produto=self.p3,estado='nao_oferecer',
                                                    usuario=self.user,versao=1,origem_decisao='operador')
        produtos={p.pk:p for p in m.Produto.objects.filter(ativo=True,excluido=False)}
        comum=PreparacaoComercial([self.cliente.pk],produtos,self.hoje)
        for cond in ('vista','prazo'):
            expected=motor.oportunidades_produtos_cliente(self.cliente.pk,condicao=cond,contexto='pedido',completo=True)
            habitual=motor.recomendar_produtos_cliente(self.cliente.pk,condicao=cond)
            with transaction.atomic(), self.assertNumQueries(0):
                atual=motor.oportunidades_produtos_cliente(self.cliente.pk,condicao=cond,contexto='pedido',completo=True,preparacao=comum)
                sugestoes=motor.recomendar_produtos_cliente(self.cliente.pk,condicao=cond,preparacao=comum)
            self.assertEqual(atual,expected);self.assertEqual(sugestoes,habitual)

    def test_permissoes_device_post_e_suspensao_legada_preservada(self):
        self.assertEqual(self.client.get('/api/modo-rua/carga/').status_code,400)
        self.assertEqual(self.client.put('/api/modo-rua/carga/').status_code,405)
        leitor=get_user_model().objects.create_user('leitorRua')
        self.client.force_login(leitor)
        self.assertEqual(self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())}).status_code,403)
        self.assertEqual(self.client.get('/modo-rua/').status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())}).status_code,401)
        self.assertEqual(self.client.get('/modo-rua/shell/').status_code,200)

    def test_custo_consultas_nao_cresce_com_clientes(self):
        # Aquecer somente verificações de schema; não há cache de dados comerciais.
        rua.preparar(self.user,'testserver',uuid4())
        a=rua.preparar(self.user,'testserver',uuid4())
        for i in range(8):
            cli=m.Cliente.objects.create(nome='Mais cliente %s'%i);cli.segmentos_comerciais.add(self.bar)
        b=rua.preparar(self.user,'testserver',uuid4())
        self.assertEqual(a['medicoes']['consultas'],b['medicoes']['consultas'])
        self.assertEqual(len(b['clientes']),len(a['clientes'])+8)

    def test_painel_central_acesso_condicionado_e_gestao_sem_menus_paralelos(self):
        self.assertContains(self.client.get('/'),'id="btnModoRuaPainel"')
        pagina=self.client.get('/modo-rua/')
        self.assertContains(pagina,'href="/">← Painel central')
        self.assertNotContains(pagina,'aria-label="Consultas do Modo Rua"')
        self.assertNotContains(pagina,'id="rua-search"')
        self.assertContains(pagina,'id="rua-pending"')
        leitor=get_user_model().objects.create_user('consulta-painel-rua')
        leitor.user_permissions.add(Permission.objects.get(content_type__app_label='estoque',codename='view_produto'))
        self.client.force_login(leitor)
        painel = self.client.get('/')
        self.assertNotContains(painel,'id="btnModoRuaPainel"')
        self.assertNotContains(painel,'Métricas Comerciais')
        self.assertEqual(self.client.get('/modo-rua/').status_code,403)


@skipUnless(Path(CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ModoRuaBrowserTests(Fixtures,StaticLiveServerTestCase):
    def test_espera_progressiva_cancelamento_e_relogio_do_servidor(self):
        with TemporaryDirectory(prefix='rua-espera-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome)
                tab.call('Emulation.setTimezoneOverride',{'timezoneId':'Asia/Tokyo'})
                tab.evaluate("""window.origFetch=fetch;window.ids=[];
                    window.fetch=(u,o)=>{
                      if(!String(u).startsWith('/api/modo-rua/carga/'))return origFetch(u,o);
                      ids.push(o.headers['X-Modo-Rua-Tentativa']);
                      return Promise.resolve(new Response('{}',{status:429,headers:{'Retry-After':'10','X-Modo-Rua-Ocupado':'1'}}));
                    };document.querySelector('#rua-load').click();true""")
                tab.wait("document.querySelector('#rua-load').textContent==='Cancelar espera'")
                tab.evaluate("document.querySelector('#rua-load').click();true")
                tab.wait("document.querySelector('#rua-status').textContent.includes('cancelada')")
                result=tab.evaluate("""(async()=>{
                    const m=await import('/static/offline/rua-store.js'),repo=await m.repository();
                    const headers=new Headers({'Retry-After':'45'});
                    let limited=false;
                    try{m.busyDelay(headers,8,220000)}catch{limited=true}
                    const a={relogio:{server:Date.parse('2026-01-01T02:59:00Z'),local:performance.timeOrigin+performance.now()}};
                    Date.now=()=>0;
                    return [ids.length,!!await repo.get('metadata',m.ACTIVE),limited,
                            m.busyDelay(headers,0,0)>=45000,m.operationTime(a).slice(0,16)];
                })()""")
                self.assertEqual(result,[1,False,True,True,'2026-01-01T02:59'])
            finally:chrome.stop()

    def test_nova_tentativa_ao_virar_dia(self):
        with TemporaryDirectory(prefix='rua-virada-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome)
                tab.evaluate("""window.saved=fetch;window.attempts=[];
                    window.fetch=(u,o)=>{
                        if(String(u).startsWith('/api/modo-rua/carga/')){
                            attempts.push(o.headers['X-Modo-Rua-Tentativa']);
                            sessionStorage.setItem('tentativas',JSON.stringify(attempts));
                            if(attempts.length===1)return Promise.resolve(new Response('{"code":"virada_dia"}',{status:409}));
                        }
                        return saved(u,o);
                    };true""")
                self.loaded(tab)
                ids=tab.evaluate("JSON.parse(sessionStorage.getItem('tentativas'))")
                self.assertEqual(len(set(ids)),2)
            finally:chrome.stop()

    def test_incremental_reabertura_horario_coleta_e_base_corrompida(self):
        with TemporaryDirectory(prefix='rua-incremental-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome)
                self.loaded(tab)
                def recarregar(corromper=False):
                    tab.evaluate('document.querySelector("#rua-unload").click();true')
                    tab.wait('!document.querySelector("#rua-load").disabled')
                    if corromper:
                        tab.evaluate("""(async()=>{
                            const m=await import('/static/offline/rua-store.js'),r=await m.repository();
                            const last=await r.get('metadata','modo-rua:ultima-base');
                            const old=await r.get('snapshots',m.SNAPSHOT_PREFIX+last.id);
                            old.data.contas[0].valor_em_aberto='9999';
                            await r.put('snapshots',old);return true;
                        })()""")
                    self.loaded(tab)
                    return tab.evaluate("""(async()=>{
                        const m=await import('/static/offline/rua-store.js'),r=await m.repository();
                        const d=(await m.current(r)).data;
                        return [d.incremental.reutilizadas,d.gerado_em,
                            (await r.all('snapshots')).filter(x=>x.key.startsWith(m.SNAPSHOT_PREFIX)).length,
                            (await caches.keys()).filter(x=>x.startsWith('modo-rua-')).length];
                    })()""")
                self.assertEqual(recarregar(True)[0],0)
                hits,clock,bases,caches=recarregar()
                self.assertGreater(hits,0)
                self.assertEqual((bases,caches),(1,1))
                chrome.stop()
                chrome=Chrome(CHROME,profile).start()
                tab=chrome.tab()
                tab.call('Network.enable')
                tab.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
                tab.call('Page.navigate',{'url':self.live_server_url+reverse('estoque:venda_detalhe',args=[self.notas[-1].pk])})
                tab.wait('!!document.getElementById("rua-context")')
                self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-context").textContent).gerado_em'),clock)
            finally:
                chrome.stop()

    def open(self,chrome):
        tab=chrome.tab();tab.call('Network.enable')
        tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
        tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
        tab.wait('!!document.querySelector("#rua-load") && !document.querySelector("#rua-load").disabled')
        return tab

    def loaded(self,tab):
        tab.evaluate('document.querySelector("#rua-load").click();true')
        tab.wait('location.pathname==="/" && !!window.ModoRua?.ativo && document.documentElement.dataset.ruaPainel==="confirmado"',timeout=60)
        tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
        tab.wait('document.querySelector("#rua-load")?.textContent==="Modo Rua carregado" && document.querySelector("#rua-load").disabled')
        return tab.evaluate('(async()=>{const m=await import("/static/offline/rua-store.js");const r=await m.repository();return (await m.current(r)).data.carga_id})()')

    def test_interrupcao_preserva_anterior_operacoes_e_bloqueia_nova_carga_pendente(self):
        self.historico_locacao()
        with TemporaryDirectory(prefix='modo-rua-interrupcao-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);old=self.loaded(tab)
                # Nova regra operacional: só iniciar outra carga após encerrar
                # com sucesso o ciclo vazio. O snapshot anterior é preservado.
                tab.evaluate('document.querySelector("#rua-unload").click();true')
                tab.wait('!document.querySelector("#rua-load").disabled')
                # Estáticos íntegros agora são reaproveitados; interromper a tela
                # de gestão, que continua sendo conferida no servidor a cada carga.
                tab.evaluate('''window.originalFetch=window.fetch;window.fetch=(u,o)=>String(u)==='/modo-rua/shell/'?Promise.reject(new Error('Interrupção de teste')):originalFetch(u,o);document.querySelector('#rua-load').click();true''')
                try:tab.wait('document.querySelector("#rua-status").textContent.includes("Interrupção de teste")')
                except AssertionError:
                    self.fail('Interrupção não identificada: '+str(tab.evaluate('({status:document.querySelector("#rua-status")?.textContent,actor:document.body.dataset.ruaActor,busy:document.querySelector("#rua-load")?.getAttribute("aria-busy")})')))
                preserved='(async()=>{const m=await import("/static/offline/rua-store.js");return (await (await m.repository()).get("snapshots",m.SNAPSHOT_PREFIX+"'+old+'")).data.carga_id})()'
                now=tab.evaluate(preserved)
                self.assertEqual(now,old)
                # Falha de integridade e quota também não podem promover uma carga parcial.
                tab.evaluate('''window.fetch=async(u,o)=>{const r=await originalFetch(u,o);if(String(u).startsWith('/api/modo-rua/carga/')){const b=await r.text();return new Response(b+' ',{headers:r.headers})}return r};document.querySelector('#rua-load').click();true''')
                tab.wait('document.querySelector("#rua-status").textContent.includes("integridade")')
                self.assertEqual(tab.evaluate(preserved),old)
                tab.evaluate('''window.fetch=originalFetch;window.originalPut=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(v,...args){if(this.name==='snapshots'&&String(v.key).startsWith('modo-rua:carga:'))throw new DOMException('Quota de teste','QuotaExceededError');return originalPut.call(this,v,...args)};document.querySelector('#rua-load').click();true''')
                tab.wait('document.querySelector("#rua-status").classList.contains("rua-error") && !document.querySelector("#rua-load").disabled')
                self.assertEqual(tab.evaluate(preserved),old)
                tab.evaluate('IDBObjectStore.prototype.put=originalPut;true')
                tab.evaluate('''(async()=>{window.fetch=originalFetch;const m=await import('/static/offline/rua-store.js');await (await m.repository()).put('operations',{operation_id:'teste-antigo',status:'pendente',payload:{preservar:true}});return true})()''')
                new=self.loaded(tab);self.assertNotEqual(old,new)
                tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');await (await m.repository()).put('operations',{operation_id:'teste-rua',modo_rua:true,status:'pendente',payload:{preservar:true}});return true})()''')
                estado = '''(async()=>{const m=await import('/static/offline/rua-store.js'),r=await m.repository();
                    return [(await m.current(r)).data.carga_id,await r.all('operations')]})()'''
                antes = tab.evaluate(estado)
                erro=tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');try{await m.load(await m.repository(),document.body.dataset.ruaActor,()=>{});return ''}catch(e){return e.message}})()''')
                self.assertIn('para descarregar',erro)
                self.assertEqual(tab.evaluate(estado), antes)
                self.assertEqual(tab.evaluate('(async()=>{const m=await import("/static/offline/rua-store.js");return (await (await m.repository()).all("operations")).length})()'),2)
                self.assertEqual(OperacaoSincronizacao.objects.count(),0)
            finally:chrome.stop()


@skipUnless(Path(CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
    MIDDLEWARE=[*settings.MIDDLEWARE,'offline.tests_modo_rua.CapturarPedidosRua'])
class ModoRuaIntegracaoBrowserTests(Fixtures,StaticLiveServerTestCase):
    open=ModoRuaBrowserTests.open
    loaded=ModoRuaBrowserTests.loaded

    def test_comprovantes_da_mesma_tarefa_sem_rede_apos_reabrir(self):
        loc, registros = self.historico_locacao()
        detalhe = reverse('locacoes:detalhe', args=[loc.pk])
        destinos = [reverse('locacoes:checklist_recolhimento_cliente', args=[r.pk]) for r in registros]
        with TemporaryDirectory(prefix='rua-comprovantes-') as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open(chrome)
                self.loaded(tab)
                REQUISICOES_RUA.clear()
                for reabrir in (False, True):
                    if reabrir:
                        chrome.stop()
                        chrome = Chrome(CHROME, profile).start()
                        tab = chrome.tab()
                        tab.call('Network.enable')
                        tab.call('Network.emulateNetworkConditions', dict(offline=True, latency=0,
                            downloadThroughput=0, uploadThroughput=0))
                        tab.call('ServiceWorker.enable')
                        tab.call('ServiceWorker.startWorker', {'scopeURL': self.live_server_url+'/'})
                    for alvo in (tab, chrome.worker(self.live_server_url+'/service-worker.js')):
                        alvo.call('Network.enable')
                        alvo.call('Network.emulateNetworkConditions', dict(offline=True, latency=0,
                            downloadThroughput=0, uploadThroughput=0))
                    self.navegar(tab, detalhe)
                    tab.wait(f'location.pathname==="{detalhe}" && document.readyState==="complete"')
                    for n, destino in enumerate(destinos):
                        self.assertIn(registros[n].observacao, tab.evaluate(
                            f"""document.querySelector('a[href="{destino}"]').closest('.border').innerText"""))
                        tab.evaluate(f"""document.querySelector('a[href="{destino}"]').click();true""")
                        tab.wait(f'location.pathname==="{destino}" && !!window.ModoRua?.ativo && document.readyState==="complete"')
                        texto = tab.evaluate('document.body.innerText')
                        self.assertIn(registros[n].observacao, texto)
                        self.assertNotIn(registros[1-n].observacao, texto)
                        tab.evaluate(f"""document.querySelector('a[href="{detalhe}"]').click();true""")
                        tab.wait(f'location.pathname==="{detalhe}" && !!window.ModoRua?.ativo && document.readyState==="complete"')
                    if not reabrir:
                        # Forçar a reconstrução a partir do pacote no próximo início.
                        self.assertTrue(tab.evaluate("""(async()=>{const m=await import('/static/offline/rua-store.js');
                            const a=await (await m.repository()).get('metadata',m.ACTIVE);
                            const cache=await caches.open(a.cache_name);
                            for(const url of """+json.dumps([detalhe, *destinos])+"""){
                                await cache.delete(url);
                                if(await cache.match(url,{ignoreSearch:true}))return false;
                            }
                            return true})()"""))
                self.assertFalse([p for _, p in REQUISICOES_RUA if p.startswith('/locacoes/')])
            finally:
                chrome.stop()

    def test_pedido_local_transacao_reenvio_concorrencia_e_falha_preservam_dados(self):
        with TemporaryDirectory(prefix='modo-rua-pedido-transacao-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab)
                self.navegar(tab,'/pedidos/criar/')
                tab.evaluate('''window.testPedido=async()=>{
                    const m=await import('/static/offline/rua-pedidos.js');
                    const s=await import('/static/offline/rua-store.js');
                    const repo=await s.repository(),record=await s.current(repo),a=await repo.get('metadata',s.ACTIVE);
                    const p=record.data.produtos.find(p=>p.apresentacoes?.precos?.UN);
                    // Pendência do motor de recomendações não pode impedir pedido manual.
                    p.apresentacoes=null;p.conversao_pendente=true;await repo.put('snapshots',record);
                    const f=new FormData();f.set('data_pedido',record.data.gerado_em.slice(0,10));f.set('cliente_id',String(record.data.clientes[0].id));
                    f.set('operador',String(record.data.operadores[0].id));f.set('observacao','Preservar');
                    f.set('itens_json',JSON.stringify([{produto_id:p.id,quantidade:'1.235',unidade:'UN',preco_unitario:'8.00',valor_total:'9.88',observacao:'Item preservado'}]));
                    const config=JSON.parse(document.getElementById('rua-pedido').textContent);
                    const first=await m.save(f,config),repeat=await m.save(f,config);
                    let stale='';try{await m.save(f,{...config,command:crypto.randomUUID()})}catch(e){stale=e.message}
                    const originalPut=IDBObjectStore.prototype.put;
                    IDBObjectStore.prototype.put=function(v,...rest){if(this.name==='operations')throw new DOMException('Quota de teste','QuotaExceededError');return originalPut.call(this,v,...rest)};
                    let failed=false;try{await m.save(f,{...config,version:1,command:crypto.randomUUID()})}catch{failed=true}finally{IDBObjectStore.prototype.put=originalPut}
                    const saved=(await m.orders(repo,a))[0],ops=(await repo.all('operations')).filter(o=>o.modo_rua),history=(await repo.all('history')).filter(o=>o.modo_rua);
                    const next=await m.save(f,{...config,version:1,command:crypto.randomUUID()});
                    const concorrentes=await Promise.allSettled([1,2].map(()=>m.save(f,{...config,version:2,command:crypto.randomUUID()})));
                    const originalPermissions=record.data.permissions;record.data.permissions=[];await repo.put('snapshots',record);
                    let denied=false;try{await m.save(f,{...config,id:crypto.randomUUID(),command:crypto.randomUUID()})}catch(e){denied=e.message.includes('permissão')}finally{record.data.permissions=originalPermissions;await repo.put('snapshots',record)}
                    const other={...a,actor_id:'outro-usuario'};
                    return {first,repeat,stale,failed,versionAfterFail:saved.version,operations:ops.length,history:history.length,next,isolated:(await m.orders(repo,other)).length,
                     payload:saved.payload,denied,concorrentes:concorrentes.map(r=>r.status),sequence:(await repo.get('metadata','device')).sequence};
                };true''')
                result=tab.evaluate('(async()=>await window.testPedido())()')
                self.assertEqual(result['first'],result['repeat'])
                self.assertIn('outra aba',result['stale'])
                self.assertTrue(result['failed']);self.assertEqual(result['versionAfterFail'],1)
                self.assertEqual(result['operations'],1);self.assertEqual(result['history'],1)
                self.assertEqual(result['next']['version'],2);self.assertEqual(result['sequence'],3)
                self.assertEqual(sorted(result['concorrentes']),['fulfilled','rejected']);self.assertTrue(result['denied'])
                self.assertEqual(result['isolated'],0)
                self.assertEqual(result['payload']['total'],'9.88')
                self.assertEqual(result['payload']['itens'][0]['quantidade'],'1.235')
                tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
                tab.wait('document.getElementById("rua-count-pending").textContent==="1"')
                self.assertTrue(tab.evaluate('document.getElementById("rua-load").disabled'))
                self.assertEqual(m.Pedido.objects.count(),1)
            finally:chrome.stop()

    def test_pedido_local_criar_editar_reabrir_sem_envio_ou_duplicidade(self):
        before={cls.__name__:list(cls.objects.order_by('pk').values()) for cls in (m.Pedido,m.ItemPedido,m.Venda,m.MovimentoFinanceiro,m.EntregaChecklistItem)}
        with TemporaryDirectory(prefix='modo-rua-pedido-local-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab);REQUISICOES_RUA.clear()
                for width in (1366,390,320):
                    for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
                        target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':width==390,'latency':0,'downloadThroughput':0 if width==390 else -1,'uploadThroughput':0 if width==390 else -1})
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<400})
                    self.navegar(tab,'/pedidos/criar/')
                    tab.evaluate('document.getElementById("cliente_id").value='+json.dumps(str(self.cliente.pk))+';document.getElementById("cliente_id").dispatchEvent(new Event("change",{bubbles:true}));document.getElementById("operador").value='+json.dumps(str(self.operador.pk))+';document.getElementById("operador").dispatchEvent(new Event("change",{bubbles:true}));document.getElementById("observacao").value="Pedido de teste isolado";true')
                    tab.evaluate('document.getElementById("btn-sugestoes-usar").click();true')
                    tab.wait('!!document.querySelector("[data-suggestion-quantity]")')
                    tab.evaluate('document.querySelector("[data-sugestao-adicionar]")?.click();true')
                    tab.wait('document.querySelectorAll("#tbody-itens tr").length>0')
                    tab.evaluate('document.getElementById("btn-salvar").click();document.getElementById("btn-salvar").click();true')
                    tab.wait('location.pathname.includes("/pedidos/local/") && !!document.getElementById("rua-pedido-confirmado")',timeout=20)
                    self.assertIn('aguardando descarga',tab.evaluate('document.getElementById("rua-pedido-confirmado").textContent'))
                    path=tab.evaluate('location.pathname')
                    self.assertEqual(tab.evaluate('document.getElementById("observacao").value'),'Pedido de teste isolado')
                    self.assertEqual(tab.evaluate('document.querySelectorAll("#tbody-itens tr").length'),1)
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    if width==1366:
                        tab.evaluate('''window.putAntesFalha=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(v,...args){if(this.name==='operations')throw new DOMException('Quota isolada','QuotaExceededError');return putAntesFalha.call(this,v,...args)};document.getElementById('observacao').value='Preservar após falha';document.getElementById('btn-salvar').click();true''')
                        tab.wait('!document.getElementById("btn-salvar").disabled && document.body.textContent.includes("interrompida")')
                        self.assertEqual(tab.evaluate('document.getElementById("observacao").value'),'Preservar após falha')
                        self.assertTrue(tab.evaluate('document.getElementById("btn-salvar-venda").disabled'))
                        self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-pedido").textContent).version'),1)
                        tab.evaluate('IDBObjectStore.prototype.put=putAntesFalha;true')
                    # Alteração e salvamento consecutivos mantém uma operação por pedido.
                    tab.evaluate('document.querySelector("[data-campo-item=quantidade]").value="1,235";document.getElementById("observacao").value="Editado";document.getElementById("btn-salvar").click();true')
                    tab.wait('JSON.parse(document.getElementById("rua-pedido")?.textContent||"{}").version===2',timeout=20)
                    self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-pedido").textContent).payload.itens[0].quantidade'),'1.235')
                    self.navegar(tab,'/pedidos/')
                    tab.wait('!!document.querySelector("a[href="+JSON.stringify('+json.dumps(path)+')+"]")')
                self.assertEqual(tab.evaluate('document.querySelector("[data-rua-local]").dataset.ruaLocal'),path.split('/')[3])
                self.navegar(tab,'/pedidos/?data_inicio=2099-01-01')
                tab.wait('!!document.querySelector("[data-rua-local]") && [...document.querySelectorAll("[data-rua-local]")].every(r=>r.style.display==="none")')
                tab.evaluate('document.querySelector("[name=data_inicio]").value="";document.querySelector("[name=data_inicio]").dispatchEvent(new Event("input",{bubbles:true}));true')
                tab.wait('[...document.querySelectorAll("[data-rua-local]")].every(r=>r.style.display!=="none")')
                # Persistência após fechar e reabrir o navegador com o mesmo perfil, sem rede.
                chrome.stop();chrome=Chrome(CHROME,profile).start();tab=chrome.tab()
                tab.call('Network.enable');tab.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                self.navegar(tab,path)
                self.assertEqual(tab.evaluate('document.getElementById("observacao").value'),'Editado')
                self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-pedido").textContent).version'),2)
                tab.evaluate('document.getElementById("observacao").value="Sem internet";document.getElementById("btn-salvar").click();true')
                tab.wait('JSON.parse(document.getElementById("rua-pedido")?.textContent||"{}").version===3',timeout=20)
                values=tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js');const r=await s.repository();return (await r.all('operations')).filter(o=>o.modo_rua)})()''')
                pedidos=[v for v in values if v['type']=='modo_rua.pedido']
                visitas=[v for v in values if v['type']=='modo_rua.atendimento']
                self.assertEqual(len(values),6)
                self.assertEqual(len(pedidos),3)
                self.assertEqual(sorted(v['version'] for v in pedidos),[2,2,3])
                self.assertEqual(len({v['aggregate_id'] for v in visitas}),3)
                self.assertEqual({v['aggregate_id'] for v in visitas},{v['payload']['piloto']['id'] for v in pedidos})
                self.assertTrue(all(v['status']=='pendente' for v in values))
                self.assertFalse([r for r in REQUISICOES_RUA if r[0]=='POST'])
                self.assertFalse([r for r in REQUISICOES_RUA if r[1].startswith(('/pedidos/','/clientes/'))])
                self.assertEqual(before,{cls.__name__:list(cls.objects.order_by('pk').values()) for cls in (m.Pedido,m.ItemPedido,m.Venda,m.MovimentoFinanceiro,m.EntregaChecklistItem)})
                # A precisão de 1,235 acima é uma prova de persistência. Para a descarga
                # usar uma quantidade inteira permitida pela apresentação UN da fixture.
                for op in pedidos:
                    self.navegar(tab,'/pedidos/local/'+op['aggregate_id']+'/editar/')
                    tab.wait("!!document.querySelector('[data-campo-item=quantidade]')")
                    tab.evaluate('document.querySelector("[data-campo-item=quantidade]").value="2";document.getElementById("btn-salvar").click();true')
                    tab.wait('JSON.parse(document.getElementById("rua-pedido")?.textContent||"{}").version==='+str(op['version']+1),timeout=20)
                # Reconexão somente depois das verificações de ausência de envio offline.
                tab.call('Network.emulateNetworkConditions',dict(offline=False,latency=0,downloadThroughput=-1,uploadThroughput=-1))
                tab.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
                tab.call('Page.navigate',dict(url=self.live_server_url+'/modo-rua/'))
                tab.wait("document.getElementById('rua-count-pending')?.textContent==='6'")
                resultado=tab.evaluate("(async()=>await (await import('/static/offline/rua-descarga.js')).unload())()")
                self.assertEqual(resultado['confirmadas'],6,resultado)
                self.assertEqual(m.Atendimento.objects.filter(rua=True,pedido__isnull=False).count(),3)
                self.assertEqual(m.Atendimento.objects.count(),3)
                self.assertEqual(m.Pedido.objects.count(),len(before['Pedido'])+3)
                self.assertEqual(m.ItemPedido.objects.filter(pedido_id__in=m.Atendimento.objects.values('pedido_id'),quantidade=2).count(),3)
            finally:chrome.stop()

    def test_retencao_sem_links_para_checklists_excluidos_no_navegador_offline(self):
        concluidas=[]
        for n in range(7):
            rota=m.EntregaRota.objects.create(data=self.hoje,tipo='unitaria')
            item=m.EntregaRotaItem.objects.create(rota=rota,venda=self.notas[0],entrega_concluida=True)
            ck=m.EntregaChecklistItem.objects.create(rota_item=item,item_venda=self.notas[0].itens.first(),entregue=True)
            m.EntregaChecklistItem.objects.filter(pk=ck.pk).update(atualizado_em=timezone.now()-timedelta(days=n))
            concluidas.append(rota.pk)
        with TemporaryDirectory(prefix='modo-rua-retencao-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab);REQUISICOES_RUA.clear()
                retencao=tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');return (await m.current(await m.repository())).data.retencao_checklists})()''')
                self.assertEqual(retencao['ids_concluidos'],concluidas[:5])
                for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                self.navegar(tab,'/entregas/?data='+str(self.hoje))
                links=tab.evaluate('[...document.querySelectorAll("a[data-route-checklist-link]")].map(a=>Number(a.dataset.rotaId))')
                self.assertEqual(set(links),set(concluidas[:5]+[self.rota.pk]))
                for rota_id in concluidas[5:]:
                    self.assertFalse(tab.evaluate('!!document.querySelector('+json.dumps('a[href="/entregas/%s/checklist/"]'%rota_id)+')'))
                self.navegar(tab,'/entregas/%s/checklist/'%concluidas[0])
                self.navegar(tab,'/')
                self.assertFalse([r for r in REQUISICOES_RUA if r[1].startswith('/entregas/')])
            finally:chrome.stop()

    def test_checklists_concluidos_retornos_e_notas_sem_rede(self):
        self.entrega.entrega_concluida=True;self.entrega.conferido_cliente=True
        self.entrega.save(update_fields=['entrega_concluida','conferido_cliente'])
        m.EntregaChecklistItem.objects.filter(rota_item=self.entrega).update(carregado=True,entregue=True)
        outra=m.EntregaRota.objects.create(data=self.hoje,tipo='unitaria',status='concluida')
        outro_item=m.EntregaRotaItem.objects.create(rota=outra,venda=self.notas[2],entrega_concluida=True,conferido_cliente=True)
        m.EntregaChecklistItem.objects.create(rota_item=outro_item,item_venda=self.notas[2].itens.first(),carregado=True,entregue=True)
        antes={cls.__name__:list(cls.objects.order_by('pk').values()) for cls in (m.Venda,m.EntregaRotaItem,m.EntregaChecklistItem,m.MovimentoFinanceiro)}
        with TemporaryDirectory(prefix='modo-rua-checklists-concluidos-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab);REQUISICOES_RUA.clear()
                for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                for rota,item in ((self.rota,self.entrega),(outra,outro_item)):
                    self.navegar(tab,'/entregas/?data='+str(self.hoje))
                    tab.evaluate('document.querySelector('+json.dumps('a[href="/entregas/%s/checklist/"]'%rota.pk)+').click();true')
                    tab.wait('location.pathname==='+json.dumps('/entregas/%s/checklist/'%rota.pk)+' && !!window.ModoRua?.ativo && document.readyState==="complete"')
                    self.assertEqual(tab.evaluate('performance.getEntriesByType("navigation")[0].responseStatus'),200)
                    self.assertTrue(tab.evaluate('document.body.textContent.includes('+json.dumps(self.p1.nome)+')'))
                    self.assertTrue(tab.evaluate('!!document.querySelector("[data-locked-block=true]")'))
                    individual='/entregas/%s/checklist/item/%s/'%(rota.pk,item.pk)
                    self.navegar(tab,individual)
                    self.assertIn('Entrega concluída',tab.evaluate('document.body.textContent'))
                    self.navegar(tab,'/entregas/%s/checklist/cliente/%s/'%(rota.pk,item.venda_id))
                    self.assertEqual(tab.evaluate('location.pathname'),individual)
                    self.navegar(tab,'/vendas/%s/'%item.venda_id)
                    self.navegar(tab,'/estoque/')
                self.assertFalse([r for r in REQUISICOES_RUA if r[1].startswith(('/entregas/','/vendas/'))])
                self.assertEqual(antes,{cls.__name__:list(cls.objects.order_by('pk').values()) for cls in (m.Venda,m.EntregaRotaItem,m.EntregaChecklistItem,m.MovimentoFinanceiro)})
            finally:chrome.stop()

    def test_retorno_recupera_painel_do_snapshot_se_cache_perder_pagina(self):
        with TemporaryDirectory(prefix='modo-rua-retorno-cache-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab)
                tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');const a=await (await m.repository()).get('metadata',m.ACTIVE);return (await caches.open(a.cache_name)).delete('/')})()''')
                for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                tab.call('Page.navigate',{'url':self.live_server_url+'/entregas/999999/checklist/'})
                tab.wait('document.body?.textContent.includes("não está disponível")')
                self.assertTrue(tab.evaluate("""!!document.querySelector('nav[aria-label="Retornar ao sistema"]')"""))
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                tab.evaluate('document.querySelector("a.principal").click();true')
                tab.wait('!!document.getElementById("btnModoRuaPainel") && !!window.ModoRua?.ativo')
                self.assertEqual(tab.evaluate('performance.getEntriesByType("navigation")[0].responseStatus'),200)
            finally:chrome.stop()

    def test_aviso_indisponivel_permite_voltar_ao_painel_sem_rede(self):
        with TemporaryDirectory(prefix='modo-rua-retorno-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab)
                for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                tab.call('Page.navigate',{'url':self.live_server_url+'/entregas/999999/checklist/'})
                tab.wait('document.body?.textContent.includes("não está disponível")')
                self.assertEqual(tab.evaluate('[...document.querySelectorAll("a")].find(a=>a.textContent.includes("Voltar ao painel central")).getAttribute("href")'),'/')
                tab.evaluate('[...document.querySelectorAll("a")].find(a=>a.textContent.includes("Voltar ao painel central")).click();true')
                tab.wait('document.readyState==="complete" && !!document.getElementById("btnModoRuaPainel") && !!window.ModoRua?.ativo')
                self.assertEqual(tab.evaluate('performance.getEntriesByType("navigation")[0].responseStatus'),200)
            finally:chrome.stop()

    def test_buscar_entregas_aplica_data_local_online_offline(self):
        anterior=self.hoje-timedelta(days=1)
        rota=m.EntregaRota.objects.create(data=anterior,tipo='rota')
        m.EntregaRotaItem.objects.create(rota=rota,venda=self.notas[1])
        extra=m.Venda.objects.create(cliente=self.cliente,data_venda=self.hoje,total=5,tipo_pagamento='Pix')
        antes={cls.__name__:cls.objects.count() for cls in (m.Venda,m.MovimentoFinanceiro,m.EntregaRota,m.EntregaRotaItem)}
        with TemporaryDirectory(prefix='modo-rua-data-entregas-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab);REQUISICOES_RUA.clear()
                for offline in (False,True):
                    if offline:
                        for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
                            target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                    self.navegar(tab,'/entregas/')
                    for dia,ids in ((anterior,[self.notas[1].pk]),(self.hoje,[extra.pk,self.notas[0].pk]),(anterior,[self.notas[1].pk])):
                        tab.evaluate('document.getElementById("data").value='+json.dumps(str(dia))+';document.querySelector("form.entregas-filtro button").click();true')
                        tab.wait('document.readyState==="complete" && location.search==='+json.dumps('?data='+str(dia))+' && document.getElementById("data")?.value==='+json.dumps(str(dia)))
                        atual=tab.evaluate('[...[...document.querySelectorAll(".entregas-card")].find(s=>s.querySelector("h2")?.textContent.trim()==="Vendas disponiveis").querySelectorAll("tbody tr")].map(r=>Number(r.querySelector(".entregas-numero").textContent.trim().slice(1)))')
                        self.assertEqual(atual,ids)
                        self.assertTrue(tab.evaluate('[...document.querySelectorAll(".entregas-card")].find(s=>s.querySelector("h2")?.textContent.trim()==="Vendas disponiveis").querySelector(".entregas-muted").textContent.includes('+json.dumps(str(len(ids))+' venda(s)')+')'))
                        self.assertEqual(tab.evaluate('performance.getEntriesByType("navigation")[0].responseStatus'),200)
                self.assertEqual([p for method,p in REQUISICOES_RUA if p=='/entregas/'],[])
                self.assertEqual(antes,{cls.__name__:cls.objects.count() for cls in (m.Venda,m.MovimentoFinanceiro,m.EntregaRota,m.EntregaRotaItem)})
            finally:chrome.stop()

    def navegar(self,tab,path):
        tab.call('Page.navigate',{'url':self.live_server_url+path})
        try:tab.wait('document.readyState==="complete" && !!window.ModoRua?.ativo',timeout=25)
        except AssertionError:
            self.fail(path+' '+str(tab.evaluate('document.body?.innerText.slice(0,800)')))
        self.assertEqual(tab.evaluate('performance.getEntriesByType("navigation")[0].responseStatus'),200,path)
        self.assertTrue(tab.evaluate('!!document.getElementById("rua-referencia")'),path)

    def test_telas_habituais_fonte_local_online_offline_e_bloqueio_gravacoes(self):
        before={cls.__name__:cls.objects.count() for cls in (m.Venda,m.MovimentoFinanceiro,m.Pedido,m.EntregaChecklistItem)}
        with TemporaryDirectory(prefix='modo-rua-integrado-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab);REQUISICOES_RUA.clear()
                paths=['/','/clientes/consulta/','/pedidos/','/pedidos/criar/','/contas-a-receber/',
                    '/contas-a-receber/cliente/%s/receber/'%self.cliente.pk,'/vendas/consultar/',
                    '/vendas/%s/'%self.notas[-1].pk,'/entregas/','/entregas/%s/checklist/'%self.rota.pk,
                    '/pedidos/%s/'%self.pedido.pk,'/locacoes/','/locacoes/checklist-operacional/',
                    '/locacoes/%s/'%self.locacao.pk,'/locacoes/tarefas-operacionais/%s/conferencia-entrega/'%self.tarefa.pk]
                for path in paths:self.navegar(tab,path)
                self.assertEqual([p for method,p in REQUISICOES_RUA if p in paths],[])
                self.navegar(tab,'/vendas/consultar/?numero='+str(self.notas[-1].pk))
                tab.wait('document.querySelectorAll("[data-rua-id]").length>0')
                tab.wait('[...document.querySelectorAll("[data-rua-id]")].filter(r=>getComputedStyle(r).display!=="none").length===1')
                self.assertEqual(tab.evaluate('[...document.querySelectorAll("[data-rua-id]")].find(r=>getComputedStyle(r).display!=="none").dataset.ruaId'),str(self.notas[-1].pk))
                self.navegar(tab,'/pedidos/criar/')
                tab.evaluate('document.getElementById("cliente_id").value='+json.dumps(str(self.cliente.pk))+';document.getElementById("cliente_id").dispatchEvent(new Event("change",{bubbles:true}));document.getElementById("operador").value='+json.dumps(str(self.operador.pk))+';document.getElementById("operador").dispatchEvent(new Event("change",{bubbles:true}));true')
                tab.evaluate('document.getElementById("btn-sugestoes-usar").click();true')
                tab.wait('!!document.querySelector("[data-suggestion-quantity]")')
                tab.evaluate('document.getElementById("btn-oportunidades-cliente").click();true')
                tab.wait('!!document.querySelector(".oportunidades-painel [data-incluir]")',timeout=15)
                self.assertNotIn(self.p1.nome,tab.evaluate('document.querySelector(".oc-grupos").textContent'))
                tab.evaluate('document.querySelectorAll(".oportunidades-painel details").forEach(d=>d.open=true);document.querySelector(".oportunidades-painel [data-incluir]").click();true')
                tab.wait('document.getElementById("tbody-itens").textContent.includes("Copo") || document.getElementById("tbody-itens").textContent.includes("Pote")')
                tab.wait('!document.getElementById("btn-salvar").disabled')
                self.assertTrue(tab.evaluate('document.getElementById("btn-salvar-venda").disabled'))
                self.assertEqual(tab.evaluate('(async()=>{const r=await fetch("/pedidos/criar/",{method:"POST",body:"teste=1"});return r.status})()'),423)
                self.assertEqual([p for method,p in REQUISICOES_RUA if method=='POST'],[])
                # A mudança de conectividade não muda a fonte de dados.
                worker=chrome.worker(self.live_server_url+'/service-worker.js')
                for target in (tab,worker):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                # Nova navegação descarta somente a preparação fictícia de itens deste teste.
                tab.evaluate('window.onbeforeunload=null;true')
                tab.call('Page.navigate',{'url':self.live_server_url+'/'})
                try:tab.call('Page.handleJavaScriptDialog',{'accept':True})
                except Exception:pass
                tab.wait('!!window.ModoRua?.ativo && !!document.getElementById("btnModoRuaPainel")',timeout=20)
                for path in paths[1:]:self.navegar(tab,path)
                response=tab.evaluate('(async()=>{const r=await fetch("/clientes/autocomplete/?q=Cliente");return {origem:r.headers.get("X-Modo-Rua"),json:await r.json()}})()')
                self.assertEqual(response['origem'],'local');self.assertEqual(response['json']['clientes'][0]['id'],self.cliente.pk)
                self.assertEqual(before,{cls.__name__:cls.objects.count() for cls in (m.Venda,m.MovimentoFinanceiro,m.Pedido,m.EntregaChecklistItem)})
            finally:chrome.stop()

    def test_modo_inativo_preserva_a_fonte_online(self):
        with TemporaryDirectory(prefix='modo-rua-inativo-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome)
                tab.evaluate('await navigator.serviceWorker.register("/service-worker.js",{scope:"/"});await navigator.serviceWorker.ready;true')
                REQUISICOES_RUA.clear()
                tab.call('Page.navigate',{'url':self.live_server_url+'/pedidos/criar/'})
                tab.wait('document.readyState==="complete" && !!document.getElementById("cliente_id")')
                self.assertFalse(tab.evaluate('!!window.ModoRua'))
                self.assertIn(('GET','/pedidos/criar/'),REQUISICOES_RUA)
                r=tab.evaluate('(async()=>{const r=await fetch("/clientes/autocomplete/?q=Cliente");return {status:r.status,local:r.headers.get("X-Modo-Rua")}})()')
                self.assertEqual(r['status'],200);self.assertIsNone(r['local'])
                self.assertIn(('GET','/clientes/autocomplete/'),REQUISICOES_RUA)
                tab.evaluate('document.getElementById("cliente-busca").value="Digitação preservada";true')
                # Ativar em outra aba não pode misturar o formulário online com
                # a fonte local, nem descartá-lo em recarregamento automático.
                gerencia=chrome.tab();gerencia.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
                gerencia.wait('!!document.querySelector("#rua-load") && !document.querySelector("#rua-load").disabled')
                self.loaded(gerencia)
                tab.wait('!!document.getElementById("rua-contexto-alterado")')
                self.assertEqual(tab.evaluate('location.pathname'),'/pedidos/criar/')
                self.assertEqual(tab.evaluate('document.getElementById("cliente-busca").value'),'Digitação preservada')
                self.assertTrue(tab.evaluate('!!document.getElementById("rua-contexto-alterado").querySelector("a")'))
            finally:chrome.stop()

    def test_offline_real_reabertura_gestao_mobile_sem_post(self):
        with TemporaryDirectory(prefix='modo-rua-navegacao-') as profile:
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=self.open(chrome)
                self.assertEqual(tab.evaluate('getComputedStyle(document.querySelector("#rua-mode")).color'),'rgb(71, 85, 105)')
                carga=self.loaded(tab)
                self.assertEqual(tab.evaluate('getComputedStyle(document.querySelector("#rua-mode")).color'),'rgb(22, 101, 52)')
                self.assertEqual(tab.evaluate('document.querySelector("#rua-return").getAttribute("href")'),'/')
                self.assertFalse(tab.evaluate('!!document.querySelector("#rua-search")'))
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=window.innerWidth'))
                worker=chrome.worker(self.live_server_url+'/service-worker.js')
                for target in (tab,worker):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
                tab.wait('document.querySelector("#rua-mode")?.textContent==="Modo Rua carregado"')
                self.assertTrue(tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');const r=await m.current(await m.repository());return r.data.contas[0].valor_em_aberto==='4.00' && r.data.comerciais && r.data.comercial_itens.length>0})()'''))
                self.assertIn('Nenhuma movimentação',tab.evaluate('document.querySelector("#rua-pending").textContent'))
                self.assertFalse(tab.evaluate('!!window.salesOffline || !!window.salesDraftUI'))
                # Não transmitir no retorno da rede: somente health pode ser consultado.
                tab.evaluate('window.posts=0;const f=window.fetch;window.fetch=(u,o)=>{if(o?.method&&o.method!=="GET")posts++;return f(u,o)};true')
                for target in (tab,worker):target.call('Network.emulateNetworkConditions',{'offline':False,'latency':0,'downloadThroughput':-1,'uploadThroughput':-1})
                tab.evaluate('dispatchEvent(new Event("online"));true')
                self.assertEqual(tab.evaluate('posts'),0)
                self.assertEqual(OperacaoSincronizacao.objects.count(),0)
            finally:chrome.stop()
            # Novo processo, mesmo perfil: carga continua acessível sem sessão do servidor.
            chrome=Chrome(CHROME,profile).start()
            try:
                tab=chrome.tab();tab.call('Network.enable');tab.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                tab.call('Network.deleteCookies',{'name':'sessionid','url':self.live_server_url})
                # A emulação CDP da aba não desliga a rede do worker reiniciado.
                # Wi-Fi desligado afeta ambos; reproduzir essa condição também
                # no processo novo, antes da primeira consulta de gerenciamento.
                tab.call('ServiceWorker.enable')
                tab.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
                cold_worker=chrome.worker(self.live_server_url+'/service-worker.js')
                cold_worker.call('Network.enable');cold_worker.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
                tab.wait('document.querySelector("#rua-mode")?.textContent==="Modo Rua carregado"')
                self.assertTrue(tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');return (await m.current(await m.repository())).data.clientes.some(c=>c.nome==='Cliente Rua')})()'''))
                self.assertTrue(tab.evaluate('document.querySelector("#rua-load").disabled'))
                # Conhecer outra identidade bloqueia acesso sem apagar a fotografia anterior.
                self.assertTrue(tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');const r=await m.repository();return (await m.current(r,'outro-usuario'))===null && (await r.all('snapshots')).some(s=>s.key.startsWith('modo-rua:carga:'))})()'''))
                self.assertIsNone(tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');return await m.current(await m.repository())})()'''))
            finally:chrome.stop()

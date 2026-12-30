"""Descarga somente nas fixtures PostgreSQL e perfis de navegador descartáveis."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest import skipUnless
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection,close_old_connections
from django.test import TestCase,TransactionTestCase,override_settings,Client
from django.utils import timezone
from locacoes.models import Locacao
from estoque import models as m
from . import tests_modo_rua as prev
from .browser_support import Chrome
from .rua_descarga import processar,validar,referencia_bloco,OPERACOES_TESTE,PEDIDOS_TESTE
from .services import command_hash
from .models import OperacaoSincronizacao

class Common(prev.Fixtures):
 def setUp(self):
  super().setUp();Locacao.objects.filter(pk=self.locacao.pk).update(saldo_devedor=0,total_pago=20,status_financeiro='pago')
 def order_payload(self):
  return dict(cliente_id=str(self.cliente.pk),data_pedido=str(self.hoje),data_prevista_entrega='',operador=str(self.operador.pk),observacao='Rua',total='8.00',itens=[dict(produto_id=self.p1.pk,quantidade='1.000',unidade='UN',preco_unitario='8.00',valor_total='8.00')])
 def command(self,payload,tipo='modo_rua.pedido',aggregate=None,device=None):
  c=dict(operation_id=str(uuid4()),device_id=device or str(uuid4()),actor_id=str(self.user.pk),environment_id='testserver',type=tipo,schema_version=1,aggregate_id=aggregate or str(uuid4()),payload=payload,created_at=timezone.now().isoformat(),sequence=1)
  return c
 def send(self,c):return self.client.post('/api/modo-rua/descarga/',data=json.dumps({**c,'payload_hash':command_hash(c)}),content_type='application/json')

class CarregamentoEquivalenteTests(Common, TestCase):
    """Protocolo 94dccd0f. Comandos e clientes exclusivamente de fixture."""
    def setUp(self):
        super().setUp()
        self.entrega.refresh_from_db()
        self.entrega.checklist_itens.all().delete()
        venda = self.entrega.venda
        venda.itens.update(quantidade=2)
        for quantidade in (2, 3, 1):
            m.ItemVenda.objects.create(venda=venda, produto=self.p1, quantidade=quantidade,
                unidade='UN', preco_unitario=8, valor_total=quantidade*8)
        self.rows = [m.EntregaChecklistItem(rota_item=self.entrega, item_venda=i)
                     for i in venda.itens.order_by('pk')]
        base = referencia_bloco(self.entrega, self.rows)
        for item in base['itens']:
            item.update(quantidade_original=item['quantidade'], quantidade_entregue=None,
                        quantidade_faltante=None)
        payload = dict(fase='carregamento', rota_id=self.rota.pk, bloco_id=self.entrega.pk,
            venda_id=venda.pk, base_carga=base, referencia_carga=command_hash(base),
            depende_de=[], version_local=1, exigir_conferencia_versao=True, observacao='',
            itens=[dict(id=None, campo=i['campo'], item_venda_id=i['item_venda_id'], valor=True)
                   for i in base['itens']])
        self.cmd = self.command(payload, 'modo_rua.checklist_entrega', str(self.entrega.pk))
        self.cmd['sequence'] = 37
        for row in self.rows:
            row.save()

    def deposito(self, obs=''):
        from estoque.services.checklist_entrega import salvar_fase
        salvar_fase(self.entrega, self.rows, 'carregamento',
                    {r.item_venda_id: True for r in self.rows}, usuario=self.user, observacao=obs)

    def estado(self):
        return (list(self.entrega.checklist_itens.order_by('pk').values()),
                m.EntregaRotaItem.objects.values().get(pk=self.entrega.pk))

    def test_conflito_recuperado_entrega_envio_e_respostas_perdidas(self):
        from . import rua_descarga
        self.deposito()
        antes = self.estado()
        # Reproduzir a decisão da versão anterior com o mesmo comando.
        with patch.object(rua_descarga, '_carregamento_equivalente', return_value=False):
            conflito = self.send(self.cmd)
        self.assertEqual(conflito.status_code, 409)
        self.assertIn('alterados no depósito', conflito.json()['erro'])
        entrega = deepcopy(self.cmd)
        entrega.update(operation_id=str(uuid4()), sequence=38)
        entrega['payload'].update(fase='entrega', version_local=2, conferido_cliente=True,
            entrega_concluida=True, depende_de=[self.cmd['operation_id']])
        envio = self.command(dict(depende_de=[entrega['operation_id']], hash_original=command_hash(entrega)),
            'modo_rua.envio_checklist', self.cmd['aggregate_id'], self.cmd['device_id'])
        envio['sequence'] = 39
        self.assertEqual(self.send(entrega).status_code, 409)
        self.assertEqual(self.send(envio).status_code, 409)
        recebido = self.send(self.cmd)
        self.assertEqual(recebido.status_code, 200, recebido.content)
        self.assertTrue(recebido.json()['carregamento_equivalente'])
        self.assertEqual(recebido.json()['conflito_original']['resultado'], conflito.json())
        self.assertEqual(antes, self.estado())
        for cmd in (self.cmd, entrega, envio):
            r = self.send(cmd)
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(self.send(cmd).json(), r.json())
        self.entrega.refresh_from_db()
        self.assertTrue(self.entrega.entrega_concluida)
        self.assertEqual(self.entrega.checklist_itens.filter(entregue=True).count(), 4)
        eventos = m.EventoVenda.objects.filter(venda=self.entrega.venda)
        self.assertEqual(eventos.filter(tipo_evento='checklist_cliente_enviado').count(), 1)
        self.assertEqual(eventos.filter(tipo_evento='conferencia_entrega_registrada').count(), 1)
        self.assertEqual(eventos.filter(descricao__contains=self.cmd['operation_id']).count(), 1)
        self.assertEqual(OperacaoSincronizacao.objects.filter(status='confirmada').count(), 3)
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_divergencias_preservam_deposito(self):
        self.deposito()
        antes = self.estado()
        for campo, valor in [('produto','Outro'), ('quantidade','9.000'), ('unidade','CX'),
                             ('item_venda_id',99999), ('quantidade_original','8.000'),
                             ('quantidade_entregue','1.000'), ('entregue',True)]:
            with self.subTest(campo=campo):
                cmd = deepcopy(self.cmd)
                cmd['operation_id'] = str(uuid4())
                p = cmd['payload']
                p['base_carga']['itens'][0][campo] = valor
                p['referencia_carga'] = command_hash(p['base_carga'])
                self.assertEqual(self.send(cmd).status_code, 409)
        for campo, valor in [('observacao','Outra'), ('bloco_id',99999), ('referencia_carga','0'*64),
                             ('fase','entrega'), ('version_local',2)]:
            with self.subTest(campo=campo):
                cmd = deepcopy(self.cmd)
                cmd['operation_id'] = str(uuid4())
                cmd['payload'][campo] = valor
                self.assertEqual(self.send(cmd).status_code, 409)
        self.cmd['payload']['itens'][0]['valor'] = False
        self.assertEqual(self.send(self.cmd).status_code, 409)
        self.assertEqual(self.estado(), antes)
        self.assertFalse(OperacaoSincronizacao.objects.filter(status='confirmada').exists())

    def test_interrupcao_antes_do_commit_e_dependencias_invalidas(self):
        self.deposito()
        antes = self.estado()
        save = OperacaoSincronizacao.save
        def interromper(op, *args, **kwargs):
            if op.status == 'confirmada':
                raise RuntimeError('interrupção')
            return save(op, *args, **kwargs)
        with patch.object(OperacaoSincronizacao, 'save', interromper):
            with self.assertRaises(RuntimeError):
                processar(self.cmd, self.user)
        self.assertFalse(OperacaoSincronizacao.objects.exists())
        self.assertFalse(m.EventoVenda.objects.filter(descricao__contains=self.cmd['operation_id']).exists())
        self.assertEqual(self.send(self.cmd).status_code, 200)
        entrega = deepcopy(self.cmd)
        entrega.update(sequence=38)
        entrega['payload'].update(fase='entrega', version_local=2, conferido_cliente=True,
            entrega_concluida=True, depende_de=[self.cmd['operation_id']])
        for campo, valor in [('device_id', str(uuid4())), ('sequence', 36),
                             ('version_local', 3), ('referencia_carga', 'a'*64)]:
            with self.subTest(campo=campo):
                outro = deepcopy(entrega)
                outro['operation_id'] = str(uuid4())
                (outro if campo in outro else outro['payload'])[campo] = valor
                self.assertEqual(self.send(outro).status_code, 409)
        self.assertEqual(antes, self.estado())
        entrega['operation_id'] = str(uuid4())
        self.assertEqual(self.send(entrega).status_code, 200)
        envio = self.command(dict(depende_de=[entrega['operation_id']], hash_original='a'*64),
            'modo_rua.envio_checklist', self.cmd['aggregate_id'], self.cmd['device_id'])
        self.assertEqual(self.send(envio).status_code, 409)
        self.assertFalse(m.EventoVenda.objects.filter(tipo_evento='checklist_cliente_enviado').exists())

    def test_observacao_igual_e_uuid_divergente(self):
        self.deposito('Separado')
        self.cmd['payload']['observacao'] = 'Separado'
        self.assertEqual(self.send(self.cmd).status_code, 200)
        self.cmd['payload']['observacao'] = 'Outro'
        self.assertEqual(self.send(self.cmd).status_code, 409)

    def test_rota_substituida_cancelamento_e_entrega_posterior(self):
        self.deposito()
        for status in ('substituida','concluida'):
            m.EntregaRota.objects.filter(pk=self.rota.pk).update(status=status)
            self.assertEqual(self.send(self.cmd).status_code, 409)
        m.EntregaRota.objects.filter(pk=self.rota.pk).update(status='aberta')
        m.EntregaRotaItem.objects.filter(pk=self.entrega.pk).update(status='cancelada')
        self.assertEqual(self.send(self.cmd).status_code, 409)
        m.EntregaRotaItem.objects.filter(pk=self.entrega.pk).update(status='pendente', conferido_cliente=True)
        self.assertEqual(self.send(self.cmd).status_code, 409)
        m.EntregaRotaItem.objects.filter(pk=self.entrega.pk).update(conferido_cliente=False)
        self.entrega.checklist_itens.update(entregue=True)
        self.assertEqual(self.send(self.cmd).status_code, 409)


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class DescargaRuaTests(Common,TransactionTestCase):
 def test_recebimento_misto_conta_locacao_preserva_distribuicao_e_saldos(self):
  Locacao.objects.filter(pk=self.locacao.pk).update(total=20,saldo_devedor=20,total_pago=0,status_financeiro='pendente')
  self.locacao.refresh_from_db();row=m.ContaReceber.objects.get(cliente=self.cliente)
  p=dict(cliente_id=self.cliente.pk,cliente=self.cliente.nome,data_recebimento=str(self.hoje),valor='5.00',forma_pagamento='Dinheiro',responsavel_snapshot=self.user.username,
   destino_diferenca='troco',confirmar_credito=False,selecionadas=[],credito_gerado='0.00',saldo_anterior='24.00',saldo_apos='19.00',depende_de=[],
   distribuicao=[dict(token='conta:'+str(row.pk),tipo='conta',id=row.pk,valor=400,saldo_anterior=400,referencia_carga=str(row.atualizado_em)),dict(token='locacao:'+str(self.locacao.pk),tipo='locacao',id=self.locacao.pk,valor=100,saldo_anterior=2000,referencia_carga=str(self.locacao.atualizado_em))])
  result=self.send(self.command(p,'modo_rua.recebimento',str(self.cliente.pk)))
  self.assertEqual(result.status_code,200,result.content);row.refresh_from_db();self.locacao.refresh_from_db()
  self.assertEqual(row.valor_em_aberto,0);self.assertEqual(self.locacao.saldo_devedor,19)

 def test_recebimento_excedente_com_credito_confirmado(self):
  row=m.ContaReceber.objects.get(cliente=self.cliente)
  p=dict(cliente_id=self.cliente.pk,cliente=self.cliente.nome,data_recebimento=str(self.hoje),valor='6.00',forma_pagamento='PIX',responsavel_snapshot=self.user.username,
   destino_diferenca='credito',confirmar_credito=True,selecionadas=[],credito_gerado='2.00',saldo_anterior='4.00',saldo_apos='0.00',depende_de=[],
   distribuicao=[dict(token='conta:'+str(row.pk),tipo='conta',id=row.pk,valor=400,saldo_anterior=400,referencia_carga=str(row.atualizado_em))])
  cmd=self.command(p,'modo_rua.recebimento',str(self.cliente.pk))
  response=self.send(cmd);self.assertEqual(response.status_code,200,response.content)
  self.assertEqual(self.send(cmd).json(),response.json());self.assertEqual(m.CreditoCliente.objects.get(cliente=self.cliente).valor,Decimal('2.00'))
 def test_pedido_preserva_preco_negociado_e_arredondamento_original(self):
  m.Produto.objects.filter(pk=self.p1.pk).update(unidade_venda_1='KG',unidade_compra='KG')
  p=self.order_payload();p['itens'][0].update(quantidade='0.625',unidade='KG',preco_unitario='1.00',valor_total='0.63');p['total']='0.63'
  response=self.send(self.command(p));self.assertEqual(response.status_code,200,response.content)
  order=m.Pedido.objects.get(pk=response.json()['record_id']);self.assertEqual(order.total,Decimal('.63'));self.assertEqual(order.itens.get().preco_unitario,Decimal('1.00'))

 def test_conversao_alterada_rejeita_sem_modificar_pedido(self):
  from estoque.services.recomendacoes_clientes import apresentacoes_produto
  a=apresentacoes_produto(self.p1);p=self.order_payload()
  p['itens'][0]['referencia_apresentacao']=dict(base=a['base'],secundaria=a['secundaria'],fator=str(a['fator']),unidades=sorted(a['precos']))
  m.Produto.objects.filter(pk=self.p1.pk).update(fator_conversao=999)
  self.assertEqual(self.send(self.command(p)).status_code,409)
 def test_recebimentos_concorrentes_nao_recebem_duas_vezes_o_mesmo_saldo(self):
  row=m.ContaReceber.objects.get(cliente=self.cliente)
  p=dict(cliente_id=self.cliente.pk,cliente=self.cliente.nome,data_recebimento=str(self.hoje),valor='1.00',forma_pagamento='Dinheiro',responsavel_snapshot=self.user.username,
   destino_diferenca='troco',confirmar_credito=False,selecionadas=[],credito_gerado='0.00',saldo_anterior='4.00',saldo_apos='3.00',depende_de=[],
   distribuicao=[dict(token='conta:'+str(row.pk),tipo='conta',id=row.pk,valor=100,saldo_anterior=400,referencia_carga=str(row.atualizado_em))])
  first=self.command(p,'modo_rua.recebimento',str(self.cliente.pk));second=deepcopy(first);second['operation_id']=str(uuid4())
  def run(c):
   close_old_connections()
   try:return processar(c,get_user_model().objects.get(pk=self.user.pk))
   finally:connection.close()
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[first,second]))
  self.assertEqual(sorted(r[1] for r in results),[200,409]);self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),1)
  row.refresh_from_db();self.assertEqual(row.valor_em_aberto,Decimal('3.00'))
 def test_pedido_idempotente_concorrente_sem_estoque_ou_financeiro(self):
  c=self.command(self.order_payload());before=(m.Pedido.objects.count(),m.MovimentoFinanceiro.objects.count(),list(m.Produto.objects.values('id','quantidade')))
  def run(_):
   close_old_connections()
   try:return processar(c,get_user_model().objects.get(pk=self.user.pk))
   finally:connection.close()
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[1,2]))
  self.assertEqual(results[0],results[1]);self.assertEqual(results[0][1],200)
  self.assertEqual(m.Pedido.objects.count(),before[0]+1);self.assertEqual(m.MovimentoFinanceiro.objects.count(),before[1]);self.assertEqual(list(m.Produto.objects.values('id','quantidade')),before[2])
  changed=deepcopy(c);changed['payload']['observacao']='Outro';self.assertEqual(self.send(changed).status_code,409)
  duplicate=deepcopy(c);duplicate['operation_id']=str(uuid4());self.assertEqual(self.send(duplicate).status_code,409)
  self.assertEqual(m.Pedido.objects.count(),before[0]+1)

 def test_rejeicao_permissoes_csrf_hash_produto_inativo_e_rollback(self):
  c=self.command(self.order_payload());before=m.Pedido.objects.count()
  with patch('estoque.views._salvar_itens_pedido',side_effect=RuntimeError('falha de servidor')):
   with self.assertRaises(RuntimeError):processar(c,self.user)
  self.assertFalse(OperacaoSincronizacao.objects.filter(operation_id=c['operation_id']).exists());self.assertEqual(m.Pedido.objects.count(),before)
  m.Produto.objects.filter(pk=self.p1.pk).update(ativo=False)
  self.assertEqual(self.send(c).status_code,409);self.assertEqual(m.Pedido.objects.count(),before)
  m.Produto.objects.filter(pk=self.p1.pk).update(ativo=True)
  self.assertEqual(self.send(c).status_code,200)
  csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
  self.assertEqual(csrf.post('/api/modo-rua/descarga/',json.dumps(c),content_type='application/json').status_code,403)
  anon=Client();self.assertEqual(anon.post('/api/modo-rua/descarga/',json.dumps(c),content_type='application/json').status_code,401)
  self.user.is_superuser=False;self.user.is_staff=False;self.user.save();self.client.force_login(self.user)
  self.assertEqual(self.send(c).status_code,403)

 def test_protecoes_servidor_antes_de_qualquer_gravacao(self):
  for opid in OPERACOES_TESTE:
   c=self.command(self.order_payload());c['operation_id']=opid
   with self.assertNumQueries(0):
    with self.assertRaises(Exception):validar({**c,'payload_hash':command_hash(c)},self.user,'testserver')
  for aggregate in PEDIDOS_TESTE:
   c=self.command(self.order_payload(),aggregate=aggregate)
   self.assertEqual(self.send(c).status_code,400)
  self.assertEqual(OperacaoSincronizacao.objects.count(),0)

@skipUnless(Path(prev.CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
 MIDDLEWARE=[*settings.MIDDLEWARE,'offline.tests_modo_rua.CapturarPedidosRua'])
class DescargaRuaBrowserTests(Common,StaticLiveServerTestCase):
 open=prev.ModoRuaBrowserTests.open
 loaded=prev.ModoRuaBrowserTests.loaded
 def test_retomar_carga_original_com_duas_baixas_ja_confirmadas(self):
  from estoque.services.checklist_entrega import salvar_fase
  from . import rua_descarga
  self.entrega.checklist_itens.all().delete()
  with TemporaryDirectory(prefix='rua-equivalencia-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome)
    self.loaded(tab)
    row=m.EntregaChecklistItem.objects.create(rota_item=self.entrega,item_venda=self.entrega.venda.itens.first())
    salvar_fase(self.entrega,[row],'carregamento',{row.item_venda_id:True},usuario=self.user)
    tab.evaluate("""(async()=>{
      const s=await import('/static/offline/rua-store.js'),repo=await s.repository(),
        d=(await s.current(repo)).data,a=await repo.get('metadata',s.ACTIVE),
        check=await import('/static/offline/rua-checklists.js'),
        rota=Object.values(d.checklists_operacionais)[0],b=rota.blocos[0],f=new FormData();
      f.set('carregado_'+b.itens[0].campo,'on');f.set('entregue_'+b.itens[0].campo,'on');
      f.set('conferido_'+b.id,'on');f.set('concluida_'+b.id,'on');
      for(const [version,fase] of ['carregamento','entrega'].entries()){
        await check.save(f,{carga_id:a.carga_id,rota_id:rota.id,
          blocos:[{...b,version,commands:{[fase]:crypto.randomUUID()}}]},b.id,fase);
      }
    })()""")
    tab.call('Page.navigate',{'url':self.live_server_url+'/entregas/%s/checklist/'%self.rota.pk})
    tab.wait('document.readyState==="complete" && typeof document.querySelector(".is-locked [data-send-client-checklist]")?.onclick==="function"')
    tab.evaluate('document.querySelector("[data-send-client-checklist]").click();true')
    tab.wait('document.querySelector("#rua-documento img")?.naturalWidth>0')
    tab.evaluate('document.querySelector("#rua-confirmar-envio").click();true')
    tab.wait('!document.querySelector("#rua-documento")')
    tab.evaluate("""(async()=>{
      const s=await import('/static/offline/rua-store.js'),repo=await s.repository(),
        d=(await s.current(repo)).data,a=await repo.get('metadata',s.ACTIVE),
        pay=await import('/static/offline/rua-recebimentos.js'),f=new FormData();
      f.set('data_recebimento',d.entregas_dia_padrao);f.set('forma_pagamento','Dinheiro');
      for(const [version,valor] of ['1.00','3.00'].entries()){
        f.set('valor',valor);
        await pay.save(f,{cliente_id:d.clientes[0].id,version,command:crypto.randomUUID(),carga_id:a.carga_id});
      }
    })()""")
    unload="""(async()=>await (await import('/static/offline/rua-descarga.js')).unload())()"""
    with patch.object(rua_descarga,'_carregamento_equivalente',return_value=False):
     first=tab.evaluate(unload)
    self.assertEqual((first['confirmadas'],first['pendentes'],first['encerrado']),(2,3,False),first)
    def financeiro():
     return [list(model.objects.order_by('pk').values()) for model in (
      m.OperacaoRecebimentoCliente,m.RecebimentoContaReceber,m.MovimentoFinanceiro,m.ContaReceber)]
    antes=financeiro()
    self.assertEqual([len(x) for x in antes[:3]],[2,2,2])
    self.assertEqual(antes[3][0]['valor_em_aberto'],0)
    final=tab.evaluate(unload)
    self.assertEqual((final['confirmadas'],final['pendentes'],final['encerrado']),(3,0,True),final)
    self.assertEqual(antes,financeiro())
    self.assertEqual(OperacaoSincronizacao.objects.filter(status='confirmada').count(),5)
    self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='checklist_cliente_enviado').count(),1)
   finally:chrome.stop()

 def test_novo_login_permite_descarregar_sem_reativar_carga_e_sem_cruzar_usuario(self):
  with TemporaryDirectory(prefix='rua-descarga-login-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js');await (await s.repository()).transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(s.ACTIVE));return true})()''')
    other=get_user_model().objects.create_superuser('Outro Rua',password='teste');other_client=Client();other_client.force_login(other)
    tab.call('Network.setCookie',{'name':'sessionid','value':other_client.cookies['sessionid'].value,'url':self.live_server_url})
    result=tab.evaluate('''(async()=>{return await (await import('/static/offline/rua-descarga.js')).unload()})()''')
    self.assertEqual(result['confirmadas'],0);self.assertEqual(OperacaoSincronizacao.objects.count(),0)
    tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
    tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
    tab.wait('document.getElementById("rua-unload") && !document.getElementById("rua-unload").disabled')
    self.assertEqual(tab.evaluate('document.getElementById("rua-mode").textContent'),'Modo Rua não carregado')
    tab.evaluate('document.getElementById("rua-unload").click();true')
    tab.wait('document.getElementById("rua-status")?.textContent.includes("Descarga concluída")',timeout=30)
    self.assertEqual(OperacaoSincronizacao.objects.filter(status='confirmada',actor=self.user).count(),4)
   finally:chrome.stop()
 def prepare(self,tab):
  return tab.evaluate('''(async()=>{
   const s=await import('/static/offline/rua-store.js'),repo=await s.repository(),r=await s.current(repo),a=await repo.get('metadata',s.ACTIVE),d=r.data;
   const order=await import('/static/offline/rua-pedidos.js'),receipt=await import('/static/offline/rua-recebimentos.js'),check=await import('/static/offline/rua-checklists.js');
   const f=new FormData(),cliente=d.clientes[0],p=d.produtos.find(p=>p.id==='''+str(self.p1.pk)+''');
   f.set('cliente_id',cliente.id);f.set('data_pedido',d.entregas_dia_padrao);f.set('operador',d.operadores[0].id);f.set('itens_json',JSON.stringify([{produto_id:p.id,quantidade:'1.000',unidade:'UN',preco_unitario:'8.00',valor_total:'8.00'}]));
   await order.save(f,{id:crypto.randomUUID(),command:crypto.randomUUID(),version:0,carga_id:a.carga_id});
   const pay=new FormData();pay.set('data_recebimento',d.entregas_dia_padrao);pay.set('valor','1.00');pay.set('forma_pagamento','Dinheiro');
   await receipt.save(pay,{cliente_id:cliente.id,version:0,command:crypto.randomUUID(),carga_id:a.carga_id});
   pay.set('valor','1.50');await receipt.save(pay,{cliente_id:cliente.id,version:1,command:crypto.randomUUID(),carga_id:a.carga_id});
   const base=Object.values(d.checklists_operacionais)[0],b=base.blocos[0],cfg={carga_id:a.carga_id,rota_id:base.id,blocos:[{...b,version:0,commands:{entrega:crypto.randomUUID()}}]},cf=new FormData();
   cf.set('concluida_'+b.id,'on');cf.set('observacao_'+b.id+'_entrega','Faltante informado');
   await check.save(cf,cfg,b.id,'entrega');return {rota:base.id,bloco:b.id,ops:await repo.all('operations'),cliente:cliente.id};
  })()''')
 def test_descarga_completa_recebimentos_sucessivos_checklist_pendente_idempotencia(self):
  with TemporaryDirectory(prefix='rua-descarga-completa-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);local=self.prepare(tab)
    result=tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-descarga.js');return await m.unload()})()''')
    self.assertEqual(result['confirmadas'],4,result);self.assertTrue(result['encerrado']);self.assertEqual(result['pendentes'],0)
    self.assertEqual(result['por_tipo'],{'pedidos':1,'recebimentos':2,'checklists':1})
    self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),2)
    self.assertEqual(m.ContaReceber.objects.get(cliente=self.cliente).valor_em_aberto,Decimal('1.50'))
    self.entrega.refresh_from_db();self.assertTrue(self.entrega.entrega_concluida)
    self.assertFalse(m.EntregaChecklistItem.objects.get(rota_item=self.entrega).entregue)
    self.assertIn('[checklist_entrega_salva]',self.entrega.observacao)
    online=self.client.get('/entregas/%s/checklist/'%self.rota.pk)
    native=next(b for b in online.context['itens_entrega_conferidos'] if b.pk==self.entrega.pk)
    self.assertTrue(native.entrega_concluida);self.assertTrue(native.entrega_pendente_salva);self.assertFalse(native.entrega_completa)
    self.assertRegex(online.content.decode(),r'id="bloco-'+str(self.entrega.pk)+r'-entrega"\s+class="[^"]*is-pendente-salva')
    self.assertEqual(m.Pedido.objects.latest('pk').total,Decimal('8.00'))
    ops=tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js');return (await (await s.repository()).all('operations'))})()''')
    for op in ops:
     self.assertEqual(op['status'],'confirmada')
     response=self.client.post('/api/modo-rua/descarga/',json.dumps({**op['comando_descarga'],'payload_hash':op['hash_descarga']}),content_type='application/json',HTTP_HOST=self.live_server_url.split('//')[1])
     self.assertEqual(response.status_code,200,response.content)
    self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),2)
    # Nova carga já incorpora as baixas centrais: não reaplicar overlays antigos.
    tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
    tab.wait('document.getElementById("rua-load")?.textContent==="Carregar Modo Rua" && !document.getElementById("rua-load").disabled')
    self.loaded(tab)
    tab.call('Page.navigate',{'url':self.live_server_url+'/contas-a-receber/cliente/'+str(self.cliente.pk)+'/receber/'})
    tab.wait('!!document.getElementById("rua-recebimento")')
    self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-recebimento").textContent).total'),150)
    self.assertEqual(tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),m=await import('/static/offline/rua-pedidos.js'),r=await s.repository();return (await m.orders(r,await r.get('metadata',s.ACTIVE))).length})()'''),0)
   finally:chrome.stop()

 def test_identificar_e_proteger_todos_testes_checklist_sem_apagar_operacoes(self):
  with TemporaryDirectory(prefix='rua-descarga-protecao-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    result=tab.evaluate('''(async()=>{
     const s=await import('/static/offline/rua-store.js'),repo=await s.repository(),r=await s.current(repo),a=await repo.get('metadata',s.ACTIVE),t=await import('/static/offline/rua-testes-checklists.js');
     const b=Object.values(r.data.checklists_operacionais)[0],spec={rota_id:b.id,venda_id:b.blocos[0].venda_id,cliente:b.blocos[0].cliente};
     const identified=await t.identify(repo,spec,a.actor_id);let rejected=false;try{await t.mark(repo,spec,a.actor_id)}catch{rejected=true}
     const ids=await t.mark(repo,{...spec,ids_confirmados:identified.map(o=>o.operation_id)},a.actor_id);
     return {ids,rejected,ops:(await repo.all('operations')).filter(o=>o.type==='modo_rua.checklist_entrega'),snapshots:await repo.all('snapshots')};
    })()''')
    self.assertTrue(result['rejected']);self.assertEqual(len(result['ids']),1)
    self.assertTrue(all(o['nao_descarregar'] and o['status']=='teste_preservado' for o in result['ops']))
    self.assertTrue(any(s.get('nao_descarregar') and 'teste-preservado' in s['key'] for s in result['snapshots']))
    self.assertEqual(OperacaoSincronizacao.objects.count(),0)
   finally:chrome.stop()

 def test_pagamento_no_deposito_descarga_parcial_dependencias_e_preservacao(self):
  with TemporaryDirectory(prefix='rua-descarga-deposito-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    from estoque.views import _criar_operacao_recebimento_cliente
    _criar_operacao_recebimento_cliente(self.cliente,Decimal('1'),self.hoje,'Dinheiro',usuario=self.user)
    result=tab.evaluate('''(async()=>{return await (await import('/static/offline/rua-descarga.js')).unload()})()''')
    self.assertEqual(result['confirmadas'],2,result);self.assertEqual(result['pendentes'],2);self.assertFalse(result['encerrado'])
    self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),1)
    self.assertIn('Saldo do cliente mudou',' '.join(result['conflitos']))
    state=tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository();return {active:!!(await s.current(r)),receipts:(await r.all('operations')).filter(o=>o.type==='modo_rua.recebimento')}})()''')
    self.assertTrue(state['active']);self.assertEqual(len(state['receipts']),2);self.assertTrue(all(o['status']=='pendente' for o in state['receipts']))
   finally:chrome.stop()

 def test_checklist_alterado_no_deposito_nao_sobrescrito(self):
  with TemporaryDirectory(prefix='rua-descarga-check-concorrente-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    m.EntregaChecklistItem.objects.filter(rota_item=self.entrega).update(entregue=True)
    result=tab.evaluate('''(async()=>{return await (await import('/static/offline/rua-descarga.js')).unload()})()''')
    self.assertEqual(result['confirmadas'],3,result);self.assertEqual(result['pendentes'],1)
    self.assertTrue(m.EntregaChecklistItem.objects.get(rota_item=self.entrega).entregue)
    self.entrega.refresh_from_db();self.assertFalse(self.entrega.entrega_concluida)
   finally:chrome.stop()

 def test_resposta_perdida_reabertura_sem_rede_e_reenvio_sem_duplicidade(self):
  with TemporaryDirectory(prefix='rua-descarga-resposta-perdida-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    initial_orders=m.Pedido.objects.count()
    result=tab.evaluate('''(async()=>{
     const original=window.fetch;let once=true;
     window.fetch=async(u,o)=>{const response=await original(u,o);if(String(u)==='/api/modo-rua/descarga/'&&once){once=false;throw Error('Conexão caiu depois do commit');}return response;};
     return await (await import('/static/offline/rua-descarga.js')).unload();
    })()''')
    self.assertEqual(result['confirmadas'],0);self.assertEqual(result['pendentes'],4)
    self.assertEqual(m.Pedido.objects.count(),initial_orders+1)
    chrome.stop();chrome=Chrome(prev.CHROME,profile).start();tab=chrome.tab()
    tab.call('Network.enable');tab.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
    tab.call('ServiceWorker.enable');tab.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
    worker=chrome.worker(self.live_server_url+'/service-worker.js');worker.call('Network.enable');worker.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
    tab.call('Page.navigate',{'url':self.live_server_url+'/modo-rua/'})
    tab.wait('document.getElementById("rua-count-pending")?.textContent==="4"')
    before=OperacaoSincronizacao.objects.count()
    self.assertTrue(tab.evaluate('''(async()=>{try{await (await import('/static/offline/rua-descarga.js')).unload();return false}catch{return true}})()'''))
    self.assertEqual(OperacaoSincronizacao.objects.count(),before)
    for target in (tab,worker):target.call('Network.emulateNetworkConditions',{'offline':False,'latency':0,'downloadThroughput':-1,'uploadThroughput':-1})
    tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
    result=tab.evaluate('''(async()=>{return await (await import('/static/offline/rua-descarga.js')).unload()})()''')
    self.assertEqual(result['confirmadas'],4,result);self.assertTrue(result['encerrado'])
    self.assertEqual(m.Pedido.objects.count(),initial_orders+1);self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),2)
   finally:chrome.stop()

 def test_falha_servidor_preserva_fila_e_retry_parcial(self):
  with TemporaryDirectory(prefix='rua-descarga-falha-servidor-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    with patch('offline.rua_descarga._recebimento',side_effect=RuntimeError('Falha controlada isolada')):
     result=tab.evaluate('''(async()=>{return await (await import('/static/offline/rua-descarga.js')).unload()})()''')
    self.assertEqual(result['confirmadas'],1);self.assertEqual(result['pendentes'],3);self.assertFalse(result['encerrado'])
    self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),0)
    result=tab.evaluate('''(async()=>{return await (await import('/static/offline/rua-descarga.js')).unload()})()''')
    self.assertEqual(result['confirmadas'],3,result);self.assertTrue(result['encerrado'])
    self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),2)
   finally:chrome.stop()

 def test_checklist_fases_sucessivas_e_interface_descarga_mobile(self):
  with TemporaryDirectory(prefix='rua-descarga-fases-ui-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.prepare(tab)
    tab.evaluate('''(async()=>{
     const s=await import('/static/offline/rua-store.js'),r=await s.current(await s.repository()),m=await import('/static/offline/rua-checklists.js'),base=Object.values(r.data.checklists_operacionais)[0],b=base.blocos[0],f=new FormData();
     f.set('carregado_'+b.itens[0].campo,'on');await m.save(f,{carga_id:r.data.carga_id,rota_id:base.id,blocos:[{...b,version:1,commands:{carregamento:crypto.randomUUID()}}]},b.id,'carregamento');
     f.set('entregue_'+b.itens[0].campo,'on');f.set('conferido_'+b.id,'on');f.set('concluida_'+b.id,'on');await m.save(f,{carga_id:r.data.carga_id,rota_id:base.id,blocos:[{...b,version:2,commands:{entrega:crypto.randomUUID()}}]},b.id,'entrega');return true;
    })()''')
    for width in (1366,390,320):
     tab.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
     self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
    tab.evaluate('document.getElementById("rua-unload").click();document.getElementById("rua-unload").click();true')
    tab.wait('document.getElementById("rua-unload")?.getAttribute("aria-busy")==="true"')
    self.assertTrue(tab.evaluate('document.getElementById("rua-unload").disabled'))
    tab.wait('document.getElementById("rua-status")?.textContent.includes("Descarga concluída")',timeout=30)
    self.assertEqual(OperacaoSincronizacao.objects.filter(status='confirmada').count(),6)
    row=m.EntregaChecklistItem.objects.get(rota_item=self.entrega);self.assertTrue(row.carregado);self.assertTrue(row.entregue)
   finally:chrome.stop()

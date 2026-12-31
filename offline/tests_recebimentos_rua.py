"""Gravações apenas no PostgreSQL descartável e no perfil temporário do navegador."""
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.db import transaction
from estoque import models as m
from . import tests_modo_rua as anteriores
REQUISICOES_RUA=anteriores.REQUISICOES_RUA
CHROME=anteriores.CHROME
from .browser_support import Chrome

@skipUnless(Path(CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
 MIDDLEWARE=[*settings.MIDDLEWARE,'offline.tests_modo_rua.CapturarPedidosRua'])
class RecebimentosRuaBrowserTests(anteriores.Fixtures,StaticLiveServerTestCase):
 open=anteriores.ModoRuaBrowserTests.open
 loaded=anteriores.ModoRuaBrowserTests.loaded
 navegar=anteriores.ModoRuaIntegracaoBrowserTests.navegar

 def setUp(self):
  super().setUp()
  from locacoes.models import Locacao
  Locacao.objects.filter(pk=self.locacao.pk).update(saldo_devedor=0,total_pago=20,status_financeiro='pago')
  self.conta=m.ContaReceber.objects.get(cliente=self.cliente)
  self.nova=m.ContaReceber.objects.create(cliente=self.cliente,data_emissao=self.hoje,data_vencimento=self.hoje,valor_original=6,valor_em_aberto=6,status='aberta')
  self.terceira=m.ContaReceber.objects.create(cliente=self.cliente,data_emissao=self.hoje,valor_original=10,valor_em_aberto=10,status='aberta')

 def snapshot(self):
  from locacoes.models import Locacao,PagamentoLocacao
  return {cls.__name__:list(cls.objects.order_by('pk').values()) for cls in (m.ContaReceber,m.RecebimentoContaReceber,m.OperacaoRecebimentoCliente,m.MovimentoFinanceiro,m.CreditoCliente,m.Pedido,m.EntregaChecklistItem,Locacao,PagamentoLocacao)}

 def test_tela_original_parciais_selecao_quitacao_reabertura_e_sem_servidor(self):
  before=self.snapshot()
  with TemporaryDirectory(prefix='rua-receber-ui-') as profile:
   chrome=Chrome(CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);REQUISICOES_RUA.clear();stages=[]
    tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"addEventListener('error',e=>sessionStorage.setItem('rua-test-error',JSON.stringify({message:e.message,stack:e.error?.stack})));"})
    path='/contas-a-receber/cliente/%s/receber/?rota=TESTE-RUA'%self.cliente.pk
    for index,(width,amount,total) in enumerate(((1366,'2,00',1800),(390,'6,00',1200),(320,'12,00',0))):
     self.navegar(tab,path)
     stages.append(('navegar '+str(index),list(REQUISICOES_RUA)))
     tab.wait('!!JSON.parse(document.getElementById("rua-recebimento")?.textContent||"null")?.pode_salvar')
     tab.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<400})
     if index:
      for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
       target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
     if index==1:
      tab.evaluate('const c=document.querySelector('+json.dumps('input[name=dividas][value="conta:%s"]'%self.nova.pk)+');c.checked=true;c.dispatchEvent(new Event("change",{bubbles:true}));true')
      tab.wait('document.getElementById("valorRecebidoCliente").readOnly')
     else:tab.evaluate('document.getElementById("valorRecebidoCliente").value='+json.dumps(amount)+';document.getElementById("valorRecebidoCliente").dispatchEvent(new Event("input",{bubbles:true}));true')
     self.assertTrue(tab.evaluate('btnConfirmarRecebimentoCliente.disabled'))
     if index==1:
      self.assertTrue(tab.evaluate('enterValorRua.offsetWidth>0'))
      tab.evaluate('enterValorRua.click();true')
     else:
      tab.evaluate('valorRecebidoCliente.focus();true')
      for tipo in ('keyDown','keyUp'):
       tab.call('Input.dispatchKeyEvent',{'type':tipo,'key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
     self.assertTrue(tab.evaluate('!btnConfirmarRecebimentoCliente.disabled && !receberClienteModalOverlay.classList.contains("visivel")'))
     self.assertTrue(tab.evaluate('formaPagamentoModalOverlay.classList.contains("visivel") && document.activeElement.matches("[data-forma-pagamento].selecionada")'))
     def tecla(key,code):
      for tipo in ('keyDown','keyUp'):
       tab.call('Input.dispatchKeyEvent',{'type':tipo,'key':key,'code':key,'windowsVirtualKeyCode':code})
     if index==0:
      for _ in range(tab.evaluate('document.querySelectorAll("[data-forma-pagamento]").length')):
       if tab.evaluate('document.activeElement.dataset.formaPagamento==="PIX"'):break
       tecla('ArrowDown',40)
      tecla('Enter',13)
     else:
      tab.evaluate('document.querySelector("[data-forma-pagamento=PIX]").click();true')
     self.assertEqual(tab.evaluate('[formaPagamentoCliente.value,document.activeElement.id,formaPagamentoModalOverlay.classList.contains("visivel")]'),['PIX','dataRecebimentoCliente',False])
     tecla('Enter',13)
     self.assertTrue(tab.evaluate('document.activeElement===btnConfirmarRecebimentoCliente && !receberClienteModalOverlay.classList.contains("visivel")'))
     tab.evaluate('document.getElementById("observacaoRecebimentoRua").value="Observação preservada";btnConfirmarRecebimentoCliente.click();true')
     try:tab.wait('document.getElementById("receberClienteModalOverlay")?.classList.contains("visivel")')
     except AssertionError:self.fail(str(tab.evaluate('({path:location.href,body:document.body.textContent.slice(0,1800),error:sessionStorage.getItem("rua-test-error")})')))
     if index==0:
      tab.evaluate('window.putNormalReceber=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(v,...args){if(this.name==="operations")throw Error("Interrupção isolada");return putNormalReceber.call(this,v,...args)};document.getElementById("receberClienteModalPrimary").click();true')
      tab.wait('!!document.getElementById("rua-recebimento-erro") && !document.getElementById("btnConfirmarRecebimentoCliente").disabled')
      self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-recebimento").textContent).version'),0)
      self.assertEqual(tab.evaluate('document.getElementById("observacaoRecebimentoRua").value'),'Observação preservada')
      tab.evaluate('IDBObjectStore.prototype.put=putNormalReceber;document.getElementById("btnConfirmarRecebimentoCliente").focus();document.getElementById("btnConfirmarRecebimentoCliente").click();true')
      tab.wait('document.getElementById("receberClienteModalOverlay").classList.contains("visivel")')
     tab.evaluate('document.getElementById("receberClienteModalPrimary").click();document.getElementById("receberClienteModalPrimary").click();true')
     tab.wait('!!document.getElementById("rua-recebimento-feedback") && JSON.parse(document.getElementById("rua-recebimento").textContent).total==='+str(total),timeout=20)
     self.assertIn('salvo localmente',tab.evaluate('document.getElementById("rua-recebimento-feedback").textContent'))
     self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
     self.assertEqual(self.snapshot(),before)
     stages.append(('salvo '+str(index),list(REQUISICOES_RUA)))
     if index==0:
      # Novo processo de navegador, mesmo perfil; saldo abatido permanece disponível.
      chrome.stop();chrome=Chrome(CHROME,profile).start();stages.append(('reaberto antes tab',list(REQUISICOES_RUA)));tab=chrome.tab();self.navegar(tab,path)
      stages.append(('reaberto apos navegar',list(REQUISICOES_RUA)))
      self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-recebimento").textContent).total'),1800)
      self.navegar(tab,'/contas-a-receber/')
      tab.wait('!!document.querySelector("[data-rua-id]")')
      values=tab.evaluate('[...document.querySelector('+json.dumps('.contas-row[data-rua-id="%s"] .contas-valor'%self.conta.pk)+').parentElement.querySelectorAll(".contas-valor")].map(e=>e.textContent)')
      self.assertEqual(Decimal(values[0].split()[-1].replace(',','.')),Decimal('8.00'))
      self.assertEqual(Decimal(values[1].split()[-1].replace(',','.')),Decimal('2.00'))
    self.assertTrue(tab.evaluate('document.getElementById("btnConfirmarRecebimentoCliente").disabled'))
    state=tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-store.js');return (await (await m.repository()).all('operations')).filter(o=>o.type==='modo_rua.recebimento')})()''')
    self.assertEqual(len(state),3)
    self.assertEqual([o['payload']['valor_aplicado'] for o in sorted(state,key=lambda x:x['sequence'])],['2.00','6.00','12.00'])
    self.assertTrue(all(o['payload']['exigir_conferencia_saldos'] and o['payload']['observacao']=='Observação preservada' for o in state))
    self.assertTrue(all(o['payload']['rota_snapshot']=='TESTE-RUA' for o in state))
    self.assertFalse([r for r in REQUISICOES_RUA if r[0]=='POST' or r[1].startswith('/contas-a-receber/')],str({'detalhes':[r for r in anteriores.DETALHES_RUA if r['path'].startswith('/contas-a-receber/')],'stages':stages}))
    self.assertEqual(self.snapshot(),before)
   finally:chrome.stop()

 def test_recebimento_atomicidade_reenvio_concorrencia_permissao_e_credito(self):
  before=self.snapshot()
  with TemporaryDirectory(prefix='rua-receber-transacao-') as profile:
   chrome=Chrome(CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/contas-a-receber/cliente/%s/receber/'%self.cliente.pk)
    result=tab.evaluate('''(async()=>{
     const m=await import('/static/offline/rua-recebimentos.js'),s=await import('/static/offline/rua-store.js');
     const repo=await s.repository(),a=await repo.get('metadata',s.ACTIVE),cfg=JSON.parse(document.getElementById('rua-recebimento').textContent);
     const f=new FormData(document.getElementById('formReceberCliente'));f.set('valor','2,00');
     const normalChannel=globalThis.BroadcastChannel;
     globalThis.BroadcastChannel=class{constructor(){throw Error('Canal isolado indisponivel')}};
     let first;try{first=await m.save(f,cfg)}finally{globalThis.BroadcastChannel=normalChannel}
     const repeat=await m.save(f,cfg);
     const results=await Promise.allSettled([1,2].map(()=>m.save(f,{...cfg,version:1,command:crypto.randomUUID()})));
     const oldPut=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(v,...args){if(this.name==='operations')throw Error('Falha isolada');return oldPut.call(this,v,...args)};
     let failure=false;try{await m.save(f,{...cfg,version:2,command:crypto.randomUUID()})}catch{failure=true}finally{IDBObjectStore.prototype.put=oldPut}
     const ledger=await repo.get('snapshots',m.prefix(a)+cfg.cliente_id);
     const record=await s.current(repo),perms=record.data.permissions;record.data.permissions=[];await repo.put('snapshots',record);
     let denied=false;try{await m.save(f,{...cfg,version:2,command:crypto.randomUUID()})}catch{denied=true}finally{record.data.permissions=perms;await repo.put('snapshots',record)}
     f.set('valor','18,00');f.set('confirmar_credito','1');
     await m.save(f,{...cfg,version:2,command:crypto.randomUUID()});
     const final=await repo.get('snapshots',m.prefix(a)+cfg.cliente_id);
     return {first,repeat,statuses:results.map(r=>r.status),failure,denied,before:ledger,final,ops:(await repo.all('operations')).filter(o=>o.type==='modo_rua.recebimento')};
    })()''')
    self.assertEqual(result['first'],result['repeat'])
    self.assertEqual(sorted(result['statuses']),['fulfilled','rejected'])
    self.assertTrue(result['failure']);self.assertTrue(result['denied'])
    self.assertEqual(result['before']['version'],2)
    self.assertEqual(result['final']['version'],3);self.assertEqual(result['final']['credito'],200)
    self.assertEqual(len(result['ops']),3)
    self.assertEqual(result['ops'][-1]['status'],'pendente')
    self.assertEqual(self.snapshot(),before)
   finally:chrome.stop()

 def test_distribuicao_paridade_com_recebimento_online_e_arredondamento(self):
  from estoque.views import _criar_operacao_recebimento_cliente
  with TemporaryDirectory(prefix='rua-receber-paridade-') as profile:
   chrome=Chrome(CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/contas-a-receber/cliente/%s/receber/'%self.cliente.pk)
    base=tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js');return (await s.current(await s.repository())).data.recebimentos_clientes['''+json.dumps(str(self.cliente.pk))+''']})()''')
    for amount,selected in (('2.00',None),('4.00',None),('6.00',['conta:'+str(self.nova.pk)]),('20.00',None),('22.00',None)):
     plan=tab.evaluate('''(async()=>{await import('/static/offline/rua-recebimentos-core.js');return RuaRecebimentos.distribute('''+json.dumps(base)+',null,RuaRecebimentos.cents('+json.dumps(amount)+'),'+json.dumps(selected)+',true)})()')
     with transaction.atomic():
      online=_criar_operacao_recebimento_cliente(self.cliente,Decimal(amount),self.hoje,'Dinheiro',destino_diferenca='credito',usuario=self.user,dividas_selecionadas=selected,exigir_quitacao_selecionadas=bool(selected))
      self.assertEqual(int(online['valor_aplicado_total']*100),plan['aplicado'])
      self.assertEqual(int(online['credito_gerado_total']*100),plan['credito'])
      for item in plan['allocations']:
       self.assertEqual(int(m.ContaReceber.objects.get(pk=item['id']).valor_em_aberto*100),item['saldo_apos'])
      transaction.set_rollback(True)
    self.assertEqual(tab.evaluate('RuaRecebimentos.cents("1.005")'),100)
    self.assertEqual(tab.evaluate('RuaRecebimentos.cents("1.015")'),102)
   finally:chrome.stop()

 def test_locacao_selecionada_preserva_contas_e_rejeita_excedente(self):
  from locacoes.models import Locacao
  Locacao.objects.filter(pk=self.locacao.pk).update(saldo_devedor=20,total_pago=0,status_financeiro='pendente')
  before=self.snapshot()
  with TemporaryDirectory(prefix='rua-receber-locacao-') as profile:
   chrome=Chrome(CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/contas-a-receber/cliente/%s/receber/'%self.cliente.pk)
    result=tab.evaluate('''(async()=>{
     const m=await import('/static/offline/rua-recebimentos.js'),s=await import('/static/offline/rua-store.js');
     const repo=await s.repository(),cfg=JSON.parse(document.getElementById('rua-recebimento').textContent),f=new FormData(document.getElementById('formReceberCliente'));
     f.set('valor','50,00');f.set('confirmar_credito','1');let denied=false;try{await m.save(f,cfg)}catch(e){denied=e.message.includes('ultrapassa')}
     f.set('valor','20,00');f.set('selecao_dividas_ativa','1');f.set('dividas','locacao:'''+str(self.locacao.pk)+'''');
     await m.save(f,{...cfg,command:crypto.randomUUID()});
     return {denied,ops:(await repo.all('operations')).filter(o=>o.type==='modo_rua.recebimento')};
    })()''')
    self.assertTrue(result['denied']);self.assertEqual(len(result['ops']),1)
    self.assertEqual(result['ops'][0]['payload']['distribuicao'][0]['tipo'],'locacao')
    self.assertEqual(result['ops'][0]['payload']['valor_aplicado'],'20.00')
    self.assertEqual(self.snapshot(),before)
   finally:chrome.stop()

 def test_isolamento_entre_clientes_e_saldo_do_deposito_nao_sobrescrito(self):
  from estoque.views import _criar_operacao_recebimento_cliente
  outro=m.Cliente.objects.create(nome='Cliente Isolado Rua')
  m.ContaReceber.objects.create(cliente=outro,data_emissao=self.hoje,valor_original=3,valor_em_aberto=3,status='aberta')
  with TemporaryDirectory(prefix='rua-receber-conflito-') as profile:
   chrome=Chrome(CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab)
    # Movimento simultâneo no depósito, SOMENTE no PostgreSQL descartável.
    _criar_operacao_recebimento_cliente(self.cliente,Decimal('1.00'),self.hoje,'Dinheiro',usuario=self.user)
    central=self.snapshot()
    self.navegar(tab,'/contas-a-receber/cliente/%s/receber/'%self.cliente.pk)
    op=tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-recebimentos.js'),s=await import('/static/offline/rua-store.js');const cfg=JSON.parse(document.getElementById('rua-recebimento').textContent),f=new FormData(document.getElementById('formReceberCliente'));f.set('valor','2,00');await m.save(f,cfg);return (await (await s.repository()).all('operations')).find(o=>o.type==='modo_rua.recebimento')})()''')
    self.assertTrue(op['payload']['exigir_conferencia_saldos'])
    self.assertEqual(op['payload']['distribuicao'][0]['saldo_anterior'],400)
    self.assertEqual(m.ContaReceber.objects.get(pk=self.conta.pk).valor_em_aberto,Decimal('3.00'))
    self.navegar(tab,'/contas-a-receber/cliente/%s/receber/'%outro.pk)
    self.assertEqual(tab.evaluate('JSON.parse(document.getElementById("rua-recebimento").textContent).total'),300)
    self.assertEqual(self.snapshot(),central)
   finally:chrome.stop()

 def test_pedidos_de_teste_preservados_identificados_e_fora_da_descarga(self):
  with TemporaryDirectory(prefix='rua-pedidos-teste-') as profile:
   chrome=Chrome(CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/pedidos/criar/')
    result=tab.evaluate('''(async()=>{
     const p=await import('/static/offline/rua-pedidos.js'),s=await import('/static/offline/rua-store.js'),t=await import('/static/offline/rua-testes-pedidos.js');
     const repo=await s.repository(),a=await repo.get('metadata',s.ACTIVE),record=await s.current(repo),d=record.data,f=new FormData();
     f.set('cliente_id',String(d.clientes[0].id));f.set('operador',String(d.operadores[0].id));f.set('data_pedido',d.gerado_em.slice(0,10));f.set('data_prevista_entrega','2026-12-10');
     f.set('itens_json',JSON.stringify([{produto_id:d.produtos[0].id,quantidade:'1',unidade:'UN',preco_unitario:'8.00',valor_total:'8.00'}]));
     for(let i=0;i<2;i++)await p.save(f,{carga_id:a.carga_id,id:crypto.randomUUID(),command:crypto.randomUUID(),version:0});
     const before=await p.orders(repo,a),criteria=before.map(o=>({prefix:o.id.slice(0,8),cliente:o.display.cliente,total:o.payload.total,entrega:o.payload.data_prevista_entrega,criado_em:o.created_at.slice(0,10),operador:o.display.operador}));
     await repo.transaction(['metadata'],true,tx=>tx.objectStore('metadata').delete(s.ACTIVE));
     const ids=await t.mark(repo,criteria,a.actor_id),again=await t.mark(repo,criteria,a.actor_id),after=await p.orders(repo,a);
     const continuouInativo=!(await repo.get('metadata',s.ACTIVE));
     await repo.put('metadata',a);
     const {unload}=await import('/static/offline/rua-descarga.js');
     const fim=await unload(()=>{},a.actor_id);
     if(!fim.encerrado||fim.confirmadas!==0||fim.pendentes!==0||await repo.get('metadata',s.ACTIVE))
        throw Error('A descarga deveria encerrar sem transmitir pedidos de teste.');
     const refreshed=await s.load(repo,a.actor_id,()=>{});
     const next=await repo.get('metadata',s.ACTIVE);
     await p.save(f,{carga_id:next.carga_id,id:crypto.randomUUID(),command:crypto.randomUUID(),version:0});
     let blocked=false;try{await s.load(repo,a.actor_id,()=>{})}catch{blocked=true}
     return {ids,again,before,after,blocked,continuouInativo,ops:(await repo.all('operations')).filter(o=>o.modo_rua),cargaNova:refreshed.data.carga_id!==a.carga_id};
    })()''')
    self.assertEqual(result['ids'],result['again']);self.assertEqual(len(result['ids']),2)
    self.assertTrue(result['cargaNova']);self.assertTrue(result['blocked'])
    self.assertTrue(result['continuouInativo'])
    self.assertTrue(all(o['nao_descarregar'] for o in result['after']))
    self.assertEqual([o['payload'] for o in result['before']],[o['payload'] for o in result['after']])
    self.assertEqual(len([o for o in result['ops'] if o.get('nao_descarregar') and o['status']=='teste_preservado']),2)
    self.assertEqual(len([o for o in result['ops'] if o['status']=='pendente']),1)
   finally:chrome.stop()

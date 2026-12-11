import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from estoque import models as m
from . import tests_modo_rua as prev
from .browser_support import Chrome

@skipUnless(Path(prev.CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True,
 MIDDLEWARE=[*settings.MIDDLEWARE,'offline.tests_modo_rua.CapturarPedidosRua'])
class ChecklistsRuaBrowserTests(prev.Fixtures,StaticLiveServerTestCase):
 open=prev.ModoRuaBrowserTests.open
 loaded=prev.ModoRuaBrowserTests.loaded
 navegar=prev.ModoRuaIntegracaoBrowserTests.navegar
 def setUp(self):
  super().setUp()
  self.segundo=m.ItemVenda.objects.create(venda=self.notas[0],produto=self.p2,quantidade=2,unidade='UN',preco_unitario=4,valor_total=8)
  m.EntregaChecklistItem.objects.create(rota_item=self.entrega,item_venda=self.segundo)
  self.terceiro=m.ItemVenda.objects.create(venda=self.notas[0],produto=self.p3,quantidade=1,unidade='UN',preco_unitario=3,valor_total=3)
 def snapshot(self):
  return {cls.__name__:list(cls.objects.order_by('pk').values()) for cls in (m.EntregaChecklistItem,m.EntregaRotaItem,m.EntregaRota,m.Venda,m.ItemVenda,m.Produto,m.MovimentoFinanceiro)}
 def save_phase(self,tab,phase):
  selector='#bloco-%s-%s [data-save-button]'%(self.entrega.pk,phase)
  tab.evaluate('document.querySelector('+json.dumps(selector)+').click();true')
  if phase=='entrega':
   tab.evaluate('document.querySelector('+json.dumps('#bloco-%s-entrega [data-revisao-faltas]:not([hidden]) button[type=submit]'%self.entrega.pk)+')?.click();true')
  tab.wait('document.querySelector('+json.dumps('#bloco-%s-%s [data-save-feedback]'%(self.entrega.pk,phase))+')?.textContent.includes("salvo localmente")',timeout=20)
 def test_tela_original_carregar_faltas_resolver_editar_reabrir_sem_rede(self):
  before=self.snapshot()
  with TemporaryDirectory(prefix='rua-checklist-ui-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);prev.REQUISICOES_RUA.clear()
    path='/entregas/%s/checklist/'%self.rota.pk;self.navegar(tab,path)
    tab.wait('!!document.getElementById("rua-checklist")')
    tab.call('Emulation.setDeviceMetricsOverride',{'width':1366,'height':850,'deviceScaleFactor':1,'mobile':False})
    tab.evaluate('document.querySelectorAll("#bloco-'+str(self.entrega.pk)+'-carregamento input[type=checkbox]").forEach((c,i)=>c.checked=i<2);true')
    self.save_phase(tab,'carregamento')
    self.assertTrue(tab.evaluate('document.getElementById("bloco-'+str(self.entrega.pk)+'-carregamento").classList.contains("is-pendente-salva")'))
    tab.evaluate('document.querySelector("#bloco-'+str(self.entrega.pk)+'-carregamento [data-edit-block]").click();document.querySelectorAll("#bloco-'+str(self.entrega.pk)+'-carregamento input[type=checkbox]").forEach(c=>c.checked=true);true')
    self.save_phase(tab,'carregamento')
    tab.call('Emulation.setDeviceMetricsOverride',{'width':390,'height':850,'deviceScaleFactor':1,'mobile':True})
    for target in (tab,chrome.worker(self.live_server_url+'/service-worker.js')):
     target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
    tab.evaluate('document.querySelectorAll("#bloco-'+str(self.entrega.pk)+'-entrega input[name^=entregue_]").forEach((c,i)=>c.checked=i<2);document.querySelector("[name=observacao_'+str(self.entrega.pk)+'_entrega]").value="Falta um produto";true')
    self.save_phase(tab,'entrega')
    self.assertTrue(tab.evaluate('document.getElementById("bloco-'+str(self.entrega.pk)+'-entrega").classList.contains("is-pendente-salva")'))
    tab.evaluate('document.querySelector("#bloco-'+str(self.entrega.pk)+'-entrega [data-edit-block]").click();true')
    tab.wait('!document.getElementById("reabrirEntregaModal").hidden')
    tab.evaluate('document.querySelector("[data-reabrir-confirmar]").click();document.querySelectorAll("#bloco-'+str(self.entrega.pk)+'-entrega input[type=checkbox]").forEach(c=>c.checked=true);document.querySelector("[name=observacao_'+str(self.entrega.pk)+'_entrega]").value="Pendência resolvida";true')
    self.save_phase(tab,'entrega')
    state=tab.evaluate('JSON.parse(document.getElementById("rua-checklist").textContent).blocos[0]')
    self.assertTrue(state['entrega_completa']);self.assertTrue(state['entrega_concluida']);self.assertFalse(state['entrega_pendente_salva'])
    self.assertEqual(state['observacoes']['entrega'],'Pendência resolvida')
    self.assertEqual(self.snapshot(),before)
    self.navegar(tab,'/entregas/%s/checklist/item/%s/'%(self.rota.pk,self.entrega.pk))
    tab.wait('[...document.querySelectorAll("[data-rua-item-venda] input")].every(c=>c.checked)')
    self.assertFalse(tab.evaluate('document.querySelector("[data-rua-final=concluida]").hidden'))
    chrome.stop();chrome=Chrome(prev.CHROME,profile).start();tab=chrome.tab()
    tab.call('Network.enable');tab.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
    tab.call('ServiceWorker.enable');tab.call('ServiceWorker.startWorker',{'scopeURL':self.live_server_url+'/'})
    worker=chrome.worker(self.live_server_url+'/service-worker.js');worker.call('Network.enable');worker.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
    tab.call('Emulation.setDeviceMetricsOverride',{'width':320,'height':850,'deviceScaleFactor':1,'mobile':True})
    self.navegar(tab,path)
    self.assertTrue(tab.evaluate('JSON.parse(document.getElementById("rua-checklist").textContent).blocos[0].entrega_concluida'))
    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
    ops=tab.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js');return (await (await s.repository()).all('operations')).filter(o=>o.type==='modo_rua.checklist_entrega')})()''')
    self.assertEqual(len(ops),4);self.assertTrue(all(o['payload']['exigir_conferencia_versao'] for o in ops))
    self.assertTrue(any(any(i['id'] is None for i in o['payload']['itens']) for o in ops))
    self.assertFalse([r for r in prev.REQUISICOES_RUA if r[0]=='POST' or r[1].startswith('/entregas/')])
    self.assertEqual(self.snapshot(),before)
   finally:chrome.stop()

 def test_atomicidade_reenvio_permissoes_concorrencia_todos_ou_nenhum(self):
  before=self.snapshot()
  with TemporaryDirectory(prefix='rua-checklist-tx-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/entregas/%s/checklist/'%self.rota.pk)
    result=tab.evaluate('''(async()=>{
     const m=await import('/static/offline/rua-checklists.js'),s=await import('/static/offline/rua-store.js');
     const repo=await s.repository(),a=await repo.get('metadata',s.ACTIVE),cfg=JSON.parse(document.getElementById('rua-checklist').textContent),b=cfg.blocos[0],f=new FormData();
     const first=await m.save(f,cfg,b.id,'entrega'),repeat=await m.save(f,cfg,b.id,'entrega');
     const c1={...cfg,blocos:[{...b,version:1,commands:{...b.commands,entrega:crypto.randomUUID()}}]};
     const oldPut=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(v,...args){if(this.name==='operations')throw Error('Interrupção isolada');return oldPut.call(this,v,...args)};
     let failure=false;try{await m.save(f,c1,b.id,'entrega')}catch{failure=true}finally{IDBObjectStore.prototype.put=oldPut}
     const failedState=await repo.get('snapshots',m.prefix(a)+b.id);
     b.itens.forEach(i=>f.set('entregue_'+i.campo,'on'));
     const results=await Promise.allSettled([1,2].map(()=>m.save(f,{...cfg,blocos:[{...b,version:1,commands:{...b.commands,entrega:crypto.randomUUID()}}]},b.id,'entrega')));
     const record=await s.current(repo),perms=record.data.permissions;record.data.permissions=[];await repo.put('snapshots',record);
     let denied=false;try{await m.save(f,{...cfg,blocos:[{...b,version:2,commands:{...b.commands,entrega:crypto.randomUUID()}}]},b.id,'entrega')}catch{denied=true}finally{record.data.permissions=perms;await repo.put('snapshots',record)}
     return {first,repeat,failure,failedState,denied,statuses:results.map(r=>r.status),ops:(await repo.all('operations')).filter(o=>o.type==='modo_rua.checklist_entrega')};
    })()''')
    self.assertEqual(result['first'],result['repeat']);self.assertTrue(result['failure']);self.assertTrue(result['denied'])
    self.assertEqual(result['failedState']['version'],1)
    self.assertEqual(sorted(result['statuses']),['fulfilled','rejected'])
    self.assertEqual(len(result['ops']),2)
    self.assertEqual(self.snapshot(),before)
   finally:chrome.stop()

 def test_paridade_online_fases_e_preservacao_dos_demais_blocos(self):
  other=m.EntregaRotaItem.objects.create(rota=self.rota,venda=self.notas[1],ordem_entrega=2)
  for iv in self.notas[1].itens.all():m.EntregaChecklistItem.objects.create(rota_item=other,item_venda=iv)
  before=self.snapshot()
  with TemporaryDirectory(prefix='rua-checklist-paridade-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/entregas/%s/checklist/'%self.rota.pk)
    self.assertEqual(tab.evaluate('[...document.querySelectorAll(".check-section.carregamento:not(.carregamento-salvo) .check-stop")].map(e=>Number(e.id.split("-")[1]))'),[other.pk,self.entrega.pk])
    data=tab.evaluate('''(async()=>{const m=await import('/static/offline/rua-checklists.js'),s=await import('/static/offline/rua-store.js');const cfg=JSON.parse(document.getElementById('rua-checklist').textContent),b=cfg.blocos.find(b=>b.id==='''+str(self.entrega.pk)+'''),f=new FormData();f.set('entregue_'+b.itens[0].campo,'on');f.set('conferido_'+b.id,'on');await m.save(f,cfg,b.id,'entrega');return {b,op:(await (await s.repository()).all('operations')).find(o=>o.type==='modo_rua.checklist_entrega')};})()''')
    self.assertEqual(self.snapshot(),before)
    self.assertEqual(len(data['op']['payload']['itens']),3)
    self.assertEqual(data['op']['payload']['bloco_id'],self.entrega.pk)
    # Executa o comportamento online apenas nas fixtures descartáveis.
    original_id=m.EntregaChecklistItem.objects.get(rota_item=self.entrega,item_venda_id=data['b']['itens'][0]['item_venda_id']).pk
    self.client.post('/entregas/%s/checklist/'%self.rota.pk,{'salvar_bloco':str(self.entrega.pk)+':entrega','entregue_'+str(original_id):'on','conferido_'+str(self.entrega.pk):'on'})
    for item in data['op']['payload']['itens']:
     self.assertEqual(m.EntregaChecklistItem.objects.get(rota_item=self.entrega,item_venda_id=item['item_venda_id']).entregue,item['valor'])
    current=m.EntregaRotaItem.objects.get(pk=self.entrega.pk)
    self.assertTrue(current.conferido_cliente);self.assertFalse(current.entrega_concluida)
    self.assertIn('[checklist_entrega_salva]',current.observacao)
    self.assertFalse(m.EntregaRotaItem.objects.get(pk=other.pk).conferido_cliente)
   finally:chrome.stop()

 def test_recebimentos_de_teste_identificar_antes_marcar_arquivar_sem_perda(self):
  with TemporaryDirectory(prefix='rua-checklist-testes-recebimentos-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome);self.loaded(tab);self.navegar(tab,'/contas-a-receber/cliente/%s/receber/'%self.cliente.pk)
    result=tab.evaluate('''(async()=>{
     const m=await import('/static/offline/rua-recebimentos.js'),t=await import('/static/offline/rua-testes-recebimentos.js'),s=await import('/static/offline/rua-store.js');
     const repo=await s.repository(),a=await repo.get('metadata',s.ACTIVE),record=await s.current(repo),cfg=JSON.parse(document.getElementById('rua-recebimento').textContent),f=new FormData(document.getElementById('formReceberCliente'));
     f.set('valor','1.00');await m.save(f,cfg);f.set('valor','1.50');await m.save(f,{...cfg,version:1,command:crypto.randomUUID()});
     const spec={cliente:record.data.recebimentos_clientes[cfg.cliente_id].cliente,data:f.get('data_recebimento'),responsavel:record.data.actor.name,valores:['1.00','1.50']};
     const identified=await t.identify(repo,spec,a.actor_id),before=await repo.get('snapshots',m.prefix(a)+cfg.cliente_id);
     let blocked=false;try{await t.mark(repo,spec,a.actor_id)}catch{blocked=true}
     const withIds={...spec,ids_confirmados:identified.map(o=>o.operation_id)};
     const ids=await t.mark(repo,withIds,a.actor_id),after=await repo.get('snapshots',m.prefix(a)+cfg.cliente_id);
     const twice=await t.mark(repo,withIds,a.actor_id),final=await repo.get('snapshots',m.prefix(a)+cfg.cliente_id);
     return {identified,before,blocked,ids,after,twice,final,ops:(await repo.all('operations')).filter(o=>o.type==='modo_rua.recebimento'),pending:(await repo.all('operations')).filter(s.isPending).length};
    })()''')
    self.assertTrue(result['blocked']);self.assertEqual(len(result['identified']),2)
    self.assertEqual(result['ids'],result['twice']);self.assertEqual(result['after'],result['final'])
    self.assertEqual(len(result['after']['recebimentos_teste_preservados']),2)
    self.assertEqual(result['after']['recebimentos'],[])
    self.assertTrue(all(v==0 for v in result['after']['aplicado'].values()))
    self.assertTrue(all(o['status']=='teste_preservado' and o['nao_descarregar'] for o in result['ops']))
    self.assertEqual(result['pending'],0)
   finally:chrome.stop()

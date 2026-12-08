"""Correções finais em fixtures isoladas; nenhuma regularização histórica."""
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TransactionTestCase,override_settings
from estoque import models as m
from locacoes.models import Locacao
from . import tests_modo_rua as prev
from .tests_descarga_rua import Common
from . import tests_descarga_rua as descarga_tests
from .browser_support import Chrome

@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class SaldosMistosTests(Common,TransactionTestCase):
 def setUp(self):
  super().setUp();Locacao.objects.filter(pk=self.locacao.pk).update(total=20,total_pago=0,saldo_devedor=20,status_financeiro='pendente')
 def assert_receipt(self,receipt,before,after,paid):
  self.assertEqual(receipt.saldo_anterior,Decimal(before));self.assertEqual(receipt.saldo_atual,Decimal(after));self.assertEqual(receipt.valor_aplicado,Decimal(paid))
  self.assertEqual(Decimal(str(receipt.comprovante_dados['saldo_anterior'])),Decimal(before))
  self.assertEqual(Decimal(str(receipt.comprovante_dados['saldo_atual'])),Decimal(after))
 def test_online_misto_resumo_persistido_comprovante_e_baixas(self):
  from estoque.views import _criar_operacao_recebimento_cliente
  result=_criar_operacao_recebimento_cliente(self.cliente,Decimal('5'),self.hoje,'Dinheiro',usuario=self.user)
  receipt=result['operacao'];receipt.refresh_from_db();self.assert_receipt(receipt,'24','19','5')
  self.assertEqual(m.ContaReceber.objects.get(cliente=self.cliente).valor_em_aberto,0)
  self.locacao.refresh_from_db();self.assertEqual(self.locacao.saldo_devedor,19)
 def test_online_apenas_locacao_e_quitacao_total(self):
  from estoque.views import _criar_operacao_recebimento_cliente
  m.ContaReceber.objects.filter(cliente=self.cliente).update(valor_em_aberto=0,status='paga')
  first=_criar_operacao_recebimento_cliente(self.cliente,Decimal('5'),self.hoje,'PIX',usuario=self.user)['operacao']
  self.assert_receipt(first,'20','15','5')
  last=_criar_operacao_recebimento_cliente(self.cliente,Decimal('15'),self.hoje,'Dinheiro',usuario=self.user)['operacao']
  self.assert_receipt(last,'15','0','15')
 def test_selecao_explicita_de_locacao_preserva_saldo_global(self):
  from estoque.views import _criar_operacao_recebimento_cliente
  receipt=_criar_operacao_recebimento_cliente(self.cliente,Decimal('20'),self.hoje,'Dinheiro',usuario=self.user,dividas_selecionadas=['locacao:'+str(self.locacao.pk)],exigir_quitacao_selecionadas=True)['operacao']
  self.assert_receipt(receipt,'24','4','20')
 def test_descarga_usa_o_mesmo_resumo_online(self):
  row=m.ContaReceber.objects.get(cliente=self.cliente);self.locacao.refresh_from_db()
  p=dict(cliente_id=self.cliente.pk,data_recebimento=str(self.hoje),valor='5.00',forma_pagamento='PIX',responsavel_snapshot=self.user.username,destino_diferenca='troco',confirmar_credito=False,selecionadas=[],credito_gerado='0.00',saldo_anterior='24.00',saldo_apos='19.00',depende_de=[],distribuicao=[dict(token='conta:'+str(row.pk),tipo='conta',id=row.pk,valor=400,saldo_anterior=400,referencia_carga=str(row.atualizado_em)),dict(token='locacao:'+str(self.locacao.pk),tipo='locacao',id=self.locacao.pk,valor=100,saldo_anterior=2000,referencia_carga=str(self.locacao.atualizado_em))])
  command=self.command(p,'modo_rua.recebimento',str(self.cliente.pk));response=self.send(command)
  self.assertEqual(response.status_code,200,response.content)
  self.assert_receipt(m.OperacaoRecebimentoCliente.objects.get(pk=response.json()['record_id']),'24','19','5')
  self.assertEqual(self.send(command).json(),response.json());self.assertEqual(m.OperacaoRecebimentoCliente.objects.count(),1)

@skipUnless(Path(prev.CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True,MIDDLEWARE=[*settings.MIDDLEWARE,'offline.tests_modo_rua.CapturarPedidosRua'])
class EstadosRuaBrowserTests(Common,StaticLiveServerTestCase):
 open=prev.ModoRuaBrowserTests.open
 loaded=prev.ModoRuaBrowserTests.loaded
 prepare=descarga_tests.DescargaRuaBrowserTests.prepare
 def test_painel_verde_encerramento_abas_antigas_e_nova_carga(self):
  with TemporaryDirectory(prefix='rua-estados-finais-') as profile:
   chrome=Chrome(prev.CHROME,profile).start()
   try:
    tab=self.open(chrome)
    self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-load")).backgroundColor'),'rgb(21, 128, 61)')
    self.loaded(tab)
    panel=chrome.tab();prev.ModoRuaIntegracaoBrowserTests.navegar(self,panel,'/')
    panel.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua carregado"')
    panel.wait('getComputedStyle(document.getElementById("btnModoRuaPainel")).backgroundColor==="rgb(21, 128, 61)"')
    self.assertEqual(panel.evaluate('getComputedStyle(document.getElementById("btnModoRuaPainel")).backgroundColor'),'rgb(21, 128, 61)')
    panel.wait('document.getElementById("rua-referencia")?.textContent.includes("Nenhuma movimentação operacional pendente")')
    self.assertNotIn('aguardando descarga',panel.evaluate('document.getElementById("rua-referencia").textContent'))
    for width in (1366,390,320):
     for page in (tab,panel):
      page.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':850,'deviceScaleFactor':1,'mobile':width<500})
      self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
    old=chrome.tab();prev.ModoRuaIntegracaoBrowserTests.navegar(self,old,'/pedidos/criar/')
    old.evaluate('document.getElementById("cliente-busca").value="Campo preservado";true')
    old_receipt=chrome.tab();prev.ModoRuaIntegracaoBrowserTests.navegar(self,old_receipt,'/contas-a-receber/cliente/%s/receber/'%self.cliente.pk)
    old_check=chrome.tab();prev.ModoRuaIntegracaoBrowserTests.navegar(self,old_check,'/entregas/%s/checklist/'%self.rota.pk)
    self.prepare(tab)
    tab.wait('document.getElementById("rua-load")?.textContent==="Modo Rua carregado"')
    self.assertTrue(tab.evaluate('document.getElementById("rua-load").disabled'))
    tab.evaluate('document.getElementById("rua-unload").click();true')
    tab.wait('document.getElementById("rua-status")?.textContent.includes("Descarga concluída")',timeout=30)
    tab.wait('document.getElementById("rua-load")?.textContent==="Carregar Modo Rua" && !document.getElementById("rua-load").disabled')
    self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("rua-load")).backgroundColor'),'rgb(21, 128, 61)')
    panel.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua descarregado"')
    panel.wait('getComputedStyle(document.getElementById("btnModoRuaPainel")).backgroundColor==="rgb(13, 110, 253)"')
    self.assertFalse(panel.evaluate('document.getElementById("btnModoRuaPainel").classList.contains("modo-rua-carregado")'))
    old.wait('!!document.getElementById("rua-contexto-alterado")')
    self.assertEqual(old.evaluate('document.getElementById("cliente-busca").value'),'Campo preservado')
    self.assertTrue(old.evaluate('window.ModoRua.bloqueado'))
    prev.REQUISICOES_RUA.clear()
    failed=old.evaluate('''(async()=>{try{const m=await import('/static/offline/rua-pedidos.js');await m.save(new FormData(),JSON.parse(document.getElementById('rua-pedido').textContent));return false}catch{return true}})()''')
    self.assertTrue(failed);self.assertFalse([r for r in prev.REQUISICOES_RUA if r[0]=='POST'])
    for stale,script in [(old_receipt,"const m=await import('/static/offline/rua-recebimentos.js');await m.save(new FormData(),JSON.parse(document.getElementById('rua-recebimento').textContent));"),(old_check,"const m=await import('/static/offline/rua-checklists.js'),cfg=JSON.parse(document.getElementById('rua-checklist').textContent);await m.save(new FormData(),cfg,cfg.blocos[0].id,'entrega');")]:
     stale.wait('!!document.getElementById("rua-contexto-alterado")')
     self.assertTrue(stale.evaluate('(async()=>{try{'+script+'return false}catch{return true}})()'))
    self.assertFalse([r for r in prev.REQUISICOES_RUA if r[0]=='POST'])
    chrome.stop();chrome=Chrome(prev.CHROME,profile).start();panel=chrome.tab()
    panel.call('Network.enable');panel.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
    panel.call('Page.navigate',{'url':self.live_server_url+'/'})
    panel.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua descarregado"')
    self.assertEqual(panel.evaluate('getComputedStyle(document.getElementById("btnModoRuaPainel")).backgroundColor'),'rgb(13, 110, 253)')
    panel.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository(),last=await s.lastUnloaded(r,document.querySelector('script[data-rua-user]').dataset.ruaUser);await r.put('operations',{operation_id:'pendencia-validacao',modo_rua:true,type:'modo_rua.pedido',status:'conflito',actor_id:last.actor_id,device_id:last.device_id,environment_id:last.environment_id});dispatchEvent(new Event('focus'));return true})()''')
    panel.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua"')
    panel.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository();await r.transaction(['operations'],true,tx=>tx.objectStore('operations').delete('pendencia-validacao'));dispatchEvent(new Event('focus'));return true})()''')
    panel.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua descarregado"')
    tab=self.open(chrome)
    self.loaded(tab)
    panel.call('Page.navigate',{'url':self.live_server_url+'/'})
    panel.wait('document.getElementById("btnModoRuaPainel")?.textContent==="Modo Rua carregado"')
    self.assertTrue(panel.evaluate('''(async()=>{const s=await import('/static/offline/rua-store.js'),r=await s.repository();return !(await s.lastUnloaded(r,document.querySelector('script[data-rua-user]').dataset.ruaUser))})()'''))
   finally:chrome.stop()

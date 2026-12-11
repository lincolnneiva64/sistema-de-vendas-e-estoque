"""Regressões com vendas fictícias; nunca usa banco operacional."""
import copy
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import signing
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from estoque import models as m, views
from estoque.tests_pendencias_entrega_500 import PendenciasEntregaFixtures
from estoque.tests_gestao_pendencias_entrega import GestaoPendenciasTests
from estoque.services import regularizacao_pendencias_entrega as a
from estoque.services import pendencias_operacionais as fila
from estoque.services.checklist_entrega import salvar_fase
from estoque.services.vendas import criar_ou_atualizar_venda, ErroGravarVenda


class PendenciasOperacionaisTests(PendenciasEntregaFixtures, TestCase):
    def historico_duas_casas(self, bloco, checklist=None):
        checks = list(bloco.checklist_itens.select_related('item_venda'))
        for c in checks:
            c.item_venda.quantidade = c.item_venda.quantidade.quantize(Decimal('.01'))
        bloco._prefetched_objects_cache = {'checklist_itens': checks}
        escolhido = next((c for c in checks if checklist and c.pk == checklist.pk), None)
        o = a.identificar_ocorrencia(bloco, escolhido)
        o.update(cliente=self.cliente.nome, produto='Produto fictício', quantidade='1.00', unidade='UN', situacao='Pendente')
        return m.EventoVenda.objects.create(venda=bloco.venda, tipo_evento=a.REGULARIZADA, usuario=self.user.username,
            descricao=a._json(dict(schema=1, ocorrencia=o, justificativa='Conferido anteriormente', usuario_id=self.user.pk)))

    def test_regularizacao_decimal_antiga_sem_regravar_e_sem_ocultar_mudanca_real(self):
        b, c = self.criar()
        evento = self.historico_duas_casas(b, c)
        antes = self.retrato()
        self.assertEqual(views.listar_pendencias_entrega(), [])
        self.assertEqual(fila.resumo()['total'], 0)
        self.assertEqual(antes, self.retrato())
        m.ItemVenda.objects.filter(pk=c.item_venda_id).update(quantidade=Decimal('1.001'))
        self.assertEqual(len(views.listar_pendencias_entrega()), 1)
        evento.refresh_from_db()
        self.assertEqual(m.EventoVenda.objects.count(), 1)

    def test_regularizacao_antiga_de_bloco_e_reversao(self):
        b, c = self.criar(status='cancelada')
        evento = self.historico_duas_casas(b)
        self.assertEqual(views.listar_pendencias_entrega(incluir_canceladas=True), [])
        d = json.loads(evento.descricao)
        m.EventoVenda.objects.create(venda=b.venda, tipo_evento=a.REVERTIDA,
            descricao=a._json(dict(d, regularizacao_id=evento.pk)))
        self.assertEqual(len(views.listar_pendencias_entrega(incluir_canceladas=True)), 1)

    def test_canceladas_fora_da_fila_mantem_registros_historicos(self):
        self.criar(venda_cancelada=True)
        self.criar(status='cancelada')
        antes = self.retrato()
        self.assertEqual(views.listar_pendencias_entrega(), [])
        self.assertEqual(len(views.listar_pendencias_entrega(incluir_canceladas=True)), 2)
        self.assertEqual(antes, self.retrato())

    def test_grupo_por_nota_valores_e_interface_sem_editor_antigo(self):
        b, c = self.criar(dias=4)
        outro = m.ItemVenda.objects.create(venda=b.venda, produto=c.item_venda.produto,
            quantidade=2, unidade='UN', preco_unitario=10, valor_total=20)
        m.EntregaChecklistItem.objects.create(rota_item=b, item_venda=outro)
        grupos = fila.grupos()
        self.assertEqual(len(grupos), 1)
        self.assertEqual(len(grupos[0]['itens']), 2)
        self.assertEqual(grupos[0]['valor'], 30)
        r = self.client.get('/entregas/pendencias/')
        for texto in ['Já foi entregue', 'Programar nova entrega', 'Corrigir nota de venda',
                      'Encerrar administrativamente', 'Verificar depois', '/vendas/?editar=']:
            self.assertContains(r, texto)
        self.assertNotContains(r, '/remover-da-nota/')

    def test_aviso_separa_programada_e_volta_a_pedir_atencao_apos_data(self):
        b, c = self.criar()
        b.is_pendencia = True; b.save(update_fields=['is_pendencia'])
        # Uma tentativa futura ainda não executada, sem o marcador de falha
        # produzido pela fixture original.
        b.status='pendente';b.observacao='';b.save(update_fields=['status','observacao'])
        self.assertEqual(fila.resumo()['programadas'], 1)
        self.assertEqual(fila.resumo()['total'], 0)
        m.EntregaRota.objects.filter(pk=b.rota_id).update(data=timezone.localdate()-timedelta(days=1))
        self.assertEqual(fila.resumo()['total'], 1)
        self.assertEqual(fila.resumo()['programadas'], 0)

    def dados_edicao(self):
        b, c = self.criar()
        venda = b.venda; venda.tipo_pagamento='A prazo'; venda.save()
        outro_produto=m.Produto.objects.create(nome='Outro produto fictício', quantidade=20,
            unidade_compra='UN', unidade_venda_1='UN', preco_compra=5, preco_prazo=10, preco_vista=10)
        outro=m.ItemVenda.objects.create(venda=venda, produto=outro_produto, quantidade=1,
            unidade='UN', preco_unitario=10, valor_total=10)
        venda.total=20;venda.save()
        contexto=fila.contexto_editor(venda,c.pk)
        dados=dict(venda_id=venda.pk,cliente_id=self.cliente.pk,data_venda=str(venda.data_venda),
            tipo_pagamento='A prazo',operador='Fictício',pendencia_entrega=contexto,
            itens=[dict(item_id=outro.pk,produto_id=outro_produto.pk,produto_nome=outro_produto.nome,quantidade='1',unidade='UN',preco_unitario='10')])
        return b,c,dados

    def test_editor_remove_com_evento_transacional_e_sem_confirmar_entrega(self):
        b,c,dados=self.dados_edicao()
        resultado=criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        self.assertTrue(resultado.edicao)
        evento=m.EventoVenda.objects.get(tipo_evento='pendencia_removida_da_nota')
        self.assertIn(f'Checklist #{c.pk}',evento.descricao)
        self.assertFalse(m.EntregaChecklistItem.objects.filter(pk=c.pk).exists())
        self.assertEqual(fila.resumo()['total'],0)
        b.refresh_from_db();self.assertFalse(b.entrega_concluida)
        self.assertEqual(m.ItemVendaRemovido.objects.count(),1)
        with self.assertRaises(ErroGravarVenda):
            criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        self.assertEqual(m.ItemVendaRemovido.objects.count(),1)

    def test_falha_no_evento_reverte_item_estoque_financeiro(self):
        b,c,dados=self.dados_edicao();antes=self.retrato()
        with patch('estoque.services.pendencias_operacionais.registrar_correcao', side_effect=ValueError('falha fictícia')):
            with self.assertRaises(ErroGravarVenda):criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        self.assertEqual(antes,self.retrato())
        self.assertFalse(m.ItemVendaRemovido.objects.exists())

    def test_correcao_quantidade_registra_ajuste_e_preserva_conferencia_pendente(self):
        b,c,dados=self.dados_edicao()
        m.ItemVenda.objects.filter(pk=c.item_venda_id).update(quantidade=2,valor_total=20)
        m.Venda.objects.filter(pk=b.venda_id).update(total=30)
        dados['pendencia_entrega']=fila.contexto_editor(b.venda,c.pk)
        dados['itens'].append(dict(item_id=c.item_venda_id,produto_id=c.item_venda.produto_id,
            produto_nome=c.item_venda.produto.nome,quantidade='1',unidade='UN',preco_unitario='10'))
        criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        self.assertTrue(m.EventoVenda.objects.filter(tipo_evento='pendencia_nota_corrigida').exists())
        self.assertFalse(m.EventoVenda.objects.filter(tipo_evento='pendencia_removida_da_nota').exists())
        c.refresh_from_db();self.assertFalse(c.entregue)
        ps=views.listar_pendencias_entrega()
        self.assertEqual(len(ps),1);self.assertEqual(ps[0]['quantidade'],Decimal('1'))

    def test_token_de_outro_item_alterado_e_venda_quitada_nao_contornam_protecoes(self):
        b,c,dados=self.dados_edicao()
        m.EntregaChecklistItem.objects.filter(pk=c.pk).update(entregue=True)
        antes=self.retrato()
        with self.assertRaises(ErroGravarVenda):criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        self.assertEqual(antes,self.retrato())
        m.EntregaChecklistItem.objects.filter(pk=c.pk).update(entregue=False)
        m.ContaReceber.objects.create(venda=b.venda,cliente=self.cliente,data_emissao=b.venda.data_venda,
            valor_original=20,valor_em_aberto=0,status='paga')
        with self.assertRaises(ErroGravarVenda):criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        self.assertTrue(m.ItemVenda.objects.filter(pk=c.item_venda_id).exists())

    def test_leitura_editor_e_abandono_nao_resolvem(self):
        b,c,dados=self.dados_edicao();antes=self.retrato()
        r=self.client.get('/vendas/',dict(editar=b.venda_id,pendencia=c.pk))
        self.assertContains(r,'Corrigir pendência')
        self.assertEqual(antes,self.retrato())
        r=self.client.get(reverse('estoque:revisar_remocao_pendencia_da_nota',args=[c.pk]))
        self.assertEqual(r.status_code,302);self.assertTrue(r.url.startswith('/vendas/?editar='))
        self.assertEqual(antes,self.retrato())

    def test_checklist_registra_usuario_motivo_sem_mudar_nota(self):
        b,c=self.criar();total=b.venda.total
        salvar_fase(b,[c],'entrega',{c.item_venda_id:False},usuario=self.user,observacao='Cliente ausente')
        e=m.EventoVenda.objects.get(tipo_evento='conferencia_entrega_registrada')
        self.assertEqual(e.usuario,self.user.username)
        self.assertEqual(json.loads(e.descricao)['motivo'],'Cliente ausente')
        self.assertEqual(json.loads(e.descricao)['pendentes'],[c.item_venda_id])
        b.venda.refresh_from_db();self.assertEqual(b.venda.total,total)

    def test_aviso_endpoint_so_le_e_candidatos_filtrados_no_sql(self):
        self.criar(dias=2)
        for _ in range(20):self.criar(entregue=True,status='entregue')
        antes=self.retrato()
        with CaptureQueriesContext(connection) as qs:
            r=self.client.get('/vendas/?pendencias_entrega=1')
        self.assertEqual(r.json()['total'],1)
        self.assertEqual(antes,self.retrato())
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in qs))


class DecisaoAdministrativaTests(GestaoPendenciasTests):
    # Herda também as regressões de reprogramação/concorrência existentes.
    def test_encerrar_pela_fila_preserva_fatos_e_reenvio(self):
        antes=self.bloco.checklist_itens.count()
        post=self.post('encerrar',observacao='Conferência administrativa fictícia')
        resultado=self.executar(post)
        self.assertEqual(self.executar(post),resultado)
        self.assertEqual(self.bloco.checklist_itens.count(),antes)
        self.bloco.refresh_from_db();self.assertFalse(self.bloco.entrega_concluida)
        self.assertEqual(views.listar_pendencias_entrega(),[])
        self.assertEqual(fila.resumo()['total'],0)
        self.assertEqual(m.EventoVenda.objects.filter(tipo_evento=a.REGULARIZADA).count(),2)

    def test_encerramento_exige_justificativa(self):
        with self.assertRaises(ValueError):self.executar(self.post('encerrar',observacao=''))
        self.assertFalse(m.EventoVenda.objects.filter(tipo_evento=a.REGULARIZADA).exists())

    def test_encerrar_reentrega_nao_marca_ancestral_como_entregue(self):
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota').get(rota_id=resultado['rota_destino_id'])
        self.executar(self.post('encerrar',bloco=futuro,observacao='Conferência administrativa fictícia'))
        rota=self.preparar()
        self.assertEqual(rota.andamento['pendentes'],0)
        self.assertEqual(rota.andamento['concluidas'],0)
        self.assertEqual(rota.andamento['encerradas_administrativamente'],1)
        self.assertEqual(views.listar_pendencias_entrega(),[])
        self.bloco.refresh_from_db();self.assertFalse(self.bloco.entrega_concluida)


from pathlib import Path
from tempfile import TemporaryDirectory
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline.browser_support import Chrome


class PendenciasOperacionaisBrowserTests(PendenciasEntregaFixtures, StaticLiveServerTestCase):
    def navegador(self, profile):
        chrome = Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe', profile).start()
        tab=chrome.tab();tab.call('Network.enable')
        tab.call('Network.setCookie',dict(name='sessionid',value=self.client.session.session_key,url=self.live_server_url))
        return chrome,tab

    def navegar(self,tab,path,alvo):
        tab.call('Page.navigate',{'url':self.live_server_url+path})
        tab.wait('document.readyState==="complete" && !!document.querySelector('+json.dumps(alvo)+')')

    def test_proxima_rota_sem_data_e_todos_produtos_destacados_no_editor(self):
        b,c=self.criar(dias=3)
        b.rota.observacao='Rota: Destino fictício';b.rota.save()
        produto=m.Produto.objects.create(nome='Segundo produto fictício',quantidade=20,
            unidade_compra='UN',unidade_venda_1='UN',preco_compra=5,preco_vista=10,preco_prazo=10)
        outro=m.ItemVenda.objects.create(venda=b.venda,produto=produto,
            quantidade=2,unidade='UN',preco_unitario=10,valor_total=20)
        m.EntregaChecklistItem.objects.create(rota_item=b,item_venda=outro)
        b.venda.total=30;b.venda.save(update_fields=['total'])
        with TemporaryDirectory(prefix='reentrega-local-browser-',ignore_cleanup_errors=True) as profile:
            chrome,tab=self.navegador(profile)
            try:
                self.navegar(tab,'/entregas/pendencias/','[data-resolver-form]')
                for width in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=900,deviceScaleFactor=1,mobile=width<500))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                tab.evaluate("document.querySelector('[data-decisao=reprogramar]').click();true")
                self.assertTrue(tab.evaluate("document.querySelector('[name=nova_data]').disabled"))
                tab.evaluate("document.querySelector('[name=modalidade]').value='data';document.querySelector('[name=modalidade]').dispatchEvent(new Event('change',{bubbles:true}));true")
                self.assertTrue(tab.evaluate("document.querySelector('[name=nova_data]').required"))
                tab.evaluate("document.querySelector('[name=modalidade]').value='proxima';document.querySelector('[name=modalidade]').dispatchEvent(new Event('change',{bubbles:true}));document.querySelector('[name=motivo]').value='Cliente ausente';document.querySelector('[data-resolver-form]').requestSubmit();true")
                tab.wait("document.body.innerText.includes('Aguardando inclusão na rota')")
                self.assertEqual(m.EntregaRota.objects.count(),1)
                self.navegar(tab,'/entregas/','[data-route-filter]')
                tab.evaluate("document.querySelector('[data-route-filter]').value='Destino';document.querySelector('[data-route-filter]').dispatchEvent(new Event('input',{bubbles:true}));true")
                self.assertEqual(tab.evaluate("document.querySelectorAll('[data-pendencia-row].is-visible').length"),2)
                self.navegar(tab,f'/vendas/?editar={b.venda_id}&pendencia={c.pk}','#clienteBusca')
                tab.wait('document.querySelectorAll("[data-item-id]").length>=2')
                for pk in [c.item_venda_id,outro.pk]:
                    self.assertEqual(tab.evaluate('document.querySelector(\'[data-item-id="'+str(pk)+'"]\').style.outlineStyle'),'solid')
                self.assertFalse(m.EventoVenda.objects.filter(tipo_evento='pendencia_removida_da_nota').exists())
            finally:chrome.stop()

    def test_mobile_acoes_erro_preserva_dados_retentativa_e_aviso_some_apos_encerrar(self):
        b,c=self.criar(dias=4)
        with TemporaryDirectory(prefix='pendencias-local-browser-',ignore_cleanup_errors=True) as profile:
            chrome,tab=self.navegador(profile)
            try:
                self.navegar(tab,'/entregas/pendencias/','[data-resolver-form]')
                for width in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=900,deviceScaleFactor=1,mobile=width<500))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                tab.evaluate("document.querySelector('[data-decisao=encerrar]').click();document.querySelector('textarea').value='Conferência administrativa fictícia';window.originalFetch=window.fetch;window.fetch=async()=>{throw Error('Falha de comunicação fictícia');};document.querySelector('[data-resolver-form]').requestSubmit();true")
                tab.wait("document.querySelector('.resolver-feedback').textContent.includes('Falha de comunicação')")
                self.assertEqual(tab.evaluate("document.querySelector('textarea').value"),'Conferência administrativa fictícia')
                self.assertFalse(m.EventoVenda.objects.filter(tipo_evento=a.REGULARIZADA).exists())
                tab.evaluate("window.fetch=window.originalFetch;document.querySelector('[data-resolver-form]').requestSubmit();document.querySelector('[data-resolver-form]').requestSubmit();true")
                tab.wait("!document.querySelector('[data-resolver-form]')")
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento=a.REGULARIZADA).count(),1)
                b.refresh_from_db();self.assertFalse(b.entrega_concluida)
                self.navegar(tab,'/vendas/','#avisoPendenciasEntrega')
                tab.wait("document.getElementById('avisoPendenciasEntrega').hidden")
            finally:chrome.stop()

    def test_checklist_confirma_faltas_motivo_autor_e_editor_atual_destaca(self):
        b,c=self.criar(dias=3)
        with TemporaryDirectory(prefix='checklist-local-browser-',ignore_cleanup_errors=True) as profile:
            chrome,tab=self.navegador(profile)
            try:
                self.navegar(tab,f'/entregas/{b.rota_id}/checklist/','#checklistForm')
                # O bloco salvo abre protegido; editar é a alternativa existente.
                tab.evaluate("window.confirm=()=>true;document.querySelector('#bloco-"+str(b.pk)+"-entrega [data-edit-block]')?.click();document.querySelector('#bloco-"+str(b.pk)+"-entrega [data-save-button]').click();true")
                tab.wait("!!document.querySelector('[data-revisao-faltas]:not([hidden])')")
                self.assertIn('0 de 1 produtos entregues',tab.evaluate("document.querySelector('[data-resumo-faltas]').textContent"))
                self.assertFalse(m.EventoVenda.objects.filter(tipo_evento='conferencia_entrega_registrada').exists())
                tab.evaluate("document.querySelector('[data-revisao-faltas] textarea').value='Cliente ausente';document.querySelector('[data-revisao-faltas] button[type=submit]').click();true")
                try:
                    tab.wait("!document.querySelector('[data-revisao-faltas]') && document.readyState==='complete' && !!document.querySelector('.check-save-feedback-inline')")
                except AssertionError:
                    self.fail(str(tab.evaluate("({url:location.href,text:document.body.innerText.slice(-2500),form:document.querySelector('#checklistForm')?.dataset,invalid:[...document.querySelectorAll(':invalid')].map(x=>({name:x.name,id:x.id}))})")))
                e=m.EventoVenda.objects.get(tipo_evento='conferencia_entrega_registrada')
                self.assertEqual(json.loads(e.descricao)['motivo'],'Cliente ausente')
                self.assertEqual(e.usuario,self.user.username)
                self.navegar(tab,f'/vendas/?editar={b.venda_id}&pendencia={c.pk}','#vendaEdicaoVenda')
                tab.wait("!!document.querySelector('[data-item-id=\""+str(c.item_venda_id)+"\"]')")
                self.assertEqual(tab.evaluate("document.querySelector('[data-item-id=\""+str(c.item_venda_id)+"\"]').title"),'Produto da pendência de entrega')
                tab.wait("!document.getElementById('avisoPendenciasEntrega').hidden")
                self.assertIn('1 pendência de entrega',tab.evaluate("document.getElementById('avisoPendenciasEntrega').textContent"))
            finally:chrome.stop()

    def corrigir_pelo_editor(self):
        b,c,dados=PendenciasOperacionaisTests.dados_edicao(self)
        operador=m.Funcionario.objects.create(nome='Operador fictício',ativo=True,pode_operar_sistema=True)
        m.Venda.objects.filter(pk=b.venda_id).update(operador=operador.nome)
        with TemporaryDirectory(prefix='editor-pendencia-browser-',ignore_cleanup_errors=True) as profile:
            chrome,tab=self.navegador(profile)
            try:
                self.navegar(tab,f'/vendas/?editar={b.venda_id}&pendencia={c.pk}','#tabelaProdutos tr')
                tab.wait('!!window.onlineOnlySales || (!!window.localSales && window.salesDraftUI?.ready)')
                tab.evaluate('document.querySelector(\'[data-item-id="'+str(c.item_venda_id)+'"]\').click();document.dispatchEvent(new KeyboardEvent("keydown",{key:"Delete",bubbles:true}));true')
                tab.wait('!!document.getElementById("btn-confirmar-excluir")')
                tab.evaluate('document.getElementById("btn-confirmar-excluir").click();true')
                tab.wait('document.querySelectorAll("#tabelaProdutos tr").length===1')
                tab.evaluate('document.getElementById("btnGravarVenda").click();true')
                try:
                    tab.wait('location.pathname==="/entregas/pendencias/" && document.readyState==="complete"')
                except AssertionError:
                    self.fail(str(tab.evaluate('({url:location.href,ui:document.body.innerText.slice(-3000)})')))
                self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='pendencia_removida_da_nota').count(),1)
                self.assertEqual(m.ItemVendaRemovido.objects.count(),1)
                self.assertFalse(m.ItemVenda.objects.filter(pk=c.item_venda_id).exists())
                b.refresh_from_db();self.assertFalse(b.entrega_concluida)
            finally:chrome.stop()

    @override_settings(LOCAL_SALES_LOOPBACK=False)
    def test_editor_salva_online_e_retorna_para_pendencias(self):
        self.corrigir_pelo_editor()

    @override_settings(LOCAL_SALES_LOOPBACK=True)
    def test_editor_salva_pelo_adaptador_local_com_recibo_e_retorna(self):
        self.corrigir_pelo_editor()

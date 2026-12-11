"""Pendências: fixtures isoladas, sem confirmar entregas operacionais reais."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from uuid import uuid4
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from django.conf import settings

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import connection, close_old_connections
from django.http import QueryDict
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from estoque import models as m
from estoque.services import gestao_pendencias_entrega as g
from estoque.services.andamento_entregas import preparar_andamento
from estoque.services.checklist_entrega import salvar_fase


class GestaoPendenciasTests(TransactionTestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_superuser('gestao-ficticia',password='teste')
        self.client.force_login(self.user)
        self.hoje=timezone.localdate(); self.ontem=self.hoje-timedelta(days=1)
        self.cliente=m.Cliente.objects.create(nome='Cliente fictício',bairro='Região fictícia')
        self.produto=m.Produto.objects.create(nome='Produto fictício',unidade_compra='UN',quantidade=20,
            preco_compra=2,preco_vista=4,preco_prazo=5)
        self.rota=m.EntregaRota.objects.create(tipo='rota',data=self.ontem,observacao='Rota: Região fictícia')
        self.venda=m.Venda.objects.create(cliente=self.cliente,data_venda=self.ontem,total=12)
        self.itens=[m.ItemVenda.objects.create(venda=self.venda,produto=self.produto,quantidade=1,
            unidade='UN',preco_unitario=4,valor_total=4) for _ in range(3)]
        self.bloco=m.EntregaRotaItem.objects.create(rota=self.rota,venda=self.venda,status='parcial',
            observacao='[checklist_entrega_salva]')
        self.checks=[m.EntregaChecklistItem.objects.create(rota_item=self.bloco,item_venda=i,
            entregue=indice==0,carregado=True) for indice,i in enumerate(self.itens)]

    def preparar(self,rota=None):
        r=m.EntregaRota.objects.prefetch_related('itens__venda__cliente','itens__checklist_itens__item_venda').get(pk=(rota or self.rota).pk)
        preparar_andamento([r]);g.preparar_cards([r]);return r

    def post(self,acao='reprogramar',bloco=None,**extras):
        b=bloco or self.bloco; r=self.preparar(b.rota)
        atual=next(i for i in r.itens.all() if i.pk==b.pk)
        q=QueryDict('',mutable=True)
        q.update(acao='gestao_pendencia',bloco_id=str(b.pk),acao_gestao=acao,
            operacao_pendencia=str(uuid4()),versao_entrega=atual.gestao_versao,
            nova_data=str(self.hoje),motivo='Cliente ausente',observacao='',
            data_efetiva=str(self.hoje),confirmacao='sim')
        q.update(extras);return q

    def executar(self,post):
        return g.executar(usuario=self.user,post=post)

    def test_proxima_rota_sem_data_sem_rota_antecipada_e_inclusao_unica(self):
        from estoque import views
        from estoque.services import planejamento_rotas, pendencias_operacionais
        original=list(m.EntregaChecklistItem.objects.order_by('pk').values())
        post=self.post(modalidade='proxima',nova_data='')
        resultado=self.executar(post)
        self.assertEqual(self.executar(post),resultado)
        self.assertEqual(m.EntregaRota.objects.count(),1)
        self.assertEqual(original,list(m.EntregaChecklistItem.objects.order_by('pk').values()))
        self.assertEqual(pendencias_operacionais.resumo()['total'],0)
        sugestoes=views.pendencias_sugeriveis_entrega()
        self.assertEqual(len(sugestoes),2)
        self.assertTrue(all(p['aguardando_rota'] for p in sugestoes))
        checks=list(self.bloco.checklist_itens.filter(entregue=False))
        selecao=QueryDict('',mutable=True)
        selecao.setlist('pendencias_rota',[str(c.pk) for c in checks])
        selecao['operacao_planejamento']=str(uuid4())
        kwargs=dict(usuario=self.user,data=self.hoje,tipo='rota',observacao='Rota: Região fictícia',
            sequencia=[('pendencia',self.venda,checks)],post=selecao)
        rota=planejamento_rotas.salvar(**kwargs)
        self.assertEqual(planejamento_rotas.salvar(**kwargs),rota)
        self.assertEqual(m.EntregaRota.objects.count(),2)
        self.assertEqual(views.pendencias_sugeriveis_entrega(),[])
        with self.assertRaises(planejamento_rotas.ErroPlanejamento):
            selecao['operacao_planejamento']=str(uuid4())
            planejamento_rotas.salvar(**kwargs)
        futuro=m.EntregaRotaItem.objects.get(rota_id=rota['record_id'])
        self.assertEqual(set(futuro.checklist_itens.values_list('item_venda_id',flat=True)),{i.pk for i in self.itens[1:]})
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())
        self.produto.refresh_from_db();self.assertEqual(self.produto.quantidade,20)

    def test_falha_reentrega_hoje_volta_imediatamente_ao_aviso(self):
        from estoque.services import pendencias_operacionais
        from estoque import views
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.get(rota_id=resultado['rota_destino_id'])
        checks=list(futuro.checklist_itens.all())
        self.assertEqual(pendencias_operacionais.resumo()['total'],0)
        salvar_fase(futuro,checks,'entrega',{c.item_venda_id:False for c in checks},
            conferido=True,concluida=True,usuario=self.user,observacao='Cliente ausente')
        self.assertEqual(pendencias_operacionais.resumo()['total'],1)
        self.assertFalse(pendencias_operacionais.grupos()[0]['programada'])
        self.assertEqual(views.pendencias_sugeriveis_entrega(),[])
        self.executar(self.post(bloco=futuro,modalidade='proxima',nova_data=''))
        self.assertEqual(pendencias_operacionais.resumo()['total'],0)
        self.assertEqual(len(views.pendencias_sugeriveis_entrega()),2)

    def test_troca_de_programacao_explicita_e_carga_anterior_bloqueada(self):
        from estoque import views
        from offline.rua_entregas import preparar
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota','venda').get(rota_id=resultado['rota_destino_id'])
        checks=list(futuro.checklist_itens.all())
        self.assertEqual(views.pendencias_sugeriveis_entrega(),[])
        with self.assertRaisesMessage(ValueError,'explicitamente'):
            self.executar(self.post(bloco=futuro,modalidade='proxima',nova_data=''))
        self.executar(self.post(bloco=futuro,modalidade='proxima',nova_data='',trocar_programacao='sim'))
        with self.assertRaisesMessage(ValueError,'aguardando inclusão'):
            salvar_fase(futuro,checks,'entrega',{c.item_venda_id:True for c in checks},usuario=self.user)
        dados={'entregas':[],'notas':[],'itens_notas':[]}
        preparar(dados,lambda *a,**k:None)
        self.assertNotIn(futuro.pk,{b['id'] for b in dados['entregas']})
        self.assertEqual(len(views.pendencias_sugeriveis_entrega()),2)

    def test_pesquisa_conserva_rota_original_e_editor_destaca_todos(self):
        from estoque import views
        from estoque.services.pendencias_operacionais import contexto_editor
        contexto=contexto_editor(self.venda,self.checks[1].pk)
        self.assertEqual(set(contexto['item_ids']),{i.pk for i in self.itens[1:]})
        self.executar(self.post())
        from estoque.services import pendencias_operacionais
        futuro=m.EntregaRotaItem.objects.filter(is_pendencia=True).get()
        self.executar(self.post(bloco=futuro,modalidade='proxima',nova_data='',trocar_programacao='sim'))
        ps=views.pendencias_sugeriveis_entrega()
        self.assertTrue(all('Região fictícia' in p['rota_pesquisa'] for p in ps))
        self.assertTrue(all(p['rota_origem'].pk==self.rota.pk for p in ps))
        self.assertTrue(pendencias_operacionais.grupos()[0]['aguardando_rota'])

    def test_descarga_com_nova_falta_exige_decisao_e_reenvio_nao_duplica(self):
        from offline.rua_descarga import processar,referencia_bloco
        from estoque.services.pendencias_operacionais import resumo
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota','venda').get(rota_id=resultado['rota_destino_id'])
        rows=list(futuro.checklist_itens.select_related('item_venda'))
        cmd=dict(operation_id=str(uuid4()),device_id=str(uuid4()),actor_id=str(self.user.pk),
            environment_id='isolado',type='modo_rua.checklist_entrega',schema_version=1,
            aggregate_id=str(futuro.pk),sequence=1,created_at=timezone.now().isoformat(),
            payload=dict(rota_id=futuro.rota_id,venda_id=self.venda.pk,fase='entrega',
                base_carga=referencia_bloco(futuro,rows),depende_de=[],
                itens=[dict(item_venda_id=c.item_venda_id,valor=False) for c in rows],
                conferido_cliente=True,entrega_concluida=True,observacao='Cliente ausente'))
        self.assertEqual(resumo()['total'],0)
        resposta,status=processar(cmd,self.user)
        self.assertEqual(status,200,resposta)
        self.assertEqual(resumo()['total'],1)
        self.assertEqual(processar(cmd,self.user),(resposta,status))
        self.assertEqual(m.EventoVenda.objects.filter(tipo_evento=g.CONFERENCIA).count(),1)
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_descarga_da_carga_antiga_apos_troca_para_proxima_rota_conflita(self):
        from offline.rua_descarga import processar,referencia_bloco
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota','venda').get(rota_id=resultado['rota_destino_id'])
        rows=list(futuro.checklist_itens.select_related('item_venda'))
        base=referencia_bloco(futuro,rows)
        self.executar(self.post(bloco=futuro,modalidade='proxima',nova_data='',trocar_programacao='sim'))
        cmd=dict(operation_id=str(uuid4()),device_id=str(uuid4()),actor_id=str(self.user.pk),
            environment_id='isolado',type='modo_rua.checklist_entrega',schema_version=1,
            aggregate_id=str(futuro.pk),sequence=1,created_at=timezone.now().isoformat(),
            payload=dict(rota_id=futuro.rota_id,venda_id=self.venda.pk,fase='entrega',base_carga=base,
                depende_de=[],itens=[dict(item_venda_id=c.item_venda_id,valor=True) for c in rows],
                conferido_cliente=True,entrega_concluida=True))
        resposta,status=processar(cmd,self.user)
        self.assertEqual(status,409,resposta)
        self.assertFalse(futuro.checklist_itens.filter(entregue=True).exists())

    def test_fila_agrupa_consultas_com_uma_ou_dezesseis_notas(self):
        from django.test.utils import CaptureQueriesContext
        from estoque.views import listar_pendencias_entrega
        from time import perf_counter
        medidas=[]
        for quantidade in [1,16]:
            if quantidade>1:
                for _ in range(15):
                    venda=m.Venda.objects.create(cliente=self.cliente,data_venda=self.ontem,total=4)
                    item=m.ItemVenda.objects.create(venda=venda,produto=self.produto,quantidade=1,
                        unidade='UN',preco_unitario=4,valor_total=4)
                    bloco=m.EntregaRotaItem.objects.create(rota=self.rota,venda=venda,status='parcial')
                    m.EntregaChecklistItem.objects.create(rota_item=bloco,item_venda=item)
            with CaptureQueriesContext(connection) as consultas:
                inicio=perf_counter();ps=listar_pendencias_entrega();ms=(perf_counter()-inicio)*1000
            medidas.append(dict(notas=quantidade,consultas=len(consultas),ms=round(ms,2)))
        self.assertEqual(medidas[0]['consultas'],medidas[1]['consultas'])
        print('FILA ISOLADA: '+json.dumps(medidas))

    def test_contexto_editor_revalida_tambem_segundo_produto_pendente(self):
        from estoque.services import pendencias_operacionais
        from django.db import transaction
        contexto=pendencias_operacionais.contexto_editor(self.venda,self.checks[1].pk)
        m.ItemVenda.objects.filter(pk=self.itens[2].pk).update(quantidade=2)
        with transaction.atomic(),self.assertRaisesMessage(ValueError,'produtos pendentes'):
            pendencias_operacionais.preparar_correcao(self.venda,contexto)

    def test_resumo_ate_tres_e_sem_confirmacao_fallback_sem_gravacao(self):
        for _ in range(3):
            venda=m.Venda.objects.create(cliente=self.cliente,data_venda=self.ontem)
            m.ItemVenda.objects.create(venda=venda,produto=self.produto,quantidade=1,unidade='UN',preco_unitario=4,valor_total=4)
            m.EntregaRotaItem.objects.create(rota=self.rota,venda=venda)
        antes=m.EntregaChecklistItem.objects.count()
        response=self.client.get(reverse('estoque:entregas_dia'),{'data':str(self.ontem)})
        self.assertContains(response,'Ver todas as pendências (4)')
        self.assertContains(response,'Entrega sem confirmação no checklist')
        self.assertContains(response,'4 entrega(s) pendente(s)')
        self.assertEqual(m.EntregaChecklistItem.objects.count(),antes)

    def test_reprograma_somente_faltantes_com_vinculo_e_sem_movimentacao(self):
        originais=list(self.bloco.checklist_itens.order_by('pk').values())
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.get(rota_id=resultado['rota_destino_id'])
        self.assertEqual(futuro.origem_pendencia_id,self.bloco.pk)
        self.assertEqual(set(futuro.checklist_itens.values_list('item_venda_id',flat=True)),{i.pk for i in self.itens[1:]})
        self.assertEqual(list(self.bloco.checklist_itens.order_by('pk').values()),originais)
        self.assertEqual(m.Venda.objects.count(),1)
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())
        self.produto.refresh_from_db();self.venda.refresh_from_db()
        self.assertEqual(self.produto.quantidade,20);self.assertEqual(self.venda.total,12)
        self.assertEqual(self.preparar().pendencias_cards[0]['reprogramada'].pk,futuro.pk)

    def test_mesmo_envio_e_repeticao_nao_duplicam(self):
        post=self.post();resultado=self.executar(post)
        self.assertEqual(self.executar(post),resultado)
        post['operacao_pendencia']=str(uuid4())
        with self.assertRaises(ValueError):self.executar(post)
        self.assertEqual(m.EntregaRota.objects.count(),2)
        self.assertEqual(m.EntregaRotaItem.objects.count(),2)
        self.assertEqual(m.EntregaChecklistItem.objects.count(),5)

    def test_confirmar_exige_consentimento_e_data_valida(self):
        for valores in [dict(confirmacao=''),dict(data_efetiva='data-invalida'),dict(data_efetiva=str(self.hoje+timedelta(days=1)))]:
            with self.assertRaises(ValueError):self.executar(self.post('confirmar',**valores))
        self.checks[1].refresh_from_db();self.assertFalse(self.checks[1].entregue)
        resultado=self.executar(self.post('confirmar'))
        self.assertIn('confirmada',resultado['mensagem'])
        r=self.preparar();self.assertEqual(r.andamento['concluidas_na_rota'],1)
        self.assertEqual(r.andamento['concluidas_depois'],0)

    def test_reentrega_concluida_resolve_origem_sem_forjar_checklist_antigo(self):
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota').get(rota_id=resultado['rota_destino_id'])
        self.executar(self.post('confirmar',bloco=futuro))
        r=self.preparar()
        self.assertEqual(r.andamento['concluidas_depois'],1)
        self.assertEqual(r.andamento['pendentes'],0)
        self.assertEqual(r.andamento['concluidas_na_rota'],0)
        self.assertEqual(r.andamento['codigo'],'concluida')
        self.checks[1].refresh_from_db();self.assertFalse(self.checks[1].entregue)
        self.bloco.refresh_from_db();self.assertEqual(self.bloco.status,'parcial')
        response=self.client.get(reverse('estoque:entregas_dia'),{'data':str(self.ontem)})
        self.assertContains(response,'realizada(s) posteriormente')

    def test_manter_pendente_registra_motivo_sem_mudar_checklists(self):
        antes=list(m.EntregaChecklistItem.objects.order_by('pk').values())
        self.executar(self.post('manter',observacao='Aguardar confirmação do motorista'))
        self.assertEqual(list(m.EntregaChecklistItem.objects.order_by('pk').values()),antes)
        self.assertEqual(m.EntregaRota.objects.count(),1)
        self.assertEqual(self.preparar().pendencias_cards[0]['motivo'],'Aguardar confirmação do motorista')

    def test_validacoes_de_reprogramacao_e_estado_desatualizado(self):
        for valores in [dict(nova_data=''),dict(nova_data='2026-13-70'),dict(nova_data=str(self.ontem)),dict(motivo='')]:
            with self.assertRaises(ValueError):self.executar(self.post(**valores))
        post=self.post()
        m.EntregaChecklistItem.objects.filter(pk=self.checks[1].pk).update(entregue=True)
        with self.assertRaises(ValueError):self.executar(post)
        self.assertEqual(m.EntregaRota.objects.count(),1)

    def test_nao_altera_rota_substituida_e_preserva_permissoes_csrf(self):
        post=self.post();m.EntregaRota.objects.filter(pk=self.rota.pk).update(status='substituida')
        with self.assertRaises(ValueError):self.executar(post)
        self.user.is_superuser=False
        with self.assertRaises(PermissionDenied):self.executar(post)
        from django.test import Client
        c=Client(enforce_csrf_checks=True);c.force_login(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(c.post(reverse('estoque:entregas_dia'),post).status_code,403)

    def test_post_atualiza_so_card_e_preserva_inputs_no_erro(self):
        post=self.post();response=self.client.post(reverse('estoque:entregas_dia'),post)
        self.assertEqual(response.status_code,200,response.content)
        self.assertTrue(response.json()['realizada'])
        self.assertIn('Reprogramada para',response.json()['html'])
        post['operacao_pendencia']=str(uuid4())
        response=self.client.post(reverse('estoque:entregas_dia'),post)
        self.assertEqual(response.status_code,409)
        self.assertFalse(response.json()['realizada'])

    def test_original_reprogramada_nao_aceita_checklist_antigo(self):
        post=self.post();self.executar(post)
        with self.assertRaises(ValueError):
            salvar_fase(self.bloco,self.checks,'entrega',{i.pk:True for i in self.itens},usuario=self.user)
        self.checks[1].refresh_from_db();self.assertFalse(self.checks[1].entregue)

    def test_concorrencia_mesmo_uuid_e_uuid_distinto(self):
        if connection.vendor!='postgresql':self.skipTest('Locks verificados no PostgreSQL descartável')
        post=self.post();barreira=Barrier(2)
        def enviar(_):
            close_old_connections()
            try:
                barreira.wait(timeout=10);return self.executar(post)
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as ex:resultados=list(ex.map(enviar,[0,1]))
        self.assertEqual(resultados[0],resultados[1])
        self.assertEqual(m.EntregaRotaItem.objects.filter(is_pendencia=True).count(),1)

    def test_concorrencia_uuids_distintos_nao_cria_duas_reentregas(self):
        if connection.vendor!='postgresql':self.skipTest('Locks verificados no PostgreSQL descartável')
        post=self.post();barreira=Barrier(2)
        def enviar(_):
            close_old_connections()
            try:
                q=post.copy();q['operacao_pendencia']=str(uuid4());barreira.wait(timeout=10)
                try:return self.executar(q)
                except ValueError as exc:return {'erro':str(exc)}
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as ex:resultados=list(ex.map(enviar,[0,1]))
        self.assertEqual(sum('erro' not in r for r in resultados),1)
        self.assertEqual(m.EntregaRotaItem.objects.filter(is_pendencia=True).count(),1)

    @override_settings(DEBUG=True)
    def test_preparacao_completa_modo_rua_paginas_recursos_e_sem_escritas(self):
        from offline import rua
        from offline.rua_recursos import recursos
        self.executar(self.post())
        antes=list(m.EntregaChecklistItem.objects.order_by('pk').values())
        dados=rua.preparar(self.user,'testserver',uuid4())
        manifesto=recursos(dados,lambda:b'<html></html>')
        self.assertTrue(any('gestao-pendencias-entrega.css' in r['url'] for r in manifesto))
        self.assertNotIn(self.bloco.pk,{i['id'] for i in dados['entregas']})
        self.assertEqual(antes,list(m.EntregaChecklistItem.objects.order_by('pk').values()))

    def test_reentrega_na_carga_e_conclusao_offline_atualiza_origem(self):
        from offline.rua_entregas import preparar
        from offline.rua_descarga import processar,referencia_bloco
        resultado=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota','venda').get(rota_id=resultado['rota_destino_id'])
        data={'entregas':[],'notas':[],'itens_notas':[]}
        with self.assertNumQueries(6):preparar(data,lambda *a,**k:None)
        self.assertIn(str(futuro.rota_id),data['checklists_operacionais'])
        self.assertNotIn(self.bloco.pk,{i['id'] for i in data['entregas']})
        rows=list(futuro.checklist_itens.select_related('item_venda'))
        cmd=dict(operation_id=str(uuid4()),device_id=str(uuid4()),actor_id=str(self.user.pk),
            environment_id='isolado',type='modo_rua.checklist_entrega',schema_version=1,
            aggregate_id=str(futuro.pk),sequence=1,created_at=timezone.now().isoformat(),
            payload=dict(rota_id=futuro.rota_id,venda_id=self.venda.pk,fase='entrega',
                base_carga=referencia_bloco(futuro,rows),depende_de=[],
                itens=[dict(item_venda_id=c.item_venda_id,valor=True) for c in rows],
                conferido_cliente=True,entrega_concluida=True))
        resposta,status=processar(cmd,self.user)
        self.assertEqual(status,200,resposta)
        self.assertEqual(processar(cmd,self.user),(resposta,status))
        self.assertEqual(self.preparar().andamento['concluidas_depois'],1)
        self.assertIn('dispositivo Modo Rua',m.EventoVenda.objects.get(tipo_evento=g.CONFERENCIA).descricao)
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_cadeia_de_reprogramacoes_preserva_historico_e_nao_duplica_pendencias(self):
        resultado=self.executar(self.post())
        primeiro=m.EntregaRotaItem.objects.select_related('rota').get(rota_id=resultado['rota_destino_id'])
        resultado=self.executar(self.post(bloco=primeiro,nova_data=str(self.hoje+timedelta(days=2)),trocar_programacao='sim'))
        segundo=m.EntregaRotaItem.objects.select_related('rota').get(rota_id=resultado['rota_destino_id'])
        self.assertEqual(segundo.origem_pendencia_id,primeiro.pk)
        from estoque.views import listar_pendencias_entrega
        self.assertEqual({p['item_rota_id'] for p in listar_pendencias_entrega()},{segundo.pk})
        # Entrega antecipada é permitida: a data real não precisa coincidir com a programada.
        self.executar(self.post('confirmar',bloco=segundo,data_efetiva=str(self.hoje)))
        self.assertEqual(self.preparar().andamento['concluidas_depois'],1)
        self.assertEqual(self.preparar(primeiro.rota).andamento['concluidas_depois'],1)
        self.assertEqual(listar_pendencias_entrega(),[])

    def test_rota_futura_sem_uso_reune_reentregas_da_mesma_rota_original(self):
        outra=m.Venda.objects.create(cliente=self.cliente,data_venda=self.ontem)
        item=m.ItemVenda.objects.create(venda=outra,produto=self.produto,quantidade=1,unidade='UN',preco_unitario=4,valor_total=4)
        bloco=m.EntregaRotaItem.objects.create(rota=self.rota,venda=outra)
        m.EntregaChecklistItem.objects.create(rota_item=bloco,item_venda=item)
        a=self.executar(self.post());b=self.executar(self.post(bloco=bloco))
        self.assertEqual(a['rota_destino_id'],b['rota_destino_id'])
        self.assertEqual(m.EntregaRota.objects.count(),2)
        self.assertEqual(m.EntregaRotaItem.objects.filter(rota_id=a['rota_destino_id']).count(),2)

    def test_rota_futura_com_carregamento_nao_recebe_outro_planejamento(self):
        outra=m.Venda.objects.create(cliente=self.cliente,data_venda=self.ontem)
        item=m.ItemVenda.objects.create(venda=outra,produto=self.produto,quantidade=1,unidade='UN',preco_unitario=4,valor_total=4)
        bloco=m.EntregaRotaItem.objects.create(rota=self.rota,venda=outra)
        m.EntregaChecklistItem.objects.create(rota_item=bloco,item_venda=item)
        a=self.executar(self.post())
        futuro=m.EntregaRotaItem.objects.select_related('rota').get(rota_id=a['rota_destino_id'])
        checks=list(futuro.checklist_itens.all())
        salvar_fase(futuro,checks,'carregamento',{c.item_venda_id:True for c in checks},usuario=self.user)
        antes=list(futuro.checklist_itens.order_by('pk').values())
        b=self.executar(self.post(bloco=bloco))
        self.assertNotEqual(a['rota_destino_id'],b['rota_destino_id'])
        self.assertEqual(list(futuro.checklist_itens.order_by('pk').values()),antes)
        self.assertEqual(m.EntregaRotaItem.objects.filter(rota_id=a['rota_destino_id']).count(),1)

    def test_status_parcial_com_checks_marcados_nao_inventa_conclusao_posterior(self):
        m.EntregaChecklistItem.objects.filter(rota_item=self.bloco).update(entregue=True)
        r=self.preparar()
        self.assertEqual(r.andamento['codigo'],'parcial')
        self.assertEqual(r.andamento['concluidas_depois'],0)

    def test_regularizacao_administrativa_preexistente_nao_reabre_nem_confirma(self):
        from estoque.services import regularizacao_pendencias_entrega as a
        manifesto=a.consultar()
        a.regularizar(manifesto,usuario=self.user,justificativa='Encerramento fictício autorizado',executar=True,confirmacao=manifesto['hash'])
        r=self.preparar()
        self.assertEqual(r.andamento['encerradas_administrativamente'],1)
        self.assertEqual(r.andamento['concluidas'],0)
        self.assertEqual(r.pendencias_cards,[])
        with self.assertRaises(ValueError):self.executar(self.post('confirmar'))

    def test_consultas_do_resumo_em_lote_sem_n_mais_um(self):
        for _ in range(15):
            venda=m.Venda.objects.create(cliente=self.cliente,data_venda=self.ontem)
            m.ItemVenda.objects.create(venda=venda,produto=self.produto,quantidade=1,unidade='UN',preco_unitario=4,valor_total=4)
            m.EntregaRotaItem.objects.create(rota=self.rota,venda=venda)
        r=m.EntregaRota.objects.prefetch_related('itens__venda__cliente','itens__checklist_itens__item_venda').get(pk=self.rota.pk)
        preparar_andamento([r])
        with self.assertNumQueries(2):g.preparar_cards([r])
        self.assertEqual(len(r.pendencias_cards),16)

    def test_navegador_mobile_erro_retentativa_sem_perder_dados_e_sem_duplo_envio(self):
        from offline.browser_support import Chrome
        chrome_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not Path(chrome_path).is_file():self.skipTest('Chrome indisponível')
        html=self.client.get(reverse('estoque:entregas_dia'),{'data':str(self.ontem)}).content.decode()
        resposta=self.client.post(reverse('estoque:entregas_dia'),self.post(observacao='Cliente pediu nova tentativa')).json()
        html=re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S)
        css=(Path(settings.BASE_DIR)/'static/estoque/gestao-pendencias-entrega.css').read_text(encoding='utf-8')
        html=html.replace('</head>','<style>'+css+'</style></head>')
        script=(Path(settings.BASE_DIR)/'static/estoque/gestao-pendencias-entrega.js').read_text(encoding='utf-8')
        with TemporaryDirectory(prefix='pendencias-browser-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(chrome_path,profile).start()
            try:
                tab=chrome.tab();tab.call('Network.enable');tab.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
                frame=tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                tab.evaluate(script)
                tab.evaluate('''window.chamadas=0; window.tokens=[]; window.fetch=async(url,opts)=>{chamadas++;tokens.push(opts.body.get('operacao_pendencia'));return {ok:false,json:async()=>({realizada:false,erro:'Falha fictícia, nada gravado.'})};};
                    document.getElementById('nomeRota').value='Preservar montagem em andamento';
                    window.formGestao=document.querySelector('[data-gestao-pendencia]');
                    formGestao.closest('details').open=true;
                    formGestao.querySelector('[value="reprogramar"]').checked=true;
                    formGestao.dispatchEvent(new Event('change',{bubbles:true}));''')
                tab.evaluate("formGestao.elements.nova_data.value="+json.dumps(str(self.hoje))+";formGestao.elements.motivo.value='Cliente ausente';formGestao.elements.observacao.value='Cliente pediu nova tentativa';")
                for largura in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<500})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                tab.evaluate('formGestao.requestSubmit();formGestao.requestSubmit();')
                tab.wait("formGestao.querySelector('[data-gestao-erro]').textContent.includes('Falha fictícia')")
                self.assertEqual(tab.evaluate('chamadas'),1)
                self.assertEqual(tab.evaluate('formGestao.elements.observacao.value'),'Cliente pediu nova tentativa')
                tab.evaluate('window.respostaGestao='+json.dumps(resposta)+';window.fetch=async(url,opts)=>{chamadas++;tokens.push(opts.body.get("operacao_pendencia"));return {ok:true,json:async()=>respostaGestao};};')
                tab.evaluate('formGestao.requestSubmit();')
                tab.wait("document.querySelector('[data-gestao-feedback]').textContent.includes('reprogramada')")
                self.assertEqual(tab.evaluate('chamadas'),2)
                self.assertEqual(tab.evaluate('new Set(tokens).size'),1)
                self.assertEqual(tab.evaluate('document.getElementById("nomeRota").value'),'Preservar montagem em andamento')
                self.assertTrue(tab.evaluate("document.querySelector('[data-gestao-rota]').textContent.includes('Reprogramada para')"))
            finally:chrome.stop()

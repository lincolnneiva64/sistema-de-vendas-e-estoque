"""Somente PostgreSQL descartável; decisões reais nunca são modificadas."""
import importlib,json
from uuid import uuid4
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import connection,transaction,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase,TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from .tests_associacoes_comerciais import Base
from .models import Cliente,Produto,Venda,ItemVenda,PreferenciaComercialCliente as P,EventoPreferenciaComercial as E
from .services import preferencias_comerciais as svc,recomendacoes_clientes as motor


@override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class PreferenciasTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.cli=Cliente.objects.create(nome='Cliente isolado')
        self.cli.segmentos_comerciais.add(self.bar)
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'principal'})
        self.url=reverse('estoque:preferencias_comerciais',args=[self.cli.pk])

    def decisao(self,produtos=None,**kw):
        ids=produtos or [self.p1.pk];vs,_=svc.fotografia(self.cli.pk)
        d=dict(usuario=self.user,produtos=ids,versoes={str(pk):vs.get(str(pk),0) for pk in ids},
               acao='nao_oferecer',solicitacao=str(uuid4()),contexto='venda')
        d.update(kw);return svc.salvar(self.cli.pk,**d)

    def oportunidades(self,cli=None,**kw):
        return motor.oportunidades_produtos_cliente((cli or self.cli).pk,completo=True,**kw)['sugestoes']

    def test_prazos_expiracao_exata_sem_escrita_ou_tarefa(self):
        agora=timezone.now()
        for dias in svc.PRAZOS:
            with self.subTest(dias=dias),patch.object(svc.timezone,'now',return_value=agora):
                self.decisao(acao='suspender',dias=dias)
                p=P.objects.get(cliente=self.cli,produto=self.p1)
                self.assertEqual(p.expira_em,agora+timedelta(days=dias))
                self.assertIn(self.p1.pk,svc.fotografia(self.cli.pk,p.expira_em-timedelta(microseconds=1))[1])
                self.assertNotIn(self.p1.pk,svc.fotografia(self.cli.pk,p.expira_em)[1])
                self.assertEqual(P.objects.get(pk=p.pk).estado,'suspenso')
        self.assertEqual(E.objects.count(),4)

    def test_indeterminado_reativacao_e_isolamento_entre_clientes_modulos(self):
        outro=Cliente.objects.create(nome='Outro');outro.segmentos_comerciais.add(self.bar)
        self.decisao(motivo='Pedido explícito',origem_decisao='cliente')
        for contexto in ('venda','pedido'):
            for condicao in ('vista','prazo'):
                self.assertNotIn(self.p1.pk,{s['produto_id'] for s in self.oportunidades(contexto=contexto,condicao=condicao)})
                self.assertIn(self.p1.pk,{s['produto_id'] for s in self.oportunidades(outro,contexto=contexto,condicao=condicao)})
        self.decisao(acao='reativar',contexto='pedido')
        self.assertIn(self.p1.pk,{s['produto_id'] for s in self.oportunidades()})
        self.assertEqual(list(E.objects.values_list('acao',flat=True)),['nao_oferecer','reativar'])
        self.assertEqual(E.objects.first().autor,self.user.username)

    def test_reativar_nao_fura_mascara_nem_altera_habituais_ou_associacoes(self):
        before=motor.associacoes.estado(self.bar.pk)
        v=Venda.objects.create(cliente=self.cli,data_venda=timezone.localdate(),tipo_pagamento='Pix',total=8)
        ItemVenda.objects.create(venda=v,produto=self.p1,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
        self.decisao();self.assertIn(self.p1.pk,{s['produto_id'] for s in motor.recomendar_produtos_cliente(self.cli.pk)})
        self.decisao(acao='reativar')
        self.assertNotIn(self.p1.pk,{s['produto_id'] for s in self.oportunidades()})
        self.assertEqual(motor.associacoes.estado(self.bar.pk),before)
        self.assertEqual(Produto.objects.get(pk=self.p1.pk).quantidade,10)

    def test_reenvio_idempotente_conflito_e_nao_reaplica_decisao_antiga(self):
        uid=str(uuid4());self.decisao(solicitacao=uid)
        self.assertTrue(self.decisao(solicitacao=uid,versoes={str(self.p1.pk):0})['reenvio'])
        self.assertEqual(E.objects.count(),1);self.assertEqual(P.objects.get().versao,1)
        with self.assertRaises(ValidationError):self.decisao(versoes={str(self.p1.pk):0})
        with self.assertRaises(ValidationError):self.decisao(solicitacao=uid,motivo='Outra ação')
        self.decisao(acao='reativar')
        r=self.decisao(solicitacao=uid,versoes={str(self.p1.pk):0})
        self.assertNotIn(self.p1.pk,r['bloqueados']);self.assertEqual(E.objects.count(),2)

    def test_falha_da_auditoria_reverte_estado(self):
        with patch.object(E.objects,'bulk_create',side_effect=RuntimeError('falha isolada')):
            with self.assertRaises(RuntimeError):self.decisao()
        self.assertFalse(P.objects.exists());self.assertFalse(E.objects.exists())

    def test_familia_lote_sem_produtos_futuros_e_sem_reduzir_restricao(self):
        a=Produto.objects.create(pk=132,nome='Sacola A',categoria=self.desc.nome,unidade_compra='UN',quantidade=10,preco_vista=8,preco_prazo=9)
        b=Produto.objects.create(pk=133,nome='Sacola B',categoria=self.desc.nome,unidade_compra='UN',quantidade=10,preco_vista=8,preco_prazo=9)
        self.decisao(produtos=[a.pk]);prev=svc.previa_familia(self.cli.pk,'sacolas')
        uid=str(uuid4());versoes={str(p['id']):p['versao'] for p in prev['produtos']}
        dados=dict(produtos=[a.pk,b.pk],acao='suspender',dias=15,familia={'chave':'sacolas','token':prev['token']},solicitacao=uid,versoes=versoes)
        r=self.decisao(**dados)
        self.assertEqual(r['preservados'],[a.pk]);self.assertEqual(r['aplicados'],[b.pk])
        self.assertEqual(P.objects.get(produto=a).estado,'nao_oferecer')
        repetido=self.decisao(**dados)
        self.assertTrue(repetido['reenvio']);self.assertEqual(repetido['preservados'],[a.pk]);self.assertEqual(P.objects.get(produto=b).versao,1)
        futuro=Produto.objects.create(pk=134,nome='Futura',categoria=self.desc.nome,unidade_compra='UN',quantidade=10,preco_vista=8,preco_prazo=9)
        self.assertIn(futuro.pk,{s['produto_id'] for s in self.oportunidades()})
        with self.assertRaises(ValidationError):self.decisao(produtos=[b.pk],familia={'chave':'sacolas','token':prev['token']})
        with self.assertRaises(ValidationError):svc.previa_familia(self.cli.pk,'revisar')

    def test_uma_leitura_agrupada_e_zero_quando_desativado(self):
        with CaptureQueriesContext(connection) as q:self.oportunidades()
        self.decisao(produtos=[self.p1.pk,self.p2.pk,self.p3.pk])
        with CaptureQueriesContext(connection) as depois:self.oportunidades()
        # O perfil físico não é consultado quando não há candidatos; não há N+1.
        self.assertLessEqual(len(depois),len(q))
        with self.assertNumQueries(1):svc.fotografia(self.cli.pk)
        with override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=False),self.assertNumQueries(0):
            self.assertEqual(svc.fotografia(self.cli.pk),({},set()))

    def test_consulta_paginada_com_pesquisa_sem_n_mais_um(self):
        produtos=Produto.objects.bulk_create([Produto(nome=f'Consulta {n:02}',unidade_compra='UN',preco_vista=8,preco_prazo=9) for n in range(25)])
        self.decisao(produtos=[p.pk for p in produtos])
        with self.assertNumQueries(2):r=svc.listar(self.cli.pk,pagina=2)
        self.assertEqual((r['total'],len(r['produtos'])),(25,5))
        self.assertEqual(svc.listar(self.cli.pk,busca='Consulta 24')['total'],1)

    def test_api_permissoes_csrf_e_validacoes(self):
        payload=dict(produtos=[self.p1.pk],versoes={str(self.p1.pk):0},acao='suspender',dias=30,
                     solicitacao=str(uuid4()),contexto='venda')
        # O middleware global redireciona anônimos antes de alcançar a API.
        anon=Client();self.assertEqual(anon.get(self.url).status_code,302)
        sem=get_user_model().objects.create_user('sem-permissao')
        self.client.force_login(sem);self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.client.post(self.url,data=json.dumps(payload),content_type='application/json').status_code,403)
        self.client.force_login(self.user)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url,data=json.dumps(payload),content_type='application/json').status_code,403)
        self.assertEqual(self.client.post(self.url,data=json.dumps(payload),content_type='application/json').status_code,200)
        self.assertEqual(self.client.get(self.url).json()['total'],1)
        self.assertIn('no-store',self.client.get(self.url)['Cache-Control'])
        payload.update(solicitacao=str(uuid4()),dias=5)
        self.assertEqual(self.client.post(self.url,data=json.dumps(payload),content_type='application/json').status_code,400)
        payload['dias']=30
        self.assertEqual(self.client.post(self.url,data=json.dumps(payload),content_type='application/json').status_code,409)
        self.assertEqual(E.objects.count(),1)


@override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ConcorrenciaPreferenciasTests(Base,TransactionTestCase):
    def test_duas_solicitacoes_concorrentes_nao_sobrescrevem_decisao(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        cli=Cliente.objects.create(nome='Concorrência isolada');barreira=Barrier(2)
        def executar():
            try:
                user=get_user_model().objects.get(pk=self.user.pk);barreira.wait(timeout=10)
                svc.salvar(cli.pk,usuario=user,produtos=[self.p1.pk],versoes={str(self.p1.pk):0},
                           acao='nao_oferecer',solicitacao=str(uuid4()),contexto='venda')
                return 'salvo'
            except ValidationError:return 'conflito'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futuros=[pool.submit(executar) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=20) for f in futuros),['conflito','salvo'])
        self.assertEqual(P.objects.get().versao,1);self.assertEqual(E.objects.count(),1)


class MigrationPreferenciasTests(TransactionTestCase):
    def test_aditiva_reversao_fk_codigo_antigo_auditoria_e_metadados(self):
        assert connection.settings_dict['USER']=='inventario_fixture'
        from django.db.migrations.recorder import MigrationRecorder
        MigrationRecorder(connection).ensure_schema()
        with connection.schema_editor() as editor:editor.delete_model(E);editor.delete_model(P)
        for model in ('preferenciacomercialcliente','eventopreferenciacomercial'):
            ContentType.objects.filter(app_label='estoque',model=model).delete()
        perms=set(Permission.objects.values_list('pk','codename','name','content_type_id'))
        Produto.objects.create(nome='Cadastro preservado',unidade_compra='UN',preco_vista=8,preco_prazo=9,quantidade=19)
        produtos_antes=list(Produto.objects.order_by('pk').values())
        ex=MigrationExecutor(connection)
        targets=[('estoque','0141_associacoes_comerciais') if t[0]=='estoque' else t for t in ex.loader.graph.leaf_nodes()]
        old=ex.loader.project_state(targets)
        mig=importlib.import_module('estoque.migrations.0142_preferencias_comerciais').Migration('0142_preferencias_comerciais','estoque')
        # O runner monta o schema diretamente. Registrar só neste cluster descartável
        # as dependências existentes para exercitar o comando estrito de implantação.
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from pathlib import Path
        import hashlib,io
        aplicadas=set(MigrationRecorder(connection).applied_migrations())
        MigrationRecorder.Migration.objects.bulk_create([MigrationRecorder.Migration(app=a,name=n) for a,n in ex.loader.disk_migrations if (a,n)!=('estoque','0142_preferencias_comerciais') and (a,n) not in aplicadas])
        saida=io.StringIO();call_command('aplicar_preferencias_comerciais',stdout=saida)
        self.assertIn('somente leitura',saida.getvalue());self.assertNotIn(P._meta.db_table,connection.introspection.table_names())
        with self.assertRaises(CommandError):call_command('aplicar_preferencias_comerciais',aplicar=True,sha256='incorreto',stdout=io.StringIO())
        digest=hashlib.sha256(Path(importlib.import_module(mig.__module__).__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
        call_command('aplicar_preferencias_comerciais',aplicar=True,sha256=digest,stdout=io.StringIO())
        self.assertFalse(P.objects.exists());self.assertFalse(E.objects.exists())
        self.assertEqual(list(Produto.objects.order_by('pk').values()),produtos_antes)
        with connection.cursor() as c:
            c.execute("SELECT t.relname,a.attname,c.confdeltype,c.convalidated FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=c.conkey[1] WHERE c.contype='f' AND t.relname IN ('estoque_preferenciacomercialcliente','estoque_eventopreferenciacomercial')")
            fks=c.fetchall()
        self.assertEqual(len(fks),7)
        for tabela,coluna,acao,validada in fks:
            self.assertTrue(validada)
            self.assertEqual(acao,'c' if tabela==P._meta.db_table and coluna in ('cliente_id','produto_id') else 'n')
        self.assertTrue(perms.issubset(set(Permission.objects.values_list('pk','codename','name','content_type_id'))))
        self.assertEqual(Permission.objects.count(),len(perms)+6)
        with override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True),transaction.atomic():
            user=get_user_model().objects.create_superuser('autor-auditoria')
            cli=Cliente.objects.create(nome='Legítimo');p=Produto.objects.create(nome='Produto isolado',unidade_compra='UN',preco_vista=8,preco_prazo=9)
            svc.salvar(cli.pk,usuario=user,produtos=[p.pk],versoes={str(p.pk):0},acao='nao_oferecer',solicitacao=str(uuid4()),contexto='pedido')
            for sql in ('UPDATE estoque_eventopreferenciacomercial SET motivo=\'alterado\'','DELETE FROM estoque_eventopreferenciacomercial'):
                with self.assertRaises(DatabaseError),transaction.atomic():
                    with connection.cursor() as c:c.execute(sql)
            with self.assertRaisesRegex(RuntimeError,'Reversão bloqueada'):
                ex.unapply_migration(old.clone(),mig)
            OldCliente=old.apps.get_model('estoque','Cliente')
            OldCliente.objects.get(pk=cli.pk).delete()
            self.assertFalse(P.objects.exists());e=E.objects.get();self.assertIsNone(e.cliente_id)
            self.assertEqual(e.cliente_referencia,cli.pk);self.assertEqual(e.autor,user.username)
            old.apps.get_model('estoque','Produto').objects.get(pk=p.pk).delete()
            old.apps.get_model('auth','User').objects.get(pk=user.pk).delete()
            e.refresh_from_db();self.assertIsNone(e.produto_id);self.assertIsNone(e.usuario_id)
            self.assertEqual((e.produto_referencia,e.autor),(p.pk,user.username))
            with self.assertRaisesRegex(RuntimeError,'Reversão bloqueada'):ex.unapply_migration(old.clone(),mig)
            transaction.set_rollback(True)
        ex.unapply_migration(old.clone(),mig)
        ex.apply_migration(old.clone(),mig)

    def test_comando_recusa_outras_migrations_e_reversao(self):
        from unittest.mock import MagicMock
        from types import SimpleNamespace
        from django.core.management.base import CommandError
        from .management.commands.aplicar_preferencias_comerciais import Command
        executor=MagicMock()
        for nome,reversa in [('0143_nao_autorizada',False),('0142_preferencias_comerciais',True)]:
            executor.migration_plan.return_value=[(SimpleNamespace(app_label='estoque',name=nome),reversa)]
            with self.assertRaises(CommandError):Command().plano(executor)

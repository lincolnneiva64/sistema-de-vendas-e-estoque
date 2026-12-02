"""Publication preparation only: real DDL on the disposable PostgreSQL runner."""
from copy import deepcopy
from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction, migrations
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from estoque.models import Produto
from inventario.management.commands.publicar_cancelamento import Command
from inventario.publicacao_estoque_fisico import FISICO, validar_definicao

PREVIOUS=('estoque','0138_cliente_condicoes_habituais')
PUBLICADA='d00d2d4166ae53805dd5bcfcdc91638f6a213608'


class GateFisicoTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.settings_dict['HOST'],'127.0.0.1')
        self.assertEqual(connection.settings_dict['NAME'],'test_inventario_disposable')
        MigrationExecutor(connection).migrate([PREVIOUS])
        self.addCleanup(self.restore)

    def restore(self):
        executor=MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def gate(self,*args):
        log=StringIO()
        call_command('publicar_cancelamento',*args,stdout=log)
        return log.getvalue()

    def aplicado(self):
        return MigrationRecorder(connection).migration_qs.filter(app=FISICO[0],name=FISICO[1]).exists()

    def test_plano_somente_leitura_e_execucao_exige_opcao_explicita(self):
        with CaptureQueriesContext(connection) as queries:
            self.assertIn('APLICAR estoque.0139',self.gate('--plan'))
        self.assertFalse(self.aplicado())
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('ALTER ','CREATE ','INSERT ','UPDATE ','DELETE ','DROP ')) for q in queries))
        with self.assertRaisesMessage(CommandError,'autorização específica'):
            self.gate()
        self.assertFalse(self.aplicado())

    def test_aplicar_0139_preserva_dados_e_nao_ativa_produtos(self):
        p=Produto.objects.create(nome='Fictício',quantidade=7,unidade_compra='FD',preco_compra=10,preco_vista=15,preco_prazo=16)
        antes=list(Produto.objects.values().order_by('pk'))
        self.gate('--aplicar-estoque-fisico')
        self.assertTrue(self.aplicado())
        self.assertEqual(antes,list(Produto.objects.values().order_by('pk')))
        with connection.cursor() as c:
            for table in ('estoque_estoquefisicoindivisivel','estoque_eventoestoquefisico'):
                c.execute('SELECT count(*) FROM '+table)
                self.assertEqual(c.fetchone()[0],0)
        p.refresh_from_db(); self.assertEqual(p.quantidade,7)
        with CaptureQueriesContext(connection) as queries:
            self.assertIn('Nenhuma pendência',self.gate())
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('ALTER ','CREATE ','INSERT ','UPDATE ','DELETE ','DROP ')) for q in queries))

    def test_definicoes_adulteradas_nao_sao_autorizadas(self):
        loader=MigrationExecutor(connection).loader
        original=loader.disk_migrations[FISICO]
        cases=[('atomic',False),('dependencies',[('estoque','0137_lista_coleta_mobile')]),
               ('run_before',[('estoque','0138_cliente_condicoes_habituais')]),
               ('operations',original.operations+[migrations.RunSQL('SELECT 1')])]
        altered=deepcopy(original.operations)
        altered[0].fields[1]=('unidade',__import__('django.db.models',fromlist=['CharField']).CharField(max_length=21))
        cases.append(('operations',altered))
        altered=deepcopy(original.operations)
        altered[-1].sql+='\nSELECT 1;'
        cases.append(('operations',altered))
        for attribute,value in cases:
            with self.subTest(attribute=attribute),patch.object(original,attribute,value):
                with self.assertRaises(CommandError): validar_definicao(loader)
        self.assertFalse(self.aplicado())

    def test_dependencia_nao_e_autorizada_por_arrasto(self):
        recorder=MigrationRecorder(connection)
        recorder.record_unapplied(*PREVIOUS)
        try:
            with self.assertRaisesMessage(CommandError,'migrations inesperadas'):
                self.gate('--aplicar-estoque-fisico')
            self.assertFalse(self.aplicado())
        finally:
            recorder.record_applied(*PREVIOUS)

    def test_outra_migration_pendente_bloqueia_sem_escrita(self):
        executor=MigrationExecutor(connection)
        injected=migrations.Migration('9999_nao_autorizada','estoque')
        injected.dependencies=[FISICO]
        executor.loader.graph.add_node(('estoque',injected.name),injected)
        executor.loader.graph.add_dependency(injected,('estoque',injected.name),FISICO)
        executor.loader.disk_migrations[('estoque',injected.name)]=injected
        with self.assertRaisesMessage(CommandError,'migrations inesperadas'):
            Command().checked_plan(executor)
        self.assertFalse(self.aplicado())

    def test_falha_pos_ddl_reverte_migration_inteira(self):
        with patch.object(Command,'verify_schema',side_effect=CommandError('Falha de verificação simulada')):
            with self.assertRaisesMessage(CommandError,'simulada'):
                self.gate('--aplicar-estoque-fisico')
        self.assertFalse(self.aplicado())
        with connection.cursor() as c:
            c.execute("SELECT to_regclass('estoque_estoquefisicoindivisivel')")
            self.assertIsNone(c.fetchone()[0])

    def test_schema_e_gatilhos_adulterados_bloqueiam_o_gate(self):
        self.gate('--aplicar-estoque-fisico')
        commands=[
            'ALTER TABLE estoque_eventoestoquefisico DISABLE TRIGGER estoque_fisico_evento_imutavel',
            'ALTER TABLE estoque_produto DISABLE TRIGGER estoque_fisico_produto_protegido',
            'ALTER TABLE estoque_estoquefisicoindivisivel DISABLE TRIGGER estoque_fisico_saldo_protegido',
            'ALTER TABLE estoque_eventoestoquefisico DROP CONSTRAINT fisico_evento_versao_unica',
            'ALTER TABLE estoque_estoquefisicoindivisivel ALTER COLUMN saldo TYPE numeric(20,0)',
            'ALTER TABLE estoque_eventoestoquefisico ADD COLUMN extra integer',
            'CREATE TRIGGER indevido BEFORE INSERT ON estoque_eventoestoquefisico FOR EACH ROW EXECUTE FUNCTION estoque_fisico_imutavel_fn()',
            "CREATE OR REPLACE FUNCTION estoque_fisico_produto_fn() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$",
        ]
        for sql in commands:
            with self.subTest(sql=sql),transaction.atomic():
                with connection.cursor() as c:c.execute(sql)
                with self.assertRaises(CommandError):self.gate('--plan')
                transaction.set_rollback(True)
        self.assertIn('Nenhuma pendência',self.gate('--plan'))


class CompatibilidadeFisicaTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import io,subprocess,tarfile,tempfile
        from pathlib import Path
        cls.temporary=tempfile.TemporaryDirectory(prefix='compatibilidade-fisica-publicada-')
        cls.root=Path(cls.temporary.name)
        archive=subprocess.check_output(['git','archive',PUBLICADA])
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(cls.root,filter='data')
        if (cls.root/'.env').exists():raise RuntimeError('Exportação contém credenciais!')
        cls.script=cls.root/'probe_fisico.py'
        cls.script.write_text(Path(__file__).with_name('compatibilidade_estoque_fisico_probe.py').read_text(encoding='utf-8'),encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()
        super().tearDownClass()

    def legado(self,blocked=None):
        import os,subprocess,sys,json
        self.assertEqual(connection.settings_dict['HOST'],'127.0.0.1')
        self.assertEqual(connection.settings_dict['NAME'],'test_inventario_disposable')
        config={k:connection.settings_dict[k] for k in ('ENGINE','NAME','USER','HOST','PORT')}
        with connection.cursor() as c:
            c.execute("SELECT current_setting('data_directory')")
            directory=c.fetchone()[0]
        env={**os.environ,'FISICO_COMPAT_DATABASE':json.dumps(config),'FISICO_COMPAT_DIRECTORY':directory}
        if blocked:env['FISICO_COMPAT_BLOCK_ID']=str(blocked)
        result=subprocess.run([sys.executable,'-B',str(self.script)],cwd=self.root,env=env,
            capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        return json.loads(next(l.split('=',1)[1] for l in result.stdout.splitlines() if l.startswith('RESULTADO_COMPAT=')))

    def test_aplicacao_publicada_antes_depois_migration_vazia_e_limite_gate_antigo(self):
        MigrationExecutor(connection).migrate([PREVIOUS])
        try:
            antes=self.legado()
            call_command('publicar_cancelamento','--aplicar-estoque-fisico',stdout=StringIO())
            depois=self.legado()
            self.assertEqual(antes.pop('gate'),'aceita')
            self.assertIn('migrations aplicadas ausentes',depois.pop('gate'))
            self.assertEqual(antes,depois)
            self.assertEqual(depois['saldo'],'5.000')
            self.assertEqual(depois['total_venda'],'15.00')
            from estoque.models import EstoqueFisicoIndivisivel,EventoEstoqueFisico
            self.assertFalse(EstoqueFisicoIndivisivel.objects.exists())
            self.assertFalse(EventoEstoqueFisico.objects.exists())
        finally:
            executor=MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())

    def test_contingencia_apos_ativacao_recusa_legado_e_preserva_outros_produtos(self):
        from django.test import override_settings
        from django.contrib.auth import get_user_model
        from django.db import DatabaseError
        from decimal import Decimal
        from estoque.services import estoque_fisico as f
        from estoque.models import EstoqueFisicoIndivisivel,EventoEstoqueFisico
        user=get_user_model().objects.create_superuser('contingencia-ficticia','','teste')
        p=Produto.objects.create(nome='Somente teste 1KG',unidade_compra='FD',unidade_venda_2='KG',
            vende_fracionado=True,fator_conversao=30,quantidade=0,preco_compra=10,preco_vista=15,preco_prazo=16)
        with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True):
            f.autorizar(p.pk,user,'Pacotes de 1 KG fictícios para ensaio de contingência.')
            f.escrever(p.pk,saldo=2,evidencia={'teste':'contingencia'})
        eventos=EventoEstoqueFisico.objects.filter(controle_id=p.pk).count()
        self.assertEqual(self.legado(p.pk),{'escritor_antigo':'recusado_pelo_banco'})
        with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=False):
            with self.assertRaises(DatabaseError):
                MigrationExecutor(connection).migrate([PREVIOUS])
        p.refresh_from_db();self.assertEqual(p.quantidade,Decimal('.067'))
        self.assertEqual(EstoqueFisicoIndivisivel.objects.get(pk=p.pk).saldo,2)
        self.assertEqual(EventoEstoqueFisico.objects.filter(controle_id=p.pk).count(),eventos)
        self.assertEqual(self.legado()['saldo'],'5.000')
        with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True):
            f.escrever(p.pk,quantidade=1,unidade='KG',sinal=-1)
        self.assertEqual(EstoqueFisicoIndivisivel.objects.get(pk=p.pk).saldo,1)

    def test_sincronizador_absoluto_firebird_nao_sobrescreve_produto_ativado(self):
        import ast
        from pathlib import Path
        from decimal import Decimal
        from django.test import override_settings
        from django.contrib.auth import get_user_model
        from estoque.services import estoque_fisico as f
        from estoque.models import EstoqueFisicoIndivisivel,EventoEstoqueFisico
        # Execute the actual writer body, without importing/running extraction,
        # connecting to Firebird or evaluating any operational configuration.
        source=ast.parse((Path(__file__).resolve().parents[1]/'atualizar_estoque_firebird.py').read_text(encoding='utf-8'))
        node=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='aplicar')
        namespace={'Produto':Produto,'transaction':transaction}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'writer_firebird_isolado','exec'),namespace)
        user=get_user_model().objects.create_superuser('writer-ficticio','','teste')
        p=Produto.objects.create(nome='Somente teste',codigo_legado='FICTICIO',unidade_compra='FD',
            unidade_venda_2='KG',vende_fracionado=True,fator_conversao=30,quantidade=0,
            preco_compra=10,preco_vista=15,preco_prazo=16)
        with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True):
            f.autorizar(p.pk,user,'Pacotes fechados fictícios.')
            f.escrever(p.pk,saldo=2,evidencia={'teste':'writer'})
            eventos=EventoEstoqueFisico.objects.count()
            with self.assertRaises(ValueError):
                namespace['aplicar']({'bloqueados':[], 'alterados':[{'produto':p,'quantidade_firebird':Decimal(0)}]})
        p.refresh_from_db();self.assertEqual(p.quantidade,Decimal('.067'))
        self.assertEqual(EstoqueFisicoIndivisivel.objects.get(pk=p.pk).saldo,2)
        self.assertEqual(EventoEstoqueFisico.objects.count(),eventos)

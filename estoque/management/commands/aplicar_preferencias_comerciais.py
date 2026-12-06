"""Aplicação restrita da 0142; nunca habilita o recurso ou concede acesso."""
import hashlib,inspect
from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from django.db.migrations.executor import MigrationExecutor
from locacoes.management.commands.publicar_recolhimento import LOCK

TARGET=('estoque','0142_preferencias_comerciais')


class Command(BaseCommand):
    help='Confere a 0142 por leitura; aplicar exige autorização específica, --aplicar e SHA-256 revisado.'
    requires_system_checks=[]

    def add_arguments(self,parser):
        parser.add_argument('--aplicar',action='store_true')
        parser.add_argument('--sha256',default='')

    def plano(self,executor):
        executor.loader.check_consistent_history(connection)
        if executor.loader.detect_conflicts():raise CommandError('Há conflitos no grafo de migrations.')
        plano=executor.migration_plan(executor.loader.graph.leaf_nodes())
        if [(m.app_label,m.name,reversa) for m,reversa in plano] not in ([],[(*TARGET,False)]):
            raise CommandError('Somente a migration 0142 é permitida; existem outras pendências ou dependências não aplicadas.')
        if TARGET not in executor.loader.disk_migrations:raise CommandError('Migration 0142 não localizada.')
        mig=executor.loader.disk_migrations[TARGET]
        digest=hashlib.sha256(Path(inspect.getfile(mig.__class__)).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
        return plano,digest

    def handle(self,*args,**options):
        if connection.vendor!='postgresql':raise CommandError('PostgreSQL é obrigatório.')
        with transaction.atomic():
            with connection.cursor() as c:c.execute('SET TRANSACTION READ ONLY')
            plano,digest=self.plano(MigrationExecutor(connection))
        if not options['aplicar']:
            self.stdout.write(('Pendente: estoque.0142_preferencias_comerciais' if plano else 'Migration 0142 já aplicada')+'; SHA-256 '+digest+'; somente leitura.')
            return
        if options['sha256']!=digest:raise CommandError('SHA-256 não confere com a migration revisada. Nenhuma alteração aplicada.')
        with transaction.atomic():
            with connection.cursor() as c:
                c.execute("SET LOCAL lock_timeout = '5s'");c.execute("SET LOCAL statement_timeout = '60s'")
                c.execute('SELECT pg_try_advisory_xact_lock(%s)',[LOCK])
                if not c.fetchone()[0]:raise CommandError('Outra publicação está em andamento.')
            ex=MigrationExecutor(connection);plano,atual=self.plano(ex)
            if atual!=digest:raise CommandError('Arquivo da migration mudou durante a conferência.')
            if not plano:
                self.stdout.write('0142 já aplicada; nenhuma operação repetida.');return
            alvos=[('estoque','0141_associacoes_comerciais') if t[0]=='estoque' else t for t in ex.loader.graph.leaf_nodes()]
            estado=ex.loader.project_state(alvos)
            ex.apply_migration(estado,plano[0][0])  # Sem post_migrate geral ou --fake.
            with connection.cursor() as c:
                for tabela in ('estoque_preferenciacomercialcliente','estoque_eventopreferenciacomercial'):
                    c.execute('SELECT EXISTS (SELECT 1 FROM '+tabela+')')
                    if c.fetchone()[0]:raise CommandError('As novas tabelas precisam iniciar vazias.')
        self.stdout.write('0142 aplicada; tabelas vazias. Recurso não foi habilitado por este comando; nenhum acesso concedido.')

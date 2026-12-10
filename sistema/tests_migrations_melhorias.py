"""Executa somente as duas migrations autorizadas, no cluster descartável."""
from importlib import import_module

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.test import TransactionTestCase

from estoque.models import EntregaRota


class MigrationsMelhoriasTests(TransactionTestCase):
    def test_duas_migrations_preservam_registros_e_indice_valido(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        self.assertEqual(connection.settings_dict['NAME'], 'inventario_confiabilidade')
        rota = EntregaRota.objects.create(tipo='rota', observacao='Registro fictício preservado')
        antes = EntregaRota.objects.values().get(pk=rota.pk)
        escolhas = import_module('estoque.migrations.0146_entregarota_substituida').Migration
        indice = import_module('offline.migrations.0006_indice_origem_rua').Migration
        self.assertEqual(len(escolhas.operations), 1)
        self.assertEqual(len(indice.operations), 1)
        self.assertFalse(indice.atomic)
        self.assertEqual(indice.operations[0].__class__.__name__, 'AddIndexConcurrently')
        self.assertEqual(escolhas.operations[0].__class__.__name__, 'AlterField')
        loader = MigrationLoader(None)
        estado = loader.project_state([('estoque', '0145_produtodestaque'),
                                       ('offline', '0005_validate_local_sale_principal')])
        # O bootstrap por schema_editor já cria o índice do model atual.
        # Retira apenas esse índice fictício para exercitar seu DDL real.
        with connection.cursor() as cursor:
            cursor.execute('DROP INDEX offline_rua_registro_idx')
        executor = MigrationExecutor(connection)
        for chave in [('estoque', '0146_entregarota_substituida'),
                      ('offline', '0006_indice_origem_rua')]:
            estado = executor.apply_migration(estado, loader.disk_migrations[chave])
        self.assertEqual(EntregaRota.objects.values().get(pk=rota.pk), antes)
        with connection.cursor() as cursor:
            cursor.execute("SELECT indisvalid FROM pg_index WHERE indexrelid = 'offline_rua_registro_idx'::regclass")
            self.assertEqual(cursor.fetchone(), (True,))
        self.assertEqual(set(MigrationRecorder(connection).applied_migrations()), {
            ('estoque', '0146_entregarota_substituida'), ('offline', '0006_indice_origem_rua')})

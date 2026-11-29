"""Migração real em tabela exclusiva do PostgreSQL descartável; sem Neon.

Executa as classes Cliente/ClienteForm do commit de publicação registrado e as
classes atuais, trocando apenas o nome da tabela e o registro isolado dos models.
"""
import ast
import hashlib
import importlib
import io
import json
from datetime import date
from pathlib import Path

from django.db import connection, IntegrityError, transaction
from django.core import serializers
from django.db.migrations.state import ModelState, ProjectState
from django.test import TransactionTestCase
from django.test.utils import isolate_apps

from estoque import forms as forms_module, models as models_module
from estoque.models import Cliente, ContaReceber, Venda
from estoque.tests_relatorios import PostgreSQLIsoladoTests


ROOT = Path(__file__).parent
FIXTURES = ROOT / 'testdata/compatibilidade_0138'
TABLE = 'fixture_compatibilidade_0138_cliente'
NEW_FIELDS = {'acerto_mensal', 'dia_acerto_mensal', 'frequencia_compra'}


def classe_isolada(source, name, namespace, *, model=False):
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == name)
    if model:
        meta = next(n for n in node.body if isinstance(n, ast.ClassDef) and n.name == 'Meta')
        # Sem alterações em campos, validação, save() ou regras comerciais.
        meta.body += ast.parse(f"app_label='estoque'\ndb_table='{TABLE}'\nmanaged=True").body
    tree = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    scope = dict(namespace, __name__=__name__)
    exec(compile(tree, '<classe_cliente_compatibilidade>', 'exec'), scope)
    return scope[name]


class Migration0138CompatibilidadeTests(PostgreSQLIsoladoTests, TransactionTestCase):
    def setUp(self):
        self.registry = isolate_apps('estoque')
        self.registry.enable()
        manifest = json.loads((FIXTURES / 'origem.json').read_text(encoding='utf-8'))
        for entry in manifest['fontes'].values():
            content = (FIXTURES / entry['fixture']).read_text(encoding='utf-8').encode('utf-8')
            self.assertEqual(hashlib.sha256(content).hexdigest(), entry['sha256_classe'])
        self.old = classe_isolada((FIXTURES / 'Cliente_e191b28.py.txt').read_text(encoding='utf-8'),
            'Cliente', vars(models_module), model=True)
        self.old_form = classe_isolada((FIXTURES / 'ClienteForm_e191b28.py.txt').read_text(encoding='utf-8'),
            'ClienteForm', dict(vars(forms_module), Cliente=self.old))
        self.registry.disable()
        # Cada classe mantém seu registro privado, sem substituir os models do app.
        self.registry = isolate_apps('estoque')
        self.registry.enable()
        self.new = classe_isolada((ROOT / 'models.py').read_text(encoding='utf-8'),
            'Cliente', vars(models_module), model=True)
        self.new_form = classe_isolada((ROOT / 'forms.py').read_text(encoding='utf-8'),
            'ClienteForm', dict(vars(forms_module), Cliente=self.new))
        self.registry.disable()
        with connection.schema_editor() as editor:
            editor.create_model(self.old)
        self.before_state = ProjectState()
        self.before_state.add_model(ModelState.from_model(self.old))
        self.before_customer = self.old.objects.create(nome='Cadastro anterior', prazo_padrao_dias=7)
        self.old_values = list(self.old.objects.values())
        # Sentinelas financeiras só no banco descartável, antes da migration.
        real_model_client = Cliente.objects.create(nome='Sentinela financeira isolada')
        sale = Venda.objects.create(cliente=real_model_client, data_venda=date(2026, 11, 1),
            data_vencimento=date(2026, 11, 8), tipo_pagamento='A prazo', total=100)
        ContaReceber.objects.create(venda=sale, cliente=real_model_client,
            data_emissao=sale.data_venda, data_vencimento=sale.data_vencimento,
            valor_original=100, valor_em_aberto=40, status='parcial')
        self.finance_before = (list(Venda.objects.values()), list(ContaReceber.objects.values()))
        self.migration = importlib.import_module(
            'estoque.migrations.0138_cliente_condicoes_habituais').Migration('0138', 'estoque')
        with connection.schema_editor() as editor:
            self.after_state = self.migration.apply(self.before_state.clone(), editor)

    def tearDown(self):
        with connection.schema_editor() as editor:
            editor.delete_model(self.old)
        super().tearDown()

    def assert_normal(self, pk):
        c = self.new.objects.get(pk=pk)
        self.assertIs(c.acerto_mensal, False)
        self.assertIsNone(c.dia_acerto_mensal)
        self.assertEqual(c.frequencia_compra, '')

    def test_defaults_permanentes_nulabilidade_e_preservacao(self):
        with connection.cursor() as cursor:
            cursor.execute("""SELECT column_name,is_nullable,column_default
                FROM information_schema.columns WHERE table_schema='public' AND table_name=%s
                AND column_name IN ('acerto_mensal','dia_acerto_mensal','frequencia_compra')""", [TABLE])
            fields = {r[0]: r[1:] for r in cursor.fetchall()}
        self.assertEqual(fields['acerto_mensal'], ('NO', 'false'))
        self.assertEqual(fields['dia_acerto_mensal'], ('YES', None))
        self.assertEqual(fields['frequencia_compra'][0], 'NO')
        self.assertTrue(fields['frequencia_compra'][1].startswith("''::"))
        self.assertEqual(list(self.old.objects.values()), self.old_values)
        self.assert_normal(self.before_customer.pk)
        self.assertEqual((list(Venda.objects.values()), list(ContaReceber.objects.values())), self.finance_before)
        self.assertTrue(self.migration.atomic)
        with connection.schema_editor(collect_sql=True) as editor:
            self.migration.apply(self.before_state.clone(), editor)
        print('SQL 0138 coletado, sem execução adicional:\n' + '\n'.join(editor.collected_sql))

    def test_codigo_e_formulario_publicados_criam_cliente_apos_migration(self):
        self.assertFalse(NEW_FIELDS & {f.name for f in self.old._meta.fields})
        c = self.old.objects.create(nome='Criado pelo código publicado', prazo_padrao_dias=10)
        self.assert_normal(c.pk)
        form = self.old_form({'nome': 'Criado pelo formulário publicado',
            'status_credito': 'liberado', 'ativo': 'on'})
        self.assertTrue(form.is_valid(), form.errors)
        c = form.save()
        self.assert_normal(c.pk)

    def test_codigo_antigo_edita_sem_apagar_acordo_novo(self):
        c = self.new.objects.create(nome='Especial', acerto_mensal=True,
            dia_acerto_mensal=31, frequencia_compra='mensal')
        old_instance = self.old.objects.get(pk=c.pk)
        form = self.old_form({'nome': 'Especial com endereço editado', 'bairro': 'Outro bairro',
            'status_credito': 'liberado', 'ativo': 'on'}, instance=old_instance)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        old_instance.ativo = False
        old_instance.save(update_fields=['ativo', 'atualizado_em'])
        c.refresh_from_db()
        self.assertTrue(c.acerto_mensal)
        self.assertEqual((c.dia_acerto_mensal, c.frequencia_compra), (31, 'mensal'))
        self.assertEqual(c.bairro, 'Outro bairro')
        self.assertFalse(c.ativo)

    def test_codigo_novo_cria_edita_e_desativa_acordo(self):
        normal = self.new_form({'nome': 'Normal novo', 'status_credito': 'liberado', 'ativo': 'on'})
        self.assertTrue(normal.is_valid(), normal.errors)
        c = normal.save()
        self.assert_normal(c.pk)
        for day in (1, 5, 30, 31):
            form = self.new_form({'nome': c.nome, 'status_credito': 'liberado', 'ativo': 'on',
                'acerto_mensal': 'on', 'dia_acerto_mensal': day}, instance=c)
            self.assertTrue(form.is_valid(), form.errors)
            c = form.save()
            self.assertEqual(c.dia_acerto_mensal, day)
        off = self.new_form({'nome': c.nome, 'status_credito': 'liberado', 'ativo': 'on'}, instance=c)
        self.assertTrue(off.is_valid(), off.errors)
        off.save()
        self.assert_normal(c.pk)

    def test_importacoes_orm_sql_e_copy_com_colunas_explicitas(self):
        bulk = self.old(nome='Importação ORM antiga')
        self.old.objects.bulk_create([bulk])
        self.assert_normal(bulk.pk)
        c, created = self.old.objects.get_or_create(codigo_legado='compat-001', defaults={'nome': 'Legado novo'})
        self.assertTrue(created)
        self.assert_normal(c.pk)
        self.old.objects.update_or_create(codigo_legado='compat-001', defaults={'nome': 'Legado atualizado'})
        self.assert_normal(c.pk)
        # Reproduz importadores que enviam somente as colunas antigas, sem default Python.
        fields = [f for f in self.old._meta.concrete_fields if not f.primary_key]
        columns = ','.join(connection.ops.quote_name(f.column) for f in fields)
        values = ','.join(['%s'] * len(fields))
        old = self.old(nome='Importação SQL antiga')
        data = [f.get_db_prep_save(f.pre_save(old, add=True), connection) for f in fields]
        with connection.cursor() as cursor:
            cursor.execute(f'INSERT INTO "{TABLE}" ({columns}) VALUES ({values}) RETURNING id', data)
            self.assert_normal(cursor.fetchone()[0])
            buffer = io.StringIO()
            cursor.copy_expert(f'COPY (SELECT {columns} FROM "{TABLE}" WHERE id={bulk.pk}) TO STDOUT', buffer)
            buffer.seek(0)
            cursor.copy_expert(f'COPY "{TABLE}" ({columns}) FROM STDIN', buffer)
        self.assertEqual(self.new.objects.filter(acerto_mensal=False, dia_acerto_mensal__isnull=True,
            frequencia_compra='').count(), self.new.objects.count())
        # Fixtures JSON antigas passam pelo mesmo desserializador usado por loaddata.
        payload = json.loads(serializers.serialize('json', [self.before_customer]))
        payload[0]['pk'] = None
        imported = next(serializers.deserialize('json', json.dumps(payload)))
        imported.save()
        imported_customer = Cliente.objects.get(pk=imported.object.pk)
        self.assertFalse(imported_customer.acerto_mensal)
        self.assertIsNone(imported_customer.dia_acerto_mensal)
        self.assertEqual(imported_customer.frequencia_compra, '')

    def test_integridade_sql_e_opcionais_no_formulario(self):
        for changes in [dict(acerto_mensal=True, dia_acerto_mensal=None),
                        dict(acerto_mensal=True, dia_acerto_mensal=0),
                        dict(acerto_mensal=True, dia_acerto_mensal=32),
                        dict(acerto_mensal=False, dia_acerto_mensal=5),
                        dict(acerto_mensal=None), dict(frequencia_compra=None)]:
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                self.new.objects.filter(pk=self.before_customer.pk).update(**changes)
        for day in ('', '0', '32', '1.5'):
            form = self.new_form({'nome': 'Inválido', 'status_credito': 'liberado',
                'acerto_mensal': 'on', 'dia_acerto_mensal': day})
            self.assertFalse(form.is_valid(), day)
            self.assertIn('dia_acerto_mensal', form.errors)
        self.assert_normal(self.before_customer.pk)

    def test_reversao_preserva_campos_antigos_mas_remove_acordos(self):
        c = self.new.objects.create(nome='Acordo que seria removido na reversão',
            acerto_mensal=True, dia_acerto_mensal=31, frequencia_compra='mensal')
        before = list(self.old.objects.order_by('pk').values())
        with connection.schema_editor() as editor:
            self.migration.unapply(self.before_state.clone(), editor)
        self.assertEqual(list(self.old.objects.order_by('pk').values()), before)
        self.assertTrue(self.old.objects.filter(pk=c.pk).exists())
        with connection.cursor() as cursor:
            names = {col.name for col in connection.introspection.get_table_description(cursor, TABLE)}
        self.assertFalse(NEW_FIELDS & names)
        self.old.objects.create(nome='Código antigo após reversão')
        self.assertEqual((list(Venda.objects.values()), list(ContaReceber.objects.values())), self.finance_before)

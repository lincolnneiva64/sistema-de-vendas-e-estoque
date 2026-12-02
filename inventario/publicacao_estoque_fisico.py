"""Narrow validation of the reviewed 0139 definition and its PostgreSQL schema."""
import hashlib
import re
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection, migrations, models
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.writer import MigrationWriter

FISICO = ('estoque', '0139_estoque_fisico_indivisivel')
# Reviewed serialized operations, including forward/reverse SQL. Never compute
# the expected hash from the candidate under validation.
DIGEST = 'e4eedf087e5e7f274d5d4a41a3c335e526ef8c0ccc4e390d829a383361f1ffff'


def validar_definicao(loader):
    m = loader.disk_migrations.get(FISICO)
    if (m is None or m.atomic is not True or m.initial is not None or m.replaces
            or m.run_before or m.dependencies != [('estoque', '0138_cliente_condicoes_habituais'),
                migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
            or any(op.elidable for op in m.operations)
            or hashlib.sha256(MigrationWriter.serialize(m.operations)[0].encode()).hexdigest() != DIGEST):
        raise CommandError('Publicação recusada: estoque.0139 diverge da definição revisada.')
    return m


def verificar_schema(cursor):
    loader = MigrationExecutor(connection).loader
    m = validar_definicao(loader)
    state = loader.project_state([FISICO])
    for name in ('EstoqueFisicoIndivisivel', 'EventoEstoqueFisico'):
        model = state.apps.get_model('estoque', name)
        table = model._meta.db_table
        cursor.execute('''SELECT a.attname, format_type(a.atttypid,a.atttypmod), a.attnotnull,
                pg_get_expr(d.adbin,d.adrelid)
            FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
            WHERE a.attrelid=to_regclass(%s) AND a.attnum>0 AND NOT a.attisdropped''', [table])
        actual = {n:(t,required,default) for n,t,required,default in cursor.fetchall()}
        expected = {f.column:(f.db_type(connection).replace('varchar(', 'character varying(').replace(', ', ','),
                              not f.null, None) for f in model._meta.local_fields}
        if actual != expected:
            raise CommandError(f'Publicação recusada: colunas/default de estoque.0139 incompatíveis: {table}.')
        constraints = connection.introspection.get_constraints(cursor, table)
        for field in model._meta.local_fields:
            if field.primary_key and not any(c['primary_key'] and c['columns']==[field.column] for c in constraints.values()):
                raise CommandError('Publicação recusada: chave de estoque.0139 ausente.')
            if field.is_relation:
                target=(field.remote_field.model._meta.db_table,field.target_field.column)
                if not any(c['columns']==[field.column] and c['foreign_key']==target for c in constraints.values()):
                    raise CommandError('Publicação recusada: FK de estoque.0139 ausente.')
            if field.get_internal_type() in ('PositiveIntegerField','PositiveBigIntegerField'):
                cursor.execute('''SELECT pg_get_constraintdef(oid) FROM pg_constraint
                    WHERE conrelid=to_regclass(%s) AND contype='c' ''',[table])
                checks={re.sub(r'[\s"()]','',row[0]).lower() for row in cursor.fetchall()}
                if f'check{field.column}>=0' not in checks:
                    raise CommandError('Publicação recusada: proteção de quantidade física negativa ausente.')
        for constraint in model._meta.constraints:
            c=constraints.get(constraint.name)
            columns=[model._meta.get_field(f).column for f in constraint.fields]
            if not isinstance(constraint,models.UniqueConstraint) or not c or not c['unique'] or c['columns']!=columns:
                raise CommandError('Publicação recusada: unicidade de estoque.0139 ausente.')
    sql=m.operations[-1].sql
    bodies=dict(re.findall(r'CREATE FUNCTION public\.(\w+)\(\) RETURNS trigger\s+LANGUAGE plpgsql AS \$\$(.*?)\$\$;',sql,re.S))
    expected_triggers={
        'estoque_fisico_evento_imutavel':('estoque_eventoestoquefisico','estoque_fisico_imutavel_fn',27),
        'estoque_fisico_saldo_protegido':('estoque_estoquefisicoindivisivel','estoque_fisico_saldo_fn',27),
        'estoque_fisico_produto_protegido':('estoque_produto','estoque_fisico_produto_fn',19),
    }
    for trigger,(table,function,kind) in expected_triggers.items():
        if table!='estoque_produto':
            cursor.execute('SELECT tgname FROM pg_trigger WHERE tgrelid=to_regclass(%s) AND NOT tgisinternal',[table])
            if {r[0] for r in cursor.fetchall()}!={trigger}:
                raise CommandError('Publicação recusada: gatilho inesperado em tabela da 0139.')
        cursor.execute('''SELECT t.tgenabled,t.tgtype,p.prosrc,p.proconfig,p.prosecdef,
                n.nspname,p.proname,t.tgqual,t.tgargs,l.lanname,t.tgconstraint
            FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
            JOIN pg_namespace n ON n.oid=p.pronamespace JOIN pg_language l ON l.oid=p.prolang
            WHERE t.tgrelid=to_regclass(%s) AND t.tgname=%s AND NOT t.tgisinternal''',[table,trigger])
        row=cursor.fetchone()
        if (not row or row[0] not in ('O','A') or row[1]!=kind
                or ' '.join(row[2].split())!=' '.join(bodies[function].split())
                or row[3] is not None or row[4] or row[5:7]!=('public',function)
                or row[7] is not None or bytes(row[8])!=b'' or row[9]!='plpgsql' or row[10]!=0):
            raise CommandError(f'Publicação recusada: gatilho/função de estoque.0139 incompatível: {trigger}.')

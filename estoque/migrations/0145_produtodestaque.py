"""Tabela aditiva vazia. Não configura produtos nem modifica o catálogo."""
import django.db.models.deletion
from django.db import migrations, models


def compatibilidade(apps,schema_editor):
    schema_editor.deferred_sql.append("""
    DO $destaque_fk$ DECLARE fk record; BEGIN
      FOR fk IN SELECT conname,pg_get_constraintdef(oid) AS definicao FROM pg_constraint
        WHERE contype='f' AND conrelid='estoque_produtodestaque'::regclass
      LOOP
        IF position(' ON DELETE ' IN fk.definicao)>0 OR position(' DEFERRABLE' IN fk.definicao)=0 THEN
          RAISE EXCEPTION 'FK de destaque inesperada';
        END IF;
        EXECUTE format('ALTER TABLE estoque_produtodestaque DROP CONSTRAINT %I',fk.conname);
        EXECUTE format('ALTER TABLE estoque_produtodestaque ADD CONSTRAINT %I %s',fk.conname,
          replace(fk.definicao,' DEFERRABLE',' ON DELETE CASCADE DEFERRABLE'));
      END LOOP;
    END $destaque_fk$;
    """)
    apps.get_model('contenttypes','ContentType').objects.using(schema_editor.connection.alias).get_or_create(
        app_label='estoque',model='produtodestaque')


def proteger_reversao(apps,schema_editor):
    if apps.get_model('estoque','ProdutoDestaque').objects.using(schema_editor.connection.alias).exists():
        raise RuntimeError('Existem destaques. Preserve a configuração e autorize sua remoção antes da reversão.')


class Migration(migrations.Migration):
    dependencies=[('estoque','0144_contexto_associacoes_usuario')]
    operations=[migrations.CreateModel(name='ProdutoDestaque',fields=[
        ('produto',models.OneToOneField(on_delete=django.db.models.deletion.DO_NOTHING,primary_key=True,serialize=False,to='estoque.produto')),
        ('ordem',models.PositiveIntegerField(default=0)),('ativo',models.BooleanField(default=True)),
    ],options={'ordering':('ordem','produto_id'),'default_permissions':()}),
    migrations.RunPython(compatibilidade,proteger_reversao)]

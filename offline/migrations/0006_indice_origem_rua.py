from django.db import migrations, models
from django.db.models.fields.json import KeyTransform
from django.contrib.postgres.operations import AddIndexConcurrently


class Migration(migrations.Migration):
    atomic = False
    dependencies = [('offline', '0005_validate_local_sale_principal')]
    operations = [AddIndexConcurrently(
        model_name='operacaosincronizacao',
        index=models.Index(models.F('type'), KeyTransform('record_id', 'resultado'),
                           condition=models.Q(status='confirmada', type__in=[
                               'modo_rua.pedido', 'modo_rua.recebimento', 'modo_rua.checklist_entrega']),
                           name='offline_rua_registro_idx'),
    )]

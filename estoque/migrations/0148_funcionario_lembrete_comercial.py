from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('estoque', '0147_atendimento_acaocomercial')]
    operations = [
        migrations.AddField(
            model_name='funcionario', name='lembrete_comercial',
            field=models.BooleanField(default=False, db_default=False),
        ),
    ]

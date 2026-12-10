from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('estoque', '0145_produtodestaque')]
    operations = [migrations.AlterField(model_name='entregarota', name='status',
        field=models.CharField(max_length=30, default='aberta', choices=[
            ('aberta','Aberta'), ('em_carregamento','Em carregamento'),
            ('saiu_para_entrega','Saiu para entrega'), ('concluida','Concluida'),
            ('substituida','Substituída')]))]

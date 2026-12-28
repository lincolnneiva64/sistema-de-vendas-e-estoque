from django.db import models


class Atendimento(models.Model):
    id = models.UUIDField(primary_key=True)
    cliente = models.ForeignKey('Cliente', on_delete=models.PROTECT)
    usuario = models.ForeignKey('auth.User', on_delete=models.PROTECT)
    responsavel = models.CharField(max_length=150)
    inicio = models.DateTimeField(db_index=True)
    fim = models.DateTimeField(null=True)
    canal = models.CharField(max_length=25)
    rua = models.BooleanField(default=False)
    resultado = models.CharField(max_length=30, default='Em andamento')
    motivo = models.CharField(max_length=60, blank=True)
    observacao = models.CharField(max_length=200, blank=True)
    retorno = models.DateField(null=True)
    pedido = models.OneToOneField('Pedido', null=True, on_delete=models.PROTECT)
    venda = models.OneToOneField('Venda', null=True, on_delete=models.PROTECT)
    linhas = models.JSONField(default=list)


class AcaoComercial(models.Model):
    id = models.UUIDField(primary_key=True)
    atendimento = models.ForeignKey(Atendimento, related_name='acoes', on_delete=models.CASCADE)
    sequencia = models.PositiveIntegerField()
    produto = models.ForeignKey('Produto', null=True, on_delete=models.PROTECT)
    dados = models.JSONField()
    recebido = models.DateTimeField(auto_now_add=True)
    linha_vinculada = models.PositiveBigIntegerField(null=True, unique=True)
    vinculo = models.JSONField(default=dict)

    class Meta:
        ordering = ['sequencia']
        unique_together = [('atendimento', 'sequencia')]

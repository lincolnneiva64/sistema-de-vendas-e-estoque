"""Opt-in physical stock. Commercial units and historical documents stay unchanged."""
from uuid import uuid4
from django.conf import settings
from django.db import models


class EstoqueFisicoIndivisivel(models.Model):
    produto = models.OneToOneField('estoque.Produto', primary_key=True, on_delete=models.PROTECT)
    unidade = models.CharField(max_length=20)
    fator = models.PositiveIntegerField()
    saldo = models.PositiveBigIntegerField(null=True)
    versao = models.PositiveBigIntegerField(default=0)
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    justificativa = models.TextField()
    criado_em = models.DateTimeField(auto_now_add=True)


class EventoEstoqueFisico(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    controle = models.ForeignKey(EstoqueFisicoIndivisivel, on_delete=models.PROTECT)
    versao = models.PositiveBigIntegerField()
    antes = models.PositiveBigIntegerField(null=True)
    depois = models.PositiveBigIntegerField(null=True)
    base_antes = models.DecimalField(max_digits=12, decimal_places=3, null=True)
    base_depois = models.DecimalField(max_digits=12, decimal_places=3, null=True)
    evidencia = models.JSONField()
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['controle', 'versao'], name='fisico_evento_versao_unica')]

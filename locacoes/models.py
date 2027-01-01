import uuid
from datetime import date, datetime, time, timedelta

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from estoque.models import Cliente, ContaFinanceira, MovimentoFinanceiro


class ConfiguracaoLocacao(models.Model):
    JOGO_MESAS = 1
    JOGO_CADEIRAS = 4

    total_mesas = models.PositiveIntegerField(blank=True, null=True)
    total_cadeiras = models.PositiveIntegerField(blank=True, null=True)
    preco_mesa_avulsa_diaria = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    preco_cadeira_avulsa_diaria = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    valor_reposicao_mesa = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("80.00"),
    )
    valor_reposicao_cadeira = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("40.00"),
    )
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configuracao de locacao"
        verbose_name_plural = "Configuracoes de locacao"

    def __str__(self):
        return "Configuracao de locacoes"

    def clean(self):
        campos_monetarios = [
            "preco_mesa_avulsa_diaria",
            "preco_cadeira_avulsa_diaria",
            "valor_reposicao_mesa",
            "valor_reposicao_cadeira",
        ]
        for campo in campos_monetarios:
            valor = getattr(self, campo)
            if valor is not None and valor < Decimal("0.00"):
                raise ValidationError({campo: "Informe um valor maior ou igual a zero."})
        if self.pk:
            anterior = ConfiguracaoLocacao.objects.filter(pk=self.pk).first()
            if anterior:
                erros = {}
                for campo in ["total_mesas", "total_cadeiras"]:
                    valor_anterior = getattr(anterior, campo)
                    valor_novo = getattr(self, campo)
                    if valor_anterior is not None and valor_novo != valor_anterior:
                        erros[campo] = (
                            "Saldo ja configurado. Use Registrar movimentacao "
                            "para alterar a disponibilidade de locacao."
                        )
                if erros:
                    raise ValidationError(erros)

    def save(self, *args, **kwargs):
        if not self.pk and ConfiguracaoLocacao.objects.exists():
            raise ValidationError("Ja existe uma configuracao de locacao.")
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def obter(cls):
        configuracao = cls.objects.order_by("id").first()
        if configuracao:
            return configuracao
        return cls.objects.create()

    @classmethod
    def jogos_completos(cls, mesas, cadeiras):
        return min(mesas // cls.JOGO_MESAS, cadeiras // cls.JOGO_CADEIRAS)

    @classmethod
    def composicao_jogo(cls):
        return {
            "mesas": cls.JOGO_MESAS,
            "cadeiras": cls.JOGO_CADEIRAS,
        }


class MovimentoEstoqueLocacao(models.Model):
    ITEM_MESA = "mesa"
    ITEM_CADEIRA = "cadeira"
    ITEM_CHOICES = [
        (ITEM_MESA, "Mesa"),
        (ITEM_CADEIRA, "Cadeira"),
    ]

    TIPO_ENTRADA = "entrada"
    TIPO_BAIXA_QUEBRA = "baixa_quebra"
    TIPO_BAIXA_PERDA = "baixa_perda"
    TIPO_BAIXA_DESCARTE = "baixa_descarte"
    TIPO_AJUSTE_INVENTARIO = "ajuste_inventario"
    TIPO_CHOICES = [
        (TIPO_ENTRADA, "Entrada/compra ou aquisicao"),
        (TIPO_BAIXA_QUEBRA, "Baixa definitiva por quebra"),
        (TIPO_BAIXA_PERDA, "Baixa definitiva por perda"),
        (TIPO_BAIXA_DESCARTE, "Baixa definitiva por descarte"),
        (TIPO_AJUSTE_INVENTARIO, "Ajuste de inventario"),
    ]

    item = models.CharField(max_length=20, choices=ITEM_CHOICES)
    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES)
    quantidade = models.PositiveIntegerField()
    saldo_anterior = models.PositiveIntegerField()
    saldo_posterior = models.PositiveIntegerField()
    responsavel = models.CharField(max_length=120)
    observacao = models.TextField(blank=True)
    locacao = models.ForeignKey(
        "Locacao",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="movimentos_estoque",
    )
    item_locacao = models.ForeignKey(
        "ItemLocacao",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="movimentos_estoque",
    )
    data_hora = models.DateTimeField(default=timezone.now)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data_hora", "-id"]
        verbose_name = "Movimento de estoque de locacao"
        verbose_name_plural = "Movimentos de estoque de locacao"

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.get_item_display()} #{self.id}"

    @classmethod
    def campo_saldo_configuracao(cls, item):
        if item == cls.ITEM_MESA:
            return "total_mesas"
        if item == cls.ITEM_CADEIRA:
            return "total_cadeiras"
        raise ValidationError({"item": "Item de locacao invalido."})

    @classmethod
    def calcular_saldo_posterior(cls, saldo_anterior, tipo, quantidade=None, saldo_contado=None):
        saldo_anterior = int(saldo_anterior or 0)
        if tipo == cls.TIPO_ENTRADA:
            return saldo_anterior + int(quantidade or 0)
        if tipo in {
            cls.TIPO_BAIXA_QUEBRA,
            cls.TIPO_BAIXA_PERDA,
            cls.TIPO_BAIXA_DESCARTE,
        }:
            saldo_posterior = saldo_anterior - int(quantidade or 0)
            if saldo_posterior < 0:
                raise ValidationError({"quantidade": "A baixa nao pode deixar saldo negativo."})
            return saldo_posterior
        if tipo == cls.TIPO_AJUSTE_INVENTARIO:
            if saldo_contado is None:
                raise ValidationError({"saldo_contado": "Informe o saldo contado no inventario."})
            return int(saldo_contado)
        raise ValidationError({"tipo": "Tipo de movimentacao invalido."})

    @classmethod
    def registrar(
        cls,
        item,
        tipo,
        quantidade=None,
        responsavel="",
        observacao="",
        saldo_contado=None,
        locacao=None,
        item_locacao=None,
    ):
        if tipo == cls.TIPO_AJUSTE_INVENTARIO and not str(observacao or "").strip():
            raise ValidationError({"observacao": "Informe o motivo do ajuste de inventario."})
        if not str(responsavel or "").strip():
            raise ValidationError({"responsavel": "Informe o responsavel pela movimentacao."})

        quantidade_normalizada = int(quantidade or 0)
        if tipo != cls.TIPO_AJUSTE_INVENTARIO and quantidade_normalizada <= 0:
            raise ValidationError({"quantidade": "Informe uma quantidade maior que zero."})

        with transaction.atomic():
            configuracao = ConfiguracaoLocacao.objects.select_for_update().order_by("id").first()
            if not configuracao:
                configuracao = ConfiguracaoLocacao.objects.create()
                configuracao = ConfiguracaoLocacao.objects.select_for_update().get(pk=configuracao.pk)

            campo_saldo = cls.campo_saldo_configuracao(item)
            saldo_anterior = int(getattr(configuracao, campo_saldo) or 0)
            saldo_posterior = cls.calcular_saldo_posterior(
                saldo_anterior,
                tipo,
                quantidade=quantidade_normalizada,
                saldo_contado=saldo_contado,
            )
            if saldo_posterior < 0:
                raise ValidationError({"saldo_contado": "O saldo posterior nao pode ser negativo."})
            if tipo == cls.TIPO_AJUSTE_INVENTARIO:
                quantidade_normalizada = abs(saldo_posterior - saldo_anterior)

            movimento = cls.objects.create(
                item=item,
                tipo=tipo,
                quantidade=quantidade_normalizada,
                saldo_anterior=saldo_anterior,
                saldo_posterior=saldo_posterior,
                responsavel=" ".join(str(responsavel).strip().split()),
                observacao=str(observacao or "").strip(),
                locacao=locacao,
                item_locacao=item_locacao,
            )
            ConfiguracaoLocacao.objects.filter(pk=configuracao.pk).update(
                **{campo_saldo: saldo_posterior},
                atualizado_em=timezone.now(),
            )
            return movimento


class FaixaPrecoLocacao(models.Model):
    CENTRO_PERTO = "centro_perto"
    MAIS_DISTANTE = "mais_distante"
    MUITO_DISTANTE = "muito_distante"
    CODIGO_CHOICES = [
        (CENTRO_PERTO, "Centro/perto"),
        (MAIS_DISTANTE, "Mais distante"),
        (MUITO_DISTANTE, "Muito distante"),
    ]

    codigo = models.CharField(max_length=30, choices=CODIGO_CHOICES, unique=True)
    nome = models.CharField(max_length=80)
    preco_jogo_diaria = models.DecimalField(max_digits=10, decimal_places=2)
    ordem = models.PositiveSmallIntegerField(default=0)
    ativa = models.BooleanField(default=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordem", "id"]
        verbose_name = "Faixa de preco de locacao"
        verbose_name_plural = "Faixas de preco de locacao"

    def __str__(self):
        return self.nome

    def clean(self):
        if self.preco_jogo_diaria is not None and self.preco_jogo_diaria < Decimal("0.00"):
            raise ValidationError({
                "preco_jogo_diaria": "Informe um valor maior ou igual a zero."
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Locacao(models.Model):
    RESPONSAVEL_RECEBIMENTO_OBRIGATORIO = "O campo Responsável é obrigatório. Selecione quem recebeu o pagamento."
    STATUS_RESERVADA = "reservada"
    STATUS_SAIU_PARA_ENTREGA = "saiu_para_entrega"
    STATUS_ENTREGUE = "entregue"
    STATUS_DEVOLVIDA = "devolvida"
    STATUS_DEVOLVIDA_COM_AVARIA = "devolvida_com_avaria"
    STATUS_PENDENTE_DEVOLUCAO = "pendente_devolucao"
    STATUS_CANCELADA = "cancelada"
    STATUS_CHOICES = [
        (STATUS_RESERVADA, "Reservada"),
        (STATUS_SAIU_PARA_ENTREGA, "Saiu para entrega"),
        (STATUS_ENTREGUE, "Entregue"),
        (STATUS_DEVOLVIDA, "Devolvida"),
        (STATUS_DEVOLVIDA_COM_AVARIA, "Devolvida com avaria"),
        (STATUS_PENDENTE_DEVOLUCAO, "Pendente de devolucao"),
        (STATUS_CANCELADA, "Cancelada"),
    ]

    TIPO_PESSOA_CLIENTE = "cliente"
    TIPO_PESSOA_AVULSA = "avulsa"
    TIPO_PESSOA_CHOICES = [
        (TIPO_PESSOA_CLIENTE, "Cliente cadastrado"),
        (TIPO_PESSOA_AVULSA, "Pessoa avulsa"),
    ]

    FINANCEIRO_PENDENTE = "pendente"
    FINANCEIRO_PARCIAL = "parcial"
    FINANCEIRO_QUITADA = "quitada"
    FINANCEIRO_CHOICES = [
        (FINANCEIRO_PENDENTE, "Pendente"),
        (FINANCEIRO_PARCIAL, "Parcialmente pago"),
        (FINANCEIRO_QUITADA, "Quitada"),
    ]

    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="locacoes",
    )
    tipo_pessoa = models.CharField(max_length=20, choices=TIPO_PESSOA_CHOICES)
    pessoa_avulsa_nome = models.CharField(max_length=160, blank=True)
    pessoa_avulsa_telefone = models.CharField(max_length=40, blank=True)
    pessoa_avulsa_endereco = models.TextField(blank=True)
    endereco_entrega = models.TextField()
    data_entrega = models.DateField()
    horario_entrega = models.TimeField()
    horario_previsto_devolucao = models.TimeField(null=True, blank=True)
    data_evento = models.DateField()
    horario_evento = models.TimeField()
    data_prevista_devolucao = models.DateField()
    data_vencimento_saldo = models.DateField(blank=True, null=True)
    faixa_preco = models.ForeignKey(
        FaixaPrecoLocacao,
        on_delete=models.PROTECT,
        related_name="locacoes",
    )
    faixa_preco_nome_snapshot = models.CharField(max_length=80)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_RESERVADA)
    observacao = models.TextField(blank=True)
    motivo_cancelamento = models.TextField(blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_pago = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    saldo_devedor = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    status_financeiro = models.CharField(
        max_length=20,
        choices=FINANCEIRO_CHOICES,
        default=FINANCEIRO_PENDENTE,
    )
    valor_reposicao_mesa_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    valor_reposicao_cadeira_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    termo_gerado_em = models.DateTimeField(blank=True, null=True)
    termo_gerado_por = models.CharField(max_length=120, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    cancelada_em = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-data_entrega", "-id"]
        verbose_name = "Locacao"
        verbose_name_plural = "Locacoes"

    def __str__(self):
        return f"Locacao #{self.id}"

    def save(self, *args, **kwargs):
        if self.pk:
            anterior = Locacao.objects.filter(pk=self.pk).only("status").first()
            if (
                anterior
                and anterior.status != self.status
                and not getattr(self, "_permitir_alterar_status", False)
            ):
                raise ValidationError("Status de locacao deve ser alterado por uma acao propria.")
        super().save(*args, **kwargs)

    @property
    def nome_contratante(self):
        if self.cliente_id and self.cliente:
            return self.cliente.nome
        return self.pessoa_avulsa_nome or "Pessoa avulsa"

    @property
    def telefone_contratante(self):
        if self.cliente_id and self.cliente:
            return self.cliente.whatsapp or self.cliente.telefone_alternativo or ""
        return self.pessoa_avulsa_telefone

    @property
    def endereco_contratante(self):
        if self.cliente_id and self.cliente:
            partes = [
                self.cliente.logradouro,
                self.cliente.numero,
                self.cliente.complemento,
                self.cliente.bairro,
                self.cliente.cidade,
                self.cliente.uf,
            ]
            return ", ".join(str(parte).strip() for parte in partes if parte)
        return self.pessoa_avulsa_endereco

    def atualizar_financeiro(self):
        total_pago = (
            self.pagamentos.aggregate(total=models.Sum("valor")).get("total")
            or Decimal("0.00")
        ).quantize(Decimal("0.01"))
        total = (self.total or Decimal("0.00")).quantize(Decimal("0.01"))
        saldo = max(total - total_pago, Decimal("0.00")).quantize(Decimal("0.01"))
        if total_pago <= Decimal("0.00"):
            status = self.FINANCEIRO_PENDENTE
        elif saldo > Decimal("0.00"):
            status = self.FINANCEIRO_PARCIAL
        else:
            status = self.FINANCEIRO_QUITADA
        self.total_pago = total_pago
        self.saldo_devedor = saldo
        self.status_financeiro = status
        self.save(update_fields=["total_pago", "saldo_devedor", "status_financeiro", "atualizado_em"])
        return {
            "total_pago": total_pago,
            "saldo_devedor": saldo,
            "status_financeiro": status,
        }

    @classmethod
    def calcular_diarias(cls, data_entrega, data_prevista_devolucao):
        if not data_entrega or not data_prevista_devolucao:
            raise ValidationError("Informe as datas da locacao.")
        if data_prevista_devolucao < data_entrega:
            raise ValidationError("A devolucao prevista nao pode ser anterior a entrega.")
        return max((data_prevista_devolucao - data_entrega).days, 1)

    @classmethod
    def periodo_conflita_q(cls, data_entrega, data_prevista_devolucao):
        return models.Q(data_entrega__lte=data_prevista_devolucao) & models.Q(
            data_prevista_devolucao__gte=data_entrega
        )

    @classmethod
    def reservados_no_periodo(
        cls,
        data_entrega,
        data_prevista_devolucao,
        excluir_id=None,
        locacoes_rua=None,
        horario_entrega=None,
        horario_previsto_devolucao=None,
        reservadas=None,
    ):
        inicio, fim = cls.intervalo_projetado(data_entrega, data_prevista_devolucao,
                                            horario_entrega, horario_previsto_devolucao)
        eventos = []
        compromissos = []
        if reservadas is None:
            reservadas = cls.objects.filter(status=cls.STATUS_RESERVADA,
                                            data_entrega__lte=data_prevista_devolucao).prefetch_related("itens")
        rua = locacoes_rua if locacoes_rua is not None else cls.locacoes_com_material_na_rua()
        for locacao in [*reservadas, *rua]:
            if excluir_id and locacao.pk == excluir_id:
                continue
            comeco, termino = cls.intervalo_projetado(
                locacao.data_entrega, locacao.data_prevista_devolucao,
                locacao.horario_entrega, locacao.horario_previsto_devolucao)
            na_rua = locacao.status != cls.STATUS_RESERVADA
            # Projeção comercial segue a programação, inclusive se houver atraso.
            # Pendências de recolhimento são informativas; não confirmam retorno.
            if comeco >= fim or termino <= inicio:
                continue
            quantidade = (cls.material_pendente_na_rua(locacao) if na_rua else
                          cls.necessidades_quantidades_contratadas(locacao.quantidades_contratadas()))
            if not na_rua:
                compromissos.append({
                    'id': locacao.pk, 'inicio': comeco.isoformat(), 'fim': termino.isoformat(),
                    'mesas': quantidade['mesas'], 'cadeiras': quantidade['cadeiras'],
                    'jogos': min(quantidade['mesas'], quantidade['cadeiras'] // ConfiguracaoLocacao.JOGO_CADEIRAS),
                })
            eventos.append((max(comeco, inicio), 1, quantidade))
            eventos.append((min(termino, fim), -1, quantidade))
        atual = {"mesas": 0, "cadeiras": 0}
        pico = atual.copy()
        # Intervalos [inicio, fim): devolucoes liberam antes de entregas simultaneas.
        for instante, sinal, quantidade in sorted(eventos, key=lambda e: (e[0], e[1])):
            for chave in atual:
                atual[chave] += sinal * quantidade[chave]
                pico[chave] = max(pico[chave], atual[chave])
        return {**pico, 'reservas': compromissos, 'inicio': inicio.isoformat(), 'fim': fim.isoformat()}

    @staticmethod
    def intervalo_projetado(data_entrega, data_devolucao, horario_entrega=None, horario_devolucao=None):
        inicio, fim = Locacao.intervalo_reserva(data_entrega, data_devolucao, horario_entrega, horario_devolucao)
        # Sem compromisso de horário, o retorno pode ser planejado na data.
        # Isto não registra devolução nem altera o fluxo das confirmações.
        if not horario_devolucao and data_devolucao > data_entrega:
            fim = timezone.make_aware(datetime.combine(data_devolucao, time.min))
        return inicio, fim

    @staticmethod
    def intervalo_reserva(data_entrega, data_devolucao, horario_entrega=None, horario_devolucao=None):
        def horario(valor, padrao):
            return time.fromisoformat(valor) if isinstance(valor, str) and valor else valor or padrao
        inicio = timezone.make_aware(datetime.combine(data_entrega, horario(horario_entrega, time.min)))
        fim = timezone.make_aware(datetime.combine(data_devolucao, horario(horario_devolucao, time.max)))
        if fim <= inicio:
            raise ValidationError("A devolucao prevista deve ser posterior ao horario da entrega.")
        return inicio, fim

    @classmethod
    def locacoes_com_material_na_rua(cls, prefetch=True):
        locacoes = (
            cls.objects
            .filter(
                status__in=[
                    cls.STATUS_SAIU_PARA_ENTREGA,
                    cls.STATUS_ENTREGUE,
                    cls.STATUS_PENDENTE_DEVOLUCAO,
                ],
            )
        )
        if prefetch:
            locacoes = locacoes.prefetch_related(
                "itens",
                "conferencias_entrega",
                "conferencias_recolhimento",
            )
        return locacoes

    @classmethod
    def material_pendente_na_rua(cls, locacao):
        conferencias_entrega = list(locacao.conferencias_entrega.all())

        if locacao.status == cls.STATUS_SAIU_PARA_ENTREGA or not conferencias_entrega:
            mesas = 0
            cadeiras = 0
            for item in locacao.itens.all():
                pendente = item.necessidade_pendente()
                mesas += pendente["mesas"]
                cadeiras += pendente["cadeiras"]
            if not conferencias_entrega:
                # Regularized deliveries have no delivery checklist. Real return
                # conferences still reduce pending material, without changing stock.
                retornos = list(locacao.conferencias_recolhimento.all())
                if retornos:
                    contratado = cls.necessidades_itens([
                        {"tipo": item.tipo, "quantidade": item.quantidade}
                        for item in locacao.itens.all()
                    ])
                    for chave in ("mesas", "cadeiras"):
                        recolhido = sum(
                            getattr(conferencia, f"{condicao}_{chave}")
                            for conferencia in retornos
                            for condicao in ("boa", "quebrada", "perdida", "descartada")
                        )
                        pendente = max(contratado[chave] - recolhido, 0)
                        if chave == "mesas":
                            mesas = min(mesas, pendente)
                        else:
                            cadeiras = min(cadeiras, pendente)
            return {"mesas": mesas, "cadeiras": cadeiras}

        entregues_mesas = sum(
            conferencia.entregue_mesas
            for conferencia in conferencias_entrega
        )
        entregues_cadeiras = sum(
            conferencia.entregue_cadeiras
            for conferencia in conferencias_entrega
        )

        if locacao.status == cls.STATUS_ENTREGUE:
            return {
                "mesas": max(entregues_mesas, 0),
                "cadeiras": max(entregues_cadeiras, 0),
            }

        recolhidos_mesas = 0
        recolhidos_cadeiras = 0

        for conferencia in locacao.conferencias_recolhimento.all():
            recolhidos_mesas += (
                conferencia.boa_mesas
                + conferencia.quebrada_mesas
                + conferencia.perdida_mesas
                + conferencia.descartada_mesas
            )
            recolhidos_cadeiras += (
                conferencia.boa_cadeiras
                + conferencia.quebrada_cadeiras
                + conferencia.perdida_cadeiras
                + conferencia.descartada_cadeiras
            )

        return {
            "mesas": max(entregues_mesas - recolhidos_mesas, 0),
            "cadeiras": max(entregues_cadeiras - recolhidos_cadeiras, 0),
        }

    @classmethod
    def materiais_na_rua(cls, data_prevista_devolucao_ate=None, excluir_id=None):
        locacoes = cls.locacoes_com_material_na_rua()
        if data_prevista_devolucao_ate:
            locacoes = locacoes.filter(
                data_prevista_devolucao__lte=data_prevista_devolucao_ate,
            )
        if excluir_id:
            locacoes = locacoes.exclude(pk=excluir_id)

        mesas = 0
        cadeiras = 0
        for locacao in locacoes:
            pendente = cls.material_pendente_na_rua(locacao)
            mesas += pendente["mesas"]
            cadeiras += pendente["cadeiras"]
        return {"mesas": mesas, "cadeiras": cadeiras}

    @classmethod
    def bloqueios_recolhimento(cls, locacoes_rua=None):
        agora = timezone.localtime()
        if locacoes_rua is None:
            locacoes_rua = cls.locacoes_com_material_na_rua().select_related('cliente').prefetch_related('tarefas_operacionais').filter(
                models.Q(data_prevista_devolucao__lt=agora.date())
                | models.Q(data_prevista_devolucao=agora.date(), horario_previsto_devolucao__lte=agora.time())
                | models.Q(tarefas_operacionais__tipo='recolhimento', tarefas_operacionais__status='resolvida_admin')).distinct()
        bloqueios = []
        for locacao in locacoes_rua:
            admin = any(t.tipo == 'recolhimento' and t.status == 'resolvida_admin' for t in locacao.tarefas_operacionais.all())
            _, fim = cls.intervalo_reserva(locacao.data_entrega, locacao.data_prevista_devolucao,
                locacao.horario_entrega, locacao.horario_previsto_devolucao)
            if not admin and fim > agora:
                continue
            pendente = cls.material_pendente_na_rua(locacao)
            if any(pendente.values()):
                bloqueios.append(dict(id=locacao.pk, cliente=locacao.nome_contratante,
                    administrativo=admin, **pendente))
        return bloqueios

    @classmethod
    def quadro_disponibilidade(
        cls,
        data_referencia,
        excluir_id=None,
        configuracao=None,
        locacoes_rua=None,
        data_prevista_devolucao=None,
        horario_entrega=None,
        horario_previsto_devolucao=None,
        calcular_periodo=True,
    ):
        configuracao = configuracao or ConfiguracaoLocacao.obter()
        if locacoes_rua is None:
            locacoes_rua = cls.locacoes_com_material_na_rua()
            if excluir_id:
                locacoes_rua = locacoes_rua.exclude(pk=excluir_id)
        else:
            locacoes_rua = [
                locacao
                for locacao in locacoes_rua
                if not excluir_id or locacao.pk != excluir_id
            ]

        locacoes_rua = list(locacoes_rua)
        models.prefetch_related_objects(locacoes_rua, 'tarefas_operacionais', 'cliente')
        bloqueios = cls.bloqueios_recolhimento(locacoes_rua)
        inicio = None
        if calcular_periodo:
            inicio, _ = cls.intervalo_reserva(data_referencia, data_prevista_devolucao or data_referencia,
                horario_entrega, horario_previsto_devolucao)
        previsto = {"mesas": 0, "cadeiras": 0}
        hoje = timezone.localdate()
        amanha = hoje + timedelta(days=1)
        recolher_hoje = {"mesas": 0, "cadeiras": 0}
        hora_previsao_hoje = time.min
        for locacao in locacoes_rua:
            pendente = cls.material_pendente_na_rua(locacao)
            if locacao.data_prevista_devolucao == hoje:
                hora_previsao_hoje = max(hora_previsao_hoje, locacao.horario_previsto_devolucao or time.min)
                for chave in recolher_hoje:
                    recolher_hoje[chave] += pendente[chave]
            _, retorno = cls.intervalo_projetado(locacao.data_entrega, locacao.data_prevista_devolucao,
                locacao.horario_entrega, locacao.horario_previsto_devolucao)
            if inicio and retorno <= inicio:
                previsto["mesas"] += pendente["mesas"]
                previsto["cadeiras"] += pendente["cadeiras"]

        def linha(mesas, cadeiras):
            mesas = int(mesas or 0)
            cadeiras = int(cadeiras or 0)
            return {
                "jogos": ConfiguracaoLocacao.jogos_completos(mesas, cadeiras),
                "mesas": mesas,
                "cadeiras": cadeiras,
            }

        # Material ainda na rua nao e estoque fisicamente disponivel agora.
        rua_total = {"mesas": 0, "cadeiras": 0}
        for locacao in locacoes_rua:
            pendente = cls.material_pendente_na_rua(locacao)
            for chave in rua_total:
                rua_total[chave] += pendente[chave]
        fisico_deposito = linha(
            int(configuracao.total_mesas or 0) - rua_total["mesas"],
            int(configuracao.total_cadeiras or 0) - rua_total["cadeiras"],
        )
        disponibilidade = cls.disponibilidade_periodo(data_referencia, data_prevista_devolucao or data_referencia,
            excluir_id=excluir_id, configuracao=configuracao, locacoes_rua=locacoes_rua,
            horario_entrega=horario_entrega, horario_previsto_devolucao=horario_previsto_devolucao) if calcular_periodo else None
        estoque_agora = linha(disponibilidade['disponivel_mesas'], disponibilidade['disponivel_cadeiras']) if disponibilidade else None
        # Entregas ainda comprometidas no dia civil atual, sem inferir
        # execucao a partir do status de tarefas administrativas.
        entregas = cls.objects.filter(
            status=cls.STATUS_RESERVADA, data_entrega__in=[hoje, amanha],
        ).prefetch_related("itens").order_by("horario_entrega", "pk")
        if excluir_id:
            entregas = entregas.exclude(pk=excluir_id)
        entregas = list(entregas)
        reservas_amanha = {"mesas": 0, "cadeiras": 0}
        for locacao in entregas:
            if locacao.data_entrega == amanha:
                necessidade = cls.necessidades_quantidades_contratadas(locacao.quantidades_contratadas())
                for chave in reservas_amanha:
                    reservas_amanha[chave] += necessidade[chave]
        entregas = [locacao for locacao in entregas if locacao.data_entrega == hoje]
        componentes = {"mesas": 0, "cadeiras": 0}
        for locacao in entregas:
            necessidade = cls.necessidades_quantidades_contratadas(locacao.quantidades_contratadas())
            componentes["mesas"] += necessidade["mesas"]
            componentes["cadeiras"] += necessidade["cadeiras"]
        entregar_hoje = linha(**componentes)
        comprometido_hoje = linha(rua_total['mesas'] + componentes['mesas'],
                                  rua_total['cadeiras'] + componentes['cadeiras'])
        livre_hoje = linha(fisico_deposito['mesas'] - componentes['mesas'],
                           fisico_deposito['cadeiras'] - componentes['cadeiras'])
        previsao_hoje = cls.disponibilidade_periodo(hoje, amanha,
            horario_entrega=hora_previsao_hoje, horario_previsto_devolucao=time.min,
            excluir_id=excluir_id, configuracao=configuracao, locacoes_rua=locacoes_rua)
        entregar_hoje["quantidade_entregas"] = len(entregas)
        entregar_hoje["proxima_entrega"] = (
            entregas[0].horario_entrega.strftime("%H:%M") if entregas else None
        )
        previsto_recolher = linha(
            previsto["mesas"],
            previsto["cadeiras"],
        )
        potencial_data = estoque_agora.copy() if estoque_agora is not None else None

        return {
            "estoque_agora": estoque_agora,
            "patrimonio_total": linha(configuracao.total_mesas, configuracao.total_cadeiras),
            "material_alugado": linha(**rua_total),
            "fisico_deposito": fisico_deposito,
            "disponibilidade_periodo": disponibilidade,
            "bloqueado_recolhimento": linha(sum(b['mesas'] for b in bloqueios), sum(b['cadeiras'] for b in bloqueios)),
            "bloqueios": bloqueios,
            "entregar_hoje": entregar_hoje,
            "comprometido_hoje": comprometido_hoje,
            "livre_hoje": livre_hoje,
            "prevista_hoje": linha(previsao_hoje['disponivel_mesas'], previsao_hoje['disponivel_cadeiras']),
            "recolher_hoje": linha(**recolher_hoje),
            "reservas_amanha": {**linha(**reservas_amanha), 'data': amanha.isoformat()},
            "previsto_recolher": previsto_recolher,
            "potencial_data": potencial_data,
        }

    @classmethod
    def disponibilidade_periodo(
        cls,
        data_entrega,
        data_prevista_devolucao,
        excluir_id=None,
        configuracao=None,
        locacoes_rua=None,
        horario_entrega=None,
        horario_previsto_devolucao=None,
        reservadas=None,
    ):
        configuracao = configuracao or ConfiguracaoLocacao.obter()
        reservado = cls.reservados_no_periodo(
            data_entrega,
            data_prevista_devolucao,
            excluir_id=excluir_id,
            locacoes_rua=locacoes_rua,
            reservadas=reservadas,
            horario_entrega=horario_entrega,
            horario_previsto_devolucao=horario_previsto_devolucao,
        )
        saldo_mesas = int(configuracao.total_mesas or 0)
        saldo_cadeiras = int(configuracao.total_cadeiras or 0)
        return {
            "saldo_mesas": saldo_mesas,
            "saldo_cadeiras": saldo_cadeiras,
            "reservado_mesas": reservado["mesas"],
            "reservado_cadeiras": reservado["cadeiras"],
            "disponivel_mesas": saldo_mesas - reservado["mesas"],
            "disponivel_cadeiras": saldo_cadeiras - reservado["cadeiras"],
            "reservas": reservado['reservas'],
            "inicio": reservado['inicio'],
            "fim": reservado['fim'],
        }

    @staticmethod
    def necessidades_itens(itens):
        mesas = 0
        cadeiras = 0
        for item in itens:
            tipo = item["tipo"]
            quantidade = int(item.get("quantidade") or 0)
            if tipo == ItemLocacao.TIPO_JOGO:
                mesas += quantidade * ConfiguracaoLocacao.JOGO_MESAS
                cadeiras += quantidade * ConfiguracaoLocacao.JOGO_CADEIRAS
            elif tipo == ItemLocacao.TIPO_MESA_AVULSA:
                mesas += quantidade
            elif tipo == ItemLocacao.TIPO_CADEIRA_AVULSA:
                cadeiras += quantidade
        return {"mesas": mesas, "cadeiras": cadeiras}

    @staticmethod
    def necessidades_quantidades_contratadas(quantidades):
        return Locacao.necessidades_itens([
            {
                "tipo": ItemLocacao.TIPO_JOGO,
                "quantidade": quantidades.get("jogos", 0),
            },
            {
                "tipo": ItemLocacao.TIPO_MESA_AVULSA,
                "quantidade": quantidades.get("mesas_avulsas", 0),
            },
            {
                "tipo": ItemLocacao.TIPO_CADEIRA_AVULSA,
                "quantidade": quantidades.get("cadeiras_avulsas", 0),
            },
        ])

    def quantidades_contratadas(self):
        quantidades = {
            "jogos": 0,
            "mesas_avulsas": 0,
            "cadeiras_avulsas": 0,
        }
        mapa = {
            ItemLocacao.TIPO_JOGO: "jogos",
            ItemLocacao.TIPO_MESA_AVULSA: "mesas_avulsas",
            ItemLocacao.TIPO_CADEIRA_AVULSA: "cadeiras_avulsas",
        }
        for item in self.itens.all():
            chave = mapa.get(item.tipo)
            if chave:
                quantidades[chave] += int(item.quantidade or 0)
        return quantidades

    def entrega_confirmada(self):
        return self.conferencias_entrega.exists() or self.status in {
            self.STATUS_ENTREGUE,
            self.STATUS_DEVOLVIDA,
            self.STATUS_DEVOLVIDA_COM_AVARIA,
            self.STATUS_PENDENTE_DEVOLUCAO,
        }

    def pode_editar_amplamente(self):
        return self.status == self.STATUS_RESERVADA and not self.entrega_confirmada()

    def pode_cancelar(self):
        return self.status == self.STATUS_RESERVADA

    def impedimentos_exclusao(self):
        impedimentos = []
        if self.status != self.STATUS_RESERVADA:
            impedimentos.append("Somente locacao reservada pode ser excluida.")
        if self.entrega_confirmada():
            impedimentos.append("Checklist de entrega ja foi confirmado.")
        if self.pagamentos.exists():
            impedimentos.append("Existe pagamento vinculado.")
        if self.movimentos_estoque.exists():
            impedimentos.append("Existe movimentacao de estoque vinculada.")
        if self.conferencias_recolhimento.exists():
            impedimentos.append("Existe checklist de recolhimento vinculado.")
        if self.termo_gerado_em:
            impedimentos.append("Termo de compromisso ja foi gerado.")
        tarefas_preservar = self.tarefas_operacionais.exclude(
            status__in=[
                TarefaOperacionalLocacao.STATUS_PENDENTE,
                TarefaOperacionalLocacao.STATUS_NAO_POSSIVEL,
            ]
        )
        if tarefas_preservar.exists():
            impedimentos.append("Existe tarefa operacional confirmada ou parcial.")
        return impedimentos

    def pode_excluir(self):
        return not self.impedimentos_exclusao()

    @classmethod
    def validar_disponibilidade(cls, data_entrega, data_prevista_devolucao, itens, excluir_id=None, horario_entrega=None, horario_previsto_devolucao=None):
        necessidade = cls.necessidades_itens(itens)
        disponibilidade = cls.disponibilidade_periodo(data_entrega, data_prevista_devolucao, excluir_id=excluir_id, horario_entrega=horario_entrega, horario_previsto_devolucao=horario_previsto_devolucao)
        erros = []
        if necessidade["mesas"] > disponibilidade["disponivel_mesas"]:
            erros.append(f"Mesas indisponiveis no periodo informado: {disponibilidade['disponivel_mesas']} disponiveis.")
        if necessidade["cadeiras"] > disponibilidade["disponivel_cadeiras"]:
            erros.append(f"Cadeiras indisponiveis no periodo informado: {disponibilidade['disponivel_cadeiras']} disponiveis.")
        if erros:
            raise ValidationError(erros)
        return {**disponibilidade, "solicitado_mesas": necessidade["mesas"], "solicitado_cadeiras": necessidade["cadeiras"]}

    @classmethod
    @transaction.atomic
    def criar_reserva(cls, dados, itens, responsavel=""):
        itens_validos = [item for item in itens if int(item.get("quantidade") or 0) > 0]
        if not itens_validos:
            raise ValidationError("Inclua pelo menos um item na locacao.")

        diarias = cls.calcular_diarias(dados["data_entrega"], dados["data_prevista_devolucao"])
        from .valores import calcular_itens
        itens_validos = calcular_itens(itens_validos, diarias, dados.get('total_contratado'))

        with transaction.atomic():
            configuracao = ConfiguracaoLocacao.obter()
            ConfiguracaoLocacao.objects.select_for_update().get(pk=configuracao.pk)
            cls.validar_disponibilidade(dados["data_entrega"], dados["data_prevista_devolucao"], itens_validos,
                horario_entrega=dados.get("horario_entrega"), horario_previsto_devolucao=dados.get("horario_previsto_devolucao"))
            locacao = cls.objects.create(
                cliente=dados.get("cliente"),
                tipo_pessoa=dados["tipo_pessoa"],
                pessoa_avulsa_nome=dados.get("pessoa_avulsa_nome", ""),
                pessoa_avulsa_telefone=dados.get("pessoa_avulsa_telefone", ""),
                pessoa_avulsa_endereco=dados.get("pessoa_avulsa_endereco", ""),
                endereco_entrega=dados["endereco_entrega"],
                data_entrega=dados["data_entrega"],
                horario_entrega=dados["horario_entrega"],
                horario_previsto_devolucao=dados.get("horario_previsto_devolucao"),
                data_evento=dados["data_evento"],
                horario_evento=dados["horario_evento"],
                data_prevista_devolucao=dados["data_prevista_devolucao"],
                data_vencimento_saldo=(
                    None
                    if dados.get("sem_vencimento_saldo")
                    else (
                        dados.get("data_vencimento_saldo")
                        or dados["data_entrega"]
                    )
                ),
                faixa_preco=dados["faixa_preco"],
                faixa_preco_nome_snapshot=dados["faixa_preco"].nome,
                observacao=dados.get("observacao", ""),
                valor_reposicao_mesa_snapshot=configuracao.valor_reposicao_mesa,
                valor_reposicao_cadeira_snapshot=configuracao.valor_reposicao_cadeira,
            )
            total = Decimal("0.00")
            for item in itens_validos:
                quantidade = int(item["quantidade"])
                preco_diaria = Decimal(item["preco_diaria"]).quantize(Decimal("0.01"))
                valor_total = item['valor_total']
                ItemLocacao.objects.create(
                    locacao=locacao,
                    tipo=item["tipo"],
                    quantidade=quantidade,
                    preco_diaria_snapshot=preco_diaria,
                    diarias=diarias,
                    valor_total=valor_total,
                    ajuste_manual=bool(item.get("ajuste_manual")),
                )
                total += valor_total
            locacao.total = total.quantize(Decimal("0.01"))
            locacao.saldo_devedor = locacao.total
            locacao.status_financeiro = cls.FINANCEIRO_PENDENTE
            locacao.save(update_fields=["total", "saldo_devedor", "status_financeiro", "atualizado_em"])
            EventoLocacao.objects.create(
                locacao=locacao,
                tipo="criada",
                descricao=("Reserva de locacao criada. Material ainda nao saiu para entrega."
                    + (f" Total contratado negociado: R$ {locacao.total:.2f}; unitários equivalentes aproximados quando necessário."
                       if dados.get('total_contratado') is not None else '')),
                responsavel=responsavel,
            )
            return locacao

    def atualizar_reserva(self, dados, itens, responsavel="", *, versao_esperada=None):
        if not self.pode_editar_amplamente():
            raise ValidationError(
                "Esta locacao nao permite edicao ampla. Depois da entrega, use apenas ajustes administrativos seguros."
            )

        itens_validos = [item for item in itens if int(item.get("quantidade") or 0) > 0]
        if not itens_validos:
            raise ValidationError("Inclua pelo menos um item na locacao.")

        diarias = self.calcular_diarias(
            dados["data_entrega"],
            dados["data_prevista_devolucao"],
        )
        from .valores import calcular_itens
        itens_validos = calcular_itens(itens_validos, diarias, dados.get('total_contratado'))
        with transaction.atomic():
            configuracao = ConfiguracaoLocacao.obter()
            ConfiguracaoLocacao.objects.select_for_update().get(pk=configuracao.pk)
            self.validar_disponibilidade(dados["data_entrega"], dados["data_prevista_devolucao"], itens_validos,
                excluir_id=self.pk, horario_entrega=dados.get("horario_entrega"),
                horario_previsto_devolucao=dados.get("horario_previsto_devolucao"))
            locacao = Locacao.objects.select_for_update().get(pk=self.pk)
            if versao_esperada is not None and locacao.atualizado_em.isoformat() != versao_esperada:
                raise ValidationError("A reserva foi alterada em outro atendimento. Confira a versão atual antes de salvar.")
            if not locacao.pode_editar_amplamente():
                raise ValidationError(
                    "Esta locacao nao permite edicao ampla. Depois da entrega, use apenas ajustes administrativos seguros."
                )

            locacao.cliente = dados.get("cliente")
            locacao.tipo_pessoa = dados["tipo_pessoa"]
            locacao.pessoa_avulsa_nome = dados.get("pessoa_avulsa_nome", "")
            locacao.pessoa_avulsa_telefone = dados.get("pessoa_avulsa_telefone", "")
            locacao.pessoa_avulsa_endereco = dados.get("pessoa_avulsa_endereco", "")
            locacao.endereco_entrega = dados["endereco_entrega"]
            locacao.data_entrega = dados["data_entrega"]
            locacao.horario_entrega = dados["horario_entrega"]
            locacao.horario_previsto_devolucao = dados.get("horario_previsto_devolucao")
            locacao.data_evento = dados["data_evento"]
            locacao.horario_evento = dados["horario_evento"]
            locacao.data_prevista_devolucao = dados["data_prevista_devolucao"]
            locacao.data_vencimento_saldo = (
                None
                if dados.get("sem_vencimento_saldo")
                else (
                    dados.get("data_vencimento_saldo")
                    or dados["data_entrega"]
                )
            )
            locacao.faixa_preco = dados["faixa_preco"]
            locacao.faixa_preco_nome_snapshot = dados["faixa_preco"].nome
            locacao.observacao = dados.get("observacao", "")

            total = Decimal("0.00")
            novos_itens = []
            for item in itens_validos:
                quantidade = int(item["quantidade"])
                preco_diaria = Decimal(item["preco_diaria"]).quantize(Decimal("0.01"))
                valor_total = item['valor_total']
                total += valor_total
                novos_itens.append(
                    ItemLocacao(
                        locacao=locacao,
                        tipo=item["tipo"],
                        quantidade=quantidade,
                        preco_diaria_snapshot=preco_diaria,
                        diarias=diarias,
                        valor_total=valor_total,
                        ajuste_manual=bool(item.get("ajuste_manual")),
                    )
                )

            total = total.quantize(Decimal("0.01"))
            total_pago = (
                locacao.pagamentos.aggregate(total=models.Sum("valor")).get("total")
                or Decimal("0.00")
            ).quantize(Decimal("0.01"))
            if total < total_pago:
                raise ValidationError(
                    "O novo total nao pode ficar menor que o total ja pago."
                )

            locacao.total = total
            locacao.save(update_fields=[
                "cliente",
                "tipo_pessoa",
                "pessoa_avulsa_nome",
                "pessoa_avulsa_telefone",
                "pessoa_avulsa_endereco",
                "endereco_entrega",
                "data_entrega",
                "horario_entrega",
                "horario_previsto_devolucao",
                "data_evento",
                "horario_evento",
                "data_prevista_devolucao",
                "data_vencimento_saldo",
                "faixa_preco",
                "faixa_preco_nome_snapshot",
                "observacao",
                "total",
                "atualizado_em",
            ])
            locacao.itens.all().delete()
            ItemLocacao.objects.bulk_create(novos_itens)
            locacao.atualizar_financeiro()
            EventoLocacao.objects.create(
                locacao=locacao,
                tipo="editada",
                descricao=("Reserva de locacao editada antes da entrega."
                    + (f" Total contratado negociado: R$ {locacao.total:.2f}; unitários equivalentes aproximados quando necessário."
                       if dados.get('total_contratado') is not None else '')),
                responsavel=responsavel,
            )
            self.refresh_from_db()
            return locacao

    def registrar_pagamento(
        self,
        valor,
        forma_pagamento,
        data_hora=None,
        observacao="",
        responsavel="",
        criar_movimento_financeiro=True,
        operacao_recebimento_cliente=None,
        recibo_token=None,
    ):
        valor = Decimal(valor or "0").quantize(Decimal("0.01"))
        if valor <= Decimal("0.00"):
            raise ValidationError("Informe um valor de pagamento maior que zero.")
        if forma_pagamento not in dict(PagamentoLocacao.FORMA_CHOICES):
            raise ValidationError("Forma de pagamento invalida.")

        with transaction.atomic():
            locacao = Locacao.objects.select_for_update().get(pk=self.pk)
            if recibo_token is not None:
                # O UUID identifica o envio e seu recibo. O lock serializa
                # reenvios antes de qualquer baixa ou movimento financeiro.
                existente = locacao.pagamentos.filter(recibo_token=recibo_token).first()
                if existente:
                    if (
                        existente.valor != valor
                        or existente.forma_pagamento != forma_pagamento
                        or existente.observacao != str(observacao or "").strip()
                        or existente.responsavel != str(responsavel or "").strip()
                        or (data_hora is not None and existente.data_hora != data_hora)
                    ):
                        raise ValidationError("Este envio já foi registrado com outros dados. Abra um novo pagamento para registrar outro recebimento.")
                    self.refresh_from_db()
                    return existente
            responsavel = str(responsavel or "").strip()
            if not responsavel:
                raise ValidationError(self.RESPONSAVEL_RECEBIMENTO_OBRIGATORIO)
            locacao.atualizar_financeiro()
            if valor > locacao.saldo_devedor:
                raise ValidationError("Pagamento nao pode superar o saldo devedor da locacao.")
            pagamento = PagamentoLocacao.objects.create(
                locacao=locacao,
                operacao_recebimento_cliente=operacao_recebimento_cliente,
                valor=valor,
                data_hora=data_hora or timezone.now(),
                forma_pagamento=forma_pagamento,
                observacao=str(observacao or "").strip(),
                responsavel=str(responsavel or "").strip(),
                **({"recibo_token": recibo_token} if recibo_token is not None else {}),
            )
            if criar_movimento_financeiro:
                pagamento.criar_movimento_financeiro()
            locacao.atualizar_financeiro()
            EventoLocacao.objects.create(
                locacao=locacao,
                tipo="pagamento",
                descricao=f"Pagamento de locacao registrado: R$ {valor:.2f}.",
                responsavel=responsavel,
            )
            self.refresh_from_db()
            return pagamento

    def alterar_vencimento_saldo(self, nova_data, responsavel="", observacao=""):
        data_anterior = self.data_vencimento_saldo
        self.data_vencimento_saldo = nova_data
        self.save(update_fields=["data_vencimento_saldo", "atualizado_em"])
        anterior_texto = data_anterior.strftime("%d/%m/%Y") if data_anterior else "sem data"
        nova_texto = nova_data.strftime("%d/%m/%Y") if nova_data else "sem data"
        descricao = str(observacao or "").strip()
        if descricao:
            descricao = f"{descricao}\n"
        descricao = f"{descricao}Vencimento do saldo alterado de {anterior_texto} para {nova_texto}."
        EventoLocacao.objects.create(
            locacao=self,
            tipo="vencimento_saldo",
            descricao=descricao,
            responsavel=responsavel,
        )

    def saldo_vencido_em(self, data_referencia=None):
        data_referencia = data_referencia or timezone.localdate()
        return (
            self.saldo_devedor > Decimal("0.00")
            and self.data_vencimento_saldo
            and self.data_vencimento_saldo < data_referencia
        )

    def registrar_termo_gerado(self, responsavel=""):
        self.termo_gerado_em = timezone.now()
        self.termo_gerado_por = str(responsavel or "").strip()
        self.save(update_fields=["termo_gerado_em", "termo_gerado_por", "atualizado_em"])
        EventoLocacao.objects.create(
            locacao=self,
            tipo="termo_gerado",
            descricao="Termo de compromisso gerado para impressao.",
            responsavel=self.termo_gerado_por,
        )

    def cancelar(self, motivo="", responsavel=""):
        if self.status == self.STATUS_CANCELADA:
            return
        if self.status != self.STATUS_RESERVADA:
            raise ValidationError("Somente reservas ainda nao enviadas podem ser canceladas.")
        self.status = self.STATUS_CANCELADA
        self.motivo_cancelamento = str(motivo or "").strip()
        self.cancelada_em = timezone.now()
        self._permitir_alterar_status = True
        self.save(update_fields=["status", "motivo_cancelamento", "cancelada_em", "atualizado_em"])
        self._permitir_alterar_status = False
        EventoLocacao.objects.create(
            locacao=self,
            tipo="cancelada",
            descricao=self.motivo_cancelamento or "Reserva cancelada.",
            responsavel=responsavel,
        )

    def excluir_se_seguro(self):
        impedimentos = self.impedimentos_exclusao()
        if impedimentos:
            raise ValidationError(impedimentos)
        self.delete()

    def marcar_saiu_para_entrega(self, responsavel="", observacao=""):
        if self.status != self.STATUS_RESERVADA:
            raise ValidationError("Somente reserva pode ser marcada como saiu para entrega.")
        self.status = self.STATUS_SAIU_PARA_ENTREGA
        self._permitir_alterar_status = True
        self.save(update_fields=["status", "atualizado_em"])
        self._permitir_alterar_status = False
        EventoLocacao.objects.create(
            locacao=self,
            tipo="saiu_para_entrega",
            descricao=str(observacao or "").strip() or "Material saiu para entrega.",
            responsavel=responsavel,
        )

    def confirmar_entrega(self, responsavel="", observacao=""):
        if self.status != self.STATUS_SAIU_PARA_ENTREGA:
            raise ValidationError("Somente locacao que saiu para entrega pode ter entrega confirmada.")
        self.status = self.STATUS_ENTREGUE
        self._permitir_alterar_status = True
        self.save(update_fields=["status", "atualizado_em"])
        self._permitir_alterar_status = False
        EventoLocacao.objects.create(
            locacao=self,
            tipo="entregue",
            descricao=str(observacao or "").strip() or "Entrega confirmada. Material esta na rua.",
            responsavel=responsavel,
        )

    def validar_novo_recolhimento(self):
        if self.status not in {self.STATUS_ENTREGUE, self.STATUS_PENDENTE_DEVOLUCAO}:
            raise ValidationError("Não é possível recolher esta locação porque a entrega ainda não foi confirmada.")

    @transaction.atomic
    def registrar_devolucao(self, retornos, responsavel="", observacao=""):
        atual = type(self).objects.select_for_update().get(pk=self.pk)
        atual.validar_novo_recolhimento()
        self.refresh_from_db()

        houve_avaria = False
        with transaction.atomic():
            itens = list(self.itens.select_for_update().order_by("id"))
            for item in itens:
                dados = retornos.get(item.id, {})
                item.registrar_retorno(
                    devolvida_boa=int(dados.get("devolvida_boa") or 0),
                    quebrada=int(dados.get("quebrada") or 0),
                    perdida=int(dados.get("perdida") or 0),
                    descartada=int(dados.get("descartada") or 0),
                    responsavel=responsavel,
                    observacao=observacao,
                )
                if item.quebrada or item.perdida or item.descartada:
                    houve_avaria = True

            if any(item.tem_pendencia_devolucao() for item in itens):
                novo_status = self.STATUS_PENDENTE_DEVOLUCAO
            elif houve_avaria:
                novo_status = self.STATUS_DEVOLVIDA_COM_AVARIA
            else:
                novo_status = self.STATUS_DEVOLVIDA

            self.status = novo_status
            self._permitir_alterar_status = True
            self.save(update_fields=["status", "atualizado_em"])
            self._permitir_alterar_status = False
            EventoLocacao.objects.create(
                locacao=self,
                tipo="devolucao",
                descricao=str(observacao or "").strip() or "Devolucao registrada.",
                responsavel=responsavel,
            )


class TarefaOperacionalLocacao(models.Model):
    TIPO_ENTREGA = "entrega"
    TIPO_RECOLHIMENTO = "recolhimento"
    TIPO_CHOICES = [
        (TIPO_ENTREGA, "Entrega"),
        (TIPO_RECOLHIMENTO, "Recolhimento"),
    ]

    STATUS_PENDENTE = "pendente"
    STATUS_PARCIAL = "parcial"
    STATUS_CONFIRMADA = "confirmada"
    STATUS_NAO_POSSIVEL = "nao_possivel"
    STATUS_RESOLVIDA_ADMIN = "resolvida_admin"
    STATUS_CONFIRMADA_SEM_CHECKLIST = "confirmada_sem_checklist"
    STATUS_CHOICES = [
        (STATUS_PENDENTE, "Pendente"),
        (STATUS_PARCIAL, "Parcial"),
        (STATUS_CONFIRMADA, "Confirmada"),
        (STATUS_NAO_POSSIVEL, "Nao foi possivel realizar"),
        (STATUS_RESOLVIDA_ADMIN, "Resolvida administrativamente"),
        (STATUS_CONFIRMADA_SEM_CHECKLIST, "Entrega confirmada sem checklist fisico"),
    ]

    locacao = models.ForeignKey(Locacao, on_delete=models.CASCADE, related_name="tarefas_operacionais")
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_PENDENTE)
    data_agendada = models.DateField()
    horario_agendado = models.TimeField(blank=True, null=True)
    confirmado_em = models.DateTimeField(blank=True, null=True)
    confirmado_por = models.CharField(max_length=120, blank=True)
    tentativa_em = models.DateTimeField(blank=True, null=True)
    tentativa_por = models.CharField(max_length=120, blank=True)
    motivo_nao_realizado = models.TextField(blank=True)
    resolvida_em = models.DateTimeField(blank=True, null=True)
    resolvida_por = models.CharField(max_length=120, blank=True)
    motivo_resolucao = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["data_agendada", "horario_agendado", "id"]
        unique_together = [("locacao", "tipo")]
        verbose_name = "Tarefa operacional de locacao"
        verbose_name_plural = "Tarefas operacionais de locacao"

    def __str__(self):
        return f"{self.get_tipo_display()} - Locacao #{self.locacao_id}"

    @property
    def pendente_operacional(self):
        return self.status in {
            self.STATUS_PENDENTE,
            self.STATUS_PARCIAL,
            self.STATUS_NAO_POSSIVEL,
        }

    def resolver_administrativamente(self, motivo, responsavel="", *,
                                     resultado="tarefa_engano", data_efetiva=None, registrado_por=""):
        motivo = str(motivo or "").strip()
        if resultado not in {"entrega_equipe", "retirada_cliente", "tarefa_engano", "recolhimento_realizado"}:
            raise ValidationError("Escolha um resultado valido para a tarefa.")
        entrega_realizada = resultado in {"entrega_equipe", "retirada_cliente"}
        recolhimento_realizado = resultado == "recolhimento_realizado"
        if recolhimento_realizado:
            motivo = "Recolhimento ja realizado. Regularizacao administrativa sem nova conferencia fisica."
        if entrega_realizada and not motivo:
            motivo = ("Entrega ja realizada pela equipe." if resultado == "entrega_equipe"
                      else "Material ja retirado pelo cliente.") + " Regularizacao administrativa sem checklist fisico."
        if not motivo or len(motivo) > 500:
            raise ValidationError("Informe um motivo de ate 500 caracteres.")
        responsavel = str(responsavel or "").strip()
        registrado_por = str(registrado_por or responsavel or "Sistema").strip()[:120]
        if entrega_realizada:
            if type(data_efetiva) is not date or data_efetiva > timezone.localdate():
                raise ValidationError("Informe uma data efetiva valida, que nao seja futura.")
            if not responsavel or len(responsavel) > 120:
                raise ValidationError("Informe o responsavel pela entrega (ate 120 caracteres).")
        with transaction.atomic():
            if recolhimento_realizado:
                # Match the pickup view and link issuer: task, then rental.
                tarefa = type(self).objects.select_for_update().get(pk=self.pk)
                locacao = Locacao.objects.select_for_update().get(pk=tarefa.locacao_id)
            else:
                locacao = Locacao.objects.select_for_update().get(pk=self.locacao_id)
                tarefa = type(self).objects.select_for_update().get(pk=self.pk)
            if recolhimento_realizado and tarefa.tipo != self.TIPO_RECOLHIMENTO:
                raise ValidationError("Este resultado e exclusivo para tarefas de recolhimento.")
            if recolhimento_realizado:
                locacao.validar_novo_recolhimento()
            regularizacao_posterior = (
                entrega_realizada and tarefa.status == self.STATUS_RESOLVIDA_ADMIN
                and locacao.status == Locacao.STATUS_RESERVADA
            )
            if not tarefa.pendente_operacional and not regularizacao_posterior:
                raise ValidationError("Esta tarefa ja foi encerrada.")
            if entrega_realizada:
                if tarefa.tipo != self.TIPO_ENTREGA:
                    raise ValidationError("Recolhimento exige conferencia real; nao pode regularizar entrega.")
                if (locacao.status not in {Locacao.STATUS_RESERVADA, Locacao.STATUS_SAIU_PARA_ENTREGA}
                        or locacao.entrega_confirmada()
                        or locacao.eventos.filter(tipo__in=["entregue", "checklist_entrega_confirmada"]).exists()
                        or tarefa.confirmado_em):
                    raise ValidationError("Esta locacao nao possui uma entrega reservada sem confirmacao.")
                recolhimento = locacao.tarefas_operacionais.filter(tipo=self.TIPO_RECOLHIMENTO).first()
                if (locacao.conferencias_recolhimento.exists()
                        or (recolhimento and not recolhimento.pendente_operacional)):
                    raise ValidationError("Recolhimento ja encerrado ou conferido; revise o historico da locacao.")
                descricao = (
                    f"Regularizacao sem checklist fisico. Resultado: {resultado}. "
                    f"Data efetiva: {data_efetiva.isoformat()}. Motivo: {motivo}. "
                    f"Regularizado por: {registrado_por}."
                )
                if locacao.status == Locacao.STATUS_RESERVADA:
                    locacao.marcar_saiu_para_entrega(responsavel, descricao)
                locacao.confirmar_entrega(responsavel, descricao)
                from .services import obter_ou_criar_tarefa_operacional
                obter_ou_criar_tarefa_operacional(locacao, self.TIPO_RECOLHIMENTO)
            anterior = tarefa.status
            agora = timezone.now()
            tarefa.status = self.STATUS_RESOLVIDA_ADMIN
            if not regularizacao_posterior:
                tarefa.resolvida_em = agora
                tarefa.resolvida_por = registrado_por
                tarefa.motivo_resolucao = motivo
                tarefa.save(update_fields=[
                    "status", "resolvida_em", "resolvida_por",
                    "motivo_resolucao", "atualizado_em",
                ])
            EventoLocacao.objects.create(
                locacao_id=tarefa.locacao_id,
                tipo="tarefa_resolvida_admin",
                responsavel=registrado_por,
                descricao=(
                    f"Resolucao administrativa da tarefa #{tarefa.pk}.\n"
                    f"Tipo: {tarefa.tipo}\nStatus anterior: {anterior}\n"
                    f"Data/hora: {timezone.localtime(agora).isoformat()}\n"
                    f"Responsavel: {responsavel or tarefa.resolvida_por}\nMotivo: {motivo}\n"
                    f"Regularizado por: {registrado_por}\n"
                    f"Resultado: {resultado}\nData efetiva: {data_efetiva or 'nao se aplica'}\n"
                    f"Regularizacao posterior: {regularizacao_posterior}\n"
                    "Encerramento da pendencia sem confirmar checklist fisico."
                ),
            )
        self.refresh_from_db()
        return self

    def confirmar(self, responsavel="", observacao=""):
        if not self.pendente_operacional:
            raise ValidationError("Esta tarefa operacional ja foi confirmada.")

        responsavel = str(responsavel or "").strip()
        observacao = str(observacao or "").strip()
        agora = timezone.now()

        with transaction.atomic():
            tarefa = TarefaOperacionalLocacao.objects.select_for_update().select_related("locacao").get(pk=self.pk)
            if not tarefa.pendente_operacional:
                raise ValidationError("Esta tarefa operacional ja foi confirmada.")

            locacao = tarefa.locacao
            if tarefa.tipo == self.TIPO_ENTREGA:
                if locacao.status == Locacao.STATUS_RESERVADA:
                    locacao.marcar_saiu_para_entrega(responsavel=responsavel, observacao="Saida registrada pela checklist operacional.")
                    locacao.refresh_from_db()
                if locacao.status != Locacao.STATUS_SAIU_PARA_ENTREGA:
                    raise ValidationError("Esta locacao nao possui entrega pendente.")
                locacao.confirmar_entrega(responsavel=responsavel, observacao=observacao)
                evento_tipo = "checklist_entrega_confirmada"
                descricao_padrao = "Entrega confirmada pela checklist operacional."
            elif tarefa.tipo == self.TIPO_RECOLHIMENTO:
                locacao.validar_novo_recolhimento()
                evento_tipo = "checklist_recolhimento_confirmado"
                descricao_padrao = "Recolhimento confirmado pela checklist operacional."
            else:
                raise ValidationError("Tipo de tarefa operacional invalido.")

            tarefa.status = self.STATUS_CONFIRMADA
            tarefa.confirmado_em = agora
            tarefa.confirmado_por = responsavel
            tarefa.save(update_fields=["status", "confirmado_em", "confirmado_por", "atualizado_em"])
            EventoLocacao.objects.create(
                locacao=locacao,
                tipo=evento_tipo,
                descricao=observacao or descricao_padrao,
                responsavel=responsavel,
            )

        self.refresh_from_db()
        return self

    def confirmar_entrega_realizada(self, funcionario, usuario):
        """Registra a entrega, sem declarar envio de WhatsApp ou conferencia."""
        if not usuario.is_authenticated:
            raise ValidationError("Autentique-se para confirmar a entrega.")
        with transaction.atomic():
            locacao = Locacao.objects.select_for_update().get(pk=self.locacao_id)
            tarefa = type(self).objects.select_for_update().get(pk=self.pk)
            if tarefa.tipo != self.TIPO_ENTREGA or not tarefa.pendente_operacional:
                raise ValidationError("Esta entrega ja foi encerrada ou nao e uma tarefa de entrega.")
            if tarefa.status == self.STATUS_PARCIAL or locacao.conferencias_entrega.exists():
                raise ValidationError("A entrega possui conferencia parcial. Registre o restante pelo checklist fisico.")
            if locacao.status not in {Locacao.STATUS_RESERVADA, Locacao.STATUS_SAIU_PARA_ENTREGA}:
                raise ValidationError("A locacao nao esta aguardando confirmacao de entrega.")
            agora = timezone.now()
            descricao = (
                f"Entrega realizada. Funcionario: {funcionario.nome} (#{funcionario.pk}). "
                f"Confirmada por: {usuario.get_username()} (usuario #{usuario.pk}). "
                f"Data/hora: {timezone.localtime(agora).isoformat()}. "
                "Sem declaracao de envio de WhatsApp e sem criar conferencia fisica."
            )
            if locacao.status == Locacao.STATUS_RESERVADA:
                locacao.marcar_saiu_para_entrega(funcionario.nome, descricao)
                locacao.refresh_from_db()
            locacao.confirmar_entrega(funcionario.nome, descricao)
            tarefa.status = self.STATUS_CONFIRMADA_SEM_CHECKLIST
            tarefa.confirmado_em = agora
            tarefa.confirmado_por = usuario.get_username()[:120]
            tarefa.save(update_fields=["status", "confirmado_em", "confirmado_por", "atualizado_em"])
            EventoLocacao.objects.create(locacao=locacao, tipo="entrega_confirmada_operacional",
                responsavel=tarefa.confirmado_por, descricao=descricao)
            from .services import obter_ou_criar_tarefa_operacional
            obter_ou_criar_tarefa_operacional(locacao, self.TIPO_RECOLHIMENTO)
        self.refresh_from_db()
        return self

    def confirmar_entrega_checklist_enviado(self, responsavel, modalidade):
        """Confirma entrega ja realizada sem fabricar uma conferencia fisica."""
        modalidades = {"equipe": "Entrega realizada pela equipe", "retirada_cliente": "Retirada pelo cliente no deposito"}
        responsavel = str(responsavel or "").strip()[:120]
        if not responsavel:
            raise ValidationError("Informe quem confirmou o envio do checklist.")
        if modalidade not in modalidades:
            raise ValidationError("Escolha entrega pela equipe ou retirada pelo cliente.")
        with transaction.atomic():
            locacao = Locacao.objects.select_for_update().get(pk=self.locacao_id)
            tarefa = type(self).objects.select_for_update().get(pk=self.pk)
            if tarefa.tipo != self.TIPO_ENTREGA:
                raise ValidationError("Esta acao so pode confirmar o envio do checklist de entrega.")
            if tarefa.status in {self.STATUS_CONFIRMADA, self.STATUS_CONFIRMADA_SEM_CHECKLIST, self.STATUS_RESOLVIDA_ADMIN}:
                raise ValidationError("A entrega ja foi encerrada.")
            if tarefa.status == self.STATUS_PARCIAL or locacao.conferencias_entrega.exists():
                raise ValidationError("A entrega possui conferencia parcial. Registre o restante pelo checklist fisico.")
            if locacao.status not in {Locacao.STATUS_RESERVADA, Locacao.STATUS_SAIU_PARA_ENTREGA}:
                raise ValidationError("A locacao nao esta aguardando confirmacao de entrega.")

            agora = timezone.now()
            descricao = (
                "Entrega confirmada apos declaracao de que os materiais ja foram entregues "
                "e o checklist enviado ao cliente. "
                f"Modalidade: {modalidades[modalidade]}. Responsavel pelo registro: {responsavel}. "
                f"Confirmada em: {timezone.localtime(agora).isoformat()}. "
                "Nao foi criada conferencia fisica."
            )
            if locacao.status == Locacao.STATUS_RESERVADA:
                locacao.marcar_saiu_para_entrega(responsavel, "Saida confirmada no registro de envio do checklist.")
                locacao.refresh_from_db()
            locacao.confirmar_entrega(responsavel, descricao)

            tarefa.status = self.STATUS_CONFIRMADA_SEM_CHECKLIST
            tarefa.confirmado_em = agora
            tarefa.confirmado_por = responsavel
            tarefa.save(update_fields=["status", "confirmado_em", "confirmado_por", "atualizado_em"])
            EventoLocacao.objects.create(
                locacao=locacao,
                tipo="entrega_confirmada_checklist_enviado",
                descricao=descricao,
                responsavel=responsavel,
            )
            from .services import obter_ou_criar_tarefa_operacional
            obter_ou_criar_tarefa_operacional(locacao, self.TIPO_RECOLHIMENTO)
        self.refresh_from_db()
        return self

    def registrar_nao_possivel(self, motivo="", responsavel=""):
        motivo = str(motivo or "").strip()
        if not motivo:
            raise ValidationError("Informe o motivo/observacao para manter a pendencia.")
        # Use the saved state, not a potentially stale instance. Match the lock
        # order of operational delivery: rental first, then its task.
        with transaction.atomic():
            locacao = Locacao.objects.select_for_update().get(pk=self.locacao_id)
            tarefa = type(self).objects.select_for_update().get(pk=self.pk)
            if not tarefa.pendente_operacional or locacao.status in {
                Locacao.STATUS_CANCELADA, Locacao.STATUS_DEVOLVIDA,
                Locacao.STATUS_DEVOLVIDA_COM_AVARIA,
            }:
                raise ValidationError("Esta tarefa ja foi encerrada. Registre uma correcao antes de alterar.")

            tarefa.status = self.STATUS_NAO_POSSIVEL
            tarefa.tentativa_em = timezone.now()
            tarefa.tentativa_por = str(responsavel or "").strip()[:120]
            tarefa.motivo_nao_realizado = motivo
            tarefa.save(update_fields=[
                "status", "tentativa_em", "tentativa_por",
                "motivo_nao_realizado", "atualizado_em",
            ])
            EventoLocacao.objects.create(
                locacao=locacao,
                tipo=f"checklist_{tarefa.tipo}_nao_possivel",
                descricao=motivo,
                responsavel=tarefa.tentativa_por,
            )
        self.refresh_from_db()
        return self


class ConferenciaEntregaLocacao(models.Model):
    SITUACAO_PARCIAL = "parcial"
    SITUACAO_COMPLETA = "completa"
    SITUACAO_CHOICES = [
        (SITUACAO_PARCIAL, "Entrega parcial"),
        (SITUACAO_COMPLETA, "Entrega completa"),
    ]

    RELACAO_CLIENTE = "cliente"
    RELACAO_FUNCIONARIO = "funcionario"
    RELACAO_CASEIRO = "caseiro"
    RELACAO_FAMILIAR = "familiar"
    RELACAO_OUTRO = "outro"
    RELACAO_CHOICES = [
        (RELACAO_CLIENTE, "Cliente"),
        (RELACAO_FUNCIONARIO, "Funcionario"),
        (RELACAO_CASEIRO, "Caseiro"),
        (RELACAO_FAMILIAR, "Familiar"),
        (RELACAO_OUTRO, "Outro"),
    ]
    RELACAO_ENTREGA_LABELS = {
        RELACAO_CLIENTE: "Cliente",
        RELACAO_FUNCIONARIO: "Funcionário",
        RELACAO_CASEIRO: "Caseiro",
        RELACAO_FAMILIAR: "Familiar",
        RELACAO_OUTRO: "Outro",
    }

    ESTADO_BOM = "bom"
    ESTADO_RESSALVA = "ressalva"
    ESTADO_CHOICES = [
        (ESTADO_BOM, "Em bom estado"),
        (ESTADO_RESSALVA, "Entregue com ressalva"),
    ]

    locacao = models.ForeignKey(
        Locacao,
        on_delete=models.CASCADE,
        related_name="conferencias_entrega",
    )
    tarefa = models.ForeignKey(
        TarefaOperacionalLocacao,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="conferencias_entrega",
    )

    previsto_mesas = models.PositiveIntegerField()
    previsto_cadeiras = models.PositiveIntegerField()
    previsto_jogos = models.PositiveIntegerField(default=0)
    previsto_mesas_avulsas = models.PositiveIntegerField(default=0)
    previsto_cadeiras_avulsas = models.PositiveIntegerField(default=0)

    entregue_mesas = models.PositiveIntegerField()
    entregue_cadeiras = models.PositiveIntegerField()
    entregue_jogos = models.PositiveIntegerField(default=0)
    entregue_mesas_avulsas = models.PositiveIntegerField(default=0)
    entregue_cadeiras_avulsas = models.PositiveIntegerField(default=0)

    acumulado_mesas = models.PositiveIntegerField()
    acumulado_cadeiras = models.PositiveIntegerField()
    acumulado_jogos = models.PositiveIntegerField(default=0)
    acumulado_mesas_avulsas = models.PositiveIntegerField(default=0)
    acumulado_cadeiras_avulsas = models.PositiveIntegerField(default=0)

    pendente_mesas = models.PositiveIntegerField()
    pendente_cadeiras = models.PositiveIntegerField()
    pendente_jogos = models.PositiveIntegerField(default=0)
    pendente_mesas_avulsas = models.PositiveIntegerField(default=0)
    pendente_cadeiras_avulsas = models.PositiveIntegerField(default=0)

    situacao = models.CharField(
        max_length=20,
        choices=SITUACAO_CHOICES,
    )

    recebedor_nome = models.CharField(max_length=160)
    recebedor_relacao = models.CharField(
        max_length=20,
        choices=RELACAO_CHOICES,
    )
    recebedor_relacao_outro = models.CharField(
        max_length=120,
        blank=True,
    )

    estado_material = models.CharField(
        max_length=20,
        choices=ESTADO_CHOICES,
    )
    justificativa_parcial = models.TextField(blank=True)
    previsao_conclusao = models.DateTimeField(blank=True, null=True)
    observacao = models.TextField(blank=True)
    responsavel = models.CharField(max_length=120)

    mensagem_whatsapp_snapshot = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em", "-id"]
        verbose_name = "Conferencia de entrega de locacao"
        verbose_name_plural = "Conferencias de entrega de locacao"

    def __str__(self):
        return (
            f"{self.get_situacao_display()} - "
            f"Locacao #{self.locacao_id} - Conferencia #{self.id}"
        )

    @property
    def recebedor_cargo_display(self):
        if self.recebedor_relacao == self.RELACAO_OUTRO:
            return self.recebedor_relacao_outro or "Outro"
        return self.RELACAO_ENTREGA_LABELS.get(
            self.recebedor_relacao,
            self.get_recebedor_relacao_display(),
        )

    def clean(self):
        erros = {}

        if self.entregue_mesas == 0 and self.entregue_cadeiras == 0:
            erros["entregue_mesas"] = (
                "Informe pelo menos um material entregue."
            )

        if self.acumulado_mesas > self.previsto_mesas:
            erros["acumulado_mesas"] = (
                "O total acumulado de mesas nao pode superar o previsto."
            )

        if self.acumulado_cadeiras > self.previsto_cadeiras:
            erros["acumulado_cadeiras"] = (
                "O total acumulado de cadeiras nao pode superar o previsto."
            )

        for campo in [
            "jogos",
            "mesas_avulsas",
            "cadeiras_avulsas",
        ]:
            previsto = getattr(self, f"previsto_{campo}")
            acumulado = getattr(self, f"acumulado_{campo}")
            pendente = getattr(self, f"pendente_{campo}")
            if acumulado > previsto:
                erros[f"acumulado_{campo}"] = (
                    "O total entregue nao pode superar o contratado."
                )
            if pendente != previsto - acumulado:
                erros[f"pendente_{campo}"] = (
                    "A quantidade pendente esta inconsistente."
                )

        if self.pendente_mesas != self.previsto_mesas - self.acumulado_mesas:
            erros["pendente_mesas"] = (
                "A quantidade pendente de mesas esta inconsistente."
            )

        if (
            self.pendente_cadeiras
            != self.previsto_cadeiras - self.acumulado_cadeiras
        ):
            erros["pendente_cadeiras"] = (
                "A quantidade pendente de cadeiras esta inconsistente."
            )

        if self.situacao == self.SITUACAO_PARCIAL:
            if self.pendente_mesas == 0 and self.pendente_cadeiras == 0:
                erros["situacao"] = (
                    "Entrega parcial precisa possuir material pendente."
                )
            if not str(self.justificativa_parcial or "").strip():
                erros["justificativa_parcial"] = (
                    "Informe a justificativa da entrega parcial."
                )
            if not self.previsao_conclusao:
                erros["previsao_conclusao"] = (
                    "Informe a previsao para completar a entrega."
                )

        if self.situacao == self.SITUACAO_COMPLETA:
            if self.pendente_mesas or self.pendente_cadeiras:
                erros["situacao"] = (
                    "Entrega completa nao pode possuir material pendente."
                )

        if (
            self.recebedor_relacao == self.RELACAO_OUTRO
            and not str(self.recebedor_relacao_outro or "").strip()
        ):
            erros["recebedor_relacao_outro"] = (
                "Informe o cargo ou funcao da pessoa que recebeu."
            )

        if (
            self.estado_material == self.ESTADO_RESSALVA
            and not str(self.observacao or "").strip()
        ):
            erros["observacao"] = (
                "Explique a ressalva sobre o estado do material."
            )

        if not str(self.recebedor_nome or "").strip():
            erros["recebedor_nome"] = "Informe quem recebeu o material."

        if not str(self.responsavel or "").strip():
            erros["responsavel"] = (
                "Informe o funcionario responsavel pela entrega."
            )

        if erros:
            raise ValidationError(erros)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError(
                "Uma conferencia de entrega ja registrada nao pode ser alterada."
            )
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def registrar(cls, tarefa, dados, calculos):
        agora = timezone.now()

        with transaction.atomic():
            tarefa = (
                TarefaOperacionalLocacao.objects
                .select_for_update()
                .select_related("locacao")
                .get(pk=tarefa.pk)
            )
            locacao = (
                Locacao.objects
                .select_for_update()
                .prefetch_related("itens", "conferencias_entrega")
                .get(pk=tarefa.locacao_id)
            )

            if tarefa.tipo != TarefaOperacionalLocacao.TIPO_ENTREGA:
                raise ValidationError(
                    "Esta tarefa nao corresponde a uma entrega."
                )

            if not tarefa.pendente_operacional:
                raise ValidationError(
                    "Esta entrega ja foi confirmada."
                )

            if locacao.status == Locacao.STATUS_RESERVADA:
                locacao.marcar_saiu_para_entrega(
                    responsavel=dados["responsavel"],
                    observacao=(
                        "Saida registrada pelo checklist "
                        "detalhado de entrega."
                    ),
                )
                locacao.refresh_from_db()

            if locacao.status != Locacao.STATUS_SAIU_PARA_ENTREGA:
                raise ValidationError(
                    "Esta locacao nao possui entrega pendente."
                )

            previsto_itens = locacao.quantidades_contratadas()
            previsto = Locacao.necessidades_quantidades_contratadas(
                previsto_itens
            )

            acumulados = locacao.conferencias_entrega.aggregate(
                mesas=models.Sum("entregue_mesas"),
                cadeiras=models.Sum("entregue_cadeiras"),
                jogos=models.Sum("entregue_jogos"),
                mesas_avulsas=models.Sum("entregue_mesas_avulsas"),
                cadeiras_avulsas=models.Sum("entregue_cadeiras_avulsas"),
            )
            acumulado_anterior_mesas = int(
                acumulados["mesas"] or 0
            )
            acumulado_anterior_cadeiras = int(
                acumulados["cadeiras"] or 0
            )
            acumulado_anterior_itens = {
                "jogos": int(acumulados["jogos"] or 0),
                "mesas_avulsas": int(acumulados["mesas_avulsas"] or 0),
                "cadeiras_avulsas": int(acumulados["cadeiras_avulsas"] or 0),
            }

            entregues_itens = {
                "jogos": int(dados.get("entregue_jogos") or 0),
                "mesas_avulsas": int(
                    dados.get("entregue_mesas_avulsas") or 0
                ),
                "cadeiras_avulsas": int(
                    dados.get("entregue_cadeiras_avulsas") or 0
                ),
            }
            entregues_fisicos = (
                Locacao.necessidades_quantidades_contratadas(
                    entregues_itens
                )
            )
            entregue_mesas = entregues_fisicos["mesas"]
            entregue_cadeiras = entregues_fisicos["cadeiras"]

            acumulado_mesas = (
                acumulado_anterior_mesas + entregue_mesas
            )
            acumulado_cadeiras = (
                acumulado_anterior_cadeiras + entregue_cadeiras
            )
            acumulado_itens = {
                chave: acumulado_anterior_itens[chave] + entregues_itens[chave]
                for chave in previsto_itens
            }

            if acumulado_mesas > previsto["mesas"]:
                raise ValidationError(
                    "A quantidade entregue de mesas esta maior "
                    "que a prevista no termo."
                )

            if acumulado_cadeiras > previsto["cadeiras"]:
                raise ValidationError(
                    "A quantidade entregue de cadeiras esta maior "
                    "que a prevista no termo."
                )

            for chave, texto in [
                ("jogos", "jogos"),
                ("mesas_avulsas", "mesas avulsas"),
                ("cadeiras_avulsas", "cadeiras"),
            ]:
                if acumulado_itens[chave] > previsto_itens[chave]:
                    raise ValidationError(
                        "A quantidade entregue esta maior que a "
                        "contratada para "
                        f"{texto}. Existe material excedente; "
                        "o excedente devera voltar ou ser tratado "
                        "por ajuste posterior."
                    )

            if entregue_mesas == 0 and entregue_cadeiras == 0:
                raise ValidationError(
                    "Informe pelo menos um material entregue."
                )

            pendente_mesas = previsto["mesas"] - acumulado_mesas
            pendente_cadeiras = (
                previsto["cadeiras"] - acumulado_cadeiras
            )
            pendente_itens = {
                chave: previsto_itens[chave] - acumulado_itens[chave]
                for chave in previsto_itens
            }
            parcial = any(valor > 0 for valor in pendente_itens.values())

            if parcial:
                situacao = cls.SITUACAO_PARCIAL
                if not str(
                    dados.get("justificativa_parcial") or ""
                ).strip():
                    raise ValidationError(
                        "Informe a justificativa da entrega parcial."
                    )
                if not dados.get("previsao_conclusao"):
                    raise ValidationError(
                        "Informe a previsao para completar a entrega."
                    )
            else:
                situacao = cls.SITUACAO_COMPLETA

            relacao_codigo = dados["recebedor_relacao"]
            relacao_texto = cls.RELACAO_ENTREGA_LABELS.get(
                relacao_codigo,
                relacao_codigo,
            )
            if relacao_codigo == cls.RELACAO_OUTRO:
                relacao_texto = dados["recebedor_relacao_outro"]

            linhas = [
                f"Conferencia da locacao #{locacao.id}",
                "",
                (
                    f"Material conferido com "
                    f"{dados['recebedor_nome']}, "
                    f"{str(relacao_texto).lower()}."
                ),
                "",
                (
                    f"Previsto: {previsto['mesas']} mesa(s) "
                    f"e {previsto['cadeiras']} cadeira(s)."
                ),
                (
                    "Contratado: "
                    f"{previsto_itens['jogos']} jogo(s), "
                    f"{previsto_itens['mesas_avulsas']} mesa(s) avulsa(s) e "
                    f"{previsto_itens['cadeiras_avulsas']} cadeira(s)."
                ),
                (
                    "Entregue agora: "
                    f"{entregues_itens['jogos']} jogo(s), "
                    f"{entregues_itens['mesas_avulsas']} mesa(s) avulsa(s) e "
                    f"{entregues_itens['cadeiras_avulsas']} cadeira(s)."
                ),
                (
                    "Total entregue: "
                    f"{acumulado_itens['jogos']} jogo(s), "
                    f"{acumulado_itens['mesas_avulsas']} mesa(s) avulsa(s) e "
                    f"{acumulado_itens['cadeiras_avulsas']} cadeira(s)."
                ),
                (
                    "Pendente: "
                    f"{pendente_itens['jogos']} jogo(s), "
                    f"{pendente_itens['mesas_avulsas']} mesa(s) avulsa(s) e "
                    f"{pendente_itens['cadeiras_avulsas']} cadeira(s)."
                ),
            ]

            if parcial:
                previsao_local = timezone.localtime(
                    dados["previsao_conclusao"]
                )
                linhas.append(
                    "Previsao para completar: "
                    f"{previsao_local:%d/%m/%Y as %H:%M}."
                )

            linhas.extend([
                (
                    "Estado do material: "
                    f"{dict(cls.ESTADO_CHOICES).get(dados['estado_material'])}."
                ),
                (
                    "Responsavel pela entrega: "
                    f"{dados['responsavel']}."
                ),
            ])

            observacao = str(
                dados.get("observacao") or ""
            ).strip()
            if observacao:
                linhas.append(f"Observacao: {observacao}")

            mensagem = "\n".join(linhas)

            conferencia = cls.objects.create(
                locacao=locacao,
                tarefa=tarefa,
                previsto_mesas=previsto["mesas"],
                previsto_cadeiras=previsto["cadeiras"],
                previsto_jogos=previsto_itens["jogos"],
                previsto_mesas_avulsas=previsto_itens["mesas_avulsas"],
                previsto_cadeiras_avulsas=previsto_itens["cadeiras_avulsas"],
                entregue_mesas=entregue_mesas,
                entregue_cadeiras=entregue_cadeiras,
                entregue_jogos=entregues_itens["jogos"],
                entregue_mesas_avulsas=entregues_itens["mesas_avulsas"],
                entregue_cadeiras_avulsas=entregues_itens["cadeiras_avulsas"],
                acumulado_mesas=acumulado_mesas,
                acumulado_cadeiras=acumulado_cadeiras,
                acumulado_jogos=acumulado_itens["jogos"],
                acumulado_mesas_avulsas=acumulado_itens["mesas_avulsas"],
                acumulado_cadeiras_avulsas=acumulado_itens["cadeiras_avulsas"],
                pendente_mesas=pendente_mesas,
                pendente_cadeiras=pendente_cadeiras,
                pendente_jogos=pendente_itens["jogos"],
                pendente_mesas_avulsas=pendente_itens["mesas_avulsas"],
                pendente_cadeiras_avulsas=pendente_itens["cadeiras_avulsas"],
                situacao=situacao,
                recebedor_nome=str(
                    dados["recebedor_nome"]
                ).strip(),
                recebedor_relacao=relacao_codigo,
                recebedor_relacao_outro=str(
                    dados.get("recebedor_relacao_outro") or ""
                ).strip(),
                estado_material=dados["estado_material"],
                justificativa_parcial=str(
                    dados.get("justificativa_parcial") or ""
                ).strip(),
                previsao_conclusao=(
                    dados.get("previsao_conclusao")
                    if parcial
                    else None
                ),
                observacao=observacao,
                responsavel=str(dados["responsavel"]).strip(),
                mensagem_whatsapp_snapshot=mensagem,
            )

            if parcial:
                previsao_local = timezone.localtime(
                    dados["previsao_conclusao"]
                )
                tarefa.status = (
                    TarefaOperacionalLocacao.STATUS_PARCIAL
                )
                tarefa.data_agendada = previsao_local.date()
                tarefa.horario_agendado = previsao_local.time().replace(
                    second=0,
                    microsecond=0,
                )
                tarefa.confirmado_em = None
                tarefa.confirmado_por = ""
                tarefa.save(update_fields=[
                    "status",
                    "data_agendada",
                    "horario_agendado",
                    "confirmado_em",
                    "confirmado_por",
                    "atualizado_em",
                ])
                evento_tipo = "checklist_entrega_parcial"
                descricao = (
                    "Entrega parcial registrada. Pendente: "
                    f"{pendente_itens['jogos']} jogo(s), "
                    f"{pendente_itens['mesas_avulsas']} mesa(s) avulsa(s) e "
                    f"{pendente_itens['cadeiras_avulsas']} cadeira(s)."
                )
            else:
                tarefa.status = (
                    TarefaOperacionalLocacao.STATUS_CONFIRMADA
                )
                tarefa.confirmado_em = agora
                tarefa.confirmado_por = str(
                    dados["responsavel"]
                ).strip()
                tarefa.save(update_fields=[
                    "status",
                    "confirmado_em",
                    "confirmado_por",
                    "atualizado_em",
                ])
                locacao.confirmar_entrega(
                    responsavel=dados["responsavel"],
                    observacao=(
                        "Entrega completa confirmada pelo "
                        "checklist detalhado."
                    ),
                )
                evento_tipo = "checklist_entrega_completa"
                descricao = (
                    "Entrega completa confirmada pelo "
                    "checklist detalhado."
                )

            EventoLocacao.objects.create(
                locacao=locacao,
                tipo=evento_tipo,
                descricao=descricao,
                responsavel=dados["responsavel"],
            )

        return conferencia


class ConferenciaRecolhimentoLocacao(models.Model):
    comprovante_token_hash = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)
    comprovante_expira_em = models.DateTimeField(null=True, blank=True, editable=False)
    comprovante_revogado_em = models.DateTimeField(null=True, blank=True, editable=False)
    SITUACAO_PARCIAL = "parcial"
    SITUACAO_COMPLETA = "completa"
    SITUACAO_CHOICES = [
        (SITUACAO_PARCIAL, "Recolhimento parcial"),
        (SITUACAO_COMPLETA, "Recolhimento completo"),
    ]

    locacao = models.ForeignKey(
        Locacao,
        on_delete=models.CASCADE,
        related_name="conferencias_recolhimento",
    )
    tarefa = models.ForeignKey(
        TarefaOperacionalLocacao,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="conferencias_recolhimento",
    )

    previsto_mesas = models.PositiveIntegerField()
    previsto_cadeiras = models.PositiveIntegerField()

    boa_mesas = models.PositiveIntegerField(default=0)
    boa_cadeiras = models.PositiveIntegerField(default=0)
    quebrada_mesas = models.PositiveIntegerField(default=0)
    quebrada_cadeiras = models.PositiveIntegerField(default=0)
    perdida_mesas = models.PositiveIntegerField(default=0)
    perdida_cadeiras = models.PositiveIntegerField(default=0)
    descartada_mesas = models.PositiveIntegerField(default=0)
    descartada_cadeiras = models.PositiveIntegerField(default=0)

    acumulado_boa_mesas = models.PositiveIntegerField(default=0)
    acumulado_boa_cadeiras = models.PositiveIntegerField(default=0)
    acumulado_quebrada_mesas = models.PositiveIntegerField(default=0)
    acumulado_quebrada_cadeiras = models.PositiveIntegerField(default=0)
    acumulado_perdida_mesas = models.PositiveIntegerField(default=0)
    acumulado_perdida_cadeiras = models.PositiveIntegerField(default=0)
    acumulado_descartada_mesas = models.PositiveIntegerField(default=0)
    acumulado_descartada_cadeiras = models.PositiveIntegerField(default=0)

    pendente_mesas = models.PositiveIntegerField()
    pendente_cadeiras = models.PositiveIntegerField()

    situacao = models.CharField(
        max_length=20,
        choices=SITUACAO_CHOICES,
    )

    pessoa_local_nome = models.CharField(max_length=160)
    pessoa_local_relacao = models.CharField(
        max_length=20,
        choices=ConferenciaEntregaLocacao.RELACAO_CHOICES,
    )
    pessoa_local_relacao_outro = models.CharField(
        max_length=120,
        blank=True,
    )

    justificativa_parcial = models.TextField(blank=True)
    previsao_conclusao = models.DateTimeField(
        blank=True,
        null=True,
    )
    observacao = models.TextField(blank=True)
    responsavel = models.CharField(max_length=120)

    mensagem_whatsapp_snapshot = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em", "-id"]
        verbose_name = "Conferencia de recolhimento de locacao"
        verbose_name_plural = (
            "Conferencias de recolhimento de locacao"
        )

    def __str__(self):
        return (
            f"{self.get_situacao_display()} - "
            f"Locacao #{self.locacao_id} - "
            f"Conferencia #{self.id}"
        )

    @staticmethod
    def totais_entregues(locacao):
        conferencias = locacao.conferencias_entrega.all()

        if conferencias.exists():
            totais = conferencias.aggregate(
                mesas=models.Sum("entregue_mesas"),
                cadeiras=models.Sum("entregue_cadeiras"),
            )
            return {
                "mesas": int(totais["mesas"] or 0),
                "cadeiras": int(totais["cadeiras"] or 0),
            }

        return Locacao.necessidades_itens(
            [
                {
                    "tipo": item.tipo,
                    "quantidade": item.quantidade,
                }
                for item in locacao.itens.all()
            ]
        )

    @staticmethod
    def totais_recolhidos(locacao):
        totais = locacao.conferencias_recolhimento.aggregate(
            boa_mesas=models.Sum("boa_mesas"),
            boa_cadeiras=models.Sum("boa_cadeiras"),
            quebrada_mesas=models.Sum("quebrada_mesas"),
            quebrada_cadeiras=models.Sum("quebrada_cadeiras"),
            perdida_mesas=models.Sum("perdida_mesas"),
            perdida_cadeiras=models.Sum("perdida_cadeiras"),
            descartada_mesas=models.Sum("descartada_mesas"),
            descartada_cadeiras=models.Sum("descartada_cadeiras"),
        )
        return {
            chave: int(valor or 0)
            for chave, valor in totais.items()
        }

    def clean(self):
        erros = {}

        atual_mesas = (
            self.boa_mesas
            + self.quebrada_mesas
            + self.perdida_mesas
            + self.descartada_mesas
        )
        atual_cadeiras = (
            self.boa_cadeiras
            + self.quebrada_cadeiras
            + self.perdida_cadeiras
            + self.descartada_cadeiras
        )

        if atual_mesas == 0 and atual_cadeiras == 0:
            erros["boa_mesas"] = (
                "Informe pelo menos uma mesa ou cadeira."
            )

        encerrado_mesas = (
            self.acumulado_boa_mesas
            + self.acumulado_quebrada_mesas
            + self.acumulado_perdida_mesas
            + self.acumulado_descartada_mesas
        )
        encerrado_cadeiras = (
            self.acumulado_boa_cadeiras
            + self.acumulado_quebrada_cadeiras
            + self.acumulado_perdida_cadeiras
            + self.acumulado_descartada_cadeiras
        )

        if encerrado_mesas > self.previsto_mesas:
            erros["pendente_mesas"] = (
                "O recolhimento de mesas supera o entregue."
            )

        if encerrado_cadeiras > self.previsto_cadeiras:
            erros["pendente_cadeiras"] = (
                "O recolhimento de cadeiras supera o entregue."
            )

        if (
            self.pendente_mesas
            != self.previsto_mesas - encerrado_mesas
        ):
            erros["pendente_mesas"] = (
                "A quantidade pendente de mesas esta inconsistente."
            )

        if (
            self.pendente_cadeiras
            != self.previsto_cadeiras - encerrado_cadeiras
        ):
            erros["pendente_cadeiras"] = (
                "A quantidade pendente de cadeiras esta inconsistente."
            )

        if self.situacao == self.SITUACAO_PARCIAL:
            if not self.pendente_mesas and not self.pendente_cadeiras:
                erros["situacao"] = (
                    "Recolhimento parcial precisa ter material pendente."
                )
            if not str(
                self.justificativa_parcial or ""
            ).strip():
                erros["justificativa_parcial"] = (
                    "Informe a justificativa do recolhimento parcial."
                )
            if not self.previsao_conclusao:
                erros["previsao_conclusao"] = (
                    "Informe quando o recolhimento sera concluido."
                )

        if self.situacao == self.SITUACAO_COMPLETA:
            if self.pendente_mesas or self.pendente_cadeiras:
                erros["situacao"] = (
                    "Recolhimento completo nao pode ter pendencia."
                )

        if not str(self.pessoa_local_nome or "").strip():
            erros["pessoa_local_nome"] = (
                "Informe com quem o material foi conferido."
            )

        if (
            self.pessoa_local_relacao
            == ConferenciaEntregaLocacao.RELACAO_OUTRO
            and not str(
                self.pessoa_local_relacao_outro or ""
            ).strip()
        ):
            erros["pessoa_local_relacao_outro"] = (
                "Informe a relacao da pessoa com o cliente."
            )

        if not str(self.responsavel or "").strip():
            erros["responsavel"] = (
                "Informe o funcionario responsavel."
            )

        if erros:
            raise ValidationError(erros)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError(
                "Uma conferencia de recolhimento registrada "
                "nao pode ser alterada."
            )
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def registrar(cls, tarefa, dados, *, regularizacao_administrativa=False):
        agora = timezone.now()

        with transaction.atomic():
            tarefa = (
                TarefaOperacionalLocacao.objects
                .select_for_update()
                .select_related("locacao")
                .get(pk=tarefa.pk)
            )
            locacao = (
                Locacao.objects
                .select_for_update()
                .prefetch_related(
                    "itens",
                    "conferencias_entrega",
                    "conferencias_recolhimento",
                )
                .get(pk=tarefa.locacao_id)
            )

            if (
                tarefa.tipo
                != TarefaOperacionalLocacao.TIPO_RECOLHIMENTO
            ):
                raise ValidationError(
                    "Esta tarefa nao corresponde a um recolhimento."
                )

            regularizando = regularizacao_administrativa and tarefa.status == TarefaOperacionalLocacao.STATUS_RESOLVIDA_ADMIN
            if not tarefa.pendente_operacional and not regularizando:
                raise ValidationError(
                    "Este recolhimento ja foi concluido."
                )

            locacao.validar_novo_recolhimento()

            previsto = cls.totais_entregues(locacao)
            anterior = cls.totais_recolhidos(locacao)

            atuais = {
                "boa_mesas": int(dados.get("boa_mesas") or 0),
                "boa_cadeiras": int(
                    dados.get("boa_cadeiras") or 0
                ),
                "quebrada_mesas": int(
                    dados.get("quebrada_mesas") or 0
                ),
                "quebrada_cadeiras": int(
                    dados.get("quebrada_cadeiras") or 0
                ),
                "perdida_mesas": int(
                    dados.get("perdida_mesas") or 0
                ),
                "perdida_cadeiras": int(
                    dados.get("perdida_cadeiras") or 0
                ),
                "descartada_mesas": int(
                    dados.get("descartada_mesas") or 0
                ),
                "descartada_cadeiras": int(
                    dados.get("descartada_cadeiras") or 0
                ),
            }

            if any(valor < 0 for valor in atuais.values()):
                raise ValidationError(
                    "As quantidades nao podem ser negativas."
                )

            atual_total_mesas = sum(
                valor
                for chave, valor in atuais.items()
                if chave.endswith("_mesas")
            )
            atual_total_cadeiras = sum(
                valor
                for chave, valor in atuais.items()
                if chave.endswith("_cadeiras")
            )

            if atual_total_mesas == 0 and atual_total_cadeiras == 0:
                raise ValidationError(
                    "Informe pelo menos uma mesa ou cadeira."
                )

            acumulados = {
                chave: anterior[chave] + atuais[chave]
                for chave in atuais
            }

            encerrado_mesas = sum(
                valor
                for chave, valor in acumulados.items()
                if chave.endswith("_mesas")
            )
            encerrado_cadeiras = sum(
                valor
                for chave, valor in acumulados.items()
                if chave.endswith("_cadeiras")
            )

            if encerrado_mesas > previsto["mesas"]:
                raise ValidationError(
                    "A quantidade de mesas supera o total entregue."
                )

            if encerrado_cadeiras > previsto["cadeiras"]:
                raise ValidationError(
                    "A quantidade de cadeiras supera o total entregue."
                )

            pendente_mesas = previsto["mesas"] - encerrado_mesas
            pendente_cadeiras = (
                previsto["cadeiras"] - encerrado_cadeiras
            )
            parcial = bool(
                pendente_mesas or pendente_cadeiras
            )

            justificativa = str(
                dados.get("justificativa_parcial") or ""
            ).strip()
            previsao = dados.get("previsao_conclusao")

            if parcial and not justificativa:
                raise ValidationError(
                    "Informe a justificativa do recolhimento parcial."
                )

            if parcial and not previsao:
                raise ValidationError(
                    "Informe quando o recolhimento sera concluido."
                )

            relacao_codigo = dados["pessoa_local_relacao"]
            relacao_texto = dict(
                ConferenciaEntregaLocacao.RELACAO_CHOICES
            ).get(relacao_codigo, relacao_codigo)

            if (
                relacao_codigo
                == ConferenciaEntregaLocacao.RELACAO_OUTRO
            ):
                relacao_texto = str(
                    dados.get("pessoa_local_relacao_outro") or ""
                ).strip()

            linhas = [
                f"Conferencia do recolhimento da locacao #{locacao.id}",
                "",
                (
                    "Material conferido com "
                    f"{dados['pessoa_local_nome']}, "
                    f"{str(relacao_texto).lower()}."
                ),
                "",
                (
                    f"Entregue ao cliente: "
                    f"{previsto['mesas']} mesa(s) e "
                    f"{previsto['cadeiras']} cadeira(s)."
                ),
                (
                    ('Confirmado em bom estado nesta regularização: ' if regularizando else 'Recolhido em bom estado agora: ')
                    +
                    f"{atuais['boa_mesas']} mesa(s) e "
                    f"{atuais['boa_cadeiras']} cadeira(s)."
                ),
                (
                    f"Quebrado: "
                    f"{atuais['quebrada_mesas']} mesa(s) e "
                    f"{atuais['quebrada_cadeiras']} cadeira(s)."
                ),
                (
                    f"Perdido: "
                    f"{atuais['perdida_mesas']} mesa(s) e "
                    f"{atuais['perdida_cadeiras']} cadeira(s)."
                ),
                (
                    f"Descartado: "
                    f"{atuais['descartada_mesas']} mesa(s) e "
                    f"{atuais['descartada_cadeiras']} cadeira(s)."
                ),
                (
                    f"Pendente: {pendente_mesas} mesa(s) e "
                    f"{pendente_cadeiras} cadeira(s)."
                ),
            ]

            if parcial:
                previsao_local = timezone.localtime(previsao)
                linhas.append(
                    "Previsao para concluir: "
                    f"{previsao_local:%d/%m/%Y as %H:%M}."
                )

            observacao = str(
                dados.get("observacao") or ""
            ).strip()
            if observacao:
                linhas.append(f"Observacao: {observacao}")

            responsavel = str(
                dados["responsavel"]
            ).strip()
            linhas.append(
                f"Responsavel pelo recolhimento: {responsavel}."
            )

            conferencia = cls.objects.create(
                locacao=locacao,
                tarefa=tarefa,
                previsto_mesas=previsto["mesas"],
                previsto_cadeiras=previsto["cadeiras"],
                pendente_mesas=pendente_mesas,
                pendente_cadeiras=pendente_cadeiras,
                situacao=(
                    cls.SITUACAO_PARCIAL
                    if parcial
                    else cls.SITUACAO_COMPLETA
                ),
                pessoa_local_nome=str(
                    dados["pessoa_local_nome"]
                ).strip(),
                pessoa_local_relacao=relacao_codigo,
                pessoa_local_relacao_outro=str(
                    dados.get(
                        "pessoa_local_relacao_outro"
                    ) or ""
                ).strip(),
                justificativa_parcial=justificativa,
                previsao_conclusao=(
                    previsao if parcial else None
                ),
                observacao=observacao,
                responsavel=responsavel,
                mensagem_whatsapp_snapshot="\n".join(linhas),
                **atuais,
                **{
                    f"acumulado_{chave}": valor
                    for chave, valor in acumulados.items()
                },
            )

            baixas = [
                (
                    "quebrada",
                    MovimentoEstoqueLocacao.TIPO_BAIXA_QUEBRA,
                ),
                (
                    "perdida",
                    MovimentoEstoqueLocacao.TIPO_BAIXA_PERDA,
                ),
                (
                    "descartada",
                    MovimentoEstoqueLocacao.TIPO_BAIXA_DESCARTE,
                ),
            ]

            for prefixo, tipo_movimento in baixas:
                quantidade_mesas = atuais[
                    f"{prefixo}_mesas"
                ]
                quantidade_cadeiras = atuais[
                    f"{prefixo}_cadeiras"
                ]

                if quantidade_mesas:
                    MovimentoEstoqueLocacao.registrar(
                        item=MovimentoEstoqueLocacao.ITEM_MESA,
                        tipo=tipo_movimento,
                        quantidade=quantidade_mesas,
                        responsavel=responsavel,
                        observacao=(
                            observacao
                            or f"Recolhimento da locacao #{locacao.id}."
                        ),
                        locacao=locacao,
                    )

                if quantidade_cadeiras:
                    MovimentoEstoqueLocacao.registrar(
                        item=MovimentoEstoqueLocacao.ITEM_CADEIRA,
                        tipo=tipo_movimento,
                        quantidade=quantidade_cadeiras,
                        responsavel=responsavel,
                        observacao=(
                            observacao
                            or f"Recolhimento da locacao #{locacao.id}."
                        ),
                        locacao=locacao,
                    )

            if parcial:
                previsao_local = timezone.localtime(previsao)
                tarefa.status = (
                    TarefaOperacionalLocacao.STATUS_PARCIAL
                )
                tarefa.data_agendada = previsao_local.date()
                tarefa.horario_agendado = (
                    previsao_local.time().replace(
                        second=0,
                        microsecond=0,
                    )
                )
                tarefa.confirmado_em = None
                tarefa.confirmado_por = ""
                locacao.status = (
                    Locacao.STATUS_PENDENTE_DEVOLUCAO
                )
                evento_tipo = "checklist_recolhimento_parcial"
                descricao = (
                    "Recolhimento parcial registrado. "
                    f"Pendente: {pendente_mesas} mesa(s) e "
                    f"{pendente_cadeiras} cadeira(s)."
                )
            else:
                tarefa.status = (
                    TarefaOperacionalLocacao.STATUS_CONFIRMADA
                )
                tarefa.confirmado_em = agora
                tarefa.confirmado_por = responsavel

                houve_avaria = any(
                    acumulados[chave] > 0
                    for chave in acumulados
                    if (
                        chave.startswith("quebrada_")
                        or chave.startswith("perdida_")
                        or chave.startswith("descartada_")
                    )
                )
                locacao.status = (
                    Locacao.STATUS_DEVOLVIDA_COM_AVARIA
                    if houve_avaria
                    else Locacao.STATUS_DEVOLVIDA
                )
                evento_tipo = "checklist_recolhimento_completo"
                descricao = (
                    "Recolhimento completo registrado pelo "
                    "checklist detalhado."
                )

            if not regularizando:
                tarefa.save(update_fields=[
                    "status", "data_agendada", "horario_agendado",
                    "confirmado_em", "confirmado_por", "atualizado_em",
                ])
            else:
                descricao += (' Conferência posterior ao encerramento administrativo, preservado no histórico. '
                    'Confirmação atual das quantidades; horário histórico do recolhimento não informado.')

            locacao._permitir_alterar_status = True
            locacao.save(
                update_fields=["status", "atualizado_em"]
            )
            locacao._permitir_alterar_status = False

            EventoLocacao.objects.create(
                locacao=locacao,
                tipo=evento_tipo,
                descricao=descricao,
                responsavel=responsavel,
            )

        return conferencia


class ItemLocacao(models.Model):
    TIPO_JOGO = "jogo"
    TIPO_MESA_AVULSA = "mesa_avulsa"
    TIPO_CADEIRA_AVULSA = "cadeira_avulsa"
    TIPO_CHOICES = [
        (TIPO_JOGO, "Jogo"),
        (TIPO_MESA_AVULSA, "Mesa avulsa"),
        (TIPO_CADEIRA_AVULSA, "Cadeira avulsa"),
    ]

    locacao = models.ForeignKey(Locacao, on_delete=models.CASCADE, related_name="itens")
    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES)
    quantidade = models.PositiveIntegerField()
    preco_diaria_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    diarias = models.PositiveIntegerField()
    valor_total = models.DecimalField(max_digits=12, decimal_places=2)
    ajuste_manual = models.BooleanField(default=False)
    devolvida_boa = models.PositiveIntegerField(default=0)
    quebrada = models.PositiveIntegerField(default=0)
    perdida = models.PositiveIntegerField(default=0)
    descartada = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]
        verbose_name = "Item de locacao"
        verbose_name_plural = "Itens de locacao"

    def __str__(self):
        return f"{self.get_tipo_display()} - Locacao #{self.locacao_id}"

    @property
    def unitario_aproximado(self):
        return self.valor_total != self.quantidade * self.diarias * self.preco_diaria_snapshot

    def necessidade_estoque(self):
        if self.tipo == self.TIPO_JOGO:
            return {
                "mesas": self.quantidade * ConfiguracaoLocacao.JOGO_MESAS,
                "cadeiras": self.quantidade * ConfiguracaoLocacao.JOGO_CADEIRAS,
            }
        if self.tipo == self.TIPO_MESA_AVULSA:
            return {"mesas": self.quantidade, "cadeiras": 0}
        if self.tipo == self.TIPO_CADEIRA_AVULSA:
            return {"mesas": 0, "cadeiras": self.quantidade}
        return {"mesas": 0, "cadeiras": 0}

    def quantidade_encerrada(self):
        return self.devolvida_boa + self.quebrada + self.perdida + self.descartada

    def quantidade_pendente(self):
        return max(self.quantidade - self.quantidade_encerrada(), 0)

    def tem_pendencia_devolucao(self):
        return self.quantidade_pendente() > 0

    def necessidade_pendente(self):
        return self._necessidade_para_quantidade(self.quantidade_pendente())

    def _necessidade_para_quantidade(self, quantidade):
        if self.tipo == self.TIPO_JOGO:
            return {
                "mesas": quantidade * ConfiguracaoLocacao.JOGO_MESAS,
                "cadeiras": quantidade * ConfiguracaoLocacao.JOGO_CADEIRAS,
            }
        if self.tipo == self.TIPO_MESA_AVULSA:
            return {"mesas": quantidade, "cadeiras": 0}
        if self.tipo == self.TIPO_CADEIRA_AVULSA:
            return {"mesas": 0, "cadeiras": quantidade}
        return {"mesas": 0, "cadeiras": 0}

    @transaction.atomic
    def registrar_retorno(self, devolvida_boa=0, quebrada=0, perdida=0, descartada=0, responsavel="", observacao=""):
        locacao = Locacao.objects.select_for_update().get(pk=self.locacao_id)
        locacao.validar_novo_recolhimento()
        type(self).objects.select_for_update().get(pk=self.pk)
        self.refresh_from_db()
        incrementos = {
            "devolvida_boa": int(devolvida_boa or 0),
            "quebrada": int(quebrada or 0),
            "perdida": int(perdida or 0),
            "descartada": int(descartada or 0),
        }
        if any(valor < 0 for valor in incrementos.values()):
            raise ValidationError("Quantidades de devolucao nao podem ser negativas.")
        if sum(incrementos.values()) > self.quantidade_pendente():
            raise ValidationError("A devolucao nao pode superar a quantidade pendente do item.")

        baixas = [
            ("quebrada", MovimentoEstoqueLocacao.TIPO_BAIXA_QUEBRA),
            ("perdida", MovimentoEstoqueLocacao.TIPO_BAIXA_PERDA),
            ("descartada", MovimentoEstoqueLocacao.TIPO_BAIXA_DESCARTE),
        ]
        for campo, tipo_movimento in baixas:
            quantidade = incrementos[campo]
            if quantidade <= 0:
                continue
            necessidade = self._necessidade_para_quantidade(quantidade)
            if necessidade["mesas"]:
                MovimentoEstoqueLocacao.registrar(
                    item=MovimentoEstoqueLocacao.ITEM_MESA,
                    tipo=tipo_movimento,
                    quantidade=necessidade["mesas"],
                    responsavel=responsavel or "Sistema",
                    observacao=observacao or f"Baixa vinculada a locacao #{self.locacao_id}.",
                    locacao=self.locacao,
                    item_locacao=self,
                )
            if necessidade["cadeiras"]:
                MovimentoEstoqueLocacao.registrar(
                    item=MovimentoEstoqueLocacao.ITEM_CADEIRA,
                    tipo=tipo_movimento,
                    quantidade=necessidade["cadeiras"],
                    responsavel=responsavel or "Sistema",
                    observacao=observacao or f"Baixa vinculada a locacao #{self.locacao_id}.",
                    locacao=self.locacao,
                    item_locacao=self,
                )

        for campo, valor in incrementos.items():
            setattr(self, campo, getattr(self, campo) + valor)
        self.save(update_fields=["devolvida_boa", "quebrada", "perdida", "descartada"])


class AutorizacaoRecolhimento(models.Model):
    """Revocable bearer capability for exactly one physical pickup conference."""
    tarefa = models.ForeignKey(TarefaOperacionalLocacao, on_delete=models.PROTECT, related_name='autorizacoes_recolhimento')
    funcionario = models.ForeignKey('estoque.Funcionario', on_delete=models.PROTECT)
    emitida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField()
    revogada_em = models.DateTimeField(null=True, blank=True)
    conferencia = models.OneToOneField(ConferenciaRecolhimentoLocacao, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        permissions = [('autorizar_recolhimento', 'Pode autorizar links individuais de recolhimento')]


class OperacaoReserva(models.Model):
    """Recibo durável. IDs históricos não impedem a exclusão legítima da reserva."""
    uuid = models.UUIDField(primary_key=True, editable=False)
    usuario_id = models.PositiveBigIntegerField()
    ambito = models.CharField(max_length=64)
    dispositivo = models.UUIDField()
    digest = models.CharField(max_length=64)
    alvo = models.PositiveBigIntegerField(default=0)
    estado = models.CharField(max_length=16)
    reserva = models.PositiveBigIntegerField(null=True)
    pagamento = models.PositiveBigIntegerField(null=True)
    criada_em = models.DateTimeField(auto_now_add=True)


class EventoLocacao(models.Model):
    locacao = models.ForeignKey(Locacao, on_delete=models.CASCADE, related_name="eventos")
    tipo = models.CharField(max_length=40)
    descricao = models.TextField(blank=True)
    responsavel = models.CharField(max_length=120, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em", "-id"]
        verbose_name = "Evento de locacao"
        verbose_name_plural = "Eventos de locacao"

    def __str__(self):
        return f"{self.tipo} - Locacao #{self.locacao_id}"


class CorrecaoPagamentoLocacao(models.Model):
    """Immutable evidence; PagamentoLocacao remains the current financial projection."""
    pagamento = models.ForeignKey('PagamentoLocacao', on_delete=models.PROTECT, related_name='correcoes')
    operacao_uuid = models.UUIDField(unique=True, editable=False)
    versao_anterior = models.CharField(max_length=64, editable=False)
    requisicao_hash = models.CharField(max_length=64, editable=False)
    antes = models.JSONField(editable=False)
    depois = models.JSONField(editable=False)
    motivo = models.TextField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    usuario_nome = models.CharField(max_length=150, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)
    movimento_original = models.ForeignKey(MovimentoFinanceiro, on_delete=models.PROTECT, related_name='+')
    estorno = models.OneToOneField(MovimentoFinanceiro, on_delete=models.PROTECT, related_name='+')
    movimento_novo = models.OneToOneField(MovimentoFinanceiro, on_delete=models.PROTECT, related_name='+')
    recibo_anterior_html = models.TextField(editable=False)
    recibo_corrigido_html = models.TextField(editable=False)

    class Meta:
        ordering = ['criado_em', 'pk']
        constraints = [models.UniqueConstraint(fields=['pagamento', 'versao_anterior'],
                                               name='locacao_correcao_versao_unica')]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Uma correção auditada não pode ser alterada.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Uma correção auditada não pode ser excluída.')


class PagamentoLocacao(models.Model):
    FORMA_DINHEIRO = "dinheiro"
    FORMA_PIX = "pix"
    FORMA_CARTAO = "cartao"
    FORMA_OUTRO = "outro"
    FORMA_CHOICES = [
        (FORMA_DINHEIRO, "Dinheiro"),
        (FORMA_PIX, "Pix"),
        (FORMA_CARTAO, "Cartao"),
        (FORMA_OUTRO, "Outro"),
    ]

    RECIBO_PENDENTE = "pendente"
    RECIBO_ENVIADO = "enviado"
    RECIBO_DISPENSADO = "dispensado"
    RECIBO_STATUS_CHOICES = [
        (RECIBO_PENDENTE, "Pendente"),
        (RECIBO_ENVIADO, "Enviado"),
        (RECIBO_DISPENSADO, "Dispensado / Nao enviado"),
    ]

    locacao = models.ForeignKey(Locacao, on_delete=models.CASCADE, related_name="pagamentos")
    operacao_recebimento_cliente = models.ForeignKey(
        "estoque.OperacaoRecebimentoCliente",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pagamentos_locacao",
    )
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    data_hora = models.DateTimeField(default=timezone.now)
    forma_pagamento = models.CharField(max_length=20, choices=FORMA_CHOICES)
    observacao = models.TextField(blank=True)
    responsavel = models.CharField(max_length=120, blank=True)
    movimento_financeiro = models.OneToOneField(
        MovimentoFinanceiro,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pagamento_locacao",
    )
    recibo_status = models.CharField(max_length=20, choices=RECIBO_STATUS_CHOICES, default=RECIBO_PENDENTE)
    recibo_enviado_em = models.DateTimeField(blank=True, null=True)
    recibo_enviado_por = models.CharField(max_length=120, blank=True)
    recibo_dispensado_em = models.DateTimeField(blank=True, null=True)
    recibo_dispensado_por = models.CharField(max_length=120, blank=True)
    recibo_dispensa_observacao = models.TextField(blank=True)
    recibo_token = models.UUIDField(
    default=uuid.uuid4,
    unique=True,
    editable=False,
    db_index=True,
)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data_hora", "-id"]
        verbose_name = "Pagamento de locacao"
        verbose_name_plural = "Pagamentos de locacao"

    def __str__(self):
        return f"Pagamento locacao #{self.locacao_id} - R$ {self.valor}"

    def clean(self):
        if self.valor is not None and self.valor <= Decimal("0.00"):
            raise ValidationError({"valor": "Informe um valor maior que zero."})
        if self._state.adding and not str(self.responsavel or "").strip():
            raise ValidationError({"responsavel": Locacao.RESPONSAVEL_RECEBIMENTO_OBRIGATORIO})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @staticmethod
    def conta_financeira_para_forma(forma_pagamento, criar=True):
        if forma_pagamento == PagamentoLocacao.FORMA_DINHEIRO:
            nome = "Caixa em especie"
            tipo = ContaFinanceira.TIPO_CAIXA
            aliases = ["Caixa em especie", "Caixa em espécie"]
        elif forma_pagamento == PagamentoLocacao.FORMA_CARTAO:
            nome = "Cartoes a receber"
            tipo = ContaFinanceira.TIPO_BANCO
            aliases = ["Cartoes a receber", "Cartões a receber"]
        else:
            nome = "Banco/Pix"
            tipo = ContaFinanceira.TIPO_BANCO
            aliases = ["Banco/Pix"]

        conta = (
            ContaFinanceira.objects
            .filter(ativo=True, tipo=tipo, nome__in=aliases)
            .order_by("id")
            .first()
        )
        if conta:
            return conta
        if not criar:
            return None
        return ContaFinanceira.objects.create(
            nome=nome,
            tipo=tipo,
            saldo_inicial=Decimal("0.00"),
            ativo=True,
        )

    def criar_movimento_financeiro(self, *, conta_verificada=None):
        if self.movimento_financeiro_id:
            return self.movimento_financeiro
        conta = conta_verificada or self.conta_financeira_para_forma(self.forma_pagamento)
        if not conta:
            return None
        movimento = MovimentoFinanceiro.objects.create(
            conta=conta,
            tipo=MovimentoFinanceiro.TIPO_ENTRADA,
            valor=self.valor,
            data=timezone.localtime(self.data_hora).date(),
            descricao=f"Receita de locacao #{self.locacao_id} - {self.locacao.nome_contratante}",
            operador=self.responsavel,
            origem="locacao",
        )
        self.movimento_financeiro = movimento
        self.save(update_fields=["movimento_financeiro"])
        return movimento

    def confirmar_recibo_enviado(self, responsavel=""):
        if self.recibo_status == self.RECIBO_ENVIADO:
            return
        self.recibo_status = self.RECIBO_ENVIADO
        self.recibo_enviado_em = timezone.now()
        self.recibo_enviado_por = str(responsavel or "").strip()
        self.save(update_fields=["recibo_status", "recibo_enviado_em", "recibo_enviado_por"])
        EventoLocacao.objects.create(
            locacao=self.locacao,
            tipo="recibo_enviado",
            descricao=f"Recibo do pagamento #{self.id} confirmado como enviado.",
            responsavel=self.recibo_enviado_por,
        )

    def dispensar_recibo(self, responsavel="", observacao=""):
        self.recibo_status = self.RECIBO_DISPENSADO
        self.recibo_dispensado_em = timezone.now()
        self.recibo_dispensado_por = str(responsavel or "").strip()
        self.recibo_dispensa_observacao = str(observacao or "").strip()
        self.save(update_fields=[
            "recibo_status",
            "recibo_dispensado_em",
            "recibo_dispensado_por",
            "recibo_dispensa_observacao",
        ])
        EventoLocacao.objects.create(
            locacao=self.locacao,
            tipo="recibo_dispensado",
            descricao=self.recibo_dispensa_observacao or f"Recibo do pagamento #{self.id} dispensado.",
            responsavel=self.recibo_dispensado_por,
        )


class RegistroCobrancaLocacao(models.Model):
    TIPO_WHATSAPP = "whatsapp"
    TIPO_TELEFONE = "telefone"
    TIPO_VISITA = "visita"
    TIPO_OUTRO = "outro"
    TIPO_CHOICES = [
        (TIPO_WHATSAPP, "WhatsApp"),
        (TIPO_TELEFONE, "Ligacao"),
        (TIPO_VISITA, "Visita"),
        (TIPO_OUTRO, "Outro"),
    ]

    STATUS_CONTATADO = "contatado"
    STATUS_PENDENTE = "pendente"
    STATUS_SEM_RESPOSTA = "sem_resposta"
    STATUS_PROMESSA_PAGAMENTO = "promessa_pagamento"
    STATUS_RESOLVIDO = "resolvido"
    STATUS_OUTRO = "outro"
    STATUS_CHOICES = [
        (STATUS_PENDENTE, "Pendente"),
        (STATUS_CONTATADO, "Contatado"),
        (STATUS_SEM_RESPOSTA, "Nao atendeu"),
        (STATUS_PROMESSA_PAGAMENTO, "Promessa de pagamento"),
        (STATUS_RESOLVIDO, "Resolvido"),
        (STATUS_OUTRO, "Outro"),
    ]

    locacao = models.ForeignKey(Locacao, on_delete=models.CASCADE, related_name="registros_cobranca")
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES)
    observacao = models.TextField(blank=True)
    criado_por_nome = models.CharField(max_length=150, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em", "-id"]
        verbose_name = "Registro de cobranca de locacao"
        verbose_name_plural = "Registros de cobranca de locacoes"

    def __str__(self):
        return f"Cobranca locacao #{self.locacao_id} - {self.get_tipo_display()}"

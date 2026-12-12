from django import forms
from django.utils import timezone
from .services import funcionarios_operacionais_locacoes

from estoque.models import Cliente, Funcionario

from .models import (
    ConferenciaEntregaLocacao,
    ConferenciaRecolhimentoLocacao,
    ConfiguracaoLocacao,
    FaixaPrecoLocacao,
    ItemLocacao,
    Locacao,
    MovimentoEstoqueLocacao,
    PagamentoLocacao,
)


class ConfiguracaoLocacaoForm(forms.ModelForm):
    class Meta:
        model = ConfiguracaoLocacao
        fields = [
            "total_mesas",
            "total_cadeiras",
            "preco_mesa_avulsa_diaria",
            "preco_cadeira_avulsa_diaria",
            "valor_reposicao_cadeira",
            "valor_reposicao_mesa",
        ]
        widgets = {
            "total_mesas": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "total_cadeiras": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "preco_mesa_avulsa_diaria": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
            "preco_cadeira_avulsa_diaria": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
            "valor_reposicao_cadeira": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
            "valor_reposicao_mesa": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in ["total_mesas", "total_cadeiras"]:
            if self.instance.pk and getattr(self.instance, campo) is not None:
                self.fields[campo].disabled = True
                self.fields[campo].help_text = "Saldo bloqueado. Use Registrar movimentacao."


class FaixaPrecoLocacaoForm(forms.ModelForm):
    class Meta:
        model = FaixaPrecoLocacao
        fields = ["preco_jogo_diaria"]
        widgets = {
            "preco_jogo_diaria": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
        }


class MovimentoEstoqueLocacaoForm(forms.Form):
    item = forms.ChoiceField(
        choices=MovimentoEstoqueLocacao.ITEM_CHOICES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    tipo = forms.ChoiceField(
        choices=MovimentoEstoqueLocacao.TIPO_CHOICES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    quantidade = forms.IntegerField(
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "1", "step": "1"}),
    )
    saldo_contado = forms.IntegerField(
        required=False,
        min_value=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "1"}),
    )
    responsavel = forms.ModelChoiceField(
        queryset=Funcionario.objects.none(),
        empty_label="Selecione o responsavel",
        widget=forms.Select(
            attrs={"class": "form-select"}
        ),
    )

    observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = (
            Funcionario.objects
            .filter(
                ativo=True,
                pode_operar_sistema=True,
            )
            .order_by("nome", "id")
        )

    def clean_responsavel(self):
        funcionario = self.cleaned_data["responsavel"]
        return funcionario.nome

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get("tipo")
        quantidade = cleaned_data.get("quantidade")
        saldo_contado = cleaned_data.get("saldo_contado")
        observacao = (cleaned_data.get("observacao") or "").strip()

        if tipo == MovimentoEstoqueLocacao.TIPO_AJUSTE_INVENTARIO:
            if saldo_contado is None:
                self.add_error("saldo_contado", "Informe o saldo contado no inventario.")
            if not observacao:
                self.add_error("observacao", "Informe o motivo do ajuste de inventario.")
            cleaned_data["quantidade"] = 0
        elif quantidade is None:
            self.add_error("quantidade", "Informe a quantidade movimentada.")

        cleaned_data["observacao"] = observacao
        return cleaned_data


class LocacaoForm(forms.Form):
    tipo_pessoa = forms.ChoiceField(
        choices=Locacao.TIPO_PESSOA_CHOICES,
        initial=Locacao.TIPO_PESSOA_CLIENTE,
        widget=forms.Select(
            attrs={
                "class": "form-select",
                "autofocus": True,
            }
        ),
    )
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.filter(ativo=True).order_by("nome"),
        required=False,
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )
    pessoa_avulsa_nome = forms.CharField(
        required=False,
        max_length=160,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    pessoa_avulsa_telefone = forms.CharField(
        required=False,
        max_length=40,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    endereco_entrega = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 5,
                "data-enter-next": "id_faixa_preco",
            }
        ),
    )
    data_entrega = forms.DateField(widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}))
    horario_entrega = forms.TimeField(widget=forms.TimeInput(attrs={"class": "form-control", "type": "time"}))
    horario_previsto_devolucao = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"class": "form-control", "type": "time"}))
    data_evento = forms.DateField(widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}))
    horario_evento = forms.TimeField(widget=forms.TimeInput(attrs={"class": "form-control", "type": "time"}))
    data_prevista_devolucao = forms.DateField(
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date", "data-enter-next": "id_jogos"})
    )
    data_vencimento_saldo = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={
                "class": "form-control",
                "type": "date",
                "data-enter-next": "salvar-reserva",
            }
        ),
    )
    faixa_preco = forms.ModelChoiceField(
        queryset=FaixaPrecoLocacao.objects.filter(ativa=True).order_by("ordem", "id"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    observacao = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))
    sinal_valor = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        max_digits=12,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "inputmode": "decimal",
                "autocomplete": "off",
                "data-enter-next": "id_sinal_forma_pagamento",
            }
        ),
    )
    sinal_forma_pagamento = forms.ChoiceField(
        required=False,
        choices=[("", "Sem sinal"), *PagamentoLocacao.FORMA_CHOICES],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    sinal_observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "data-enter-next": "id_data_vencimento_saldo",
            }
        ),
    )

    sinal_responsavel = forms.ModelChoiceField(
        required=False, queryset=Funcionario.objects.none(), empty_label="Selecione o responsável",
        widget=forms.Select(attrs={"class": "form-select"}),
        error_messages={"invalid_choice": "Selecione um funcionário ativo e autorizado a operar o caixa."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sinal_responsavel"].queryset = Funcionario.operadores_do_caixa()

    def clean_sinal_responsavel(self):
        funcionario = self.cleaned_data.get("sinal_responsavel")
        return funcionario.nome if funcionario else ""

    def clean(self):
        cleaned_data = super().clean()
        tipo_pessoa = cleaned_data.get("tipo_pessoa")
        cliente = cleaned_data.get("cliente")
        pessoa_avulsa_nome = (cleaned_data.get("pessoa_avulsa_nome") or "").strip()
        pessoa_avulsa_telefone = (cleaned_data.get("pessoa_avulsa_telefone") or "").strip()
        data_entrega = cleaned_data.get("data_entrega")
        data_prevista_devolucao = cleaned_data.get("data_prevista_devolucao")
        data_vencimento_saldo = cleaned_data.get("data_vencimento_saldo")
        data_evento = cleaned_data.get("data_evento")
        sinal_valor = cleaned_data.get("sinal_valor")
        sinal_forma = cleaned_data.get("sinal_forma_pagamento")

        if tipo_pessoa == Locacao.TIPO_PESSOA_CLIENTE and not cliente:
            self.add_error("cliente", "Selecione o cliente cadastrado.")
        if tipo_pessoa == Locacao.TIPO_PESSOA_AVULSA:
            if not pessoa_avulsa_nome:
                self.add_error("pessoa_avulsa_nome", "Informe o nome da pessoa avulsa.")
            cleaned_data["cliente"] = None

        if data_entrega and data_prevista_devolucao and data_prevista_devolucao < data_entrega:
            self.add_error("data_prevista_devolucao", "A devolucao prevista nao pode ser anterior a entrega.")
        if data_entrega and data_evento and data_evento < data_entrega:
            self.add_error("data_evento", "A data do evento nao pode ser anterior a entrega.")
        if not data_vencimento_saldo and data_entrega:
            cleaned_data["data_vencimento_saldo"] = data_entrega
        if sinal_valor and sinal_valor > 0 and not sinal_forma:
            self.add_error("sinal_forma_pagamento", "Informe a forma de pagamento do sinal.")
        if sinal_valor and sinal_valor > 0 and not cleaned_data.get("sinal_responsavel") and "sinal_responsavel" not in self.errors:
            self.add_error("sinal_responsavel", Locacao.RESPONSAVEL_RECEBIMENTO_OBRIGATORIO)

        cleaned_data["pessoa_avulsa_nome"] = " ".join(pessoa_avulsa_nome.split()).title()
        cleaned_data["pessoa_avulsa_telefone"] = pessoa_avulsa_telefone
        endereco_entrega = " ".join(
            (cleaned_data.get("endereco_entrega") or "").split()
        ).title()

        cleaned_data["endereco_entrega"] = endereco_entrega
        cleaned_data["observacao"] = (cleaned_data.get("observacao") or "").strip()
        cleaned_data["sinal_observacao"] = (cleaned_data.get("sinal_observacao") or "").strip()
        return cleaned_data


class ItensLocacaoReservaForm(forms.Form):
    modo_valor = forms.ChoiceField(required=False, choices=[('unitario','Unitário'),('total','Total negociado')],
        initial='unitario', widget=forms.HiddenInput())
    total_contratado = forms.CharField(required=False, max_length=32, label='Total contratado',
        widget=forms.TextInput(attrs={'class':'form-control','inputmode':'decimal','autocomplete':'off'}))

    def clean_total_contratado(self):
        if self.data.get('modo_valor') != 'total':
            return None
        valor = self.cleaned_data.get('total_contratado')
        if not valor:
            if self.data.get('modo_valor') == 'total':
                raise forms.ValidationError('Informe o total contratado.')
            return None
        from .valores import total_monetario
        return total_monetario(valor)

    def total_negociado(self):
        return self.cleaned_data.get('total_contratado') if self.cleaned_data.get('modo_valor') == 'total' else None

    def clean(self):
        dados = super().clean()
        if dados.get('modo_valor') == 'total' and not any(dados.get(c) for c in ('jogos','mesas_avulsas','cadeiras_avulsas')):
            raise forms.ValidationError('Informe a quantidade dos itens para negociar o total.')
        return dados

    jogos = forms.IntegerField(
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "1"}),
    )
    preco_jogo_diaria = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        max_digits=10,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
    )
    mesas_avulsas = forms.IntegerField(
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "1"}),
    )
    preco_mesa_avulsa_diaria = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        max_digits=10,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
    )
    cadeiras_avulsas = forms.IntegerField(
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "1"}),
    )
    preco_cadeira_avulsa_diaria = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        max_digits=10,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
    )

    def __init__(self, *args, faixa_preco=None, configuracao=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            if faixa_preco:
                self.fields["preco_jogo_diaria"].initial = faixa_preco.preco_jogo_diaria
            if configuracao:
                self.fields["preco_mesa_avulsa_diaria"].initial = configuracao.preco_mesa_avulsa_diaria
                self.fields["preco_cadeira_avulsa_diaria"].initial = configuracao.preco_cadeira_avulsa_diaria

    def itens(self, faixa_preco, configuracao):
        dados = self.cleaned_data
        referencia = {
            "preco_jogo_diaria": faixa_preco.preco_jogo_diaria,
            "preco_mesa_avulsa_diaria": configuracao.preco_mesa_avulsa_diaria,
            "preco_cadeira_avulsa_diaria": configuracao.preco_cadeira_avulsa_diaria,
        }
        itens = []
        mapa = [
            ("jogos", "preco_jogo_diaria", ItemLocacao.TIPO_JOGO),
            ("mesas_avulsas", "preco_mesa_avulsa_diaria", ItemLocacao.TIPO_MESA_AVULSA),
            ("cadeiras_avulsas", "preco_cadeira_avulsa_diaria", ItemLocacao.TIPO_CADEIRA_AVULSA),
        ]
        for campo_qtd, campo_preco, tipo in mapa:
            quantidade = int(dados.get(campo_qtd) or 0)
            if quantidade <= 0:
                continue
            preco = dados.get(campo_preco)
            if preco is None:
                preco = referencia[campo_preco]
            itens.append({
                "tipo": tipo,
                "quantidade": quantidade,
                "preco_diaria": preco,
                "ajuste_manual": preco != referencia[campo_preco],
            })
        return itens


class CancelarLocacaoForm(forms.Form):
    responsavel = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    motivo = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )


class PagamentoLocacaoForm(forms.Form):
    valor = forms.DecimalField(
        min_value=0,
        decimal_places=2,
        max_digits=12,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
    )
    data_hora = forms.DateTimeField(
        required=False,
        widget=forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M"],
    )
    forma_pagamento = forms.ChoiceField(
        choices=PagamentoLocacao.FORMA_CHOICES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    responsavel = forms.ModelChoiceField(
        required=True,
        queryset=Funcionario.objects.none(),
        empty_label="Selecione o responsável",
        error_messages={
            "required": Locacao.RESPONSAVEL_RECEBIMENTO_OBRIGATORIO,
            "invalid_choice": "Selecione um funcionário ativo e autorizado a operar o caixa.",
        },
        widget=forms.Select(attrs={"class": "form-select",
            "oninvalid": "this.setCustomValidity('" + Locacao.RESPONSAVEL_RECEBIMENTO_OBRIGATORIO + "')",
            "onchange": "this.setCustomValidity('')"}),
    )
    observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def clean_valor(self):
        valor = self.cleaned_data["valor"]
        if valor <= 0:
            raise forms.ValidationError("Informe um valor maior que zero.")
        return valor

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = Funcionario.operadores_do_caixa()

    def clean_responsavel(self):
        funcionario = self.cleaned_data.get("responsavel")
        return funcionario.nome if funcionario else ""


class CorrecaoPagamentoLocacaoForm(PagamentoLocacaoForm):
    motivo = forms.CharField(required=True, label='Motivo da correção',
        error_messages={'required': 'Informe o motivo da correção.'},
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))
    data_hora = forms.DateTimeField(required=True,
        widget=forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        input_formats=['%Y-%m-%dT%H:%M'])

    def clean_responsavel(self):
        return self.cleaned_data['responsavel']


class VencimentoSaldoLocacaoForm(forms.Form):
    data_vencimento_saldo = forms.DateField(
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
    )
    responsavel = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )


class ReciboStatusForm(forms.Form):
    responsavel = forms.ModelChoiceField(
        queryset=Funcionario.objects.none(),
        empty_label="Selecione o responsavel",
        widget=forms.Select(
            attrs={"class": "form-select"}
        ),
    )
    observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": (
                    "Informe o motivo somente quando "
                    "o recibo nao for enviado."
                ),
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = (
            Funcionario.objects
            .filter(
                ativo=True,
                pode_operar_sistema=True,
            )
            .order_by("nome", "id")
        )

    def clean_responsavel(self):
        funcionario = self.cleaned_data["responsavel"]
        return funcionario.nome


class TermoLocacaoForm(forms.Form):
    responsavel = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )


class AcaoOperacionalLocacaoForm(forms.Form):
    responsavel = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )


class IdentificacaoOperacaoLocacaoForm(forms.Form):
    modalidade = forms.ChoiceField(required=False, label="Transporte / local da operacao",
                                  widget=forms.Select(attrs={"class": "form-select"}))
    funcionario_conferente = forms.ModelChoiceField(
        queryset=Funcionario.objects.none(), required=False, label="Funcionario que conferiu e registrou",
        empty_label="Selecione o conferente", widget=forms.Select(attrs={"class": "form-select"}),
    )
    transportador = forms.ModelChoiceField(
        queryset=Funcionario.objects.none(), required=False, label="Funcionario que transportou (quando equipe)",
        empty_label="Selecione o transportador", widget=forms.Select(attrs={"class": "form-select"}),
    )
    data_efetiva = forms.DateField(required=False, label="Data efetiva", initial=timezone.localdate,
                                 widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"))

    def __init__(self, *args, **kwargs):
        exigir_identificacao = kwargs.pop("exigir_identificacao", False)
        super().__init__(*args, **kwargs)
        if exigir_identificacao:
            for campo in ("modalidade", "funcionario_conferente", "data_efetiva"):
                self.fields[campo].required = True
        entrega = self.tipo_operacao == "entrega"
        self.fields["modalidade"].choices = (
            [("entrega_equipe", "Entrega realizada pela equipe"), ("retirada_cliente", "Cliente retirou no deposito")]
            if entrega else [("recolhimento_equipe", "Recolhimento realizado pela equipe"),
                              ("devolucao_cliente", "Cliente devolveu no deposito")]
        )
        self.fields["modalidade"].initial = "entrega_equipe" if entrega else "recolhimento_equipe"
        for campo in ("funcionario_conferente", "transportador"):
            self.fields[campo].queryset = funcionarios_operacionais_locacoes()
        if self.is_bound and self.data.get("modalidade"):
            # New UI uses a selected employee; legacy checklist links remain compatible.
            self.fields["responsavel"].required = False

    def clean(self):
        dados = super().clean()
        modalidade = dados.get("modalidade")
        if modalidade:
            conferente = dados.get("funcionario_conferente")
            if not conferente:
                self.add_error("funcionario_conferente", "Selecione quem conferiu a operacao.")
            else:
                dados["responsavel"] = conferente.nome[:120]
            if modalidade.endswith("_equipe") and not dados.get("transportador"):
                self.add_error("transportador", "Selecione quem transportou os materiais.")
            data = dados.get("data_efetiva")
            if not data or data > timezone.localdate():
                self.add_error("data_efetiva", "Informe a data efetiva, que nao seja futura.")
        return dados

    def identificar_operacao(self, dados):
        modalidade = dados.get("modalidade")
        if modalidade and not self.errors:
            transportador = dados.get("transportador")
            transporte = transportador.nome if modalidade.endswith("_equipe") else "Cliente, no deposito"
            descricao = (f"Modalidade: {dict(self.fields['modalidade'].choices)[modalidade]}. "
                         f"Data efetiva: {dados['data_efetiva'].isoformat()}. "
                         f"Transportou: {transporte}. Conferiu/registrou: {dados['responsavel']}.")
            dados["observacao"] = (str(dados.get("observacao") or "").strip() + "\n" + descricao).strip()
        return dados


class ConferenciaEntregaLocacaoForm(IdentificacaoOperacaoLocacaoForm):
    tipo_operacao = "entrega"
    entregue_jogos = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Jogos entregues",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    entregue_mesas_avulsas = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Mesas avulsas entregues",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    entregue_cadeiras_avulsas = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Cadeiras entregues",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    recebedor_nome = forms.CharField(
        max_length=160,
        label="Recebido por",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )
    recebedor_relacao = forms.ChoiceField(
        choices=[
            (
                ConferenciaEntregaLocacao.RELACAO_CLIENTE,
                "Cliente",
            ),
            (
                ConferenciaEntregaLocacao.RELACAO_FUNCIONARIO,
                "Funcionário",
            ),
            (
                ConferenciaEntregaLocacao.RELACAO_CASEIRO,
                "Caseiro",
            ),
            (
                ConferenciaEntregaLocacao.RELACAO_FAMILIAR,
                "Familiar",
            ),
            (
                ConferenciaEntregaLocacao.RELACAO_OUTRO,
                "Outro",
            ),
        ],
        label="Cargo/Função",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    recebedor_relacao_outro = forms.CharField(
        required=False,
        max_length=120,
        label="Qual cargo/função",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )
    estado_material = forms.ChoiceField(
        choices=ConferenciaEntregaLocacao.ESTADO_CHOICES,
        label="Estado do material",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    justificativa_parcial = forms.CharField(
        required=False,
        label="Justificativa da entrega parcial",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
            }
        ),
    )
    previsao_conclusao = forms.DateTimeField(
        required=False,
        label="Previsao para completar",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={
                "class": "form-control",
                "type": "datetime-local",
            },
        ),
    )
    observacao = forms.CharField(
        required=False,
        label="Observacao",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
            }
        ),
    )
    responsavel = forms.CharField(
        max_length=120,
        label="Funcionario responsavel",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )

    def __init__(self, *args, locacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.use_required_attribute = False
        self.locacao = locacao
        self._dados_calculados = None

        mensagens = {
            "entregue_jogos": "Informe a quantidade de jogos.",
            "entregue_mesas_avulsas": "Informe a quantidade de mesas.",
            "entregue_cadeiras_avulsas": "Informe a quantidade de cadeiras.",
            "recebedor_nome": "Informe quem recebeu.",
            "recebedor_relacao": "Selecione o cargo ou funcao.",
            "estado_material": "Informe o estado do material.",
            "responsavel": "Informe o funcionario responsavel.",
        }
        for nome, mensagem in mensagens.items():
            self.fields[nome].error_messages.update({
                "required": mensagem,
                "invalid": "Informe um valor valido.",
                "invalid_choice": "Selecione uma opcao valida.",
                "min_value": "A quantidade nao pode ser negativa.",
            })

        self.previsto_itens = locacao.quantidades_contratadas()
        previsto = Locacao.necessidades_quantidades_contratadas(
            self.previsto_itens
        )
        self.acumulado_itens = {
            "jogos": sum(
                conferencia.entregue_jogos
                for conferencia in locacao.conferencias_entrega.all()
            ),
            "mesas_avulsas": sum(
                conferencia.entregue_mesas_avulsas
                for conferencia in locacao.conferencias_entrega.all()
            ),
            "cadeiras_avulsas": sum(
                conferencia.entregue_cadeiras_avulsas
                for conferencia in locacao.conferencias_entrega.all()
            ),
        }
        acumulado_fisico = (
            Locacao.necessidades_quantidades_contratadas(
                self.acumulado_itens
            )
        )

        self.previsto_mesas = previsto["mesas"]
        self.previsto_cadeiras = previsto["cadeiras"]
        self.acumulado_mesas = acumulado_fisico["mesas"]
        self.acumulado_cadeiras = acumulado_fisico["cadeiras"]
        self.pendente_itens = {
            chave: max(
                self.previsto_itens[chave] - self.acumulado_itens[chave],
                0,
            )
            for chave in self.previsto_itens
        }
        self.pendente_mesas = max(
            self.previsto_mesas - self.acumulado_mesas,
            0,
        )
        self.pendente_cadeiras = max(
            self.previsto_cadeiras - self.acumulado_cadeiras,
            0,
        )
        self.fields["entregue_jogos"].required = bool(
            self.previsto_itens["jogos"]
        )
        self.fields["entregue_mesas_avulsas"].required = bool(
            self.previsto_itens["mesas_avulsas"]
        )
        self.fields["entregue_cadeiras_avulsas"].required = bool(
            self.previsto_itens["cadeiras_avulsas"]
        )

        if not self.is_bound:
            self.fields["estado_material"].initial = (
                ConferenciaEntregaLocacao.ESTADO_RESSALVA
            )
            self.fields["entregue_jogos"].initial = (
                self.pendente_itens["jogos"]
            )
            self.fields["entregue_mesas_avulsas"].initial = (
                self.pendente_itens["mesas_avulsas"]
            )
            self.fields["entregue_cadeiras_avulsas"].initial = (
                self.pendente_itens["cadeiras_avulsas"]
            )

    def clean(self):
        cleaned_data = super().clean()

        entregues_itens = {
            "jogos": int(cleaned_data.get("entregue_jogos") or 0),
            "mesas_avulsas": int(
                cleaned_data.get("entregue_mesas_avulsas") or 0
            ),
            "cadeiras_avulsas": int(
                cleaned_data.get("entregue_cadeiras_avulsas") or 0
            ),
        }
        entregues_fisicos = (
            Locacao.necessidades_quantidades_contratadas(
                entregues_itens
            )
        )
        entregue_mesas = entregues_fisicos["mesas"]
        entregue_cadeiras = entregues_fisicos["cadeiras"]

        if all(valor == 0 for valor in entregues_itens.values()):
            self.add_error(
                "entregue_jogos",
                "Informe pelo menos um material entregue.",
            )

        campos = {
            "jogos": "entregue_jogos",
            "mesas_avulsas": "entregue_mesas_avulsas",
            "cadeiras_avulsas": "entregue_cadeiras_avulsas",
        }
        for chave, campo in campos.items():
            if entregues_itens[chave] > self.pendente_itens[chave]:
                self.add_error(
                    campo,
                    (
                        "Existe material excedente. O excedente "
                        "devera voltar ou ser tratado por ajuste "
                        "posterior."
                    ),
                )

        novo_acumulado_mesas = (
            self.acumulado_mesas + entregue_mesas
        )
        novo_acumulado_cadeiras = (
            self.acumulado_cadeiras + entregue_cadeiras
        )
        novo_pendente_mesas = max(
            self.previsto_mesas - novo_acumulado_mesas,
            0,
        )
        novo_pendente_cadeiras = max(
            self.previsto_cadeiras - novo_acumulado_cadeiras,
            0,
        )
        novo_acumulado_itens = {
            chave: self.acumulado_itens[chave] + entregues_itens[chave]
            for chave in self.previsto_itens
        }
        novo_pendente_itens = {
            chave: max(
                self.previsto_itens[chave] - novo_acumulado_itens[chave],
                0,
            )
            for chave in self.previsto_itens
        }

        entrega_parcial = any(
            valor > 0
            for valor in novo_pendente_itens.values()
        )

        justificativa = (
            cleaned_data.get("justificativa_parcial") or ""
        ).strip()
        previsao = cleaned_data.get("previsao_conclusao")
        relacao = cleaned_data.get("recebedor_relacao")
        relacao_outro = (
            cleaned_data.get("recebedor_relacao_outro") or ""
        ).strip()
        estado = cleaned_data.get("estado_material")
        observacao = (
            cleaned_data.get("observacao") or ""
        ).strip()

        if entrega_parcial:
            if not justificativa:
                self.add_error(
                    "justificativa_parcial",
                    (
                        "Informe a justificativa da entrega "
                        "parcial."
                    ),
                )
            if not previsao:
                self.add_error(
                    "previsao_conclusao",
                    (
                        "Informe a previsao para completar "
                        "a entrega."
                    ),
                )

        if (
            relacao
            == ConferenciaEntregaLocacao.RELACAO_OUTRO
            and not relacao_outro
        ):
            self.add_error(
                "recebedor_relacao_outro",
                "Informe o cargo ou funcao da pessoa que recebeu.",
            )

        if (
            estado
            == ConferenciaEntregaLocacao.ESTADO_RESSALVA
            and not observacao
        ):
            self.add_error(
                "observacao",
                (
                    "Explique a ressalva sobre o estado "
                    "do material."
                ),
            )

        cleaned_data["justificativa_parcial"] = justificativa
        cleaned_data["recebedor_relacao_outro"] = relacao_outro
        cleaned_data["observacao"] = observacao

        self._dados_calculados = {
            "previsto_mesas": self.previsto_mesas,
            "previsto_cadeiras": self.previsto_cadeiras,
            "acumulado_anterior_mesas": self.acumulado_mesas,
            "acumulado_anterior_cadeiras": (
                self.acumulado_cadeiras
            ),
            "acumulado_mesas": novo_acumulado_mesas,
            "acumulado_cadeiras": novo_acumulado_cadeiras,
            "pendente_mesas": novo_pendente_mesas,
            "pendente_cadeiras": novo_pendente_cadeiras,
            "previsto_itens": dict(self.previsto_itens),
            "entregues_itens": dict(entregues_itens),
            "acumulado_itens": dict(novo_acumulado_itens),
            "pendente_itens": dict(novo_pendente_itens),
            "situacao": (
                ConferenciaEntregaLocacao.SITUACAO_PARCIAL
                if entrega_parcial
                else ConferenciaEntregaLocacao.SITUACAO_COMPLETA
            ),
        }

        return self.identificar_operacao(cleaned_data)

    def dados_conferencia(self):
        if not self.is_valid():
            raise ValueError(
                "O formulario precisa ser valido antes do calculo."
            )
        return dict(self._dados_calculados)


class NaoPossivelOperacionalLocacaoForm(forms.Form):
    responsavel = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    observacao = forms.CharField(
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def clean_observacao(self):
        observacao = (self.cleaned_data.get("observacao") or "").strip()
        if not observacao:
            raise forms.ValidationError("Informe o motivo/observacao.")
        return observacao


class ConferenciaRecolhimentoLocacaoForm(IdentificacaoOperacaoLocacaoForm):
    tipo_operacao = "recolhimento"
    boa_mesas = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Mesas recolhidas em bom estado",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    boa_cadeiras = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Cadeiras recolhidas em bom estado",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    quebrada_mesas = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Mesas quebradas",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    quebrada_cadeiras = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Cadeiras quebradas",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    perdida_mesas = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Mesas perdidas",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    perdida_cadeiras = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Cadeiras perdidas",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    descartada_mesas = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Mesas descartadas",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )
    descartada_cadeiras = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Cadeiras descartadas",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "1",
            }
        ),
    )

    pessoa_local_nome = forms.CharField(
        max_length=160,
        label="Com quem foi conferido",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )
    pessoa_local_relacao = forms.ChoiceField(
        choices=ConferenciaEntregaLocacao.RELACAO_CHOICES,
        label="Relacao com o cliente",
        widget=forms.Select(
            attrs={"class": "form-select"}
        ),
    )
    pessoa_local_relacao_outro = forms.CharField(
        required=False,
        max_length=120,
        label="Qual e a relacao",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )

    justificativa_parcial = forms.CharField(
        required=False,
        label="Justificativa do recolhimento parcial",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
            }
        ),
    )
    previsao_conclusao = forms.DateTimeField(
        required=False,
        label="Previsao para concluir",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={
                "class": "form-control",
                "type": "datetime-local",
            },
        ),
    )
    observacao = forms.CharField(
        required=False,
        label="Observacao",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
            }
        ),
    )
    responsavel = forms.CharField(
        max_length=120,
        label="Funcionario responsavel",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )

    def __init__(self, *args, locacao, operacional=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.locacao = locacao
        self.operacional = operacional
        if operacional:
            self.fields["funcionario"] = forms.ModelChoiceField(
                queryset=Funcionario.objects.filter(ativo=True).order_by("nome"),
                label="Funcionário responsável",
                widget=forms.Select(attrs={"class": "form-select"}),
                empty_label="Selecione o funcionário",
            )
            self.fields["responsavel"].required = False
            self.fields["pessoa_local_nome"].required = False
            self.fields["pessoa_local_relacao"].required = False
            self.fields["pessoa_local_relacao"].initial = ConferenciaEntregaLocacao.RELACAO_CLIENTE

        previsto = (
            ConferenciaRecolhimentoLocacao
            .totais_entregues(locacao)
        )
        recolhido = (
            ConferenciaRecolhimentoLocacao
            .totais_recolhidos(locacao)
        )

        encerrado_mesas = sum(
            valor
            for chave, valor in recolhido.items()
            if chave.endswith("_mesas")
        )
        encerrado_cadeiras = sum(
            valor
            for chave, valor in recolhido.items()
            if chave.endswith("_cadeiras")
        )

        self.previsto_mesas = previsto["mesas"]
        self.previsto_cadeiras = previsto["cadeiras"]
        self.recolhido_mesas = encerrado_mesas
        self.recolhido_cadeiras = encerrado_cadeiras
        self.pendente_mesas = max(
            self.previsto_mesas - encerrado_mesas,
            0,
        )
        self.pendente_cadeiras = max(
            self.previsto_cadeiras - encerrado_cadeiras,
            0,
        )

        if not self.is_bound:
            self.fields["boa_mesas"].initial = (
                self.pendente_mesas
            )
            self.fields["boa_cadeiras"].initial = (
                self.pendente_cadeiras
            )

    def clean(self):
        cleaned_data = super().clean()
        if self.operacional:
            funcionario = cleaned_data.get("funcionario")
            if funcionario:
                cleaned_data["responsavel"] = funcionario.nome
            cleaned_data["pessoa_local_nome"] = (cleaned_data.get("pessoa_local_nome") or self.locacao.nome_contratante).strip()
            cleaned_data["pessoa_local_relacao"] = cleaned_data.get("pessoa_local_relacao") or ConferenciaEntregaLocacao.RELACAO_CLIENTE


        campos_quantidade = [
            "boa_mesas",
            "boa_cadeiras",
            "quebrada_mesas",
            "quebrada_cadeiras",
            "perdida_mesas",
            "perdida_cadeiras",
            "descartada_mesas",
            "descartada_cadeiras",
        ]

        quantidades = {
            campo: int(cleaned_data.get(campo) or 0)
            for campo in campos_quantidade
        }

        atual_mesas = sum(
            valor
            for campo, valor in quantidades.items()
            if campo.endswith("_mesas")
        )
        atual_cadeiras = sum(
            valor
            for campo, valor in quantidades.items()
            if campo.endswith("_cadeiras")
        )

        if atual_mesas == 0 and atual_cadeiras == 0:
            self.add_error(
                "boa_mesas",
                "Informe pelo menos uma mesa ou cadeira.",
            )

        if atual_mesas > self.pendente_mesas:
            self.add_error(
                "boa_mesas",
                (
                    "A quantidade de mesas informada supera "
                    "o total que ainda esta pendente."
                ),
            )

        if atual_cadeiras > self.pendente_cadeiras:
            self.add_error(
                "boa_cadeiras",
                (
                    "A quantidade de cadeiras informada supera "
                    "o total que ainda esta pendente."
                ),
            )

        novo_pendente_mesas = max(
            self.pendente_mesas - atual_mesas,
            0,
        )
        novo_pendente_cadeiras = max(
            self.pendente_cadeiras - atual_cadeiras,
            0,
        )
        parcial = bool(
            novo_pendente_mesas or novo_pendente_cadeiras
        )

        justificativa = str(
            cleaned_data.get("justificativa_parcial") or ""
        ).strip()
        previsao = cleaned_data.get("previsao_conclusao")
        observacao = str(
            cleaned_data.get("observacao") or ""
        ).strip()
        relacao = cleaned_data.get("pessoa_local_relacao")
        relacao_outro = str(
            cleaned_data.get("pessoa_local_relacao_outro") or ""
        ).strip()

        if parcial:
            if not justificativa:
                self.add_error(
                    "justificativa_parcial",
                    (
                        "Informe a justificativa do "
                        "recolhimento parcial."
                    ),
                )
            if not previsao:
                self.add_error(
                    "previsao_conclusao",
                    (
                        "Informe quando o recolhimento "
                        "sera concluido."
                    ),
                )

        if (
            relacao
            == ConferenciaEntregaLocacao.RELACAO_OUTRO
            and not relacao_outro
        ):
            self.add_error(
                "pessoa_local_relacao_outro",
                "Informe a relacao da pessoa com o cliente.",
            )

        houve_ocorrencia = any(
            quantidades[campo] > 0
            for campo in [
                "quebrada_mesas",
                "quebrada_cadeiras",
                "perdida_mesas",
                "perdida_cadeiras",
                "descartada_mesas",
                "descartada_cadeiras",
            ]
        )

        if houve_ocorrencia and not observacao:
            self.add_error(
                "observacao",
                (
                    "Explique a quebra, perda ou descarte "
                    "registrado."
                ),
            )

        cleaned_data["justificativa_parcial"] = (
            justificativa
        )
        cleaned_data["pessoa_local_relacao_outro"] = (
            relacao_outro
        )
        cleaned_data["observacao"] = observacao

        return self.identificar_operacao(cleaned_data)


class DevolucaoLocacaoForm(forms.Form):
    responsavel = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    observacao = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def __init__(self, *args, locacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.locacao = locacao
        for item in locacao.itens.all():
            prefixo = f"item_{item.id}"
            attrs = {"class": "form-control", "min": "0", "step": "1"}
            self.fields[f"{prefixo}_boa"] = forms.IntegerField(
                required=False,
                min_value=0,
                initial=0,
                widget=forms.NumberInput(attrs=attrs),
            )
            self.fields[f"{prefixo}_quebrada"] = forms.IntegerField(
                required=False,
                min_value=0,
                initial=0,
                widget=forms.NumberInput(attrs=attrs),
            )
            self.fields[f"{prefixo}_perdida"] = forms.IntegerField(
                required=False,
                min_value=0,
                initial=0,
                widget=forms.NumberInput(attrs=attrs),
            )
            self.fields[f"{prefixo}_descartada"] = forms.IntegerField(
                required=False,
                min_value=0,
                initial=0,
                widget=forms.NumberInput(attrs=attrs),
            )

    def clean(self):
        cleaned_data = super().clean()
        for item in self.locacao.itens.all():
            prefixo = f"item_{item.id}"
            total = sum(
                cleaned_data.get(f"{prefixo}_{campo}") or 0
                for campo in ["boa", "quebrada", "perdida", "descartada"]
            )
            if total > item.quantidade_pendente():
                self.add_error(
                    f"{prefixo}_boa",
                    f"A soma informada para {item.get_tipo_display()} supera o pendente.",
                )
        return cleaned_data

    def retornos_por_item(self):
        retornos = {}
        for item in self.locacao.itens.all():
            prefixo = f"item_{item.id}"
            retornos[item.id] = {
                "devolvida_boa": self.cleaned_data.get(f"{prefixo}_boa") or 0,
                "quebrada": self.cleaned_data.get(f"{prefixo}_quebrada") or 0,
                "perdida": self.cleaned_data.get(f"{prefixo}_perdida") or 0,
                "descartada": self.cleaned_data.get(f"{prefixo}_descartada") or 0,
            }
        return retornos

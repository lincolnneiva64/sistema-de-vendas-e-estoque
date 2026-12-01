"""Change exactly one receivable due date; never synchronize its sale or payments."""
from calendar import monthrange
from datetime import date, datetime, timedelta
from uuid import uuid4

from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from estoque.models import ContaReceber, EventoVenda
from .inteligencia_clientes import coletivos_confirmados
from .resumo_dividas_cliente import STATUS_DIVIDAS_ABERTAS

SALT = 'estoque.vencimento-conta.v1'
EVENTO = 'vencimento_conta_corrigido'


def sugestao(conta):
    """Presentation only; confirmed dates take precedence over current customer defaults."""
    venda = conta.venda if conta.venda_id else None
    compra = venda.data_venda if venda else None
    if conta.data_vencimento:
        return compra, conta.data_vencimento, ''
    if venda and venda.data_vencimento:
        return compra, venda.data_vencimento, 'Sugestão: vencimento já informado na venda. Confira antes de salvar.'
    if not compra:
        return None, None, 'Data da compra não disponível. Informe o vencimento acordado com o cliente.'
    cliente = conta.cliente
    if cliente.acerto_mensal:
        dia = cliente.dia_acerto_mensal
        if not isinstance(dia, int) or not 1 <= dia <= 31:
            return compra, None, 'Cliente com acerto mensal. Confirme o dia acordado antes de informar o vencimento.'
        ano, mes = (compra.year + 1, 1) if compra.month == 12 else (compra.year, compra.month + 1)
        vencimento = date(ano, mes, min(dia, monthrange(ano, mes)[1]))
        return compra, vencimento, f'Sugestão: acerto mensal, dia {dia} do mês seguinte à compra. Confira antes de salvar.'
    prazo = cliente.prazo_padrao_dias or 7
    try:
        vencimento = compra + timedelta(days=prazo)
    except OverflowError:
        return compra, None, 'Confira o prazo cadastrado e informe o vencimento acordado.'
    origem = 'prazo cadastrado do cliente' if cliente.prazo_padrao_dias else 'padrão de 7 dias corridos após a compra'
    return compra, vencimento, f'Sugestão: {origem}' + (f' ({prazo} dias)' if cliente.prazo_padrao_dias else '') + '. Confira antes de salvar.'


def autorizado(usuario):
    return bool(usuario.is_authenticated and usuario.is_active and usuario.is_staff and usuario.is_superuser)


def validar_conta(conta):
    if (conta.status not in STATUS_DIVIDAS_ABERTAS or conta.valor_em_aberto <= 0
            or not conta.cliente_id or conta.cliente_id in coletivos_confirmados()):
        raise ValidationError('A correção está disponível apenas para contas individuais em aberto ou parcialmente pagas.')


def estado(conta):
    return {'conta': conta.pk, 'cliente': conta.cliente_id, 'venda': conta.venda_id,
            'vencimento': conta.data_vencimento.isoformat() if conta.data_vencimento else None,
            'original': f'{conta.valor_original:.2f}', 'saldo': f'{conta.valor_em_aberto:.2f}',
            'status': conta.status, 'versao': conta.atualizado_em.isoformat()}


def preparar(conta, usuario):
    if not autorizado(usuario):
        raise PermissionDenied
    validar_conta(conta)
    return signing.dumps({'usuario': usuario.pk, 'estado': estado(conta), 'operacao': uuid4().hex}, salt=SALT, compress=True)


def _descricao(conta, anterior, nova, operacao):
    antigo = date.fromisoformat(anterior).strftime('%d/%m/%Y') if anterior else 'Não informado'
    return (f'Vencimento da conta #{conta.pk} corrigido: {antigo} → {nova.strftime("%d/%m/%Y")}. '
            f'Cliente #{conta.cliente_id}; venda #{conta.venda_id or "sem vínculo"}. '
            f'Valores, saldo, recebimentos, status e outras contas preservados. Operação {operacao}.')


def _auditoria(conta, usuario, descricao):
    if conta.venda_id:
        return EventoVenda.objects.filter(venda_id=conta.venda_id, tipo_evento=EVENTO,
                                         usuario=usuario.get_username(), descricao=descricao)
    tipo = ContentType.objects.get_for_model(ContaReceber)
    return LogEntry.objects.filter(content_type=tipo, object_id=str(conta.pk),
                                   user_id=usuario.pk, action_flag=CHANGE, change_message=descricao)


@transaction.atomic
def corrigir(*, conta_id, cliente_id, usuario, confirmacao, novo_vencimento):
    if not autorizado(usuario):
        raise PermissionDenied
    if not isinstance(novo_vencimento, date) or isinstance(novo_vencimento, datetime):
        raise ValidationError('Informe uma data de vencimento válida.')
    try:
        dados = signing.loads(confirmacao, salt=SALT, max_age=3600)
    except (signing.BadSignature, TypeError, ValueError):
        raise ValidationError('Esta consulta expirou ou não é válida. Reabra a conta pelo relatório.')
    anterior = dados.get('estado', {})
    if (dados.get('usuario') != usuario.pk or anterior.get('conta') != conta_id
            or anterior.get('cliente') != cliente_id):
        raise ValidationError('A confirmação não corresponde à conta e ao cliente selecionados.')
    conta = ContaReceber.objects.select_for_update().get(pk=conta_id, cliente_id=cliente_id)
    validar_conta(conta)
    descricao = _descricao(conta, anterior.get('vencimento'), novo_vencimento, dados['operacao'])
    if anterior != estado(conta):
        # Lost response/double click: an already audited identical correction has no repeated effects.
        if conta.data_vencimento == novo_vencimento and _auditoria(conta, usuario, descricao).exists():
            return conta, False
        raise ValidationError('A conta foi alterada desde a abertura. Volte ao relatório e consulte novamente antes de corrigir.')
    if conta.data_vencimento == novo_vencimento:
        return conta, False
    conta.data_vencimento = novo_vencimento
    # One column only: preserve even the financial update timestamp; the audit has its own timestamp.
    conta.save(update_fields=['data_vencimento'])
    if conta.venda_id:
        from estoque.views import _registrar_evento_venda
        _registrar_evento_venda(conta.venda, EVENTO, descricao, usuario=usuario.get_username())
    else:
        LogEntry.objects.create(user_id=usuario.pk, content_type=ContentType.objects.get_for_model(ContaReceber),
                                object_id=str(conta.pk), object_repr=f'Conta #{conta.pk}',
                                action_flag=CHANGE, change_message=descricao)
    return conta, True

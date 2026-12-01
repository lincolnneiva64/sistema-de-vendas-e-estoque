"""Physical timing decisions never change the documentary stock ledger."""
import re

from django.db import transaction
from django.utils import timezone

from estoque.models import Venda, Compra
from .models import EventoInventario

ACAO = 'momento_fisico_decidido'


class ConflitoTemporal(ValueError):
    def __init__(self, conflito):
        self.conflito = conflito
        super().__init__(f'Movimento #{conflito["movimento"]}: momento físico não resolvido; decida ou solicite nova contagem.')


def carregar(lote):
    if not hasattr(lote, 'decisoes_temporais'):
        lote.decisoes_temporais = list(EventoInventario.objects.filter(
            rodada_id__in=lote.rodadas, acao=ACAO).order_by('-pk'))


def contexto(rodada, movimento, detalhe=None, lote=None):
    from .ajustes import assinatura, token
    match = re.fullmatch(r'(Venda|Compra) #(\d+)', movimento.referencia or '')
    documento = None
    if match:
        venda = match[1] == 'Venda'
        if lote is not None:
            documento = (lote.vendas if venda else lote.compras).get(int(match[2]))
        else:
            documento = (Venda if venda else Compra).objects.filter(pk=int(match[2])).first()
    data = getattr(documento, 'data_venda', getattr(documento, 'data_compra', None))
    retroativo = data is not None and data < timezone.localtime(rodada.ok_em).date()
    acao = detalhe.acao if detalhe else ''
    ambiguo = (retroativo or acao in {'edicao', 'cancelamento', 'sincronizacao', 'ajuste'}
        or movimento.origem in {'edicao_compra', 'estorno_compra', 'sincronizacao_firebird'})
    if not ambiguo:
        return None
    evidencia = dict(rodada=rodada.pk, versao=rodada.versao,
        ok_em=rodada.ok_em.isoformat(), sequencia_ok=rodada.sequencia_ok,
        movimento=movimento.pk, sequencia=movimento.sequencia,
        antes=str(movimento.antes), depois=str(movimento.depois),
        registrado_em=movimento.registrado_em.isoformat(),
        data_comercial=str(data), acao=acao,
        documento_atualizado=str(getattr(documento, 'atualizado_em', '')),
        documento_cancelado=bool(getattr(documento, 'cancelada', False)))
    chave = assinatura(evidencia)
    eventos = (lote.decisoes_temporais if lote is not None else
        EventoInventario.objects.filter(rodada=rodada, acao=ACAO).order_by('-pk'))
    decisao = next((e for e in eventos if e.rodada_id == rodada.pk and e.dados.get('chave') == chave), None)
    return dict(movimento=movimento.pk, referencia=movimento.referencia,
        data_comercial=data, chave=chave, evidencia=evidencia,
        previa=token(dict(tipo='momento_fisico', chave=chave, rodada=rodada.pk, movimento=movimento.pk)),
        decisao=decisao)


def aplicar(prova, conflito):
    if conflito is None:
        return prova
    decisao = conflito['decisao']
    if decisao is None or decisao.dados['decisao'] == 'incerto':
        raise ConflitoTemporal(conflito)
    prova = dict(prova, efeito_documental=prova['efeito'],
        momento_fisico=decisao.dados['decisao'], decisao_temporal=decisao.pk,
        evidencia_temporal=conflito['chave'])
    if decisao.dados['decisao'] == 'anterior':
        prova['efeito'] = '0'
    return prova


@transaction.atomic
def decidir(usuario, inventario_id, rodada_id, previa, decisao, justificativa):
    from . import ajustes, services
    from .contexto_ajustes import carregar as carregar_lote
    services.permitir(usuario, 'aprovar_ajuste')
    if decisao not in {'anterior', 'posterior', 'incerto'}:
        raise ValueError('Selecione explicitamente o momento físico, sem opção prévia.')
    justificativa = str(justificativa or '').strip()
    if not justificativa or len(justificativa) > 4000:
        raise ValueError('Informe a justificativa da decisão (até 4000 caracteres).')
    dados = ajustes.ler_token(previa)
    if dados.get('tipo') != 'momento_fisico' or dados.get('rodada') != rodada_id:
        raise ValueError('Prévia temporal inválida. Atualize a página.')
    [(rodada, produto)] = ajustes.bloquear(inventario_id, [rodada_id])
    if rodada.propostas.filter(estado='aplicado').exists():
        raise ValueError('Referência já aplicada. Preserve a auditoria e solicite nova contagem.')
    with carregar_lote([rodada], travar=True) as lote:
        from .marco_fisico import carregar as carregar_marco, validar_contagem
        carregar_marco(lote)
        validar_contagem(rodada, produto, lote)
        carregar(lote)
        movimento = next((m for m in lote.movimentos[produto.pk] if m.pk == dados.get('movimento')), None)
        conflito = contexto(rodada, movimento, lote.detalhes_marco.get(movimento.pk), lote) if movimento else None
        if not conflito or conflito['chave'] != dados.get('chave'):
            raise ValueError('Dados alterados. Atualize a prévia antes de decidir.')
        anterior = conflito['decisao']
        if anterior and anterior.dados['decisao'] == decisao and anterior.dados['justificativa'] == justificativa:
            return anterior
        nova = (services.recontar(usuario, rodada.pk,
            'Momento físico indeterminado: ' + justificativa) if decisao == 'incerto' else None)
        return EventoInventario.objects.create(inventario_id=inventario_id, rodada=rodada,
            usuario=usuario, acao=ACAO, dados=dict(chave=conflito['chave'],
                movimento=movimento.pk, decisao=decisao, justificativa=justificativa,
                evidencia=conflito['evidencia'], substitui=anterior.pk if anterior else None,
                nova_rodada=nova.pk if nova else None))

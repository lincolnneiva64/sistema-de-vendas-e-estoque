"""Origem comprovada, somente leitura e em lote; nunca inferida por dispositivo."""
import re

from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import OperacaoSincronizacao

TIPOS = {'pedido': 'modo_rua.pedido', 'recebimento': 'modo_rua.recebimento',
         'checklist': 'modo_rua.checklist_entrega'}


def _valor(objeto, campo, padrao=None):
    return objeto.get(campo, padrao) if isinstance(objeto, dict) else getattr(objeto, campo, padrao)


def _instante(valor):
    try:
        instante = parse_datetime(valor) if isinstance(valor, str) else None
    except ValueError:
        return None
    return instante if instante and timezone.is_aware(instante) else None


def comprovantes(tipo, ids):
    if not ids:
        return {}
    resultado = {}
    registros = (OperacaoSincronizacao.objects.filter(type=TIPOS[tipo], status='confirmada',
        origin='authenticated', resultado__record_id__in=list(ids))
        .annotate(instante_dispositivo=KeyTextTransform('created_at', 'comando'),
                  fase_rua=KeyTextTransform('fase', 'payload'))
        .values('operation_id', 'resultado__record_id', 'concluido_em', 'actor__username',
                'instante_dispositivo', 'fase_rua').order_by('concluido_em', 'pk'))
    for registro in registros:
        origem = dict(registro_rua=_instante(registro['instante_dispositivo']),
                      confirmado_servidor=registro['concluido_em'],
                      usuario=registro['actor__username'], referencia=str(registro['operation_id']),
                      fase=registro['fase_rua'] if tipo == 'checklist' else None)
        resultado.setdefault(registro['resultado__record_id'], []).append(origem)
    return resultado


def identificar(objetos, tipo):
    """Anexa apenas dados de apresentação aos objetos da página, sem gravar."""
    if objetos is None:
        return
    if isinstance(objetos, dict) or hasattr(objetos, '_meta'):
        objetos = [objetos]
    objetos = list(objetos)
    if not objetos:
        return
    ids = {_valor(o, 'operacao_id') or _valor(o, 'pk') or _valor(o, 'id') for o in objetos}
    ids.discard(None)
    if tipo == 'venda':
        from estoque.models import EventoVenda
        pedidos = {}
        # Referências explícitas de conversão; sem aproximação por cliente/data/total.
        eventos = EventoVenda.objects.filter(venda_id__in=ids, canal='sistema',
            tipo_evento__in=['venda_gravada', 'pedido_parcial']).values('venda_id', 'descricao', 'tipo_evento', 'usuario')
        for evento in eventos:
            if evento['tipo_evento'] == 'venda_gravada':
                match = re.fullmatch(r'Venda gravada com sucesso\. Estoque baixado para os itens vendidos\. Pedido de origem #(\d+)\.', evento['descricao'])
            else:
                match = re.match(r'^Venda gerada parcialmente a partir do Pedido #(\d+)\.\n', evento['descricao'])
            if match:
                pedidos.setdefault(evento['venda_id'], set()).add(int(match[1]))
        pedidos = {venda: next(iter(origens)) for venda, origens in pedidos.items() if len(origens) == 1}
        por_pedido = comprovantes('pedido', set(pedidos.values()))
        mapa = {venda: [dict(origem, pedido_id=pedido) for origem in por_pedido.get(pedido, [])]
                for venda, pedido in pedidos.items()}
    else:
        mapa = comprovantes(tipo, ids)
    for objeto in objetos:
        chave = _valor(objeto, 'operacao_id') or _valor(objeto, 'pk') or _valor(objeto, 'id')
        origens = mapa.get(chave, [])
        if isinstance(objeto, dict):
            objeto['origens_modo_rua'] = origens
        else:
            objeto.origens_modo_rua = origens

"""Saldos comerciais de pedidos. A entrega física pertence ao checklist."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_DOWN
from fractions import Fraction
import json
import re
from zoneinfo import ZoneInfo

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils import timezone

from estoque import models as m
from .estoque_fisico import consulta_controles, controle

BELEM = ZoneInfo('America/Belem')
ATIVOS = ('aberto', 'parcial')
ZERO = Decimal('0')
MILESIMAL = Decimal('.001')
PREFIXO = 'Pedido comercial · '
ORIGEM = 'Venda gravada com sucesso. Estoque baixado para os itens vendidos. Pedido de origem #'
PARCIAL = 'Venda gerada parcialmente a partir do Pedido #'


def hoje():
    return timezone.localdate(timezone=BELEM)


def chave(item):
    return f'{item.produto_id}:{(item.unidade or "").strip().upper()}'


def registrar(pedido, usuario, acao, **dados):
    # Auditoria do Django, sempre na mesma transação do pedido.
    if not getattr(usuario, 'is_authenticated', False):
        raise ValueError('Identifique o responsável pelo pedido.')
    LogEntry.objects.create(
        user_id=usuario.pk, content_type_id=ContentType.objects.get_for_model(m.Pedido).pk,
        object_id=str(pedido.pk), object_repr=f'Pedido #{pedido.pk}', action_flag=CHANGE,
        change_message=PREFIXO + json.dumps(dict(acao=acao, usuario=usuario.get_username(), **dados),
                                            ensure_ascii=False, default=str))


def registros(ids):
    return LogEntry.objects.filter(content_type__app_label='estoque', content_type__model='pedido',
        object_id__in=[str(pk) for pk in ids], change_message__startswith=PREFIXO
    ).order_by('-id').values_list('object_id', 'action_time', 'change_message')


def dados_log(texto):
    return json.loads(texto[len(PREFIXO):])


def historico(pedido):
    return [dict(dados_log(texto), quando=instante.astimezone(BELEM)) for _, instante, texto in registros([pedido.pk])]


def fotografia(itens):
    return [dict(id=i.pk, produto=i.produto_id, unidade=i.unidade, quantidade=str(i.quantidade),
                 preco=str(i.preco_unitario)) for i in itens]


def origem(venda):
    ids = set()
    for texto in m.EventoVenda.objects.filter(venda_id=venda.pk,
            tipo_evento__in=('venda_gravada', 'pedido_parcial')).values_list('descricao', flat=True):
        for prefixo in (ORIGEM, PARCIAL):
            match = re.fullmatch(re.escape(prefixo) + r'(\d+)\.', texto.split('\n')[0].strip())
            if match:
                ids.add(int(match[1]))
    if len(ids) > 1:
        raise ValueError('Vínculos de pedido divergentes. Confira a venda.')
    if ids:
        return m.Pedido.objects.select_for_update().get(pk=ids.pop())


def notas(pedido):
    origens = m.EventoVenda.objects.filter(
        Q(tipo_evento='venda_gravada', descricao=f'{ORIGEM}{pedido.pk}.') |
        Q(tipo_evento='pedido_parcial', descricao__startswith=f'{PARCIAL}{pedido.pk}.')
    ).values('venda_id')
    return m.Venda.objects.filter(pk__in=origens, cancelada=False, cliente_id=pedido.cliente_id)


def faturado(pedido, itens, vinculos=None):
    totais = defaultdict(Decimal)
    unidades = defaultdict(set)
    linhas = defaultdict(list)
    for i in itens:
        unidades[i.produto_id].add(chave(i))
        linhas[chave(i)].append(i.pk)
    for i in m.ItemVenda.objects.filter(venda__in=notas(pedido)).select_related('produto'):
        k = chave(i)
        qt = i.quantidade
        destinos = unidades.get(i.produto_id)
        if destinos and k not in destinos and i.produto:
            p = i.produto
            base = f'{p.pk}:{(p.unidade_venda_1 or p.unidade_compra or "").strip().upper()}'
            fracao = f'{p.pk}:{(p.unidade_venda_2 or "").strip().upper()}'
            if not p.vende_fracionado or not p.fator_conversao or len(destinos) != 1 or (
                    {k, *destinos} != {base, fracao}):
                raise ValueError(f'Confira a unidade do pedido para {p.nome}.')
            qt = qt * p.fator_conversao if k == base else qt / p.fator_conversao
            if qt != qt.quantize(MILESIMAL):
                raise ValueError(f'Use a unidade original do pedido para {p.nome}.')
            k = next(iter(destinos))
        if vinculos is not None:
            # Mesmo conjunto de notas e mesma conversão da conciliação oficial.
            vinculos.append(dict(venda=i.venda_id,item=i.pk,linha=linhas[k][0] if len(linhas[k])==1 else None,
                                 quantidade=str(qt),original=str(i.quantidade),unidade=i.unidade))
        totais[k] += qt
    return totais


def preparar(pedido):
    """Captura o saldo antes da mudança sob o bloqueio do pedido.

    Mantém uma referência por linha. Um excedente vendido não aumenta a
    demanda original quando a nota é reduzida ou cancelada posteriormente.
    """
    if not pedido or pedido.status in ('cancelado', 'encerrado'):
        return
    itens = list(pedido.itens.select_for_update().order_by('pk'))
    referencia = None
    for _, _, texto in registros([pedido.pk]):
        evento = dados_log(texto)
        if evento['acao'] in ('Editar', 'Encerrar'):
            break
        if 'referencia' in evento:
            referencia = evento['referencia']
            break
    if referencia is None:
        referencia = {str(i.pk): str(i.quantidade) for i in itens}
        # Nos pedidos parciais, ItemPedido guarda o restante. Nos
        # convertidos antigos o último faturamento manteve as linhas.
        if pedido.status == 'parcial':
            anteriores = faturado(pedido, itens)
            vistos = set()
            for i in itens:
                k = chave(i)
                if k not in vistos:
                    referencia[str(i.pk)] = str(i.quantidade + anteriores[k])
                    vistos.add(k)
    if set(referencia) != {str(i.pk) for i in itens}:
        raise ValueError('Itens do pedido alterados. Confira o saldo antes de continuar.')
    return pedido, itens, referencia, fotografia(itens)


def reconciliar(estado, venda, usuario):
    if not estado:
        return
    pedido, itens, referencia, antes = estado
    vinculos = []
    totais = faturado(pedido, itens, vinculos)
    restantes = totais.copy()
    saldo = []
    for i in itens:
        k = chave(i)
        original = Decimal(referencia[str(i.pk)])
        usado = min(original, restantes[k])
        restantes[k] -= usado
        saldo.append(original - usado)
    pendente = any(saldo)
    if not itens:
        raise ValueError('Pedido sem linhas para conciliar.')
    for i, q in zip(itens, saldo):
        # A tela de convertidos exibe as quantidades solicitadas.
        i.quantidade = q if pendente else Decimal(referencia[str(i.pk)])
        i.valor_total = (i.quantidade * i.preco_unitario).quantize(Decimal('.01'))
    m.ItemPedido.objects.bulk_update(itens, ['quantidade', 'valor_total'])
    pedido.total = sum(i.valor_total for i in itens)
    pedido.status = 'parcial' if pendente else 'convertido_em_venda'
    pedido.save(update_fields=['status','total','atualizado_em'])
    registrar(pedido, usuario, 'Faturamento', venda=venda.pk, referencia=referencia,
              antes=antes, faturado=dict(totais), pendente=saldo, vinculos=vinculos)
    return [(i, q) for i, q in zip(itens, saldo) if q]


def status_idade(dias):
    return 'Revisar' if dias >= 15 else 'Atenção' if dias >= 8 else 'Normal'


def quantidade_atendivel(produto, unidade, pedido, disponivel):
    """Disponível em unidade comercial e consumo do saldo compartilhado."""
    from estoque.views import UNIDADES_MEDIDA_CONTINUA, _normalizar_unidade_estoque
    u = _normalizar_unidade_estoque(unidade)
    base = _normalizar_unidade_estoque(produto.unidade_venda_1 or produto.unidade_compra)
    fisico = controle(produto.pk)
    if fisico:
        if fisico.saldo is None or u not in ('FD', fisico.unidade):
            return None, ZERO
        fator = Decimal(fisico.fator if u == 'FD' else 1)
        q = min(pedido, disponivel // fator)
        return q, q * fator
    if produto.quantidade is None:
        return None, ZERO
    fator = Decimal(1)
    if u != base and u:
        if not produto.vende_fracionado or u != _normalizar_unidade_estoque(produto.unidade_venda_2):
            return None, ZERO
        fator = Decimal(produto.fator_conversao or 0)
        if fator <= 0:
            return None, ZERO
    q = min(pedido, disponivel * fator)
    if u in ('UN','CB') and pedido != pedido.to_integral_value():
        return None, ZERO
    if q < pedido and u not in UNIDADES_MEDIDA_CONTINUA:
        # Menor passo representável em três casas com frações inteiras.
        divisor = 1
        if u == 'DZ':
            divisor = 12
        elif u == base and u in ('PCT','PACOTE','FD','FARDO','CX','CAIXA'):
            divisor = produto.fator_conversao if produto.vende_fracionado and produto.fator_conversao else 2
        passo = MILESIMAL * Fraction(MILESIMAL * divisor).denominator
        q = (q // passo) * passo
    q = q.quantize(MILESIMAL, rounding=ROUND_DOWN)
    return q, q / fator


def sinalizar(pedidos, *, calcular_fila=True):
    ativos = {p.pk:p for p in pedidos if p.status in ATIVOS}
    if not ativos:
        return
    atual = hoje()
    revisoes = ultimas_revisoes(ativos)
    for p in ativos.values():
        p.dias_pendentes = max(0, (atual-p.data_pedido).days)
        p.revisao = revisoes.get(p.pk)
        p.alerta = status_idade(p.dias_pendentes)
        p.revisar_hoje = bool(p.revisao and p.revisao <= atual)
        p.revisavel = p.status == m.Pedido.STATUS_PARCIAL or bool(p.revisao) or p.alerta != 'Normal'
        p.itens_alerta = []
        p.tem_disponivel = False
    if not calcular_fila:
        return
    # A fila inclui concorrentes fora do filtro de cliente ou da data.
    consulta = m.ItemPedido.objects.filter(quantidade__gt=0, pedido__status__in=ATIVOS)
    produtos = consulta.filter(pedido_id__in=ativos).values('produto_id')
    itens = list(consulta.filter(Q(produto_id__in=produtos) | Q(pedido_id__in=ativos))
                 .select_related('produto').order_by('pedido__data_pedido','pedido_id','id'))
    livres = {}
    with consulta_controles({i.produto_id for i in itens if i.produto_id}):
        for i in itens:
            i.disponivel = None
            if i.produto_id:
                f = controle(i.produto_id)
                livre = livres.setdefault(i.produto_id, max(ZERO, (f.saldo if f else i.produto.quantidade) or ZERO))
                i.disponivel, uso = quantidade_atendivel(i.produto, i.unidade, i.quantidade, livre)
                livres[i.produto_id] = max(ZERO, livre-uso) if i.disponivel is not None else ZERO
            if i.pedido_id in ativos:
                ativos[i.pedido_id].itens_alerta.append(i)
                if i.disponivel:
                    ativos[i.pedido_id].tem_disponivel = True


def ultimas_revisoes(ids):
    revisoes = {}
    for pk, _, texto in registros(ids).filter(change_message__startswith=PREFIXO+'{"acao": "Manter"'):
        revisoes.setdefault(int(pk), date.fromisoformat(dados_log(texto)['revisao']))
    return revisoes


def avisos_painel():
    atual = hoje()
    ativos = dict(m.Pedido.objects.filter(status__in=ATIVOS, itens__quantidade__gt=0)
                  .values_list('pk','data_pedido').distinct())
    revisoes = ultimas_revisoes(ativos)
    return sum(revisoes.get(pk, data + timedelta(days=8)) <= atual for pk,data in ativos.items())

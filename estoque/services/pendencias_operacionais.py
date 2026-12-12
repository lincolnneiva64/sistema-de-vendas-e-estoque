"""Fila operacional compartilhada; leituras não criam conferências."""
from collections import defaultdict
from decimal import Decimal
from urllib.parse import urlencode

from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from estoque import models as m
from . import gestao_pendencias_entrega as gestao

SALT = 'correcao-pendencia-entrega-v1'


def grupos(pendencias=None):
    from estoque.views import listar_pendencias_entrega
    pendencias = listar_pendencias_entrega() if pendencias is None else pendencias
    por_venda = {}
    for p in pendencias:
        venda = p['venda']
        grupo = por_venda.setdefault(venda.pk, dict(venda=venda, cliente=p['cliente'], itens=[],
            blocos=[], data=p['data'], valor=Decimal('0.00'), programada=True))
        grupo['itens'].append(p)
        grupo['data'] = min(grupo['data'], p['data'])
    if not por_venda:
        return []
    blocos = list(m.EntregaRotaItem.objects.filter(pk__in={p['item_rota_id'] for p in pendencias})
        .select_related('rota', 'venda', 'venda__cliente', 'origem_pendencia__rota').prefetch_related('checklist_itens__item_venda__produto'))
    rotas = {}
    for b in blocos:
        rotas.setdefault(b.rota_id, b.rota)
    por_rota = defaultdict(list)
    for b in blocos:
        b.rota = rotas[b.rota_id]
        por_rota[b.rota_id].append(b)
    for pk, rota in rotas.items():
        rota._prefetched_objects_cache = {'itens': por_rota[pk]}
    from .andamento_entregas import preparar_andamento
    preparar_andamento(rotas.values())
    gestao.preparar_cards(rotas.values(), pendencias=pendencias)
    checks = {c.pk: c for b in blocos for c in b.checklist_itens.all()}
    por_nota = defaultdict(list)
    por_bloco = {b.pk: b for b in blocos}
    for b in blocos:
        por_nota[b.venda_id].append(b)
    for grupo in por_venda.values():
        for p in grupo['itens']:
            c = checks.get(p['id'])
            b = por_bloco[p['item_rota_id']]
            p['valor'] = ((p['quantidade_faltante'] * c.item_venda.preco_unitario).quantize(Decimal('.01'))
                if c and p.get('entrega_parcial') else c.item_venda.valor_total if c else Decimal('0.00'))
            grupo['valor'] += p['valor']
            if c:
                p['editor_url'] = reverse('estoque:vendas') + '?' + urlencode(dict(
                    editar=grupo['venda'].pk, pendencia=c.pk, next=reverse('estoque:pendencias_entrega')))
        grupo['idade'] = max(0, (timezone.localdate() - grupo['data']).days)
        for b in por_nota[grupo['venda'].pk]:
            p = next((p for p in b.rota.pendencias_cards if p['bloco'].pk == b.pk), None)
            if p:
                p.update(gestao.acoes_nota(b, list(b.checklist_itens.all()), reverse('estoque:pendencias_entrega')))
                grupo['blocos'].append(p)
        grupo['programada'] = all(p['programada'] for p in grupo['itens'])
        grupo['aguardando_rota'] = grupo['programada'] and any(p['aguardando_rota'] for p in grupo['itens'])
    return sorted(por_venda.values(), key=lambda g: (g['programada'], g['data'], g['venda'].pk))


def resumo():
    # Consulta adiada e sem cache: não acrescenta SQL à abertura de Vendas.
    # A lista filtra no SQL os candidatos; não carrega rotas sem uso/concluídas.
    from estoque.views import listar_pendencias_entrega
    ps = listar_pendencias_entrega()
    atencao = [p for p in ps if not p['programada']]
    notas_atencao = {p['venda'].pk for p in atencao}
    return dict(total=len(notas_atencao),
        mais_antiga=min((p['data'] for p in atencao), default=None),
        programadas=len({p['venda'].pk for p in ps if p['programada']} - notas_atencao),
        url=reverse('estoque:pendencias_entrega'))


def pagina(request):
    if not gestao.pode_tratar(request.user):
        raise PermissionDenied
    if request.method == 'POST':
        try:
            resultado = gestao.executar(usuario=request.user, post=request.POST)
        except (ValueError, signing.BadSignature, ValidationError) as exc:
            erro = ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            return JsonResponse({'erro': erro, 'realizada': False}, status=409)
        return JsonResponse(dict(realizada=True, mensagem=resultado['mensagem'],
            url=reverse('estoque:pendencias_entrega')))
    return render(request, 'estoque/pendencias_operacionais.html', {'grupos': grupos(),
        'hoje': timezone.localdate()})


def abrir_editor(request, checklist_id):
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    c = m.EntregaChecklistItem.objects.filter(pk=checklist_id).select_related('rota_item').first()
    if not c:
        return redirect('estoque:pendencias_entrega')
    return redirect(reverse('estoque:vendas') + '?' + urlencode(dict(editar=c.rota_item.venda_id,
        pendencia=c.pk, next=reverse('estoque:pendencias_entrega'))))


def contexto_editor(venda, checklist_id):
    from estoque.views import listar_pendencias_entrega
    pendencias = listar_pendencias_entrega(venda_ids=[venda.pk])
    p = next((p for p in pendencias
              if str(p['id']) == str(checklist_id)), None)
    if p is None:
        return {'indisponivel': True}
    o = dict(p['ocorrencia_administrativa'], ocorrencias=[p['ocorrencia_administrativa'] for p in pendencias])
    return dict(token=signing.dumps(o, salt=SALT), item_id=p['item_venda_id'],
        item_ids=sorted({p['item_venda_id'] for p in pendencias if p['item_venda_id']}),
        tem_parciais=any(p.get('entrega_parcial') for p in pendencias),
        produtos=[dict(produto=p['produto'], quantidade=str(p['quantidade']), unidade=p['unidade'],
            parcial=p.get('entrega_parcial',False),entregue=str(p.get('quantidade_entregue') or ''),faltante=str(p.get('quantidade_faltante') or '')) for p in pendencias if p['item_venda_id']],
        produto=p['produto'], quantidade=str(p['quantidade']), unidade=p['unidade'])


def preparar_correcao(venda, contexto):
    """Dentro da transação de venda, antes de qualquer alteração comercial."""
    from estoque.views import listar_pendencias_entrega
    try:
        o = signing.loads(contexto['token'], salt=SALT, max_age=7*86400)
    except (signing.BadSignature, KeyError, TypeError):
        raise ValueError('A pendência mudou ou expirou. Volte à lista e abra a correção novamente.')
    if o['chave']['venda_id'] != venda.pk:
        raise ValueError('A pendência não pertence a esta venda.')
    list(m.ItemVenda.objects.select_for_update().filter(venda=venda).order_by('pk'))
    list(m.EntregaRotaItem.objects.select_for_update().filter(venda=venda).order_by('pk'))
    list(m.EntregaChecklistItem.objects.select_for_update().filter(rota_item__venda=venda).order_by('pk'))
    ps = listar_pendencias_entrega(venda_ids=[venda.pk])
    atual = next((p for p in ps if p['ocorrencia_administrativa']['identificador'] == o['identificador']), None)
    if atual is None or atual['ocorrencia_administrativa']['versao'] != o['versao']:
        raise ValueError('A pendência mudou ou já foi resolvida. Nenhuma correção foi gravada; reabra a lista.')
    if 'ocorrencias' in o:
        esperadas = {p['identificador']: p['versao'] for p in o['ocorrencias']}
        atuais = {p['ocorrencia_administrativa']['identificador']: p['ocorrencia_administrativa']['versao'] for p in ps}
        if atuais != esperadas:
            raise ValueError('Os produtos pendentes desta nota mudaram. Reabra a correção pela lista de pendências.')
    return ps


def registrar_correcao(venda, pendencias, anteriores, usuario, total_anterior):
    """O evento e a alteração comercial confirmam ou revertem juntos."""
    from estoque.views import descricao_pendencia_removida_da_nota
    atuais = {i.pk: i for i in m.ItemVenda.objects.filter(venda=venda)}
    for p in pendencias:
        antigo = anteriores.get(p['item_venda_id'])
        if antigo is None:
            continue
        atual = atuais.get(antigo.pk)
        if p.get('entrega_parcial'):
            mudou = atual is None or (atual.produto_id,atual.quantidade,atual.unidade)!=(antigo.produto_id,antigo.quantidade,antigo.unidade)
            if mudou and (atual is None or atual.produto_id!=antigo.produto_id or atual.unidade!=antigo.unidade or atual.quantidade!=p['quantidade_entregue']):
                raise ValueError(f"Para resolver a entrega parcial de {p['produto']}, mantenha o produto e a unidade e corrija para {p['quantidade_entregue']} {antigo.unidade} efetivamente entregues.")
            if mudou:
                import json
                from .checklist_entrega import CORRECAO_PARCIAL
                m.EventoVenda.objects.create(venda=venda,tipo_evento=CORRECAO_PARCIAL,canal='sistema',usuario=usuario.get_username(),
                    descricao=json.dumps(dict(bloco_id=p['item_rota_id'],rota_id=p['rota'].pk,produto=p['produto'],item_id=antigo.pk,conferencia_id=p['conferencia_quantidade_id'],
                        original=str(p['quantidade_original']),entregue=str(p['quantidade_entregue']),retirada=str(p['quantidade_faltante']),
                        unidade=antigo.unidade),ensure_ascii=False))
        if atual is None:
            m.EventoVenda.objects.create(venda=venda, tipo_evento='pendencia_removida_da_nota',
                canal='sistema', usuario=usuario.get_username(), descricao=descricao_pendencia_removida_da_nota(
                    p['rota'].pk, p['produto'], antigo.quantidade, antigo.unidade, antigo.valor_total,
                    total_anterior, venda.total, origem='edicao da venda')
                    + f" Checklist #{p['id']}, bloco #{p['item_rota_id']}, item #{antigo.pk}. Sem confirmação de entrega física.")
        elif (atual.produto_id, atual.quantidade, atual.unidade) != (antigo.produto_id, antigo.quantidade, antigo.unidade):
            m.EventoVenda.objects.create(venda=venda, tipo_evento='pendencia_nota_corrigida', canal='sistema',
                usuario=usuario.get_username(), descricao=f"Nota corrigida pelo editor atual: checklist #{p['id']}, "
                f"bloco #{p['item_rota_id']}, item #{antigo.pk}. Quantidade {antigo.quantidade} {antigo.unidade} "
                f"para {atual.quantidade} {atual.unidade}. A conferência dos produtos restantes continua pendente.")
    # Retirar somente o status agregado parcial quando já não há linhas faltantes.
    # Não marcar entrega/conferência nem os checklists antigos como realizados.
    afetados = {p['item_rota_id'] for p in pendencias if p['item_venda_id'] not in atuais}
    from django.db.models import Exists, OuterRef
    faltantes = m.EntregaChecklistItem.objects.filter(rota_item_id=OuterRef('pk'), entregue=False)
    m.EntregaRotaItem.objects.filter(pk__in=afetados, status='parcial').alias(
        tem_falta=Exists(faltantes)).filter(tem_falta=False).update(status='pendente')

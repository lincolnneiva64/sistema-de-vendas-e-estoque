"""Gestão de entregas por bloco, reutilizando checklists e vínculos de reentrega."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from uuid import UUID, uuid4
from types import SimpleNamespace

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.urls import reverse

from estoque import models as m
from estoque.services import planejamento_rotas as planejamento
from offline.models import OperacaoSincronizacao

TIPO = 'entregas.pendencia'
EVENTO = 'gestao_pendencia_entrega'
CONFERENCIA = 'reentrega_checklist_registrado'
MOTIVOS = ('Mercadoria não entregue', 'Cliente ausente', 'Mercadoria faltante', 'Outro motivo')
MARCO_OPERACIONAL = date(2026, 12, 11)
EVENTOS_ITENS = ('quantidade_item_alterada', 'item_adicionado_na_nota', 'produto_adicionado_na_nota')


def escopo_operacional(bloco, checks, *, rota_iniciada=False):
    """Projeção somente leitura; o marco é fixo, nunca uma janela móvel."""
    from estoque.views import checklist_fase_salva
    return bool(bloco.is_pendencia or checklist_fase_salva(bloco, 'entrega')
        or bloco.conferido_cliente or bloco.entrega_concluida or bloco.status in ('parcial', 'cancelada')
        or bloco.rota.data >= MARCO_OPERACIONAL and bloco.rota.data < timezone.localdate()
        and (rota_iniciada or checklist_fase_salva(bloco, 'carregamento') or any(c.carregado or c.entregue for c in checks)))


def acoes_nota(bloco, checks, retorno):
    """Links para os editores/cancelamento existentes; abrir não resolve nada."""
    corrigir = next((c for c in checks if c.pk and not c.entregue and not getattr(c, 'parcial_corrigida', False)), None)
    parametros = dict(editar=bloco.venda_id, next=retorno)
    if corrigir:
        parametros['pendencia'] = corrigir.pk
    return dict(editor_url=reverse('estoque:vendas') + '?' + urlencode(parametros),
        cancelar_url=reverse('estoque:venda_cancelar', args=[bloco.venda_id]) + '?' + urlencode(dict(
            next=retorno, origem_pendencia=bloco.pk)))


def confirmacoes_validas(checks, eventos):
    """Cobertura por item; não soma cópias nem altera checklists históricos."""
    from estoque.views import checklist_fase_salva
    snapshots = {}; alteracoes = defaultdict(list)
    for e in sorted(eventos, key=lambda e: e['id']):
        if e['tipo_evento'] in EVENTOS_ITENS and e.get('criado_em'):
            alteracoes[e['venda_id']].append(e['criado_em'])
        if e['tipo_evento'] != 'conferencia_entrega_registrada':
            continue
        try:
            d = json.loads(e['descricao'])
            for pk, q in d.get('quantidades', {}).items():
                snapshots[d['bloco_id'], int(pk)] = q
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    cobertura = defaultdict(list)
    for c in checks:
        b = c.rota_item
        if not c.entregue or c.atualizado_em is None or b.status == 'cancelada' or b.rota.status == 'substituida':
            continue
        if not (checklist_fase_salva(b, 'entrega') or b.conferido_cliente or b.entrega_concluida or b.status == 'entregue'):
            continue
        i = c.item_venda; q = snapshots.get((b.pk, i.pk))
        if q is not None:
            try:
                valido = (int(q['produto_id']) == i.produto_id and q['unidade'] == i.unidade
                    and Decimal(q['original']) == i.quantidade and Decimal(q['entregue']) == i.quantidade)
            except (ValueError, TypeError, KeyError, InvalidOperation):
                valido = False
        else:
            valido = not any(t > c.atualizado_em for t in alteracoes[b.venda_id])
        if valido:
            cobertura[b.venda_id, i.pk].append((b.pk, c.atualizado_em))
    return cobertura


def coberta_em_outro(bloco, checklist, cobertura):
    if checklist.atualizado_em is None:
        return False
    return any(pk != bloco.pk and instante >= checklist.atualizado_em
        for pk, instante in cobertura.get((bloco.venda_id, checklist.item_venda_id), ()))


def reconciliar_fila(pendencias, blocos, eventos):
    if not pendencias:
        return pendencias
    positivos = m.EntregaChecklistItem.objects.filter(
        rota_item__venda_id__in={p['venda'].pk for p in pendencias}, entregue=True,
        rota_item__venda__cancelada=False).select_related('rota_item__rota', 'item_venda')
    cobertura = confirmacoes_validas(positivos, eventos)
    checks = {c.pk: c for b in blocos.values() for c in b.checklist_itens.all()}
    unicos = {}
    for p in pendencias:
        b = blocos[p['item_rota_id']]; c = checks.get(p['id'])
        if c and coberta_em_outro(b, c, cobertura):
            continue
        chave = p['venda'].pk, p['item_venda_id'] or 'bloco'
        anterior = unicos.get(chave)
        if anterior is None or (p['data'], b.rota_id, b.pk) > (anterior['data'], anterior['rota'].pk, anterior['item_rota_id']):
            unicos[chave] = p
    return list(unicos.values())


def pode_tratar(usuario):
    from sistema.acesso import TRATAR_PENDENCIAS_ENTREGA
    return bool(usuario and usuario.is_authenticated and usuario.is_active
                and usuario.has_perms(TRATAR_PENDENCIAS_ENTREGA))


def _hash(dados):
    return hashlib.sha256(json.dumps(dados, sort_keys=True, default=str).encode()).hexdigest()


def _data(valor):
    try:
        return parse_date(valor)
    except (ValueError,TypeError):
        return None


def _evento(bloco, dados, usuario, tipo=EVENTO):
    m.EventoVenda.objects.create(venda_id=bloco.venda_id, tipo_evento=tipo, canal='sistema',
        usuario=usuario.get_username(), descricao=json.dumps(dict(bloco_id=bloco.pk, **dados), ensure_ascii=False))


def registrar_checklist(bloco, checklists, usuario, data_efetiva=None, fonte='checklist online'):
    """Chamado dentro da transação original, sem modificar a conferência anterior."""
    if not bloco.is_pendencia or not usuario or fonte=='confirmação no card':
        return
    _evento(bloco, dict(acao='conferencia', data_efetiva=str(data_efetiva or timezone.localdate()) if any(c.entregue for c in checklists) else None,
        fonte=fonte, itens_entregues=[c.item_venda_id for c in checklists if c.entregue]), usuario, CONFERENCIA)


def _observacao(texto):
    texto = re.sub(r'\[checklist_[^]]+\]', '', texto or '')
    return '\n'.join(l.strip() for l in texto.splitlines() if l.strip() and not l.startswith('Pendencia incluida da rota #'))


def programacoes_pendentes(bloco_ids, *, eventos=None):
    """Projeta decisões existentes; uma conferência posterior exige nova decisão."""
    ids = set(bloco_ids)
    if not ids:
        return {}
    if eventos is None:
        eventos = m.EventoVenda.objects.filter(
            venda_id__in=m.EntregaRotaItem.objects.filter(pk__in=ids).values('venda_id'),
            tipo_evento__in=(EVENTO, CONFERENCIA, 'conferencia_entrega_registrada')).values('id', 'descricao')
    estados = {}
    for evento in sorted(eventos, key=lambda e: e['id']):
        try:
            dados = json.loads(evento['descricao'])
            pk = dados.get('bloco_id')
            if pk not in ids:
                continue
            # O evento genérico também registra a primeira tentativa, inclusive
            # quando nenhuma mercadoria foi entregue.
            if 'pendentes' in dados or dados.get('acao') in ('conferencia', 'confirmar', 'encerrar'):
                estados.pop(pk, None)
            elif dados.get('acao') == 'reprogramar':
                if dados.get('modalidade') == 'proxima' and not dados.get('destino_id'):
                    estados[pk] = dados
                else:
                    estados.pop(pk, None)
        except (ValueError, TypeError):
            continue
    return estados


def preparar_cards(rotas, *, todos_blocos=None, eventos=None, pendencias=None):
    """Consultas agrupadas online; na carga reutiliza os mapas já carregados."""
    from estoque.views import checklists_validos_rota_item, checklist_fase_salva
    from . import regularizacao_pendencias_entrega as administrativa
    rotas = [r for r in rotas if r.status != m.EntregaRota.STATUS_SUBSTITUIDA]
    atuais = {b.pk:b for r in rotas for b in r.itens.all()}
    if not atuais:
        return
    por_id = dict(todos_blocos) if todos_blocos is not None else dict(atuais)
    if todos_blocos is None:
        fronteira = set(atuais)
        primeira = True
        while fronteira:
            from django.db.models import Q
            filtro = Q(origem_pendencia_id__in=fronteira)
            if primeira:
                filtro |= Q(venda_id__in={b.venda_id for b in atuais.values()}) & ~Q(pk__in=atuais)
                primeira = False
            filhos = list(m.EntregaRotaItem.objects.filter(filtro)
                .exclude(rota__status=m.EntregaRota.STATUS_SUBSTITUIDA).exclude(status='cancelada')
                .select_related('rota', 'venda', 'venda__cliente').prefetch_related('checklist_itens__item_venda'))
            novos = {b.pk:b for b in filhos if b.pk not in por_id}
            fronteira = set(novos)
            por_id.update(novos)
    filhos = defaultdict(list)
    for b in por_id.values():
        if b.origem_pendencia_id and b.rota.status != m.EntregaRota.STATUS_SUBSTITUIDA and b.status != 'cancelada' and not b.venda.cancelada:
            filhos[b.origem_pendencia_id].append(b)
            if b.origem_pendencia_id in por_id:
                b.origem_pendencia = por_id[b.origem_pendencia_id]
    if eventos is None:
        eventos = list(m.EventoVenda.objects.filter(venda_id__in={b.venda_id for b in por_id.values()},
            tipo_evento__in=(EVENTO, CONFERENCIA, 'conferencia_entrega_registrada', 'pendencia_parcial_corrigida')+administrativa.TIPOS+EVENTOS_ITENS).order_by('criado_em', 'pk').values('id','venda_id','descricao','usuario','criado_em','tipo_evento'))
    from .checklist_entrega import preparar_quantidades
    preparar_quantidades(por_id.values(),eventos=eventos)
    aguardando_rota = programacoes_pendentes(por_id, eventos=eventos)
    administrativas=administrativa._ativas(SimpleNamespace(pk=e['id'], **e) for e in sorted(eventos,key=lambda e:e.get('id',0)) if e['tipo_evento'] in administrativa.TIPOS)
    por_bloco = defaultdict(list)
    for evento in eventos:
        if evento['tipo_evento'] not in (EVENTO, CONFERENCIA):
            continue
        try:
            dados = json.loads(evento['descricao'])
            registro = dict(dados, usuario=evento['usuario'], registrado_em=evento['criado_em'],evento_id=evento['id'])
            for chave in ('data_original','data_anterior','nova_data','data_efetiva'):
                registro[chave+'_exibicao'] = _data(dados.get(chave))
            por_bloco[dados['bloco_id']].append(registro)
            if dados.get('destino_id'):
                por_bloco[dados['destino_id']].append(registro)
        except (ValueError, TypeError, KeyError):
            continue
    checks_map = {pk:list(b.checklist_itens.all()) for pk,b in por_id.items()}

    def regularizada(bloco, checklist=None):
        # A projeção offline inclui itens sem registro. Não há identidade
        # administrativa para eles nem para o conjunto que os contém.
        if not administrativas:
            return False
        checks = (checklist,) if checklist is not None else checks_map[bloco.pk]
        if any(c.pk is None or c.criado_em is None or c.atualizado_em is None for c in checks):
            return False
        return administrativa._esta_regularizada(
            administrativa.identificar_ocorrencia(bloco, checklist), administrativas)

    for pk, checks in checks_map.items():
        for c in checks:
            c.rota_item = por_id[pk]  # O preparo offline já possui os blocos; não reler por linha.
    positivos = [c for cs in checks_map.values() for c in cs if c.entregue]
    cobertura_outros = confirmacoes_validas(positivos, eventos)
    fila_ids = {p['item_rota_id'] for p in pendencias} if pendencias is not None else None
    if fila_ids is None:
        iniciadas = {b.rota_id for b in por_id.values() if b.status != 'cancelada' and not b.venda.cancelada
            and (checklist_fase_salva(b, 'entrega') or b.conferido_cliente or b.entrega_concluida or b.status in ('entregue','parcial'))}
        canonicos = {}
        for b in por_id.values():
            if b.status == 'cancelada' or b.venda.cancelada or not escopo_operacional(b, checks_map[b.pk], rota_iniciada=b.rota_id in iniciadas):
                continue
            faltam = [c for c in checks_map[b.pk] if not c.entregue and not c.parcial_corrigida
                and not coberta_em_outro(b,c,cobertura_outros)
                and not regularizada(b, c)]
            chaves = [c.item_venda_id for c in faltam]
            if not checks_map[b.pk] or b.status == 'parcial' and all(c.entregue for c in checks_map[b.pk]):
                chaves.append('bloco')
            for item_id in chaves:
                key = b.venda_id, item_id
                anterior = canonicos.get(key)
                if anterior is None or (b.rota.data,b.rota_id,b.pk) > (anterior.rota.data,anterior.rota_id,anterior.pk):
                    canonicos[key] = b
        fila_ids = {b.pk for b in canonicos.values()}

    def descendentes(pk, vistos=None):
        vistos = set() if vistos is None else vistos
        saida = []
        for b in filhos[pk]:
            if b.pk not in vistos:
                vistos.add(b.pk); saida.append(b); saida.extend(descendentes(b.pk, vistos))
        return saida

    def entregues(b):
        salva = checklist_fase_salva(b, 'entrega') or b.conferido_cliente or b.entrega_concluida or b.status in ('entregue','parcial')
        return {c.item_venda_id for c in checklists_validos_rota_item(b, checklists_por_origem=checks_map) if c.entregue} if salva else set()

    def encerrados(b):
        if not administrativas:
            return set()
        if regularizada(b):
            return {c.item_venda_id for c in checks_map[b.pk]}
        return {c.item_venda_id for c in checks_map[b.pk] if not c.entregue and
                regularizada(b, c)}

    for rota in rotas:
        pendencias = []; depois = encerradas = corrigidas = 0
        rota.historicas_sem_conferencia = 0
        rota_iniciada = any(checklist_fase_salva(b, 'entrega') or b.conferido_cliente or b.entrega_concluida
            or b.status in ('entregue', 'parcial') for b in rota.itens.all() if b.status != 'cancelada' and not b.venda.cancelada)
        for b in rota.itens.all():
            if b.pk not in atuais or b.status=='cancelada' or b.venda.cancelada:
                continue
            descend = descendentes(b.pk)
            esperados = b.itens_esperados_ids
            recebidos = entregues(b)
            posteriores = set().union(*(entregues(f) for f in descend)) if descend else set()
            faltantes_outros = [c for c in checks_map[b.pk] if not c.entregue and not c.parcial_corrigida]
            outra_conferencia = bool(faltantes_outros) and all(coberta_em_outro(b,c,cobertura_outros) for c in faltantes_outros)
            b.resolvida_posteriormente = bool(not b.entrega_original_concluida and (
                posteriores and esperados and esperados <= recebidos | posteriores or outra_conferencia))
            b.aguardando_rota = b.pk in aguardando_rota and not descend
            b.reprogramada_ativa = bool(descend) or b.aguardando_rota
            depois += b.resolvida_posteriormente
            historico = por_bloco[b.pk]
            registros_descendentes = [e for f in descend for e in por_bloco[f.pk]]
            completo = b.entrega_original_concluida or b.resolvida_posteriormente
            futuros = [f for f in descend if not filhos[f.pk] and not (set(c.item_venda_id for c in checks_map[f.pk]) <= entregues(f))]
            ultimo_motivo = next((e for e in reversed(historico) if e.get('motivo') and e.get('acao') in ('manter','reprogramar')), None)
            motivo = ultimo_motivo['motivo'] if ultimo_motivo else _observacao(b.observacao)
            if ultimo_motivo and ultimo_motivo.get('observacao') and ultimo_motivo['observacao']!=motivo:
                motivo += ' — '+ultimo_motivo['observacao']
            faltantes=[c for c in checks_map[b.pk] if not c.entregue]
            cobertura_documental = {c.item_venda_id for tentativa in [b,*descend] for c in checks_map[tentativa.pk] if c.parcial_corrigida}
            saldo_documental = esperados - recebidos - posteriores
            b.corrigida_documentalmente = bool(saldo_documental and saldo_documental <= cobertura_documental)
            corrigidas += b.corrigida_documentalmente
            encerrada_admin = regularizada(b) or bool(faltantes and all(regularizada(b, c) for c in faltantes))
            # Encerrar a tentativa vigente também encerra o acompanhamento dos
            # ancestrais cobertos, sem converter o encerramento em prova física.
            saldo_ids = esperados - recebidos - posteriores
            cobertura_admin = set().union(*(encerrados(f) for f in [b, *descend]))
            encerrada_admin = encerrada_admin or bool(saldo_ids and saldo_ids <= cobertura_admin)
            b.encerrada_administrativamente = encerrada_admin
            b.gestao_versao = _hash([b.pk, b.status, b.rota.status, b.rota.atualizado_em, b.observacao,
                b.conferido_cliente, b.entrega_concluida, b.venda.atualizado_em, b.itens_planejados,
                [(c.pk,c.item_venda_id,c.carregado,c.entregue,c.atualizado_em) for c in checks_map[b.pk]],
                [(f.pk,f.status,f.rota.status) for f in descend], historico])
            b.gestao_token = str(uuid4())
            b.gestao_historico = sorted({e['evento_id']:e for e in historico+registros_descendentes}.values(),key=lambda e:(e['registrado_em'],e['evento_id']))
            if completo:
                continue
            if b.corrigida_documentalmente:
                continue
            if encerrada_admin:
                encerradas += 1
                continue
            elegivel = b.pk in fila_ids if fila_ids is not None else escopo_operacional(b, checks_map[b.pk], rota_iniciada=rota_iniciada)
            if not elegivel and not descend and not b.aguardando_rota:
                rota.historicas_sem_conferencia += b.rota.data < MARCO_OPERACIONAL
                continue
            retorno = reverse('estoque:entregas_dia') + '?' + urlencode(dict(data=str(rota.data))) + f'#rota-{rota.pk}'
            pendencias.append(dict(bloco=b, cliente=b.venda.cliente.nome if b.venda.cliente else 'Consumidor',
                **acoes_nota(b, checks_map[b.pk], retorno),
                nota=b.venda_id, motivo='Pendência encerrada administrativamente; não é confirmação de entrega.' if encerrada_admin else motivo or 'Entrega sem confirmação no checklist',
                reprogramada=futuros[0] if futuros else None,
                aguardando_rota=b.aguardando_rota,
                entrega_parcial=b.tem_parciais,
                troca_programacao=b.is_pendencia and not b.aguardando_rota and not checklist_fase_salva(b, 'entrega') and not b.conferido_cliente and not b.entrega_concluida and b.status not in ('parcial', 'entregue'),
                permite_acao=not descend and bool(esperados) and not encerrada_admin,
                data_minima=timezone.localdate(),
                historico=b.gestao_historico))
        rota.pendencias_cards = pendencias
        rota.tem_reprogramacoes = any(getattr(b,'reprogramada_ativa',False) for b in rota.itens.all())
        rota.andamento['concluidas_na_rota'] = rota.andamento['concluidas']
        rota.andamento['concluidas_depois'] = depois
        rota.andamento['encerradas_administrativamente'] = encerradas
        rota.andamento['concluidas'] += depois
        rota.andamento['corrigidas_documentalmente'] = corrigidas
        rota.andamento['pendentes'] = rota.andamento['total']-rota.andamento['concluidas']-encerradas-corrigidas
        if rota.andamento['total'] and rota.andamento['concluidas']==rota.andamento['total']:
            rota.andamento.update(codigo='concluida', texto='Entregas concluídas e conferidas')
        elif depois:
            rota.andamento.update(codigo='parcial', texto='Parcialmente conferida')
        rota.gestao_historico = [dict(bloco=b, registros=b.gestao_historico) for b in rota.itens.all() if getattr(b,'gestao_historico',None)]


@transaction.atomic
def executar(*, usuario, post):
    from estoque import views as v
    from estoque.services.andamento_entregas import preparar_andamento
    from estoque.services.checklist_entrega import salvar_fase
    if not pode_tratar(usuario):
        raise PermissionDenied
    try:
        token = UUID(post.get('operacao_pendencia',''))
        bloco_id = int(post.get('bloco_id',''))
    except (ValueError,TypeError):
        raise ValueError('Identificação inválida. Atualize a consulta antes de tentar novamente.')
    acao = post.get('acao_gestao','')
    if acao not in ('confirmar','reprogramar','manter','encerrar'):
        raise ValueError('Escolha como deseja tratar a entrega pendente.')
    if acao == 'encerrar' and not usuario.is_superuser:
        raise PermissionDenied('Encerramento administrativo exige administrador ativo.')
    payload={k:post.get(k,'') for k in ('bloco_id','acao_gestao','nova_data','data_efetiva','motivo','observacao','confirmacao','versao_entrega')}
    payload.update({k:post[k] for k in ('modalidade', 'trocar_programacao') if post.get(k)})
    digest=_hash(payload)
    recibo,novo=OperacaoSincronizacao.objects.get_or_create(operation_id=token, defaults=dict(actor=usuario,
        device_id=UUID(int=0),environment_id='planejamento-servidor',type=TIPO,schema_version=1,
        aggregate_id=str(bloco_id),payload=payload,payload_hash=digest,comando=payload,status='enviando'))
    if not novo:
        recibo=OperacaoSincronizacao.objects.select_for_update().get(pk=recibo.pk)
        if recibo.actor_id!=usuario.pk or recibo.type!=TIPO or recibo.payload_hash!=digest:
            raise ValueError('Esta tentativa já foi recebida com outro conteúdo. Atualize a consulta.')
        if recibo.status=='confirmada':
            return recibo.resultado
    planejamento.travar_planejamento()
    inicial=m.EntregaRotaItem.objects.filter(pk=bloco_id).first()
    if not inicial:
        raise ValueError('Entrega não encontrada. Nenhuma operação foi realizada.')
    venda=m.Venda.objects.select_for_update().get(pk=inicial.venda_id)
    itens=list(m.ItemVenda.objects.select_for_update().filter(venda=venda).order_by('pk'))
    list(m.EntregaRotaItem.objects.select_for_update().filter(venda=venda).order_by('pk'))
    list(m.EntregaChecklistItem.objects.select_for_update().filter(rota_item__venda=venda).order_by('pk'))
    bloco=m.EntregaRotaItem.objects.select_related('rota','venda','venda__cliente').prefetch_related('checklist_itens__item_venda').get(pk=bloco_id)
    if not v.entrega_rota_item_ativo(bloco):
        raise ValueError('Entrega cancelada ou rota substituída. Nenhuma operação foi realizada.')
    rota=bloco.rota; rota._prefetched_objects_cache={'itens':[bloco]}
    preparar_andamento([rota],itens_por_venda={venda.pk:itens})
    preparar_cards([rota], pendencias=v.listar_pendencias_entrega(venda_ids=[venda.pk]))
    pendencia=next((p for p in rota.pendencias_cards if p['bloco'].pk==bloco.pk),None)
    if not pendencia or not pendencia['permite_acao'] or bloco.gestao_versao!=post.get('versao_entrega'):
        raise ValueError('A entrega mudou, já foi confirmada ou reprogramada. Atualize a consulta; nenhuma operação foi realizada.')
    observacao=post.get('observacao','').strip()
    if len(observacao)>500:
        raise ValueError('Use até 500 caracteres na observação.')
    checks=v.checklists_validos_rota_item(bloco)
    if bloco.tem_parciais and acao in ('confirmar','reprogramar'):
        raise ValueError('Há entrega parcial nesta nota. Corrija a nota para a quantidade efetivamente entregue; o restante poderá ser solicitado em novo pedido.')
    if not bloco.is_pendencia and acao in ('confirmar', 'reprogramar'):
        existentes={c.item_venda_id for c in checks}
        m.EntregaChecklistItem.objects.bulk_create([m.EntregaChecklistItem(rota_item=bloco,item_venda=i) for i in itens if i.pk not in existentes])
        bloco._prefetched_objects_cache={}
        from .checklist_entrega import preparar_quantidades
        preparar_quantidades([bloco])
        checks=v.checklists_validos_rota_item(bloco)
    checks=[c for c in checks if not getattr(c,'parcial_corrigida',False)]
    pendentes=[c for c in checks if not c.entregue]
    raiz=bloco
    while raiz.origem_pendencia_id:
        raiz=m.EntregaRotaItem.objects.select_related('rota').get(pk=raiz.origem_pendencia_id)
    dados=dict(acao=acao,data_original=str(raiz.rota.data),data_anterior=str(rota.data),observacao=observacao)
    resultado=dict(record_id=rota.pk,bloco_id=bloco.pk,gestao_acao=acao)
    if acao=='confirmar':
        data=_data(post.get('data_efetiva')) if post.get('data_efetiva') else timezone.localdate()
        if post.get('confirmacao')!='sim' or not data or data>timezone.localdate():
            raise ValueError('Confirme que toda a entrega já foi realizada e informe a data efetiva, até hoje.')
        if not checks:
            raise ValueError('A nota não possui itens disponíveis para confirmação.')
        bloco.status=m.EntregaRotaItem.STATUS_ENTREGUE
        bloco.save(update_fields=['status'])
        salvar_fase(bloco,checks,'entrega',{c.item_venda_id:True for c in checks},conferido=True,concluida=True,
            usuario=usuario,bloqueado=True,data_efetiva=data,fonte='confirmação no card')
        dados.update(data_efetiva=str(data),motivo='Entrega já realizada confirmada pelo responsável')
        mensagem=f'Entrega da nota #{venda.pk} confirmada. A pendência foi resolvida.'
    elif acao=='reprogramar':
        modalidade = post.get('modalidade', 'data')
        data=_data(post.get('nova_data',''))
        motivo=post.get('motivo','')
        if modalidade not in ('proxima', 'data'):
            raise ValueError('Escolha a próxima rota correspondente ou uma data específica.')
        if motivo not in MOTIVOS:
            raise ValueError('Informe o motivo da nova entrega.')
        if modalidade == 'data' and (not data or data<timezone.localdate() or data==rota.data):
            raise ValueError('Informe uma data diferente da programação atual, a partir de hoje.')
        if not pendentes:
            raise ValueError('Todos os produtos estão marcados como entregues. Confirme a entrega ou revise o checklist antes de reprogramar.')
        if pendencia['troca_programacao'] and post.get('trocar_programacao') != 'sim':
            raise ValueError('Esta reentrega já está vinculada a uma rota. Confirme explicitamente a troca de programação.')
        if modalidade == 'proxima':
            dados.update(modalidade='proxima', motivo=motivo)
            _evento(bloco, dados, usuario)
            resultado.update(mensagem=f'Nota #{venda.pk} programada para a próxima rota correspondente. Inclua a reentrega ao montar a rota.',
                rota_origem_id=rota.pk)
            recibo.status='confirmada';recibo.resultado=resultado;recibo.concluido_em=timezone.now()
            recibo.save(update_fields=['status','resultado','concluido_em'])
            return resultado
        futuras=m.EntregaRota.objects.filter(data=data,tipo='rota',status='aberta',
            itens__origem_pendencia__rota_id=rota.pk).distinct().prefetch_related('itens__checklist_itens')
        destino=None
        for candidata in futuras:
            # Não altera os blocos existentes: congela sua conferência durante
            # a checagem de uso e o acréscimo, inclusive se alguém abriu o
            # checklist entre a consulta inicial e este ponto.
            list(m.EntregaRotaItem.objects.select_for_update().filter(rota=candidata).order_by('pk'))
            atual=planejamento.carregar_rota(candidata.pk)
            if v.rota_pode_ser_excluida(atual):
                destino=atual
                break
        antes=None
        if destino:
            if destino.itens.filter(venda=venda).exists():
                raise ValueError('A nota já está programada nessa rota. Nenhuma duplicidade foi criada.')
            antes=dict(id=destino.pk,data=str(destino.data),tipo=destino.tipo,observacao=destino.observacao,
                blocos=list(destino.itens.values('venda_id','ordem_entrega','is_pendencia')))
        else:
            destino=m.EntregaRota.objects.create(data=data,tipo='rota',observacao=(rota.observacao or '').split('\n')[0])
        ordem=max((b.ordem_entrega for b in destino.itens.all()),default=0)+1
        futuro=m.EntregaRotaItem.objects.create(rota=destino,venda=venda,ordem_entrega=ordem,
            is_pendencia=True,origem_pendencia=bloco,observacao=f'Pendencia incluida da rota #{rota.pk} em {rota.data:%d/%m/%Y}.')
        m.EntregaChecklistItem.objects.bulk_create([m.EntregaChecklistItem(rota_item=futuro,item_venda_id=c.item_venda_id) for c in pendentes])
        destino.save(update_fields=['atualizado_em'])
        dados.update(nova_data=str(data),motivo=motivo,destino_id=futuro.pk,rota_destino_id=destino.pk)
        resultado.update(rota_destino_id=destino.pk,antes=antes,acao='editar' if antes else 'reprogramar',record_id=destino.pk)
        mensagem=f'Entrega da nota #{venda.pk} reprogramada para {data:%d/%m/%Y}, na rota #{destino.pk}. A nota, o estoque e o financeiro foram preservados.'
    elif acao == 'encerrar':
        if not observacao:
            raise ValueError('Informe por que esta pendência pode ser encerrada administrativamente.')
        from . import regularizacao_pendencias_entrega as administrativa
        ocorrencias = v.listar_pendencias_entrega(venda_ids=[venda.pk])
        identificadores = [p['ocorrencia_administrativa']['identificador'] for p in ocorrencias
                          if p['item_rota_id'] == bloco.pk]
        manifesto = administrativa.consultar(identificadores)
        if not identificadores:
            raise ValueError('Esta pendência não está mais aberta. Atualize a lista.')
        administrativa.regularizar(manifesto, usuario=usuario, justificativa=observacao,
            executar=True, confirmacao=manifesto['hash'])
        dados.update(motivo=observacao)
        mensagem=f'Pendência da nota #{venda.pk} encerrada administrativamente. Nenhuma entrega física foi confirmada.'
    else:
        dados.update(motivo=observacao)
        mensagem=f'Nota #{venda.pk} mantida pendente. Nenhuma entrega foi confirmada.'
    _evento(bloco,dados,usuario)
    resultado.update(mensagem=mensagem,rota_origem_id=rota.pk)
    recibo.status='confirmada';recibo.resultado=resultado;recibo.concluido_em=timezone.now()
    recibo.save(update_fields=['status','resultado','concluido_em'])
    return resultado

"""Planejamento transacional, histórico e idempotência; não movimenta mercadorias."""
import hashlib
import json
from uuid import UUID, uuid4

from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.utils import timezone

from estoque import models as m
from offline.models import OperacaoSincronizacao

TIPO = 'entregas.planejamento'
TIPO_REGULARIZACAO = 'rota_substituida_administrativamente'


class ErroPlanejamento(ValueError):
    def __init__(self, mensagem, candidato=None):
        super().__init__(mensagem)
        self.candidato = candidato


def travar_planejamento():
    # Serializa apenas mudanças do planejamento. Escritores físicos também usam
    # os bloqueios de venda/bloco/checklist abaixo, na ordem operacional habitual.
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s, %s)', [1163022164, 1])


def carregar_rota(pk, *, bloquear=False):
    qs = m.EntregaRota.objects
    if bloquear:
        qs = qs.select_for_update()
    rota = qs.filter(pk=pk).prefetch_related('itens__venda', 'itens__checklist_itens').first()
    if not rota:
        raise ErroPlanejamento('A rota não existe mais. Nenhum planejamento foi alterado.')
    return rota


def versao(rota):
    dados = [str(rota.data), rota.tipo, rota.status, rota.observacao, str(rota.atualizado_em),
        [[b.pk, b.venda_id, b.ordem_entrega, b.status, b.conferido_cliente, b.entrega_concluida,
          b.is_pendencia, b.origem_pendencia_id, b.observacao,
          [[c.pk, c.item_venda_id, c.carregado, c.entregue, str(c.atualizado_em)]
           for c in b.checklist_itens.all()]] for b in rota.itens.all()]]
    return hashlib.sha256(json.dumps(dados, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def pode_alterar(rota):
    from estoque.views import rota_pode_ser_excluida
    return (not any(b.is_pendencia for b in rota.itens.all())
        and rota_pode_ser_excluida(rota)) and not m.EntregaRotaItem.objects.filter(
        origem_pendencia__rota=rota).exists()


def preparar_edicao(pk, usuario):
    if not usuario.is_active or not usuario.is_superuser:
        raise PermissionDenied
    rota = carregar_rota(pk)
    if not pode_alterar(rota):
        raise ErroPlanejamento(f'Rota #{rota.pk}: há uso operacional, conferência ou reentrega vinculada. O planejamento foi preservado.')
    return rota, versao(rota)


def _composicao(rota):
    return [(b.venda_id, b.is_pendencia, sorted(c.pk for c in b.checklist_itens.all()) if b.is_pendencia else [])
            for b in rota.itens.all()]


@transaction.atomic
def salvar(*, usuario, data, tipo, observacao, sequencia, post):
    from estoque import views as v
    from estoque.services.regularizacao_pendencias_entrega import validar_reprogramacao
    if not usuario.is_authenticated or not usuario.is_active or not usuario.is_superuser:
        raise PermissionDenied
    try:
        operacao_id = UUID(post.get('operacao_planejamento') or str(uuid4()))
        alvo_id = int(post.get('rota_alvo') or 0)
    except (ValueError, TypeError):
        raise ErroPlanejamento('Identificação do planejamento inválida. Reabra o formulário.')
    decisao = post.get('planejamento', 'criar')
    if decisao not in {'criar', 'editar', 'substituir'} or decisao != 'criar' and not alvo_id:
        raise ErroPlanejamento('Escolha válida de planejamento não informada.')
    pendencias = {int(i) for i in post.getlist('pendencias_rota') if str(i).isdigit()}
    sequencia_normalizada = [(t, venda.pk, sorted(c.pk for c in (checks or []))) for t,venda,checks in sequencia]
    if not sequencia or len({(t,pk) for t,pk,_ in sequencia_normalizada}) != len(sequencia):
        raise ErroPlanejamento('Seleção vazia ou com vendas repetidas. Confira as marcações.')
    payload = dict(data=str(data), tipo=tipo, observacao=observacao, sequencia=sequencia_normalizada,
                   decisao=decisao, rota_alvo=alvo_id, versao=post.get('versao_rota',''))
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    recibo, novo = OperacaoSincronizacao.objects.get_or_create(operation_id=operacao_id, defaults=dict(
        actor=usuario, device_id=UUID(int=0), environment_id='planejamento-servidor', type=TIPO,
        schema_version=1, aggregate_id=str(operacao_id), payload=payload, payload_hash=digest,
        comando=payload, status='enviando'))
    if not novo:
        recibo = OperacaoSincronizacao.objects.select_for_update().get(pk=recibo.pk)
        if recibo.type != TIPO or recibo.actor_id != usuario.pk or recibo.payload_hash != digest:
            raise ErroPlanejamento('Esta tentativa já foi recebida com outro conteúdo. Reabra o planejamento.')
        if recibo.status == 'confirmada':
            return recibo.resultado
    travar_planejamento()
    antigos_ids = set(m.EntregaRotaItem.objects.filter(rota_id=alvo_id).values_list('venda_id',flat=True)) if alvo_id else set()
    ids = antigos_ids | {venda.pk for _,venda,_ in sequencia}
    vendas = {v.pk:v for v in m.Venda.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if set(vendas) != ids or any(v.cancelada for v in vendas.values()):
        raise ErroPlanejamento('Há venda cancelada ou indisponível. Nenhuma rota foi alterada.')
    if m.EventoVenda.objects.filter(venda_id__in=ids, tipo_evento=m.Venda.EVENTO_ENTREGA_ANTERIOR).exists():
        raise ErroPlanejamento('A mercadoria desta venda já foi entregue antes da gravação.')
    # A mesma ordem é usada na gravação online/offline dos checklists.
    list(m.EntregaRotaItem.objects.select_for_update().filter(venda_id__in=ids).order_by('pk'))
    list(m.EntregaChecklistItem.objects.select_for_update().filter(rota_item__venda_id__in=ids).order_by('pk'))
    alvo = carregar_rota(alvo_id, bloquear=True) if alvo_id else None
    if alvo and (not pode_alterar(alvo) or versao(alvo) != post.get('versao_rota')):
        raise ErroPlanejamento(f'Rota #{alvo.pk}: o planejamento mudou ou já possui uso operacional. Nenhuma alteração foi feita.')
    normais = {v.pk for t,v,_ in sequencia if t == 'normal'}
    conflitantes = m.EntregaRotaItem.objects.filter(venda_id__in=normais,is_pendencia=False).exclude(status=m.EntregaRotaItem.STATUS_CANCELADA).values('rota_id')
    conflitos = list(m.EntregaRota.objects.filter(pk__in=conflitantes).exclude(status=m.EntregaRota.STATUS_SUBSTITUIDA)
        .exclude(pk=alvo_id)
        .distinct().prefetch_related('itens__venda','itens__checklist_itens').order_by('pk'))
    desejada = [(v.pk,t=='pendencia', sorted(c.pk for c in (checks or [])) if t=='pendencia' else [])
                for t,v,checks in sequencia]
    # Reenvios antigos sem UUID e cliques com UUIDs diferentes também não criam outra rota.
    igual = next((r for r in conflitos if r.data==data and r.tipo==tipo
        and r.observacao==observacao and _composicao(r)==desejada), None)
    if decisao == 'criar' and igual:
        resultado = dict(record_id=igual.pk, mensagem=f'Essa composição já está na rota #{igual.pk}. Nenhuma duplicidade foi criada.', acao='existente')
    else:
        if conflitos:
            candidato = None
            if decisao=='criar' and len(conflitos)==1 and pode_alterar(conflitos[0]):
                candidato = dict(id=conflitos[0].pk, versao=versao(conflitos[0]))
            nomes = ', '.join('#'+str(r.pk) for r in conflitos)
            raise ErroPlanejamento(f'As vendas selecionadas já pertencem à rota vigente {nomes}. '
                + ('Você pode atualizar ou substituir o planejamento existente.' if candidato else
                   'Há uso operacional ou mais de uma rota envolvida; é necessária conferência administrativa.'), candidato)
        if not validar_reprogramacao(pendencias):
            raise ErroPlanejamento('As pendências mudaram ou já foram regularizadas. Reabra a seleção; nenhuma alteração foi feita.')
        antes = None
        if alvo:
            antes = dict(id=alvo.pk,data=str(alvo.data),tipo=alvo.tipo,observacao=alvo.observacao,
                blocos=list(alvo.itens.values('id','venda_id','ordem_entrega','is_pendencia','origem_pendencia_id','status','conferido_cliente','entrega_concluida','observacao')))
        rota = alvo if decisao=='editar' else m.EntregaRota.objects.create(data=data,tipo=tipo,observacao=observacao)
        if decisao=='editar':
            rota.data=data;rota.tipo=tipo;rota.observacao=observacao
            rota.save(update_fields=['data','tipo','observacao','atualizado_em'])
        existentes = {(b.venda_id,b.is_pendencia):b for b in rota.itens.all()} if decisao=='editar' else {}
        manter = []
        for ordem,(t,venda,checks) in enumerate(sequencia,start=1):
            pendente = t=='pendencia'
            selecionados = v.checklists_pendencia_selecionados(checks,pendencias) if pendente else []
            if pendente and not selecionados:
                raise ErroPlanejamento('Uma pendência selecionada não está mais disponível.')
            bloco = existentes.get((venda.pk,pendente))
            origem = checks[0].rota_item if pendente else None
            if bloco:
                bloco.ordem_entrega=ordem
                bloco.save(update_fields=['ordem_entrega'])
            else:
                bloco=m.EntregaRotaItem.objects.create(rota=rota,venda=vendas[venda.pk],ordem_entrega=ordem,
                    is_pendencia=pendente,origem_pendencia=origem,
                    observacao=f'Pendencia incluida da rota #{origem.rota_id} em {origem.rota.data:%d/%m/%Y}.' if origem else '')
            manter.append(bloco.pk)
            if pendente:
                desejados={c.item_venda_id for c in selecionados}
                bloco.checklist_itens.exclude(item_venda_id__in=desejados).delete()
                ja=set(bloco.checklist_itens.values_list('item_venda_id',flat=True))
                m.EntregaChecklistItem.objects.bulk_create([m.EntregaChecklistItem(rota_item=bloco,item_venda_id=pk) for pk in desejados-ja])
        if decisao=='editar':
            rota.itens.exclude(pk__in=manter).delete()
        if decisao=='substituir':
            alvo.status=m.EntregaRota.STATUS_SUBSTITUIDA
            alvo.save(update_fields=['status','atualizado_em'])
        resultado=dict(record_id=rota.pk, rota_anterior_id=alvo.pk if decisao=='substituir' else None,
            antes=antes, acao=decisao, mensagem=f'Rota #{rota.pk} '+('atualizada.' if decisao=='editar' else 'criada.')
                +(f' Rota #{alvo.pk} substituída; histórico preservado.' if decisao=='substituir' else ''))
    recibo.status='confirmada';recibo.resultado=resultado;recibo.concluido_em=timezone.now()
    recibo.save(update_fields=['status','resultado','concluido_em'])
    return resultado


def historico_substituicoes(rotas):
    ids=[r.pk for r in rotas if r.status==m.EntregaRota.STATUS_SUBSTITUIDA]
    if not ids:
        return
    recibos=OperacaoSincronizacao.objects.filter(type=TIPO,status='confirmada',resultado__rota_anterior_id__in=ids).select_related('actor').order_by('concluido_em')
    por_id={r.pk:r for r in rotas}
    for recibo in recibos:
        rota=por_id.get(recibo.resultado.get('rota_anterior_id'))
        if rota:
            rota.substituicao=dict(vigente_id=recibo.resultado['record_id'],usuario=recibo.actor.get_username(),em=recibo.concluido_em)
    # Regularizações históricas autorizadas usam o diário existente de eventos,
    # com executor textual explícito, sem simular login de um usuário do sistema.
    sem_recibo = [r for r in rotas if r.pk in ids and not hasattr(r, 'substituicao')]
    vendas_ids = {b.venda_id for r in sem_recibo for b in r.itens.all()}
    for evento in m.EventoVenda.objects.filter(venda_id__in=vendas_ids,
            tipo_evento=TIPO_REGULARIZACAO).order_by('criado_em', 'pk'):
        try:
            dados = json.loads(evento.descricao)
        except (ValueError, TypeError):
            continue
        rota = por_id.get(dados.get('rota_anterior_id'))
        if rota and rota.pk in ids:
            rota.substituicao = dict(vigente_id=dados['record_id'], usuario=evento.usuario, em=evento.criado_em)


def historico_edicoes(rota):
    """Versões anteriores sem criar outra rota operacional."""
    rota.historico_edicoes = [dict(antes=r.resultado.get('antes'), em=r.concluido_em,
        usuario=r.actor.get_username()) for r in OperacaoSincronizacao.objects.filter(
            type__in=(TIPO,'entregas.pendencia'), status='confirmada', resultado__record_id=rota.pk,
            resultado__acao='editar').select_related('actor').order_by('-concluido_em', '-pk')]

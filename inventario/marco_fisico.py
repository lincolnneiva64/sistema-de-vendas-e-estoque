"""Physical reference in the existing confirmation/proposal/application journal."""
from decimal import Decimal
from types import SimpleNamespace

from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from .models import (AplicacaoAjuste, DetalheMovimentoEstoque, EventoAjuste,
                     EventoInventario, PropostaAjuste, SinalizacaoFisica)

REGRA = 'marco_fisico_v1'
ROTULOS_SALDO = {
    'provavel': 'Saldo provável',
    'aplicado': 'Referência física aplicada',
    'posterior': 'Saldo atualizado por movimentações posteriores',
}


def ok_referencia(rodada, confirmacoes=None, eventos_admin=None):
    """Select the current immutable OK; administrative corrections keep its time."""
    confirmacoes = list(rodada.confirmacoes.all() if confirmacoes is None else confirmacoes)
    conf = max(confirmacoes, key=lambda c: c.versao_entrada, default=None)
    campos = ('ok_em', 'esperado', 'contado_base', 'contado', 'sequencia_ok', 'embalagens', 'avulsos')
    if (not rodada.ok_em or not conf or conf.rodada_id != rodada.pk
            or conf.versao_entrada >= rodada.versao
            or any(getattr(conf, c) != getattr(rodada, c) for c in campos)):
        raise ValueError('OK sem confirmação original compatível; solicite recontagem.')
    if conf.acesso_id is None:
        if eventos_admin is None:
            eventos_admin = {e.dados.get('confirmacao_id'): e for e in EventoInventario.objects.filter(
                rodada=rodada, acao='contagem_admin_confirmada')}
        por_id = {c.pk: c for c in confirmacoes}
        atual, visitados = conf, set()
        while atual.acesso_id is None:
            evento = eventos_admin.get(atual.pk)
            if not evento or atual.pk in visitados:
                raise ValueError('Confirmação administrativa sem evidência de contagem física original. Registre uma nova contagem física.')
            visitados.add(atual.pk)
            dados = evento.dados
            anterior_id = dados.get('confirmacao_anterior_id')
            if dados.get('tipo') == 'nova_contagem' and anterior_id is None:
                break  # Explicit physical observation, not merely approval of an old number.
            anterior = por_id.get(anterior_id)
            if (dados.get('tipo') != 'correcao_anterior' or anterior is None
                    or anterior.versao_entrada >= atual.versao_entrada
                    or any(getattr(anterior, c) != getattr(atual, c)
                        for c in ('ok_em', 'esperado', 'sequencia_ok'))):
                raise ValueError('Confirmação administrativa não comprova novo horário de contagem física. Revise o OK original ou registre nova contagem.')
            atual = anterior
    return conf


def referencias_estoque(produtos, *, rodada_ids=(), sem_recibo=None):
    """Batch existing receipts, including other conferences; never apply or rewrite."""
    from .models import SequenciaEstoque
    produtos = list(produtos)
    ids = [p.pk for p in produtos]
    sem_ajuste = EventoAjuste.objects.filter(proposta_id=OuterRef('pk'),
        acao='marco_sem_ajuste').order_by('-criado_em').values('criado_em')[:1]
    ultima = PropostaAjuste.objects.filter(estado='aplicado',
        rodada__item__produto_id=OuterRef('rodada__item__produto_id')).annotate(
            instante=Coalesce(F('aplicacao__aplicado_em'), Subquery(sem_ajuste))).filter(
                instante__isnull=False).order_by('-instante', '-pk').values('pk')[:1]
    # Load complete evidence only for the latest reference and requested historical rounds.
    propostas = list(PropostaAjuste.objects.filter(estado='aplicado',
        rodada__item__produto_id__in=ids).filter(Q(pk=Subquery(ultima)) | Q(rodada_id__in=rodada_ids)
        ).select_related('confirmacao', 'rodada__item'))
    marcos = recibos(propostas)
    if sem_recibo is not None:
        sem_recibo.update({p.rodada_id for p in propostas} - {m.proposta.rodada_id for m in marcos})
    por_rodada, por_produto = {}, {}
    for marco in marcos:
        por_rodada[marco.proposta.rodada_id] = marco
        produto_id = marco.proposta.rodada.item.produto_id
        anterior = por_produto.get(produto_id)
        if anterior is None or (marco.aplicado_em, str(marco.proposta_id)) > (anterior.aplicado_em, str(anterior.proposta_id)):
            por_produto[produto_id] = marco
    sequencias = dict(SequenciaEstoque.objects.filter(produto_id__in=ids).values_list('produto_id', 'sequencia'))
    saldos = {p.pk: descrever_saldo(p, por_produto.get(p.pk), sequencias.get(p.pk, 0)) for p in produtos}
    return por_rodada, saldos


def descrever_saldo(produto, marco, sequencia):
    """Describe the stored balance, not an alternative balance or authorization."""
    estado, motivo = 'provavel', 'Sem referência física aplicada.'
    if marco:
        corte = marco.proposta.evidencia.get('sequencia')
        unidade = (produto.unidade_venda_1 or produto.unidade_compra or '').strip().upper()
        if (type(corte) is int and corte >= 0 and produto.quantidade is not None
                and unidade == marco.unidade.strip().upper()):
            corte += 0 if getattr(marco, 'sem_ajuste', False) else 1
            if sequencia == corte and produto.quantidade == marco.depois:
                estado, motivo = 'aplicado', 'Saldo registrado na aplicação da referência física.'
            elif sequencia > corte:
                estado, motivo = 'posterior', 'Saldo operacional após a referência física; a origem dos movimentos fica no histórico.'
            else:
                motivo = 'Referência física aplicada; continuidade do saldo atual a verificar.'
        else:
            motivo = 'Referência física aplicada; saldo, unidade ou sequência atual a verificar.'
    return dict(estado=estado, rotulo=ROTULOS_SALDO[estado], motivo=motivo, marco=marco)


def vigente(rodada, lote=None):
    """A later applied OK supersedes an older one, including zero corrections."""
    if lote is not None:
        return any(p.rodada_id != rodada.pk and p.rodada.item.produto_id == rodada.item.produto_id
            and (p.confirmacao.ok_em >= rodada.ok_em or p.confirmacao.sequencia_ok > rodada.sequencia_ok)
            for p in lote.marcos_aplicados)
    return PropostaAjuste.objects.filter(
        rodada__item__produto_id=rodada.item.produto_id, estado='aplicado').exclude(
        rodada=rodada).filter(Q(confirmacao__ok_em__gte=rodada.ok_em) |
                             Q(confirmacao__sequencia_ok__gt=rodada.sequencia_ok)).exists()


def validar_contagem(rodada, produto, lote=None):
    from .conversao import cadastro_compativel, converter
    from .conversao_fisica import exigir_precisao_ajuste, cadastro_contagem
    from .selecao import itens_incluidos
    conf = ok_referencia(rodada, lote.confirmacoes[rodada.pk] if lote is not None else None,
        lote.confirmacoes_admin if lote is not None else None)
    if rodada.encerrada_em:
        raise ValueError('Contagem retirada ou substituída por recontagem.')
    if vigente(rodada, lote):
        raise ValueError('Existe marco físico mais recente aplicado para este produto.')
    if ((rodada.item_id not in lote.incluidos or lote.maior_numero[rodada.item_id] > rodada.numero)
            if lote is not None else (not itens_incluidos().filter(pk=rodada.item_id).exists()
                or rodada.item.rodadas.filter(numero__gt=rodada.numero).exists())):
        raise ValueError('Contagem retirada ou substituída por recontagem.')
    if not produto.ativo or produto.excluido or not cadastro_compativel(produto, rodada.item.cadastro):
        raise ValueError('Produto ou unidade alterados desde a contagem.')
    exigir_precisao_ajuste(rodada)
    valores = converter(cadastro_contagem(rodada.item), rodada.embalagens, rodada.avulsos)
    if valores[2:] != (rodada.contado, rodada.contado_base):
        raise ValueError('Contagem incompatível com as quantidades físicas registradas.')
    # Earlier signals remain audit evidence; only unresolved issues at/after this
    # OK affect the new reference. The responsible person still authorizes it.
    if (any(item == rodada.item_id and criado >= rodada.ok_em for item, criado in lote.sinais_marco)
            if lote is not None else SinalizacaoFisica.objects.filter(rodada__item_id=rodada.item_id,
                criado_em__gte=rodada.ok_em, resolvida_em__isnull=True).exists()):
        raise ValueError('Sinalização física posterior ao OK sem resolução.')
    return conf


def carregar(lote):
    """Request-local batches, including all products in the authorized lot."""
    if hasattr(lote, 'marcos_aplicados'):
        return
    produtos = [r.item.produto_id for r in lote.rodadas.values()]
    lote.marcos_aplicados = list(PropostaAjuste.objects.filter(estado='aplicado',
        rodada__item__produto_id__in=produtos).select_related('confirmacao', 'rodada__item'))
    lote.detalhes_marco = {d.movimento_id: d for d in DetalheMovimentoEstoque.objects.filter(
        movimento_id__in=[m.pk for ms in lote.movimentos.values() for m in ms])}
    lote.aplicacoes_marco = {f'Movimentação manual #{a.decisao.movimentacao_id}': a
        for a in AplicacaoAjuste.objects.filter(proposta__rodada_id__in=lote.rodadas,
            proposta__estado='aplicado').select_related('proposta__confirmacao', 'decisao__movimentacao')}
    lote.sinais_marco = list(SinalizacaoFisica.objects.filter(
        rodada__item_id__in=[r.item_id for r in lote.rodadas.values()],
        resolvida_em__isnull=True).values_list('rodada__item_id', 'criado_em'))


def comprovar(rodada, produto, movimentos, *, travar=False, lote=None):
    """Only effective writes after the chosen OK; never sum documents twice."""
    from .services import sequencia, verificar_observador
    from .conciliacao_documental import conciliar
    from .saldo_documental import quantidade_historica, unidade
    from . import temporalidade
    if lote is not None:
        lote.conferir(rodada, travar)
        carregar(lote)
        temporalidade.carregar(lote)
        if lote.erro_observador:
            raise ValueError(lote.erro_observador)
    else:
        verificar_observador()
    validar_contagem(rodada, produto, lote)
    movimentos = [m for m in movimentos if m.sequencia > rodada.sequencia_ok]
    detalhes = lote.detalhes_marco if lote is not None else {
        d.movimento_id: d for d in DetalheMovimentoEstoque.objects.filter(movimento_id__in=[m.pk for m in movimentos])}
    saldo, posicao, documentos = rodada.esperado, rodada.sequencia_ok, []
    for m in movimentos:
        if (m.sequencia != posicao + 1 or m.antes != saldo or m.depois is None
                or m.registrado_em < rodada.ok_em):
            raise ValueError(f'Movimento #{m.pk}: sequência posterior ao OK incompleta.')
        from estoque.services.estoque_fisico import prova_evento
        d = detalhes.get(m.pk)
        aplicacao = (lote.aplicacoes_marco.get(m.referencia) if lote is not None else AplicacaoAjuste.objects.filter(decisao__movimentacao__produto_id=m.produto_id,
            decisao__movimentacao__estoque_antes=m.antes,
            decisao__movimentacao__estoque_depois=m.depois,
            proposta__rodada=rodada, proposta__estado='aplicado').select_related(
                'decisao__movimentacao', 'proposta__confirmacao').first()) if m.origem == 'ajuste_manual' else None
        if aplicacao and m.referencia == f'Movimentação manual #{aplicacao.decisao.movimentacao_id}':
            # The correction establishes this count; it is not another physical
            # receipt to add to that same count's projection.
            from .ajustes import assinatura
            e = aplicacao.proposta.evidencia
            if (assinatura(e) != aplicacao.proposta.assinatura
                    or aplicacao.evidencia['preparacao'] != e
                    or aplicacao.antes + aplicacao.diferenca != aplicacao.depois
                    or m.sequencia != e['sequencia'] + 1):
                raise ValueError('Auditoria da aplicação incompatível.')
            prova = dict(observador=m.pk, sequencia=m.sequencia, efeito='0',
                origem=m.origem, referencia=m.referencia, unidade=aplicacao.unidade,
                antes=str(m.antes), depois=str(m.depois), produto=m.produto_id, referencia_aplicada=True)
        elif (evento_fisico := prova_evento(m)) is not None:
            if evento_fisico.antes is None or evento_fisico.depois is None:
                raise ValueError('Movimento físico sem referência exata.')
            prova = dict(observador=m.pk, sequencia=m.sequencia, produto=m.produto_id,
                origem=m.origem, referencia=m.referencia, antes=str(m.antes), depois=str(m.depois),
                efeito=str(m.depois-m.antes), evento_fisico=str(evento_fisico.pk),
                registrado_em=m.registrado_em.isoformat())
        elif d:
            # Immutable attribution identifies the operand and frozen conversion.
            # A manual adjustment's operand is an absolute target, not a delta.
            valor = quantidade_historica(d, d.quantidade_entrada, d.unidade_entrada)
            delta = m.depois - m.antes
            if (unidade(d.unidade_base) != unidade(rodada.item.cadastro['base'])
                    or valor is None or d.acao in ('regularizacao', 'regularizacao_conferencia', 'cadastro')):
                raise ValueError(f'Movimento #{m.pk}: efeito físico posterior não comprovado.')
            esperado = (m.depois if d.acao == 'ajuste' else
                        -delta if d.acao == 'saida' else delta if d.acao in ('entrada', 'devolucao') else None)
            if (esperado is None or valor.quantize(Decimal('.001')) != esperado
                    or (d.acao != 'ajuste' and valor <= 0)):
                raise ValueError(f'Movimento #{m.pk}: quantidade posterior incompatível com a atribuição.')
            prova = dict(observador=m.pk, sequencia=m.sequencia, produto=m.produto_id,
                origem=m.origem, referencia=m.referencia, unidade=d.unidade_base,
                antes=str(m.antes), depois=str(m.depois), efeito=str(delta),
                registrado_em=m.registrado_em.isoformat(), atribuicao=d.pk,
                conversao=d.conversao, fator=str(d.fator),
                quantidade_entrada=str(d.quantidade_entrada), unidade_entrada=d.unidade_entrada)
        else:
            prova = conciliar(rodada, [m], travar=travar, _lote=lote)[0]
            prova['efeito'] = str(m.depois - m.antes)
        # Documentary continuity is always checked above, even when the goods
        # had physically moved before the count. Only the physical delta differs.
        if not aplicacao:
            prova = temporalidade.aplicar(prova, temporalidade.contexto(rodada, m, d, lote))
        documentos.append(prova)
        saldo, posicao = m.depois, m.sequencia
    atual = lote.sequencias.get(produto.pk, 0) if lote is not None else sequencia(produto.pk)
    if posicao != atual or saldo != produto.quantidade:
        raise ValueError('Saldo ou sequência posterior ao OK incompletos.')
    return posicao, documentos


def resultante(contado, documentos):
    return contado + sum((Decimal(d['efeito']) for d in documentos), Decimal(0))


def previa(contado, documentos, saldo_documental):
    """Single arithmetic for the panel, signed preview and locked execution."""
    projetado = resultante(contado, documentos)
    if saldo_documental is None or not Decimal(0) <= projetado < Decimal('1000000000'):
        raise ValueError('Saldo proposto fora dos limites do estoque.')
    return dict(resultante=projetado, diferenca=projetado - saldo_documental,
        efeito_fisico=projetado - contado)


def recibos(propostas):
    """Normalize zero-effect receipts without inventing a stock movement."""
    propostas = list(propostas)
    aplicacoes = {a.proposta_id: a for a in AplicacaoAjuste.objects.filter(
        proposta__in=propostas).select_related('proposta__confirmacao', 'proposta__rodada__item', 'decisao')}
    eventos = {e.proposta_id: e for e in EventoAjuste.objects.filter(
        proposta__in=propostas, acao='marco_sem_ajuste').select_related(
            'proposta__confirmacao', 'proposta__rodada__item', 'usuario')}
    return [r for p in propostas
            if (r := normalizar_recibo(p, aplicacoes.get(p.pk), eventos.get(p.pk))) is not None]


def normalizar_recibo(p, a=None, e=None):
    """Validate a preloaded receipt with the same rules used by application readers."""
    if a is not None:
        from .ajustes import assinatura
        if (p.estado != 'aplicado' or assinatura(p.evidencia) != p.assinatura
                or a.evidencia.get('preparacao') != p.evidencia
                or a.decisao.rodada_id != p.rodada_id
                or a.decisao.item_id != a.proposta.rodada.item_id
                or a.antes + a.diferenca != a.depois
                or a.unidade != p.evidencia.get('cadastro', {}).get('base')):
            raise ValueError('Auditoria da referência física aplicada incompatível.')
        return a
    elif e is not None:
        from .ajustes import assinatura
        dados = e.dados
        if (p.estado != 'aplicado' or p.evidencia.get('regra') != REGRA
                or assinatura(p.evidencia) != p.assinatura
                or assinatura(dados.get('preparacao')) != p.assinatura
                or Decimal(p.evidencia['diferenca']) != 0
                or Decimal(p.evidencia['atual']) != Decimal(p.evidencia['resultante'])):
            raise ValueError('Auditoria do marco sem ajuste incompatível.')
        return SimpleNamespace(pk=e.pk, proposta=e.proposta, proposta_id=p.pk,
            usuario_id=e.usuario_id, usuario=e.usuario, aplicado_em=e.criado_em,
            antes=Decimal(p.evidencia['atual']), depois=Decimal(p.evidencia['resultante']),
            diferenca=Decimal(0), unidade=p.evidencia['cadastro']['base'],
            evidencia=dados, sem_ajuste=True)
    return None


def registrar_sem_ajuste(usuario, proposta, rodada, atual):
    """Called under the same product lock and atomic application transaction."""
    from estoque.models import Produto
    from django.utils import timezone
    proposta.estado = 'aplicado'
    proposta.save(update_fields=['estado'])
    EventoAjuste.objects.create(proposta=proposta, usuario=usuario,
        acao='marco_sem_ajuste', dados=dict(preparacao=proposta.evidencia,
            autorizado_por=proposta.autorizado_por_id, justificativa=proposta.justificativa))
    EventoInventario.objects.create(inventario_id=rodada.item.inventario_id,
        rodada=rodada, usuario=usuario, acao='marco_fisico_aplicado',
        dados=dict(proposta=str(proposta.pk), confirmacao=proposta.confirmacao_id,
                   regra=REGRA, ajuste='0', saldo=str(atual['resultante'])))
    Produto.objects.filter(pk=rodada.item.produto_id).update(estoque_conferido=True,
        estoque_conferido_em=timezone.now(), estoque_conferido_por=usuario)
    return recibos([proposta])[0]

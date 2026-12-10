"""Exact integer physical balance; decimal commercial balance is only a projection.

Inactive until the additive migration AND explicit operational activation. No
product is inferred from its name, ID, old decimal stock or historical documents.
"""
from contextvars import ContextVar
from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_EVEN
from django.conf import settings
from django.db import transaction, connection

_escrevendo = ContextVar('estoque_fisico_escrevendo', default=False)
_consulta_controles = ContextVar('estoque_fisico_consulta_controles', default=None)


@contextmanager
def consulta_controles(produtos):
    """Snapshot exclusivo da apresentação; nunca envolver gravações neste contexto."""
    from estoque.models import EstoqueFisicoIndivisivel
    controles = ({c.produto_id: c for c in EstoqueFisicoIndivisivel.objects.filter(
        produto_id__in=produtos)} if habilitado() else {})
    token = _consulta_controles.set(controles)
    try:
        yield
    finally:
        _consulta_controles.reset(token)


def habilitado():
    return getattr(settings, 'ESTOQUE_FISICO_INDIVISIVEL_HABILITADO', False)


def controle(produto_id):
    if not habilitado() or produto_id is None:
        return None
    consulta = _consulta_controles.get()
    if consulta is not None:
        return consulta.get(produto_id)
    from estoque.models import EstoqueFisicoIndivisivel
    return EstoqueFisicoIndivisivel.objects.filter(produto_id=produto_id).first()


def inteiro(valor):
    valor = Decimal(str(valor))
    if not valor.is_finite() or valor < 0 or valor != valor.to_integral_value():
        raise ValueError('Informe uma quantidade inteira de pacotes físicos de 1 KG.')
    return int(valor)


def projetar(saldo, fator):
    return (Decimal(saldo) / Decimal(fator)).quantize(Decimal('.001'), rounding=ROUND_HALF_EVEN)


def validar(c, produto):
    if ((produto.unidade_venda_1 or '').upper() != 'FD'
            or (produto.unidade_venda_2 or '').upper() != c.unidade
            or produto.fator_conversao != c.fator or not produto.vende_fracionado
            or c.unidade != 'KG' or not 1 <= c.fator <= 1000):
        raise ValueError('Característica física incompatível com o cadastro autorizado.')


@transaction.atomic
def autorizar(produto_id, usuario, justificativa):
    """Records capability only; never derives or changes stock. No automatic IDs."""
    from estoque.models import Produto, EstoqueFisicoIndivisivel, EventoEstoqueFisico
    if not habilitado() or not usuario.has_perm('inventario.aprovar_ajuste'):
        raise ValueError('Ativação física exige ambiente habilitado e permissão gerencial.')
    if not justificativa.strip():
        raise ValueError('Informe a comprovação da embalagem indivisível de 1 KG.')
    p = Produto.objects.select_for_update().get(pk=produto_id)
    fator = inteiro(p.fator_conversao)
    c = EstoqueFisicoIndivisivel(produto=p, unidade='KG', fator=fator,
        autorizado_por=usuario, justificativa=justificativa)
    validar(c, p)
    c.save(force_insert=True)
    EventoEstoqueFisico.objects.create(controle=c, versao=0, antes=None, depois=None,
        base_antes=p.quantidade, base_depois=p.quantidade,
        evidencia=dict(regra='pacotes_1kg_v1', acao='autorizacao', usuario=usuario.pk,
                       justificativa=justificativa, unidade='KG', fator=fator))
    return c


@transaction.atomic
def escrever(produto_id, *, quantidade=None, unidade=None, sinal=1,
             saldo=None, evidencia=None):
    if not habilitado():
        raise ValueError('Controle físico indivisível desabilitado neste processo.')
    from estoque.models import Produto, EstoqueFisicoIndivisivel, EventoEstoqueFisico
    p = Produto.objects.select_for_update().get(pk=produto_id)
    c = EstoqueFisicoIndivisivel.objects.select_for_update().get(produto_id=produto_id)
    validar(c, p)
    if c.saldo is not None and p.quantidade != projetar(c.saldo, c.fator):
        raise ValueError('Saldo físico e projeção divergentes; operação recusada.')
    if saldo is None:
        if c.saldo is None:
            raise ValueError('Aguarde confirmação da referência física; contagens preservadas.')
        q = Decimal(str(quantidade))
        u = str(unidade or '').upper()
        if u == 'FD':
            q *= c.fator
        elif u != c.unidade:
            raise ValueError('Unidade incompatível com os pacotes físicos.')
        unidades = inteiro(q)
        if sinal not in (-1, 1):
            raise ValueError('Sentido de movimentação inválido.')
        if c.saldo + sinal * unidades < 0:
            raise ValueError(f'Estoque insuficiente. Disponível: {c.saldo} {c.unidade}.')
        novo = inteiro(c.saldo + sinal * unidades)
    else:
        novo = inteiro(saldo)
    antes = p.quantidade
    depois = projetar(novo, c.fator)
    if depois >= Decimal('1000000000'):
        raise ValueError('Saldo fora dos limites do estoque.')
    from inventario.models import SequenciaEstoque
    sequencia = SequenciaEstoque.objects.filter(produto_id=p.pk).values_list('sequencia', flat=True).first() or 0
    from inventario.rastreabilidade import autoria_venda
    autoria = autoria_venda()
    evento = EventoEstoqueFisico.objects.create(controle=c, versao=c.versao+1,
        antes=c.saldo, depois=novo, base_antes=antes, base_depois=depois,
        evidencia=dict(regra='pacotes_1kg_v1', unidade=c.unidade, fator=c.fator,
            quantidade=str(quantidade), unidade_entrada=unidade, sinal=sinal,
            referencia={**autoria, **(evidencia or {})}, sequencia=sequencia + int(antes != depois)))
    c.saldo, c.versao = novo, c.versao+1
    c.save(update_fields=['saldo', 'versao'])
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('estoque.evento_fisico', %s, true)", [str(evento.pk)])
    token = _escrevendo.set(True)
    try:
        Produto.objects.filter(pk=p.pk).update(quantidade=depois)
    finally:
        _escrevendo.reset(token)
        if not connection.needs_rollback:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('estoque.evento_fisico', '', true)")
    if antes != depois:
        from inventario.models import MovimentoObservado
        m = MovimentoObservado.objects.filter(produto_id=p.pk).order_by('-sequencia').first()
        if not m or m.sequencia != sequencia+1 or m.antes != antes or m.depois != depois:
            raise ValueError('Movimento físico sem observador compatível.')
    return antes, depois, evento


def atualizar_queryset(qs, valores):
    if not habilitado() or _escrevendo.get() or 'quantidade' not in valores:
        return None
    from estoque.models import EstoqueFisicoIndivisivel
    ids = list(EstoqueFisicoIndivisivel.objects.filter(produto_id__in=qs.values('pk')).values_list('produto_id', flat=True))
    if not ids:
        return None
    # Unknown writers must not silently manufacture a physical quantity from a
    # rounded decimal. All opted-in writes use explicit physical operands.
    raise ValueError('Produto com saldo físico: utilize o fluxo auditado de movimentação.')


def entradas_compra(itens, documento):
    """Apply purchase entries with one authoritative physical-profile lookup.

    Product locks also serialize physical activation. This restricted entry point
    replaces the per-update ORM lookup with that batch proof, never with a cache
    or an unguarded writer. The physical database triggers remain in force.
    """
    from django.db import models
    from django.utils import timezone
    from estoque.models import Produto, EstoqueFisicoIndivisivel
    from inventario.rastreabilidade import identificar_entradas_compra
    if not connection.in_atomic_block:
        raise ValueError('Entradas da compra exigem a transação de finalização.')
    itens = [i for i in itens if i.produto_id]
    ids = [i.produto_id for i in itens]
    if len(ids) != len(set(ids)):
        raise ValueError('Produto repetido na compra.')
    produtos = {p.pk: p for p in Produto.objects.select_for_update().filter(
        pk__in=ids).order_by('pk')}
    if set(produtos) != set(ids):
        raise ValueError('Produto da compra não encontrado.')
    perfis = (EstoqueFisicoIndivisivel.objects.filter(
        produto_id__in=ids).in_bulk() if habilitado() else {})
    saldos, convencionais, movimentos = {}, {}, []
    for item in itens:
        p = produtos[item.produto_id]
        quantidade = Decimal(str(item.quantidade))
        if not quantidade.is_finite() or quantidade <= 0:
            raise ValueError('Quantidade da compra inválida.')
        unidade_base = str(p.unidade_venda_1 or p.unidade_compra or '').strip().upper()
        if not unidade_base or str(item.unidade or '').strip().upper() != unidade_base:
            raise ValueError('Unidade da entrada da compra incompatível com o estoque.')
        antes = p.quantidade
        if p.pk in perfis:
            _, depois, _ = escrever(p.pk, quantidade=quantidade, unidade=item.unidade,
                                    evidencia={'fluxo': 'compra', 'documento': documento})
        else:
            # Absence was checked under the same row lock required by autorizar.
            # Only stock/timestamp fields are written here; price guards are not bypassed.
            depois = Decimal(str(antes or '0')) + quantidade
            convencionais[p.pk] = depois
        movimentos.append((p.pk, antes if p.pk in perfis else depois - quantidade, depois))
        saldos[p.pk] = depois
    if convencionais:
        # PostgreSQL still runs the existing row trigger once for each product.
        # All affected rows were locked before the batch profile check.
        valores = models.Case(*[
            models.When(pk=pk, then=models.Value(saldo))
            for pk, saldo in convencionais.items()
        ], output_field=Produto._meta.get_field('quantidade'))
        atualizados = models.QuerySet.update(
            Produto.objects.filter(pk__in=convencionais), quantidade=valores,
            atualizado_em=timezone.now())
        if atualizados != len(convencionais):
            raise ValueError('Nem todas as entradas da compra foram aplicadas.')
    identificar_entradas_compra(movimentos, documento)
    return saldos


def salvar_produto(p, anterior, args, kwargs):
    if not p.pk or not habilitado() or _escrevendo.get():
        return False
    c = controle(p.pk)
    if c is None:
        return False
    from estoque.models import Produto
    atual = Produto.objects.get(pk=p.pk)
    validar(c, p)
    if p.quantidade != atual.quantidade and (kwargs.get('update_fields') is None or 'quantidade' in kwargs['update_fields']):
        raise ValueError('Produto com saldo físico: utilize o fluxo auditado de movimentação.')
    return False


def representacao(rodada):
    c = controle(getattr(rodada.item, 'produto_id', None))
    if not c:
        return None
    cadastro = rodada.item.cadastro
    if cadastro['base'] != 'FD' or cadastro['secundaria'] != c.unidade or Decimal(cadastro['fator']) != c.fator:
        raise ValueError('Conversão física congelada incompatível.')
    total = inteiro(rodada.embalagens*c.fator + rodada.avulsos)
    from inventario.conversao import converter
    if converter(cadastro, rodada.embalagens, rodada.avulsos)[2:] != (rodada.contado, rodada.contado_base):
        raise ValueError('Contagem física incompatível com a projeção preservada.')
    return dict(regra='pacotes_1kg_v1', base='FD', secundaria=c.unidade, fator=str(c.fator),
        total_unidades=str(total), projecao=str(projetar(total, c.fator)),
        embalagens=str(rodada.embalagens), avulsos=str(rodada.avulsos),
        contado=str(rodada.contado), residuo_unidades=str(Decimal(total)-rodada.contado_base*c.fator),
        residuo_base_numerador=str(Decimal(total)-rodada.contado_base*c.fator), residuo_base_denominador=str(c.fator))


def ajustar_base(produto_id, base, evidencia):
    c = controle(produto_id)
    if not c:
        return None
    # Only a unique canonical projection can be interpreted as physical stock.
    # The signed conference supplies its exact target separately below.
    total = (Decimal(base)*c.fator).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    if projetar(total, c.fator) != Decimal(base):
        raise ValueError('Saldo informado não representa pacotes físicos inteiros; informe uma referência física exata.')
    return escrever(produto_id, saldo=total, evidencia=evidencia)


def prova_evento(movimento):
    if not habilitado():
        return None
    from estoque.models import EventoEstoqueFisico
    # Observer IDs/sequences are frozen when the write completes, not guessed
    # from equal quantities or approximate timestamps.
    return EventoEstoqueFisico.objects.filter(
        controle_id=movimento.produto_id,
        evidencia__sequencia=movimento.sequencia, base_antes=movimento.antes, base_depois=movimento.depois).first()


def prova_operacional(movimento, evento):
    """Keep exact physical/documentary effect separate from its decimal delta."""
    from fractions import Fraction
    if evento is None or evento.antes is None or evento.depois is None:
        return None
    return dict(exato=Fraction(evento.depois-evento.antes, evento.evidencia['fator']),
        operacional=movimento.depois-movimento.antes, unidade='FD',
        antes=movimento.antes, depois=movimento.depois, observador=movimento.pk,
        sequencia=movimento.sequencia, operacao=str(evento.pk), ordem=1,
        quantidade=evento.evidencia.get('quantidade'),
        unidade_entrada=evento.evidencia.get('unidade_entrada'),
        fator=Decimal(evento.evidencia['fator']), regra='pacotes_1kg_v1')


def enriquecer_historico(linhas, produto_id, evidencias):
    """Bounded, read-only page enrichment, without reinterpreting old records."""
    if not controle(produto_id):
        return
    from estoque.models import EventoEstoqueFisico
    from inventario.models import MovimentoObservado
    pares = []
    digitais = {r['pk']: r for r in linhas if r['fonte'] == 'digital'}
    for r in linhas:
        if r.get('documento_atual') or r.get('informacao_sem_efeito') or r.get('fluxo_invalido'):
            continue
        vinculados = evidencias.get((r['fonte'], r['pk']), [])
        if len(vinculados) == 1:
            pares.append((r, vinculados[0]))
    pares.extend((digitais[m.pk], m) for m in MovimentoObservado.objects.filter(
        produto_id=produto_id, pk__in=digitais))
    sequencias = {m.sequencia for _, m in pares}
    eventos = list(EventoEstoqueFisico.objects.filter(controle_id=produto_id,
        evidencia__sequencia__in=list(sequencias))) if sequencias else []
    for r, m in pares:
        candidatos = [e for e in eventos if e.evidencia['sequencia'] == m.sequencia
            and e.base_antes == m.antes and e.base_depois == m.depois and e.antes != e.depois]
        if len(candidatos) != 1:
            continue
        prova = prova_operacional(m, candidatos[0])
        if prova:
            r.update(operacao_historica=prova, fluxo_documental_exato=prova['exato'],
                registro_original=dict(antes=m.antes, depois=m.depois,
                    movimentado=abs(m.depois-m.antes), unidade='FD'),
                quantidade_fisica_antes=candidatos[0].antes,
                quantidade_fisica_depois=candidatos[0].depois)


def projetar_conferencia(rodada, documentos, saldo_documental):
    fisico = representacao(rodada)
    if not fisico:
        return None
    from inventario.models import MovimentoObservado
    from inventario.saldo_documental import provar_atribuicao
    from fractions import Fraction
    total = Fraction(fisico['total_unidades'])
    for doc in documentos:
        if doc.get('momento_fisico') == 'anterior' or doc.get('referencia_aplicada'):
            continue
        m = MovimentoObservado.objects.select_related('detalhe').get(pk=doc['observador'])
        evento = prova_evento(m)
        if evento:
            if evento.antes is None or evento.depois is None:
                raise ValueError('Movimento sem quantidade física comprovada.')
            efeito = Fraction(evento.depois-evento.antes)
        else:
            # Old commercial snapshots can prove an exact operand, but a bare
            # rounded observer delta can never be promoted to physical evidence.
            d = getattr(m, 'detalhe', None)
            prova = provar_atribuicao(d) if d else None
            if not prova:
                raise ValueError(f'Movimento #{m.pk}: quantidade física inteira não comprovada.')
            efeito = prova['exato'] * int(fisico['fator'])
        if efeito.denominator != 1:
            raise ValueError('Movimento histórico fracionário; revisão física necessária, sem arredondamento automático.')
        total += efeito
    if total.denominator != 1 or total < 0:
        raise ValueError('Saldo físico resultante inválido.')
    alvo = projetar(total.numerator, int(fisico['fator']))
    return dict(resultante=alvo, diferenca=alvo-saldo_documental,
        efeito_fisico=alvo-rodada.contado_base, saldo_fisico=str(total.numerator))


def quantidade_fisica(c, quantidade, unidade):
    u = str(unidade or '').strip().upper()
    q = Decimal(str(quantidade))
    if u == 'FD':
        q *= c.fator
    elif u != c.unidade:
        raise ValueError('Unidade histórica não comprova a quantidade física; revise sem arredondar.')
    return inteiro(q)


def snapshot_venda(produto, quantidade, unidade):
    c = controle(produto.pk)
    if not c:
        return None
    if c.saldo is None:
        raise ValueError('Aguarde confirmação da referência física do produto.')
    vendido = quantidade_fisica(c, quantidade, unidade)
    depois = projetar(c.saldo, c.fator)
    if produto.quantidade != depois:
        raise ValueError('Saldo físico e projeção divergentes; operação recusada.')
    antes = projetar(c.saldo+vendido, c.fator)
    return dict(estoque_antes=antes, estoque_movimentado=antes-depois,
                estoque_depois=depois, estoque_unidade_snapshot='FD')


@transaction.atomic
def corrigir_compra(produto_id, antigos, novos, *, documento, usuario):
    """Only explicit commercial operands; never reconstruct from rounded deltas."""
    if not habilitado():
        return None
    from estoque.models import Produto
    Produto.objects.select_for_update().get(pk=produto_id)
    c = controle(produto_id)
    if not c:
        return None
    anterior = sum(quantidade_fisica(c, q, u) for q, u in antigos)
    posterior = sum(quantidade_fisica(c, q, u) for q, u in novos)
    if anterior == posterior:
        return None
    if c.saldo is None:
        raise ValueError('Compra exige referência física confirmada antes da correção.')
    return escrever(produto_id, saldo=c.saldo+posterior-anterior,
        evidencia=dict(fluxo='edicao_compra', documento=documento, usuario=usuario.pk,
                       anterior=anterior, posterior=posterior))

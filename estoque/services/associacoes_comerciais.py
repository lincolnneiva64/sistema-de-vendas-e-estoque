"""Configuração administrativa. Não é chamada por Vendas/Pedidos nesta etapa."""
import hashlib
import json
from functools import lru_cache

from django.contrib.admin.models import CHANGE, LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Q

from estoque.models import (AssociacaoCategoriaSegmento as Associacao,
    ExcecaoProdutoSegmento as Excecao, Categoria, Produto, SegmentoComercial)

VER = 'estoque.view_associacaocategoriasegmento'
EDITAR = 'estoque.configurar_associacoescomerciais'
HERDAVEIS = {'principal','complementar'}
AFINIDADES_INTERFACE = [('principal','Principal'),('complementar','Complementar'),('sem','Sem definição')]


def afinidade_interface(valor):
    # Compatibilidade de leitura: não converter registros antigos no banco.
    return valor if valor in HERDAVEIS else 'sem'


def situacao_produto(produto, afinidade, excecao='', *, segmento_ativo=True):
    """Estado de apresentação e aplicabilidade; sem consultas ou gravações."""
    disponivel = produto.ativo and not produto.excluido and segmento_ativo
    herda = afinidade in HERDAVEIS
    vinculado = disponivel and (excecao=='incluir' or (excecao!='excluir' and herda))
    return {'vinculado':vinculado,'pode_vincular':disponivel and not vinculado,
            'pode_vincular_especifico':disponivel and excecao!='incluir',
            'pode_desvincular':vinculado,'pode_restaurar':bool(excecao),
            'restauracao_vincula':disponivel and herda}


@lru_cache(maxsize=1)
def schema_disponivel():
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('estoque_associacaocategoriasegmento'), to_regclass('estoque_excecaoprodutosegmento')")
        return all(cursor.fetchone())


def estado(segmento_id):
    return {'categorias': list(Associacao.objects.filter(segmento_id=segmento_id)
        .order_by('categoria_id').values_list('categoria_id', 'afinidade')),
        'produtos': list(Excecao.objects.filter(segmento_id=segmento_id)
        .order_by('produto_id').values_list('produto_id', 'acao', 'justificativa'))}


def versao(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def produtos_efetivos(segmento_ids, *, configuracoes=None, categorias=None):
    """União sem joins multiplicadores; exclusões valem somente no segmento.

    Histórico individual é outra fonte, preservada no serviço operacional atual.
    Não consultar preços, estoque ou histórico de vendas para configurar afinidade.
    """
    ids = list(segmento_ids)
    if configuracoes is None:
        ids = list(SegmentoComercial.objects.filter(pk__in=ids, ativo=True).values_list('pk', flat=True))
        configuracoes = {pk: {'categorias': [], 'produtos': []} for pk in ids}
        for sid, cid, afin in Associacao.objects.filter(segmento_id__in=ids).values_list('segmento_id','categoria_id','afinidade'):
            configuracoes[sid]['categorias'].append((cid, afin))
        for sid, pid, acao, motivo in Excecao.objects.filter(segmento_id__in=ids).values_list('segmento_id','produto_id','acao','justificativa'):
            configuracoes[sid]['produtos'].append((pid, acao, motivo))
    categorias = categorias if categorias is not None else list(Categoria.objects.filter(ativa=True))
    nomes = {c.pk: c.nome for c in categorias if c.ativa}
    total = Q(pk__in=[])
    for sid in ids:
        cfg = configuracoes[sid]
        herdadas = [nomes[cid] for cid, a in cfg['categorias'] if cid in nomes and a in HERDAVEIS]
        inclusoes = [pid for pid, a, _ in cfg['produtos'] if a == 'incluir']
        exclusoes = [pid for pid, a, _ in cfg['produtos'] if a == 'excluir']
        total |= (Q(categoria__in=herdadas) | Q(pk__in=inclusoes)) & ~Q(pk__in=exclusoes)
    return Produto.objects.filter(ativo=True, excluido=False).filter(total).order_by('nome','pk')


@transaction.atomic
def salvar(segmento_id, *, usuario, token, afinidades=None, produto_ids=(), acao=None,
           justificativa='', origem='interface', _aplicabilidade=None, _tres_afinidades=False):
    if not usuario.is_active or not usuario.has_perm(EDITAR):
        raise PermissionDenied('Sem permissão para configurar associações comerciais.')
    segmento = SegmentoComercial.objects.select_for_update().get(pk=segmento_id)
    antes = estado(segmento.pk)
    if token != versao(antes):
        raise ValidationError('A configuração foi alterada por outro operador. Recarregue antes de salvar.')
    if afinidades is not None:
        if produto_ids or acao:
            raise ValidationError('Salve categorias e exceções em operações separadas.')
        validas = set(Associacao.Afinidade.values)
        if any(v not in validas for v in afinidades.values()):
            raise ValidationError('Afinidade inválida.')
        ids = set(afinidades)
        if ids != set(Categoria.objects.filter(pk__in=ids).values_list('pk', flat=True)):
            raise ValidationError('Categoria não localizada; nenhuma alteração foi salva.')
        atuais = dict(antes['categorias'])
        if _tres_afinidades:
            # Salvar outro campo não deve regravar individual legado como sem.
            afinidades = {cid:('individual' if a=='sem' and atuais.get(cid)=='individual' else a)
                          for cid,a in afinidades.items()}
        alteradas = {cid: a for cid, a in afinidades.items() if atuais.get(cid, 'sem') != a}
        remover = [cid for cid, a in alteradas.items() if a == 'sem']
        if remover:
            Associacao.objects.filter(segmento=segmento, categoria_id__in=remover).delete()
        inserir = [Associacao(segmento=segmento, categoria_id=cid, afinidade=a)
                   for cid, a in alteradas.items() if a != 'sem']
        if inserir:
            Associacao.objects.bulk_create(inserir, update_conflicts=True,
                unique_fields=['segmento','categoria'], update_fields=['afinidade'])
    else:
        ids = set(produto_ids)
        if not ids or len(ids) > 200 or any(not isinstance(pk, int) or pk <= 0 for pk in ids):
            raise ValidationError('Selecione de 1 a 200 produtos por operação.')
        if acao not in ('incluir','excluir','restaurar') or len(justificativa) > 240:
            raise ValidationError('Ação inválida ou justificativa maior que 240 caracteres.')
        qs = Produto.objects.filter(pk__in=ids)
        if _aplicabilidade is not None:
            selecionados = list(qs.only('id','categoria','ativo','excluido'))
            if {p.pk for p in selecionados} != ids:
                raise ValidationError('Há produto não localizado na seleção. Nenhum item foi alterado.')
            afinidades_atuais = dict(antes['categorias'])
            cats = {c.nome:afinidades_atuais.get(c.pk,'sem') for c in Categoria.objects.filter(ativa=True)} if acao!='restaurar' else {}
            exs = {pid:a for pid,a,_ in antes['produtos']}
            chave = {'incluir':'pode_vincular_especifico' if _aplicabilidade.get('especifico') else 'pode_vincular',
                     'excluir':'pode_desvincular','restaurar':'pode_restaurar'}[acao]
            aplicaveis = {p.pk for p in selecionados if situacao_produto(p,cats.get(p.categoria,'sem'),exs.get(p.pk,''),segmento_ativo=segmento.ativo)[chave]}
            _aplicabilidade.update(selecionados=len(ids),aplicados=len(aplicaveis),ignorados=len(ids-aplicaveis))
            if not aplicaveis:
                raise ValidationError('A ação não se aplica aos produtos selecionados. Nenhuma configuração foi alterada.')
            ids = aplicaveis
        else:
            if acao != 'restaurar':
                qs = qs.filter(ativo=True, excluido=False)
            if set(qs.values_list('pk', flat=True)) != ids:
                raise ValidationError('Há produto indisponível na seleção. Nenhum item foi alterado.')
        if acao == 'restaurar':
            Excecao.objects.filter(segmento=segmento, produto_id__in=ids).delete()
        else:
            Excecao.objects.bulk_create([Excecao(segmento=segmento, produto_id=pk,
                acao=acao, justificativa=justificativa) for pk in sorted(ids)],
                update_conflicts=True, unique_fields=['segmento','produto'],
                update_fields=['acao','justificativa'])
    depois = estado(segmento.pk)
    if antes != depois:
        LogEntry.objects.log_actions(user_id=usuario.pk, queryset=[segmento], action_flag=CHANGE,
            change_message=json.dumps({'tipo':'associacoes_comerciais','origem':origem,
                'antes':antes,'depois':depois}, ensure_ascii=False))
    return depois


def salvar_produtos_aplicaveis(segmento_id, *, especifico=False, **kwargs):
    """A interface altera somente os selecionados que permitem a ação.

    A decisão acontece dentro do mesmo bloqueio, token e transação de salvar;
    a carga inicial e as regras de precedência existentes permanecem iguais.
    """
    resultado = {'especifico':especifico}
    config = salvar(segmento_id,_aplicabilidade=resultado,**kwargs)
    return config,resultado

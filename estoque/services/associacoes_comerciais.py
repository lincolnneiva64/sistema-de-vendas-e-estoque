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
AFINIDADES_INTERFACE = list(Associacao.Afinidade.choices)


def afinidade_interface(valor):
    # As quatro classificações existentes são preservadas sem conversão.
    return valor if valor in dict(AFINIDADES_INTERFACE) else 'sem'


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
           justificativa='', origem='interface', _aplicabilidade=None, _tres_afinidades=False, _vinculos=None, _revisao=None):
    if not usuario.is_active or not usuario.has_perm(EDITAR):
        raise PermissionDenied('Sem permissão para configurar associações comerciais.')
    segmento = SegmentoComercial.objects.select_for_update().get(pk=segmento_id)
    antes = estado(segmento.pk)
    if token != versao(antes):
        raise ValidationError('A configuração foi alterada por outro operador. Recarregue antes de salvar.',code='conflito')
    grupo_revisado = None
    if _revisao is not None:
        from . import revisoes_comerciais as revisoes
        grupo_revisado = revisoes.conferir_escopo(segmento,antes,*_revisao,_vinculos or {})
    if _vinculos is not None:
        if _vinculos or grupo_revisado is None:
            _aplicar_vinculos(segmento,antes,_vinculos)
    elif afinidades is not None:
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
    if grupo_revisado is not None:
        revisoes.registrar(segmento,*grupo_revisado,depois,usuario)
    return depois


def _aplicar_vinculos(segmento, antes, escolhas):
    """Recebe somente IDs explicitamente alterados, nunca uma seleção completa."""
    if (not isinstance(escolhas,dict) or not 1 <= len(escolhas) <= 200
        or any(type(pk) is not int or pk<=0 for pk in escolhas)
        or any(type(v) is not bool and v!='categoria' for v in escolhas.values())):
        raise ValidationError('Envie de 1 a 200 alterações de vínculo válidas.')
    produtos=list(Produto.objects.select_for_update().filter(pk__in=escolhas)
                  .only('id','categoria','ativo','excluido').order_by('pk'))
    if {p.pk for p in produtos}!=set(escolhas):
        raise ValidationError('Há produto não localizado. Nenhuma alteração foi salva.')
    afinidades=dict(antes['categorias'])
    categorias={c.nome:afinidades.get(c.pk,'sem') for c in Categoria.objects.filter(ativa=True)}
    excecoes={pk:(acao,motivo) for pk,acao,motivo in antes['produtos']}
    remover=[];inserir=[]
    for p in produtos:
        escolha=escolhas[p.pk]
        atual=excecoes.get(p.pk,('', ''))[0]
        situacao=situacao_produto(p,categorias.get(p.categoria,'sem'),atual,segmento_ativo=segmento.ativo)
        if escolha=='categoria':
            if atual:remover.append(p.pk)
            continue
        if not segmento.ativo or not p.ativo or p.excluido:
            raise ValidationError('Há produto ou segmento inativo/indisponível. Nenhuma alteração foi salva.')
        if escolha==situacao['vinculado']:
            continue  # Preserva inclusive vínculos específicos anteriormente cadastrados.
        if escolha==situacao['restauracao_vincula']:
            if atual:remover.append(p.pk)
        else:
            inserir.append(Excecao(segmento=segmento,produto_id=p.pk,
                acao='incluir' if escolha else 'excluir',justificativa=''))
    if remover:Excecao.objects.filter(segmento=segmento,produto_id__in=remover).delete()
    if inserir:
        Excecao.objects.bulk_create(inserir,update_conflicts=True,
            unique_fields=['segmento','produto'],update_fields=['acao','justificativa'])


def salvar_vinculos(segmento_id, *, escolhas, usuario, token, revisao=None):
    return salvar(segmento_id,usuario=usuario,token=token,_vinculos=escolhas,origem='checkboxes',_revisao=revisao)


def salvar_produtos_aplicaveis(segmento_id, *, especifico=False, **kwargs):
    """A interface altera somente os selecionados que permitem a ação.

    A decisão acontece dentro do mesmo bloqueio, token e transação de salvar;
    a carga inicial e as regras de precedência existentes permanecem iguais.
    """
    resultado = {'especifico':especifico}
    config = salvar(segmento_id,_aplicabilidade=resultado,**kwargs)
    return config,resultado

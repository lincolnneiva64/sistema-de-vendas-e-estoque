"""Configuração global de prioridade, sem alterar preços ou elegibilidade."""
from functools import lru_cache
import json
from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from estoque.models import Produto, ProdutoDestaque
from .associacoes_comerciais import VER, EDITAR, versao


@lru_cache(maxsize=1)
def disponivel():
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('estoque_produtodestaque')")
        return bool(cursor.fetchone()[0])


def estado():
    return list(ProdutoDestaque.objects.values('produto_id','ordem','ativo'))


def apresentar(produto):
    from .recomendacoes_clientes import apresentacoes_produto, moeda, numero
    a=apresentacoes_produto(produto)
    base=a['base'] if a else produto.unidade_compra
    precos=a['precos'][base] if a else {}
    return dict(id=produto.pk,nome=produto.nome,estoque=numero(produto.quantidade) if produto.quantidade is not None else 'Não informado',
        unidade=base,preco_vista=moeda(precos['vista']) if precos.get('vista',0)>0 else 'Não informado',
        preco_prazo=moeda(precos['prazo']) if precos.get('prazo',0)>0 else 'Não informado',
        elegivel=produto.ativo and not produto.excluido)


def configuracao():
    linhas=list(ProdutoDestaque.objects.select_related('produto'))
    foto=[dict(produto_id=d.produto_id,ordem=d.ordem,ativo=d.ativo) for d in linhas]
    return dict(versao=versao(foto),produtos=[{**apresentar(d.produto),'ativo':d.ativo} for d in linhas])


@transaction.atomic
def salvar(*,usuario,token,produtos):
    if not usuario.is_active or not usuario.has_perm(EDITAR):
        raise PermissionDenied('Sem permissão para configurar produtos em destaque.')
    if not disponivel():
        raise ValidationError('Produtos em destaque aguardam a migration 0145 autorizada.')
    if not isinstance(produtos,list) or len(produtos)>500:
        raise ValidationError('Lista de destaques inválida (máximo de 500 produtos).')
    desejado=[];ids=set()
    for n,p in enumerate(produtos,1):
        if not isinstance(p,dict) or type(p.get('id')) is not int or not 0<p['id']<10**18 or type(p.get('ativo')) is not bool:
            raise ValidationError('Informe produtos e estados válidos.')
        if p['id'] in ids:raise ValidationError('O mesmo produto não pode aparecer duas vezes.')
        ids.add(p['id']);desejado.append(dict(produto_id=p['id'],ordem=n,ativo=p['ativo']))
    # Uma lista global precisa de um bloqueio estável inclusive quando está vazia.
    # Não disputa bloqueios de estoque nem exige tabela/registro sentinela.
    with connection.cursor() as cursor:cursor.execute('SELECT pg_advisory_xact_lock(%s,%s)',[0x44455354,0x50524F44])
    antes=estado()
    if antes==desejado:return dict(alterado=False,**configuracao())
    if token!=versao(antes):
        raise ValidationError('Os destaques foram alterados por outro usuário. Recarregue antes de salvar.',code='conflito')
    catalogo={p.pk:p for p in Produto.objects.filter(pk__in=ids).only('id','ativo','excluido')}
    existentes={d['produto_id'] for d in antes}
    if set(catalogo)!=ids or any((not p.ativo or p.excluido) and pk not in existentes for pk,p in catalogo.items()):
        raise ValidationError('Há produto inexistente, inativo ou excluído. Confira a seleção.')
    ProdutoDestaque.objects.exclude(produto_id__in=ids).delete()
    if desejado:
        ProdutoDestaque.objects.bulk_create([ProdutoDestaque(**d) for d in desejado],
            update_conflicts=True,unique_fields=['produto'],update_fields=['ordem','ativo'])
    LogEntry.objects.create(user_id=usuario.pk,content_type=ContentType.objects.get_for_model(ProdutoDestaque),
        object_id=None,object_repr='Produtos em destaque',action_flag=CHANGE,
        change_message=json.dumps(dict(tipo='produtos_em_destaque',antes=antes,depois=desejado),ensure_ascii=False))
    return dict(alterado=True,**configuracao())

"""Revisão explícita por grupo; não altera afinidades nem o motor comercial."""
from functools import lru_cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone
from estoque.models import RevisaoAssociacaoComercial as Revisao
from . import familias_comerciais as familias
from .associacoes_comerciais import versao


@lru_cache(maxsize=1)
def disponivel():
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('estoque_revisaoassociacaocomercial')")
        return bool(cursor.fetchone()[0])


def fotografias(segmento, categorias, config, catalogo):
    """Reutiliza os IDs agregados da consulta de contagens. Zero consultas."""
    afinidades = dict(config['categorias'])
    excecoes = {pid:acao for pid,acao,_ in config['produtos']}
    resultado = {}
    for categoria in categorias:
        grupos = [g for g in catalogo if g['categoria'] == categoria.nome]
        chaves = {g['familia'] for g in grupos} if familias.por_categoria(categoria.nome) else {''}
        chaves.add('')
        for familia in chaves:
            ids = sorted(pid for g in grupos if not familia or g['familia'] == familia for pid in g['ids'])
            foto = {'segmento_ativo':segmento.ativo,'categoria_ativa':categoria.ativa,
                    'categoria':categoria.pk,'familia':familia,'produtos':ids,
                    'afinidade':afinidades.get(categoria.pk,'sem'),
                    'excecoes':[(pid,excecoes[pid]) for pid in ids if pid in excecoes]}
            resultado[(categoria.pk,familia)] = foto
    return resultado


def situacoes(segmento, fotos):
    """Uma consulta por segmento, independentemente do número de grupos."""
    registros = {(cid,fam):assinatura for cid,fam,assinatura in Revisao.objects.filter(segmento=segmento).values_list('categoria_id','familia','assinatura')} if disponivel() else {}
    estados = {chave:registros.get(chave) == versao(foto) for chave,foto in fotos.items()}
    # A categoria com famílias só termina quando TODAS as famílias atuais terminam.
    for cid,fam in fotos:
        if fam: continue
        filhos = [k for k in fotos if k[0] == cid and k[1]]
        if filhos: estados[(cid,'')] = estados[(cid,'')] and all(estados[k] for k in filhos)
    return estados


def conferir_escopo(segmento, config, categoria_id, familia, assinatura, escolhas):
    from estoque.models import Categoria, Produto
    from .associacoes_comerciais import versao
    if not disponivel():
        raise ValidationError('A revisão persistente aguarda a aplicação autorizada da migration 0143.')
    categoria = Categoria.objects.filter(pk=categoria_id).first()
    if categoria is None or (familia and (not familias.por_categoria(categoria.nome) or familia not in {*familias.por_categoria(categoria.nome),'revisar'})):
        raise ValidationError('Grupo de revisão inválido.')
    qs = Produto.objects.filter(categoria=categoria.nome,ativo=True,excluido=False)
    if familia: qs = familias.filtrar(qs,familia,categoria.nome)
    ids = list(qs.select_for_update().order_by('pk').values_list('pk',flat=True))
    if familia and not ids: raise ValidationError('Não há produtos elegíveis nesta família para revisar.')
    if not set(escolhas).issubset(ids):
        raise ValidationError('Há alterações de outro grupo. Nenhuma revisão foi registrada.')
    catalogo = [{'categoria':categoria.nome,'familia':familia,'ids':ids}]
    foto = fotografias(segmento,[categoria],config,catalogo)[(categoria.pk,familia)]
    if familias.por_categoria(categoria.nome) and not familia:
        if escolhas: raise ValidationError('Salve as alterações dentro de cada família antes de concluir a categoria.')
        fotos = fotos_categoria(segmento,categoria,config)
        estados = situacoes(segmento,fotos)
        if not all(estados[k] for k in fotos if k[1]):
            raise ValidationError('Confira e salve todas as famílias antes de concluir a categoria.')
    if assinatura != versao(foto):
        raise ValidationError('A composição ou configuração deste grupo mudou. Recarregue e confira antes de revisar.',code='conflito')
    return categoria,foto


def fotos_categoria(segmento,categoria,config):
    from django.contrib.postgres.aggregates import ArrayAgg
    from estoque.models import Produto
    catalogo = list(Produto.objects.filter(categoria=categoria.nome,ativo=True,excluido=False).order_by()
        .annotate(familia=familias.expressao()).values('categoria','familia').annotate(ids=ArrayAgg('pk',order_by='pk')))
    return fotografias(segmento,[categoria],config,catalogo)


def registrar(segmento,categoria,foto,config,usuario):
    from django.contrib.admin.models import LogEntry,CHANGE
    ids = set(foto['produtos'])
    foto = {**foto,'excecoes':[(pid,acao) for pid,acao,_ in config['produtos'] if pid in ids]}
    foto['excecoes'].sort()
    anterior = Revisao.objects.filter(segmento=segmento,categoria=categoria,familia=foto['familia']).values('assinatura','usuario_id','revisado_em').first()
    registro,_ = Revisao.objects.update_or_create(segmento=segmento,categoria=categoria,familia=foto['familia'],
        defaults={'assinatura':versao(foto),'fotografia':foto,'usuario':usuario,'revisado_em':timezone.now()})
    import json
    LogEntry.objects.log_actions(user_id=usuario.pk,queryset=[segmento],action_flag=CHANGE,
        change_message=json.dumps({'tipo':'revisao_associacoes_comerciais','categoria':categoria.pk,'familia':foto['familia'],
            'assinatura':registro.assinatura,'fotografia':foto,'anterior':anterior},default=str,ensure_ascii=False))
    if foto['familia']:
        fotos = fotos_categoria(segmento,categoria,config)
        estados = situacoes(segmento,fotos)
        if all(estados[k] for k in fotos if k[1]):
            registrar(segmento,categoria,fotos[(categoria.pk,'')],config,usuario)
    return registro

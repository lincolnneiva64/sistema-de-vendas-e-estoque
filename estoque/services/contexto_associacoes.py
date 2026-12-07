"""Somente navegação do próprio usuário. Nunca representa uma revisão."""
import re
from functools import lru_cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models import F,FilteredRelation,Q
from django.utils import timezone
from estoque.models import ContextoAssociacoesUsuario as Contexto,SegmentoComercial


@lru_cache(maxsize=1)
def disponivel():
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('estoque_contextoassociacoesusuario')")
        return bool(cursor.fetchone()[0])


def segmentos_com_contexto(usuario):
    # Usa a consulta de segmentos que a página já fazia: nenhum round trip
    # adicional para recuperar a preferência, mesmo após instalar a 0144.
    qs=SegmentoComercial.objects.order_by('nome','pk')
    if disponivel():
        qs=qs.alias(_retomada=FilteredRelation('contextoassociacoesusuario',
            condition=Q(contextoassociacoesusuario__usuario_id=usuario.pk))).annotate(
                _grupo_usuario=F('_retomada__grupo'),_usuario_contexto=F('_retomada__usuario_id'))
    segmentos=list(qs)
    row=next((s for s in segmentos if getattr(s,'_usuario_contexto',None)==usuario.pk),None)
    return segmentos,{'segmento':str(row.pk),'grupo':row._grupo_usuario} if row else {}


def salvar(usuario,segmento,grupo):
    if not isinstance(grupo,str) or len(grupo)>96 or (grupo and not re.fullmatch(r'(cat-[1-9][0-9]{0,17}|familia-[1-9][0-9]{0,17}-[a-z0-9_-]{1,48})',grupo)):
        raise ValidationError('Contexto de navegação inválido.')
    if not disponivel(): return False
    Contexto.objects.update_or_create(usuario=usuario,defaults={'segmento':segmento,'grupo':grupo,'atualizado_em':timezone.now()})
    return True

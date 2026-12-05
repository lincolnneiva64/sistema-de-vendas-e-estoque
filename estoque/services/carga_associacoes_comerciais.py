"""Carga inicial separada da migration; prévia não escreve no banco."""
import hashlib
import json
from pathlib import Path

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from estoque.models import Categoria, Produto, SegmentoComercial, AssociacaoCategoriaSegmento, ExcecaoProdutoSegmento
from .associacoes_comerciais import EDITAR, estado, salvar, versao


def preparar():
    carga=json.loads((Path(__file__).resolve().parents[1]/'dados/associacoes_comerciais_iniciais.json').read_text(encoding='utf8'))
    cats={c.nome:c.pk for c in Categoria.objects.filter(ativa=True)}
    segmentos={s.nome:s.pk for s in SegmentoComercial.objects.filter(ativo=True)}
    pedidos={e['produto_id'] for s in carga['segmentos'] for e in s['excecoes']}
    produtos={p.pk:p for p in Produto.objects.filter(pk__in=pedidos,ativo=True,excluido=False).only('id','nome','categoria')}
    plano=[]
    for seg in carga['segmentos']:
        if seg['nome'] not in segmentos or any(c not in cats for c in seg['categorias']):
            raise ValidationError('Segmento/categoria da matriz não localizado ou inativo. Revise a prévia; nenhum cadastro será criado.')
        for e in seg['excecoes']:
            p=produtos.get(e['produto_id'])
            if p is None or p.nome!=e['nome_esperado'] or p.categoria!=e['categoria_esperada']:
                raise ValidationError('Produto #%s diverge da referência auditada. Revise antes da carga.'%e['produto_id'])
        plano.append({'segmento_id':segmentos[seg['nome']],'nome':seg['nome'],
            'afinidades':{cats[c]:a for c,a in seg['categorias'].items()},'excecoes':seg['excecoes']})
    digest=hashlib.sha256(json.dumps(plano,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return plano,digest


@transaction.atomic
def aplicar(*,usuario,hash_confirmado):
    if not usuario.is_active or not usuario.has_perm(EDITAR):
        raise PermissionDenied
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_try_advisory_xact_lock(20261205141)')
        if not cursor.fetchone()[0]:
            raise ValidationError('Outra carga está em andamento.')
    plano,digest=preparar()
    if digest!=hash_confirmado:
        raise ValidationError('A prévia mudou. Confira o novo hash antes de aplicar.')
    # O mesmo bloqueio usado na edição impede corrida com a configuração manual.
    list(SegmentoComercial.objects.select_for_update().filter(pk__in=[p['segmento_id'] for p in plano]).order_by('pk'))
    if AssociacaoCategoriaSegmento.objects.exists() or ExcecaoProdutoSegmento.objects.exists():
        raise ValidationError('Carga inicial recusada: já existem configurações. Nenhuma será substituída.')
    for p in plano:
        cfg=salvar(p['segmento_id'],usuario=usuario,token=versao(estado(p['segmento_id'])),
                   afinidades=p['afinidades'],origem='carga_inicial_v1')
        # Agrupar exceções de mesma ação/justificativa em vez de gravar por produto.
        grupos={}
        for e in p['excecoes']:
            grupos.setdefault((e['acao'],e['justificativa']),[]).append(e['produto_id'])
        for (acao,motivo),ids in grupos.items():
            cfg=salvar(p['segmento_id'],usuario=usuario,token=versao(cfg),produto_ids=ids,
                       acao=acao,justificativa=motivo,origem='carga_inicial_v1')
    return plano,digest

"""Descarga de listas. Executada na mesma transação do comprovante."""
import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.utils.crypto import constant_time_compare, salted_hmac
from estoque import models as m
from estoque.services import coleta_lista
from estoque.services.compras_origem_consulta import anotar_compras_listas_desktop
from .models import OperacaoSincronizacao

Lista = m.ListaCompraFornecedor
Item = m.ItemListaCompraFornecedor


def resumo(value):
    raw = json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def selo(actor, ambiente, dispositivo, carga):
    return salted_hmac('offline.lista.v1', resumo([str(actor),ambiente,dispositivo,carga]), algorithm='sha256').hexdigest()


def versao(lista, itens):
    def campos(obj):
        return [getattr(obj, f.attname) for f in obj._meta.concrete_fields]
    return resumo([campos(lista), [campos(i) for i in sorted(itens,key=lambda i:i.pk)]])


def unidade(p):
    return resumo([p.pk,p.unidade_compra,p.unidade_venda_1,p.unidade_venda_2,p.vende_fracionado,p.fator_conversao])


def salvar(cmd, user, deps):
    from .rua_descarga import Conflito, dinheiro
    if not (user.is_active and user.is_superuser):
        raise Conflito('Acesso às listas revogado.')
    payload = cmd['payload']
    esperado = selo(user.pk,cmd['environment_id'],cmd['device_id'],payload.get('carga'))
    if not constant_time_compare(esperado,payload.get('selo','')):
        raise Conflito('A lista pertence a outra carga, conta ou dispositivo.')
    linhas = payload['itens']
    if not isinstance(linhas,list) or not 0 < len(linhas) <= 2000 or not all(isinstance(i,dict) for i in linhas):
        raise Conflito('Confira os itens da lista.')
    chave = cmd['aggregate_id']
    if payload.get('legada'):
        raise Conflito('Confirme o estado inicial dos produtos da lista antiga.')
    if str(UUID(chave)) != chave:
        raise Conflito('Identificação local inválida.')
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [int.from_bytes(UUID(chave).bytes[:8],'big',signed=True)])
    if OperacaoSincronizacao.objects.filter(type=cmd['type'],aggregate_id=chave,
            environment_id=cmd['environment_id'],status='confirmada').exists():
        raise Conflito('Lista local já descarregada. Confira a confirmação.')
    antigos = {}
    if payload['id'] is not None:
        lista = Lista.objects.select_for_update().get(pk=payload['id'])
        antigos = {i.pk:i for i in lista.itens.select_for_update()}
        if lista.status not in (Lista.STATUS_ABERTA,Lista.STATUS_ENVIADA) or anotar_compras_listas_desktop([lista])[0].compra_gerada:
            raise Conflito('Lista encerrada, cancelada ou com compra gerada. A versão local foi preservada.')
        if (versao(lista,antigos.values()) != payload['versao'] or lista.fornecedor_id != payload['fornecedor']
                or f'{lista.data_inicio_periodo}/{lista.data_fim_periodo}' != payload['periodo']):
            raise Conflito('A lista mudou no depósito. Confira as duas versões antes de continuar.')
    else:
        inicio,fim = map(date.fromisoformat,payload['periodo'].split('/'))
        if inicio > fim:
            raise Conflito('Período inválido.')
        lista = Lista(fornecedor_id=payload['fornecedor'],data_lista=date.fromisoformat(payload['dia']),
            data_inicio_periodo=inicio,data_fim_periodo=fim,total_sugerido_original=dinheiro(payload['original']))
    if not m.Fornecedor.objects.select_for_update().filter(pk=lista.fornecedor_id,ativo=True).exists():
        raise Conflito('Fornecedor indisponível.')
    ids = [i['produto'] for i in linhas]
    if not all(type(pk) is int and pk>0 for pk in ids) or len(set(ids))!=len(ids):
        raise Conflito('Há produto repetido ou sem cadastro. Confira a lista original.')
    produtos = {p.pk:p for p in m.Produto.objects.select_for_update().filter(pk__in=ids,ativo=True,excluido=False).order_by('pk')}
    novos, alterados, remover, estados = [], [], [], {}
    total = Decimal(0)
    for row in linhas:
        pk = row['produto']
        p = produtos.get(pk)
        if not p or unidade(p)!=row['assinatura']:
            raise Conflito('Produto desativado, excluído ou com unidade/conversão alterada. Revise a lista.')
        item = antigos.pop(row['id'],None)
        if row['id'] is not None and (not item or item.produto_id!=pk):
            raise Conflito('O item original não corresponde ao produto.')
        if row['estado'] not in coleta_lista.ESTADOS:
            raise Conflito('Estado da coleta inválido.')
        protegido = item and (item.conferido or item.conferido_em or item.observacao_conferencia or
            item.quantidade_recebida is not None or item.status_conferencia!=Item.STATUS_CONFERENCIA_PENDENTE)
        if row['estado']=='removido':
            if protegido:
                raise Conflito('Item com conferência não pode ser removido.')
            if item:
                remover.append(item.pk)
            continue
        if not item:
            if row['unidade'] != (p.unidade_compra or p.unidade_venda_1):
                raise Conflito('A unidade de compra mudou.')
            try:
                saldo = Decimal(str(row['estoque'] if row['estoque'] is not None else 0))
            except InvalidOperation:
                raise Conflito('Saldo de referência inválido.')
            item = Item(produto=p,unidade=row['unidade'],quantidade_sugerida=dinheiro(row['sugestao'],'.001'),
                estoque_atual=saldo,estoque_minimo=dinheiro(0 if row['minimo'] is None else row['minimo'],'.001'),
                vendido_periodo=dinheiro(row['vendido'],'.001'),pedidos_abertos=dinheiro(row['pedidos'],'.001'))
            if not item.estoque_atual.is_finite() or abs(item.estoque_atual)>=10**9:
                raise Conflito('Saldo de referência inválido.')
            novos.append(item)
        elif item.unidade != row['unidade']:
            raise Conflito('Unidade da lista alterada.')
        qtd,preco = dinheiro(row['qtd'],'.001'), dinheiro(row['preco'])
        if not qtd:
            raise Conflito('Informe uma quantidade positiva.')
        if not item.pk or qtd!=item.quantidade_final or preco!=item.preco_compra:
            if protegido:
                raise Conflito('Confira no depósito o item já conferido.')
            item.quantidade_final, item.preco_compra = qtd,preco
            item.preco_unitario = dinheiro((preco / (p.fator_conversao if p.fator_conversao and p.fator_conversao>0 else 1)).quantize(Decimal('.01')))
            item.total = dinheiro((qtd*preco).quantize(Decimal('.01')))
            if item.pk:
                alterados.append(item)
        total += item.total
        estados[str(pk)] = row['estado']
    if antigos or not estados or dinheiro(payload['total'])!=total:
        raise Conflito('Lista incompleta ou total divergente. Confira os itens.')
    # Cargas anteriores não enviam a chegada. Não apagar a data do depósito.
    if 'chegada' in payload:
        chegada = payload['chegada']
        if chegada is not None:
            try:
                chegada = date.fromisoformat(chegada)
            except (ValueError, TypeError):
                raise Conflito('Confira a data prevista de chegada.')
        lista.data_chegada_prevista = chegada
    lista.total_lista = total
    lista.coleta_mobile = dict(iniciada=True,versao=coleta_lista.versao(lista)+1,itens=estados)
    lista.save()
    if remover:
        lista.itens.filter(pk__in=remover).delete()
    for item in novos:
        item.lista=lista
    Item.objects.bulk_create(novos)
    Item.objects.bulk_update(alterados,['quantidade_final','preco_compra','preco_unitario','total'])
    return dict(record_id=lista.pk,total=total)

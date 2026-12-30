"""Descarga explícita. Um comprovante durável e uma transação por comando."""
import json
import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID
from django.core.exceptions import ValidationError, ObjectDoesNotExist
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction, connection, DatabaseError
from django.http import JsonResponse, QueryDict
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from estoque import models as m
from .models import OperacaoSincronizacao
from .services import COMMAND_KEYS, command_hash
from .views import environment_id

from .rua_listas import salvar as _lista

TIPOS={'modo_rua.atendimento':('estoque.add_pedido','estoque.view_cliente','estoque.view_produto'),'modo_rua.lista':('estoque.view_produto',),'modo_rua.pedido':('estoque.add_pedido',),
       'modo_rua.recebimento':('estoque.add_recebimentocontareceber','estoque.change_contareceber','estoque.view_cliente','estoque.view_contareceber'),
       'modo_rua.checklist_entrega':('estoque.view_entregarota','estoque.change_entregachecklistitem')}
ENVIOS = {'modo_rua.envio_recibo': 'modo_rua.recebimento',
          'modo_rua.envio_checklist': 'modo_rua.checklist_entrega'}
for envio, original in ENVIOS.items():
    TIPOS[envio] = TIPOS[original]

PEDIDOS_TESTE={'8f7dfaea-8783-41b0-8482-8a750ccd6242','409b66fc-4431-4f43-a3c6-3a055d7d6ac2'}
OPERACOES_TESTE={'572d9173-7654-44bd-a168-e484d40458f7','f81161c5-ae59-404e-b54c-b7579078aa2d'}
OPERACOES_TESTE.update({'0595b1cb-36fb-4a1f-a6e9-a72ed7d7f2c7','9428ac11-9f63-4d40-847a-4a4e005b01b2','b19beced-e7f4-4906-ab11-960935383e46','b1b9ba59-a512-4d48-919d-def4b307d0a8','cb6fbae7-e296-437f-822a-7a33da388dd8','f23c83cb-78e3-4c62-883f-cb5d2fe6e528'})

class Conflito(ValueError): pass

def validar(data,user,environment):
    if not isinstance(data,dict) or set(data)!=COMMAND_KEYS|{'payload_hash'}:raise ValidationError('Formato de descarga inválido.')
    cmd={k:data[k] for k in COMMAND_KEYS}
    if cmd['operation_id'] in OPERACOES_TESTE or cmd['type']=='modo_rua.pedido' and cmd['aggregate_id'] in PEDIDOS_TESTE:
        raise ValidationError('Movimentação de teste protegida: envio bloqueado.')
    for key in ('operation_id','device_id'):
        if not isinstance(cmd[key],str) or str(UUID(cmd[key]))!=cmd[key]:raise ValidationError('UUID inválido.')
    if cmd['actor_id']!=str(user.pk) or cmd['environment_id']!=environment:raise ValidationError('Usuário ou ambiente diferente da carga.')
    if cmd['type'] not in TIPOS or cmd['schema_version']!=1 or type(cmd['schema_version']) is not int:raise ValidationError('Tipo de movimentação não autorizado.')
    if cmd['type']=='modo_rua.lista' and not (user.is_active and user.is_superuser):
        raise PermissionError('Sem permissão para listas de compras.')
    if not user.has_perms(('offline.registrar_observacao',*TIPOS[cmd['type']])):raise PermissionError('Sem permissão para efetivar esta movimentação.')
    if not isinstance(cmd['aggregate_id'],str) or not 0<len(cmd['aggregate_id'])<=40:raise ValidationError('Identidade inválida.')
    if type(cmd['sequence']) is not int or not 0<cmd['sequence']<=9007199254740991:raise ValidationError('Sequência inválida.')
    created=parse_datetime(cmd['created_at']) if isinstance(cmd['created_at'],str) else None
    if not created or timezone.is_naive(created):raise ValidationError('Data inválida.')
    if not isinstance(cmd['payload'],dict) or data['payload_hash']!=command_hash(cmd):raise ValidationError('Comando divergente ou hash inválido.')
    return cmd

def dinheiro(value,casas='0.01'):
    try:
        d=Decimal(str(value));q=Decimal(casas)
        if not d.is_finite() or d<0 or d>=Decimal('1000000000') or d!=d.quantize(q):raise ValueError()
        return d
    except (ValueError,InvalidOperation):raise Conflito('Valor ou quantidade inválida; revise o registro local.')

def _normal(value):return json.loads(json.dumps(value,cls=DjangoJSONEncoder))

def _dependencies(cmd,user):
    ids=cmd['payload'].get('depende_de',[])
    if not isinstance(ids,list) or len(ids)!=len(set(ids)) or len(ids)>10000:raise Conflito('Dependências inválidas.')
    rows=list(OperacaoSincronizacao.objects.filter(operation_id__in=ids))
    if len(rows)!=len(ids) or any(r.status!='confirmada' or r.actor_id!=user.pk or str(r.device_id)!=cmd['device_id'] or r.environment_id!=cmd['environment_id'] or r.type!=ENVIOS.get(cmd['type'],cmd['type']) or r.aggregate_id!=cmd['aggregate_id'] for r in rows):
        raise Conflito('Existe movimentação anterior não confirmada ou de outro contexto. Nenhum dado foi efetivado.')
    return sorted(rows,key=lambda r:r.comando['sequence'])

@transaction.atomic
def processar(cmd,user):
    digest=command_hash(cmd)
    op,created=OperacaoSincronizacao.objects.get_or_create(operation_id=cmd['operation_id'],defaults=dict(
        device_id=cmd['device_id'],actor=user,environment_id=cmd['environment_id'],type=cmd['type'],schema_version=1,
        aggregate_id=cmd['aggregate_id'],payload=cmd['payload'],payload_hash=digest,comando=cmd,status='enviando'))
    if not created:
        op=OperacaoSincronizacao.objects.select_for_update().get(pk=op.pk)
        if op.actor_id!=user.pk or op.payload_hash!=digest or op.comando!=cmd:
            return {'status':'conflito','erro':'UUID já recebido com outro conteúdo. Registro original preservado.'},409
        if op.status=='confirmada':return op.resultado,200
    try:
        with transaction.atomic():
            deps=_dependencies(cmd,user)
            result=_envio(cmd,user,deps) if cmd['type'] in ENVIOS else {'modo_rua.atendimento':_atendimento,'modo_rua.lista':_lista,'modo_rua.pedido':_pedido,'modo_rua.recebimento':_recebimento,'modo_rua.checklist_entrega':_checklist}[cmd['type']](cmd,user,deps)
    except (Conflito,ValueError,ValidationError,ObjectDoesNotExist) as exc:
        result={'status':'conflito','erro':str(exc),'mensagem':str(exc)}
    else:result={**result,'status':'confirmada'}
    if op.status == 'conflito' and cmd['type'] == 'modo_rua.checklist_entrega':
        # Guardar a primeira recusa, sem encadear cópias a cada tentativa.
        result['conflito_original'] = op.resultado.get('conflito_original', {
            'resultado': op.resultado, 'erro': op.erro, 'concluido_em': op.concluido_em,
        })
    result.update(operation_id=cmd['operation_id'],hash=digest,completed_at=timezone.now().isoformat())
    op.status=result['status'];op.resultado=_normal(result);op.erro=result.get('erro','');op.concluido_em=timezone.now()
    op.save(update_fields=['status','resultado','erro','concluido_em'])
    return op.resultado,200 if op.status=='confirmada' else 409

def _envio(cmd, user, deps):
    # Apenas a baixa. O comando original já passou pela transação de descarga.
    from estoque import views as v
    if len(deps) != 1 or deps[0].payload_hash != cmd['payload'].get('hash_original'):
        raise Conflito('Comprovante sem vínculo com a movimentação original.')
    origem = deps[0]
    pk = origem.resultado['record_id']
    if origem.type == 'modo_rua.recebimento':
        recibo = m.OperacaoRecebimentoCliente.objects.select_for_update().get(
            pk=pk, cliente_id=int(cmd['aggregate_id']))
        if (recibo.comprovante_dados.get('operation_id_modo_rua') != str(origem.operation_id)
                or v._operacao_recebimento_desfeita(recibo)
                or recibo.status_recibo == recibo.STATUS_RECIBO_DISPENSADO):
            raise Conflito('Recebimento alterado. Confira o comprovante.')
        if recibo.status_recibo != recibo.STATUS_RECIBO_ENVIADO:
            v._confirmar_envio_recibo(recibo, user)
    else:
        p = origem.payload
        if p['fase'] != 'entrega':
            raise Conflito('A conferência de carregamento não é um comprovante de entrega.')
        venda = m.Venda.objects.select_for_update().get(pk=p['venda_id'], cancelada=False)
        bloco = m.EntregaRotaItem.objects.select_for_update().get(pk=pk, venda=venda, rota_id=p['rota_id'])
        linhas = list(m.EntregaChecklistItem.objects.filter(rota_item=bloco)
                      .select_related('item_venda__produto').order_by('item_venda_id'))
        if bloco.is_pendencia:
            validos = {i.item_venda_id for i in v.checklists_validos_rota_item(bloco)}
            linhas = [i for i in linhas if i.item_venda_id in validos]
        if referencia_bloco(bloco, linhas) != origem.resultado['estado_checklist']:
            raise Conflito('Checklist alterado após o envio. Confira a versão atual.')
        v._confirmar_envio_checklist(venda, bloco.rota_id, bloco.pk)
    return dict(record_id=pk, original=str(origem.operation_id), mensagem='Envio confirmado.')


def _atendimento(cmd,user,deps):
    from estoque.piloto import registrar
    from django.db import IntegrityError
    try:
        if cmd['aggregate_id'] != cmd['payload']['id']:
            raise ValueError()
        a = registrar(user,cmd['payload'],rua=True)
        return dict(record_id=a.cliente_id, atendimento=str(a.pk), mensagem='Atendimento registrado.')
    except (ValueError,TypeError,ArithmeticError,KeyError,AttributeError,IntegrityError):
        raise Conflito('Confira os dados do atendimento.')


def _pedido(cmd,user,deps):
    from estoque import views as v
    from estoque.services.quantidade_venda import unidades
    from estoque.services.recomendacoes_clientes import apresentacoes_produto
    p=cmd['payload'];items=p.get('itens')
    UUID(cmd['aggregate_id'])
    if not isinstance(items,list) or not 0<len(items)<=2000:raise Conflito('Itens do pedido inválidos.')
    # Serializa inclusive dois UUIDs diferentes tentando criar o mesmo pedido local.
    lock=int.from_bytes(bytes.fromhex(command_hash({'pedido':cmd['aggregate_id'],'ambiente':cmd['environment_id']}))[:8],'big',signed=True)
    with connection.cursor() as cursor:cursor.execute('SELECT pg_advisory_xact_lock(%s)',[lock])
    if OperacaoSincronizacao.objects.filter(type=cmd['type'],aggregate_id=cmd['aggregate_id'],actor=user,environment_id=cmd['environment_id'],status='confirmada').exclude(operation_id=cmd['operation_id']).exists():raise Conflito('Este pedido local já possui confirmação com outro identificador.')
    products={x.pk:x for x in m.Produto.objects.select_for_update().filter(pk__in=[int(i['produto_id']) for i in items]).order_by('pk')}
    total=Decimal('0')
    for i in items:
        product=products.get(int(i['produto_id']))
        if not product or not product.ativo or product.excluido:raise Conflito('Produto inativo, excluído ou indisponível no pedido.')
        qty=dinheiro(i['quantidade'],'0.001');price=dinheiro(i['preco_unitario']);line=dinheiro(i['valor_total'])
        if qty<=0 or price<=0 or abs(qty*price-line)>Decimal('.005'):raise Conflito('Subtotal ou preço divergente; condições negociadas preservadas para revisão.')
        if str(i['unidade']).upper().strip() not in unidades(product):raise Conflito('Apresentação do produto mudou; revise o pedido sem alterar silenciosamente sua unidade.')
        ref=i.get('referencia_apresentacao')
        if ref:
            now=apresentacoes_produto(product)
            if not now or now['base']!=ref['base'] or now['secundaria']!=ref['secundaria'] or Decimal(now['fator'])!=Decimal(ref['fator']) or sorted(now['precos'])!=ref['unidades']:raise Conflito('Conversão/apresentações mudaram no depósito. Quantidades e preços locais preservados para revisão.')
        elif i['unidade'].strip().upper()==(product.unidade_venda_2 or '').strip().upper() and i['unidade'].strip().upper()!=(product.unidade_venda_1 or product.unidade_compra or '').strip().upper():
            raise Conflito('Pedido antigo sem referência da conversão secundária. Necessária conferência antes da descarga.')
        v._validar_quantidade_produto_unidade(product,qty,i['unidade'])
        total+=line
    if dinheiro(p['total'])!=total:raise Conflito('Total do pedido divergente.')
    # Reutiliza as validações e a gravação original de itens; não movimenta estoque.
    from types import SimpleNamespace
    post=QueryDict('',mutable=True);post.update({k:str(p.get(k,'')) for k in ('cliente_id','data_pedido','data_prevista_entrega','operador','observacao')});post['itens_json']=json.dumps(items)
    data,error=v._validar_dados_pedido_post(SimpleNamespace(POST=post))
    if error is not None:raise Conflito(json.loads(error.content).get('mensagem','Pedido inválido.'))
    order=m.Pedido.objects.create(**{k:data[k] for k in ('cliente','data_pedido','data_prevista_entrega','operador','observacao')})
    v._salvar_itens_pedido(order,items,produtos_carregados=products,preservar_totais=True)
    order.save(update_fields=['total','atualizado_em'])
    if order.itens.count()!=len(items):raise Conflito('Um item não foi aceito; pedido inteiro preservado para revisão.')
    from estoque.piloto import vincular
    vincular(user,order,p.get('piloto'),rua=True)
    return dict(record_id=order.pk,mensagem=f'Pedido #{order.pk} confirmado.',total=str(order.total))

def _recebimento(cmd,user,deps):
    from estoque import views as v
    from locacoes.models import Locacao
    p=cmd['payload'];cid=int(cmd['aggregate_id'])
    if cid!=p['cliente_id']:raise Conflito('Cliente divergente.')
    client=m.Cliente.objects.select_for_update().get(pk=cid)
    contas=list(v._contas_receber_abertas_cliente_qs(cid,timezone.localdate(),bloquear=True))
    locacoes=list(v._locacoes_abertas_cliente_qs(cid,bloquear=True))
    debts={'conta:'+str(c.pk):(c,c.valor_em_aberto) for c in contas}
    debts.update({'locacao:'+str(l.pk):(l,l.saldo_devedor) for l in locacoes})
    if sum((d[1] for d in debts.values()),Decimal('0')).quantize(Decimal('.01'))!=dinheiro(p['saldo_anterior']):raise Conflito('Saldo do cliente mudou no depósito. Recebimento local preservado, sem redistribuição.')
    versions={k:value for dep in deps for k,value in dep.resultado.get('versoes_dividas',{}).items()}
    distribution=p['distribuicao'];expected={};before={}
    for d in distribution:
        row,saldo=debts.get(d['token'],(None,None))
        if not row or int(saldo*100)!=d['saldo_anterior'] or str(row.atualizado_em)!=versions.get(d['token'],d['referencia_carga']):raise Conflito('Dívida quitada ou alterada no depósito. Confira antes de receber novamente.')
        if type(d['valor']) is not int or not 0<d['valor']<=d['saldo_anterior']:raise Conflito('Distribuição inválida.')
        if d['token'] in expected:raise Conflito('Dívida duplicada.')
        expected[d['token']]=Decimal(d['valor'])/100;before[d['token']]=saldo
    amount=dinheiro(p['valor']);credit=dinheiro(p['credito_gerado'])
    if p['destino_diferenca'] not in {'troco','credito'} or type(p['confirmar_credito']) is not bool:raise Conflito('Tratamento da diferença inválido.')
    if amount!=sum(expected.values(),Decimal('0'))+credit:raise Conflito('Valor e distribuição divergentes.')
    if p['forma_pagamento'] not in v._formas_recebimento_cliente():raise Conflito('Forma de pagamento inválida.')
    when=date.fromisoformat(p['data_recebimento'])
    if credit and not p['confirmar_credito']:raise Conflito('Crédito não foi confirmado.')
    if p['responsavel_snapshot']!=user.get_username():raise Conflito('Responsável do recebimento divergente.')
    if v._rota_bloqueada_para_recebimento(client,p.get('rota_snapshot',''),when):raise Conflito('Rota fechada para recebimentos nesta data.')
    result=v._criar_operacao_recebimento_cliente(client,amount,when,p['forma_pagamento'],destino_diferenca=p['destino_diferenca'],rota_snapshot=p.get('rota_snapshot',''),usuario=user,dividas_selecionadas=p['selecionadas'] or None,exigir_quitacao_selecionadas=bool(p['selecionadas']))
    receipt=result['operacao']
    # Compara os efeitos efetivos do serviço original; divergência reverte tudo.
    refreshed={'conta:'+str(r.pk):r for r in m.ContaReceber.objects.filter(pk__in=[c.pk for c in contas])}
    refreshed.update({'locacao:'+str(r.pk):r for r in Locacao.objects.filter(pk__in=[l.pk for l in locacoes])})
    after={token:row.valor_em_aberto if token.startswith('conta:') else row.saldo_devedor for token,row in refreshed.items()}
    actual={token:saldo-after[token] for token,(_,saldo) in debts.items() if saldo!=after[token]}
    if actual!=expected or receipt.credito_gerado!=credit or sum(after.values(),Decimal('0'))!=dinheiro(p['saldo_apos']):raise Conflito('A distribuição atual difere da negociação local. Nenhum recebimento foi efetivado.')
    receipt.comprovante_dados={**receipt.comprovante_dados,'observacao_modo_rua':p.get('observacao',''),'operation_id_modo_rua':cmd['operation_id']}
    receipt.save(update_fields=['comprovante_dados','atualizado_em'])
    return dict(record_id=receipt.pk,mensagem=f'Recebimento #{receipt.pk} confirmado.',versoes_dividas={token:str(row.atualizado_em) for token,row in refreshed.items()})

def referencia_bloco(block,rows):
    from estoque import views as v
    return _normal(dict(id=block.pk,venda_id=block.venda_id,cliente=block.venda.cliente.nome if block.venda.cliente else 'Consumidor',
        status=block.status,is_pendencia=block.is_pendencia,origem_pendencia_id=block.origem_pendencia_id,
        observacao_original=block.observacao,criado_em=block.criado_em,conferido_cliente=block.conferido_cliente,entrega_concluida=block.entrega_concluida,
        carregamento_salvo=v.checklist_fase_salva(block,'carregamento'),entrega_salva=v.checklist_fase_salva(block,'entrega'),
        itens=[dict(campo=str(c.pk) if c.pk else 'local_'+str(c.item_venda_id),id=c.pk,item_venda_id=c.item_venda_id,
            carregado=c.carregado,entregue=c.entregue,atualizado_em=c.atualizado_em,produto=c.item_venda.produto.nome if c.item_venda.produto else 'Produto nao identificado',quantidade=str(c.item_venda.quantidade),unidade=c.item_venda.unidade) for c in rows]))

def _carregamento_equivalente(cmd, block, baseline, current):
    """Só admite a materialização das linhas e a mesma primeira conferência."""
    from estoque.views import CHECKLIST_FASE_MARKERS
    p = cmd['payload']
    if (p['fase'] != 'carregamento' or p.get('depende_de') != []
            or type(p.get('version_local')) is not int or p['version_local'] != 1
            or p.get('exigir_conferencia_versao') is not True
            or any(k in p for k in ('conferido_cliente', 'entrega_concluida'))
            or p.get('referencia_carga') != command_hash(p['base_carga'])
            or cmd['aggregate_id'] != str(block.pk) or p.get('bloco_id') != block.pk
            or p['venda_id'] != block.venda_id or p['rota_id'] != block.rota_id
            or block.rota.status not in (m.EntregaRota.STATUS_ABERTA,
                m.EntregaRota.STATUS_EM_CARREGAMENTO, m.EntregaRota.STATUS_SAIU_PARA_ENTREGA)
            or block.is_pendencia or block.origem_pendencia_id or block.status != 'pendente'
            or baseline.get('carregamento_salvo') is not False or not current['carregamento_salvo']
            or current['entrega_salva'] or block.conferido_cliente or block.entrega_concluida
            or not current['itens'] or len(baseline['itens']) != len(current['itens'])):
        return False

    # Comparar a observação completa, aceitando apenas o prefixo que identifica
    # o canal de gravação e o marcador acrescentado por salvar_fase.
    obs = p.get('observacao')
    if not isinstance(obs, str) or len(obs) > 500:
        return False
    original = baseline['observacao_original'] or ''
    marker = CHECKLIST_FASE_MARKERS['carregamento']
    if marker in original or any(token in obs for token in CHECKLIST_FASE_MARKERS.values()):
        return False
    prefix = original.strip()
    if obs:
        if obs != obs.strip():
            return False
        prefix = (original.rstrip() + '\nObservação checklist (carregamento): ' + obs).strip()
    expected = dict(baseline, carregamento_salvo=True,
                    observacao_original=(prefix + '\n' + marker).strip(), itens=[])
    marks = {i['item_venda_id']: i for i in p['itens']}
    for old, row in zip(baseline['itens'], current['itens']):
        item = old['item_venda_id']
        if (type(item) is not int or not row['id'] or row['entregue'] or old['entregue'] or item not in marks
                or marks[item] != dict(item_venda_id=item, id=old['id'], campo=old['campo'],
                                       valor=row['carregado'])):
            return False
        if old['id'] is None:
            if old['campo'] != f'local_{item}' or old['atualizado_em'] is not None or old['carregado']:
                return False
        elif old['id'] != row['id'] or old['campo'] != row['campo']:
            return False
        expected['itens'].append(dict(old, id=row['id'], campo=row['campo'],
            atualizado_em=row['atualizado_em'], carregado=row['carregado']))
    for item in p['base_carga']['itens']:
        if (item.get('quantidade_original', item['quantidade']) != item['quantidade']
                or item.get('quantidade_entregue') is not None or item.get('quantidade_faltante') is not None):
            return False
    return expected == current


def _validar_dependencia_reconciliada(cmd, deps):
    """Uma reconciliação não autoriza outra base, versão ou dispositivo."""
    if not any(d.resultado.get('carregamento_equivalente') for d in deps):
        return
    previous = deps[0]
    p = cmd['payload']
    if (len(deps) != 1 or str(previous.device_id) != cmd['device_id']
            or previous.comando['sequence'] >= cmd['sequence']
            or p.get('version_local') != previous.payload['version_local'] + 1
            or p.get('exigir_conferencia_versao') is not True
            or any(p.get(k) != previous.payload[k] for k in (
                'rota_id', 'bloco_id', 'venda_id', 'referencia_carga', 'base_carga'))):
        raise Conflito('Dependência incompatível com o carregamento reconciliado.')


def _checklist(cmd,user,deps):
    from estoque import views as v
    from estoque.services.checklist_entrega import salvar_fase
    p=cmd['payload']
    _validar_dependencia_reconciliada(cmd, deps)
    # Mesma ordem dos serviços de venda/regularização: venda, itens, bloco,
    # checklist. Impede que a composição mude entre a comparação e a gravação.
    sale=m.Venda.objects.select_for_update(of=('self',)).select_related('cliente').get(pk=p['venda_id'])
    route=m.EntregaRota.objects.select_for_update().get(pk=p['rota_id'])
    if route.status == m.EntregaRota.STATUS_SUBSTITUIDA:
        raise Conflito('Rota substituída no depósito. Nenhuma conferência foi gravada; fila local preservada para revisão.')
    sale_items=list(m.ItemVenda.objects.select_for_update(of=('self',)).filter(venda=sale).select_related('produto').order_by('pk'))
    block=m.EntregaRotaItem.objects.select_for_update().get(pk=int(cmd['aggregate_id']),rota=route,venda=sale)
    block.venda=sale
    block.rota=route
    if not v.entrega_rota_item_ativo(block):raise Conflito('Entrega cancelada ou indisponível.')
    rows=list(m.EntregaChecklistItem.objects.select_for_update(of=('self',)).filter(rota_item=block).select_related('item_venda__produto').order_by('item_venda_id'))
    for iv in sale_items:
        if not block.is_pendencia and not any(c.item_venda_id==iv.pk for c in rows):rows.append(m.EntregaChecklistItem(rota_item=block,item_venda=iv))
    rows=sorted(rows,key=lambda c:c.item_venda_id)
    valid_ids={c.item_venda_id for c in v.checklists_validos_rota_item(block)} if block.is_pendencia else {c.item_venda_id for c in rows}
    rows=[c for c in rows if c.item_venda_id in valid_ids]
    current=referencia_bloco(block,rows);baseline=deps[-1].resultado['estado_checklist'] if deps else p['base_carga']
    # A composição sempre é comparada por identidade, não pela ordem de renderização.
    extras={'quantidade_entregue','quantidade_original','quantidade_faltante'}
    baseline={**baseline,'itens':sorted(({k:v for k,v in i.items() if k not in extras} for i in baseline['itens']),key=lambda i:i['item_venda_id'])}
    items=p['itens']
    if len(items)!=len(rows) or {i['item_venda_id'] for i in items}!={c.item_venda_id for c in rows} or any(type(i['valor']) is not bool for i in items):raise Conflito('Composição do checklist divergente.')
    if current != baseline:
        if not deps and _carregamento_equivalente(cmd, block, baseline, current):
            m.EventoVenda.objects.create(venda_id=block.venda_id, tipo_evento='checklist_modo_rua',
                canal='offline', usuario=user.get_username(), descricao=(
                    f'Carregamento equivalente reconhecido sem regravação. Rota #{route.pk}, '
                    f"bloco #{block.pk}. Operação {cmd['operation_id']} de {cmd['created_at']}."))
            return dict(record_id=block.pk, mensagem='Carregamento equivalente já confirmado.',
                        estado_checklist=current, carregamento_equivalente=True)
        raise Conflito('Checklist ou itens foram alterados no depósito. Estado local preservado para conferência.')
    for c in rows:
        if not c.pk:c.save()
    changes={i['item_venda_id']:i['valor'] for i in items}
    instante_rua=parse_datetime(cmd['created_at'])
    data_rua=timezone.localtime(instante_rua).date() if timezone.is_aware(instante_rua) else instante_rua.date()
    salvar_fase(block,rows,p['fase'],changes,conferido=p.get('conferido_cliente',False),concluida=p.get('entrega_concluida',False),registrar_fase=True,usuario=user,observacao=p.get('observacao',''),bloqueado=True,
        quantidades={i['item_venda_id']:i['quantidade_entregue'] for i in items if 'quantidade_entregue' in i} if p['fase']=='entrega' else None,
        data_efetiva=data_rua,fonte='data de registro informada pelo dispositivo Modo Rua; confirmação pelo servidor na descarga')
    m.EventoVenda.objects.create(venda_id=block.venda_id,tipo_evento='checklist_modo_rua',canal='offline',usuario=user.get_username(),descricao=f"Rota #{route.pk}, bloco #{block.pk}, fase {p['fase']}. Operação {cmd['operation_id']}.")
    return dict(record_id=block.pk,mensagem='Checklist confirmado.',estado_checklist=referencia_bloco(block,rows))

@require_POST
@never_cache
def descarregar(request):
    if not request.user.is_authenticated:return JsonResponse({'erro':'Entre novamente para descarregar. A fila foi preservada.'},status=401)
    try:
        if len(request.body)>2_000_000:raise ValidationError('Movimentação excede o limite de segurança.')
        cmd=validar(json.loads(request.body),request.user,environment_id(request))
        result,status=processar(cmd,request.user)
        return JsonResponse(result,status=status)
    except PermissionError as exc:return JsonResponse({'erro':str(exc)},status=403)
    except (ValueError,TypeError,KeyError,ValidationError) as exc:return JsonResponse({'erro':str(exc)},status=400)
    except DatabaseError:return JsonResponse({'erro':'Servidor indisponível. Confirmação não recebida; fila preservada.'},status=503)
    except Exception:
        logging.getLogger(__name__).exception('Falha transacional na descarga; operação não confirmada.')
        return JsonResponse({'erro':'Falha no servidor. Operação não confirmada; tente novamente com a fila preservada.'},status=503)

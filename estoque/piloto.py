"""Atendimentos comerciais. A autoria é sempre a conta autenticada."""
import json
import logging
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from django.db import transaction, IntegrityError
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import redirect
from django.contrib import messages
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .models import Atendimento, AcaoComercial, Cliente, Produto
from .services.saldos_pedido import fotografia

SEM = ('Cliente abastecido','Estabelecimento fechado','Responsável ausente','Cliente sem dinheiro',
       'Preço elevado','Mercadoria em falta','Restrição de crédito','Retornar posteriormente','Outro motivo','Cliente não localizado','Cliente desistiu após aceitar','Cancelar atendimento')
FALTAS = ('Falta de estoque','Estoque insuficiente','Preço elevado','Concorrente com preço melhor',
          'Marca não aceita','Condição de pagamento','Restrição de crédito','Prazo de entrega',
          'Desistência do cliente','Outro motivo')
ORIGENS = ('Sugestões','Oportunidades','Destaques','Vendedor')
ACOES = ('Selecionei','Ofereci','Aceitou','Recusou','Pulei','Incluído','Espontâneo','Desfazer','Retirado','Desistiu')


def conferir(condicao):
    if not condicao:
        raise ValueError('Dados divergentes')


def numero(valor, casas):
    if valor in ('', None):
        return None
    conferir(isinstance(valor,str) and len(valor)<=14 and valor.replace('.','',1).isdigit())
    n = Decimal(valor)
    conferir(0 < n < 10**9 and n.as_tuple().exponent >= -casas)
    return n


@transaction.atomic
def registrar(user, pacote, *, documento=None, rua=False, itens=None):
    conferir(user.is_authenticated and user.is_active)
    cid = int(pacote['cliente'])
    conferir(0 < cid < 2**63 and str(user.pk)==str(pacote['usuario']))
    inicio = parse_datetime(pacote['inicio'])
    conferir(inicio and timezone.is_aware(inicio) and inicio <= timezone.now()+timezone.timedelta(minutes=5))
    canal = pacote['canal']
    conferir(canal in ('Presencial','Balcão','Remoto','Não informado'))
    eventos = pacote['acoes']
    conferir(isinstance(eventos,list) and len(eventos)<=2000 and (eventos or documento))
    if documento:
        conferir(documento.cliente_id==cid)
    else:
        conferir(Cliente.objects.filter(pk=cid,ativo=True).exists())
    a, novo = Atendimento.objects.select_for_update().get_or_create(
        pk=UUID(pacote['id']), defaults=dict(usuario=user, responsavel=user.get_username(),
        cliente_id=cid, inicio=inicio, canal=canal, rua=rua))
    conferir(a.rua==rua)
    conferir(a.cliente_id==cid and a.usuario_id==user.pk and inicio==a.inicio)
    anteriores = [] if novo else list(a.acoes.values_list('dados', flat=True))
    conferir(eventos[:len(anteriores)]==anteriores or anteriores[:len(eventos)]==eventos)
    if not documento and len(anteriores)>=len(eventos):
        return a
    conferir(not a.fim and len(eventos)>=len(anteriores))
    a.canal = canal
    novos = []
    ids = set()
    for pos, e in enumerate(eventos[len(anteriores):],len(anteriores)):
        conferir(isinstance(e, dict) and isinstance(e.get('tipo'),str))
        conferir(all(isinstance(e.get(k,''),str) for k in ('origem','unidade','nome','classe','quando')))
        tipo = e['tipo']
        produto = e.get('produto')
        if produto is not None:
            conferir(type(produto) is int and 0 < produto < 2**63)
            ids.add(produto)
        if tipo not in ACOES and tipo not in ('Procura','Perda confirmada','Substituição','Substituição recusada'):
            conferir(produto is None)
        if tipo=='Desistiu':
            conferir(produto and any(x.get('produto')==produto and x.get('tipo')=='Aceitou' and x.get('origem')==e.get('origem') for x in eventos[:pos]))
        if tipo=='Lista':
            conferir(e['origem'] in ORIGENS[:3])
            for chave in ('elegiveis','jaIncluidos'):
                grupo=e[chave]
                conferir(isinstance(grupo,list) and len(grupo)<=10000 and
                         all(type(pk) is int and 0<pk<2**63 for pk in grupo))
                ids.update(grupo)
            if 'grupos' in e:
                grupos=e['grupos']
                conferir(isinstance(grupos,dict) and len(grupos)<=10000)
                conferir(all(isinstance(k,str) and len(k)<=500 and isinstance(v,list) for k,v in grupos.items()))
                pks=[pk for lista in grupos.values() for pk in lista]
                conferir(all(type(pk) is int for pk in pks) and len(pks)==len(set(pks)) and set(pks)==set(e['elegiveis']))
            conferir(not set(e['elegiveis']).intersection(e['jaIncluidos']))
        elif tipo=='Adesão':
            conferir(not any(x['tipo']=='Adesão' for x in eventos[:pos]))
            conferir(type(e.get('ativo')) is bool and e.get('estado') in ('consulta','desativado','exibido','vazio','falha'))
            conferir(isinstance(e.get('vendedor'),str) and 0<len(e['vendedor'])<=140)
            conferir(isinstance(e.get('funcionario'),str) and e['funcionario'].isdecimal())
            conferir(e['estado']=='consulta' or e['ativo']==(e['estado']!='desativado'))
            conferir(e['estado']!='exibido' or not any(x['tipo']=='Consulta' for x in eventos[:pos]))
        elif tipo=='Finalizar direto':
            conferir(pos>0 and eventos[pos-1].get('estado')=='exibido')
        elif tipo=='Sem pedido':
            conferir(not documento and pos==len(eventos)-1 and e['motivo'] in SEM)
            a.motivo = e['motivo']
            if a.motivo=='Cancelar atendimento':
                conferir(not a.pedido_id and not a.venda_id)
                a.resultado='Cancelado'
            elif a.motivo in (*SEM[1:3],'Cliente não localizado'):
                a.resultado='Sem contato'
            else:
                a.resultado='Sem compra'
            a.observacao = e.get('obs','')
            conferir(isinstance(a.observacao,str) and len(a.observacao)<=200)
            a.retorno = date.fromisoformat(e['retorno']) if e.get('retorno') else None
            a.fim = timezone.now()
        elif tipo in ('Perda confirmada','Procura','Substituição','Substituição recusada'):
            conferir(produto and e['motivo'] in FALTAS and 'origem' not in e)
            q = numero(e.get('qtd'),3)
            numero(e.get('preco'),2)
            conferir(not q or (isinstance(e['unidade'],str) and 0<len(e['unidade'].strip())<=20))
            if tipo=='Substituição':
                conferir(type(e['substituto']) is int and 0<e['substituto']<2**63 and e['substituto']!=produto and q)
                ids.add(e['substituto'])
        elif tipo in ACOES or tipo in ('Consulta','Classe'):
            if tipo=='Consulta' and 'base' in e:
                conferir(isinstance(e['base'],list) and len(e['base'])<=2000)
                for linha in e['base']:
                    pk=linha['produto']
                    conferir(type(pk) is int and 0<pk<2**63)
                    ids.add(pk)
                    numero(linha.get('qtd'),3)
                    numero(linha.get('preco'),2)
            numero(e.get('preco'),2)
            numero(e.get('total'),3)
            conferir(e['origem'] in ORIGENS and (produto or tipo in ('Consulta','Classe')))
            numero(e.get('qtd'),3)
        else:
            conferir(tipo=='Início' or (tipo=='Retomada' and pos>0))
        novos.append(AcaoComercial(id=UUID(e['id']),atendimento=a,sequencia=pos,produto_id=produto,dados=e))
    if ids:
        conferir(Produto.objects.filter(pk__in=ids,ativo=True,excluido=False).count()==len(ids))
    AcaoComercial.objects.bulk_create(novos)
    if documento:
        setattr(a,documento._meta.model_name,documento)
        a.resultado = 'Pedido' if a.pedido_id else 'Venda'
        a.linhas = fotografia(documento.itens.all() if itens is None else itens)
        # Congela o último tratamento junto à linha gravada, sem alterar o documento.
        por_produto = {e['produto']:e for e in eventos if e['tipo'] in ACOES and e['tipo']!='Selecionei'}
        for linha in a.linhas:
            evento=por_produto.get(linha['produto'])
            if evento and evento['tipo']=='Aceitou' and evento.get('unidade')==linha['unidade']:
                linha['aceite']=evento['id']
            if pacote.get('versao')==2:
                linha['versao']=2
        a.fim = timezone.now()
    a.save()
    return a


def vincular(user, doc, bruto=None, rua=False, itens=None):
    if not doc.cliente_id or not getattr(user,'is_authenticated',False):
        return
    try:
        pacote = json.loads(bruto) if isinstance(bruto,str) and bruto else bruto
        if pacote:
            registrar(user,pacote,documento=doc,rua=rua,itens=itens)
        else:
            with transaction.atomic():
                agora = timezone.now()
                Atendimento.objects.create(id=uuid4(),cliente_id=doc.cliente_id,usuario=user,
                    responsavel=user.get_username(),inicio=agora,fim=agora,canal='Não informado',
                    rua=rua,resultado=doc._meta.object_name,
                    linhas=fotografia(doc.itens.all() if itens is None else itens),
                    **{doc._meta.model_name:doc})
    except Exception:
        logging.getLogger(__name__).exception('Conferir vínculo comercial de %s %s',doc._meta.model_name,doc.pk)


@require_POST
def sincronizar(request):
    u=request.user
    if not (u.is_authenticated and u.is_active and u.has_perms(['estoque.view_cliente','estoque.view_produto'])
            and (u.has_perm('estoque.add_pedido') or u.has_perm('estoque.add_venda'))):
        return JsonResponse({'erro':'Acesso revogado'},status=403)
    try:
        conferir(len(request.body)<=1048576)
        p=json.loads(request.body)
        conferir(not p.get('rua'))
        a=registrar(u,p)
        return JsonResponse({'id':str(a.pk),'fim':bool(a.fim),'resultado':a.resultado})
    except (ValueError,TypeError,ArithmeticError,KeyError,AttributeError,IntegrityError):
        return JsonResponse({'erro':'Confira o cliente e os dados do atendimento.'},status=409)



@require_POST
def vincular_procura(request):
    from .models import ItemPedido
    u=request.user
    if not (u.is_active and u.is_staff and u.is_superuser):
        return HttpResponseForbidden()
    try:
        with transaction.atomic():
            ac=AcaoComercial.objects.select_for_update().select_related('atendimento').get(
                pk=UUID(request.POST['acao']))
            pk=int(request.POST['linha'])
            conferir(0<pk<2**63 and ac.dados['tipo']=='Procura')
            if ac.linha_vinculada:
                conferir(ac.linha_vinculada==pk)
            else:
                l=ItemPedido.objects.select_for_update().get(pk=pk)
                destino=Atendimento.objects.get(pedido_id=l.pedido_id,cliente_id=ac.atendimento.cliente_id)
                original=next(i for i in destino.linhas if i['id']==pk)
                conferir(original['produto']==l.produto_id==ac.produto_id)
                if ac.dados.get('qtd'):
                    conferir(original['unidade']==ac.dados['unidade'] and
                             Decimal(original['quantidade'])==Decimal(ac.dados['qtd']))
                ac.linha_vinculada=pk
                ac.vinculo=dict(pedido=l.pedido_id,usuario=u.pk,quando=timezone.now().isoformat())
                ac.save(update_fields=['linha_vinculada','vinculo'])
        messages.success(request,'Procura vinculada ao pedido.')
    except (KeyError,ValueError,StopIteration,IntegrityError,ItemPedido.DoesNotExist,
            Atendimento.DoesNotExist,AcaoComercial.DoesNotExist):
        messages.error(request,'Confira cliente, produto, unidade, quantidade e linha do pedido.')
    return redirect('estoque:piloto_consulta')

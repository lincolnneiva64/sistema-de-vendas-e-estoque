"""Decisões explícitas por cliente; nunca escreve vendas, estoque ou associações."""
import hashlib
import json
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q,F,Value,FilteredRelation
from django.db.models.functions import Coalesce
from django.utils import timezone

from estoque.models import (Cliente, Produto, Funcionario, PreferenciaComercialCliente as Preferencia,
                            EventoPreferenciaComercial as Evento)
from . import familias_comerciais as familias

EDITAR='estoque.gerenciar_preferenciascomerciais'
VER='estoque.view_preferenciacomercialcliente'
PRAZOS=(15,30,60,90)


def habilitado():
    return bool(getattr(settings,'PREFERENCIAS_COMERCIAIS_HABILITADAS',False))


def filtrar_candidatos(queryset,cliente_id,agora=None):
    """Estado e versão na mesma consulta de produtos; FK única impede duplicação."""
    if not habilitado():return queryset
    return queryset.alias(_preferencia=FilteredRelation('preferenciacomercialcliente',
        condition=Q(preferenciacomercialcliente__cliente_id=cliente_id))).annotate(
            _preferencia_versao=Coalesce(F('_preferencia__versao'),Value(0))).exclude(
                Q(_preferencia__estado='nao_oferecer')|
                Q(_preferencia__estado='suspenso',_preferencia__expira_em__gt=agora or timezone.now()))


def fotografia(cliente_id, agora=None):
    """Uma leitura por cliente, sem histórico de eventos nem consultas por produto."""
    if not habilitado():return {},set()
    agora=agora or timezone.now()
    linhas=Preferencia.objects.filter(cliente_id=cliente_id).values_list('produto_id','estado','expira_em','versao')
    versoes={};bloqueados=set()
    for pk,estado,expira,versao in linhas:
        versoes[str(pk)]=versao
        if estado=='nao_oferecer' or (estado=='suspenso' and expira>agora):bloqueados.add(pk)
    return versoes,bloqueados


def _estado(p):
    return {'estado':p.estado,'expira_em':p.expira_em.isoformat() if p.expira_em else None,
            'versao':p.versao,'motivo':p.motivo,'origem_decisao':p.origem_decisao} if p else {'estado':'liberado','expira_em':None,'versao':0,'motivo':'','origem_decisao':''}


def previa_familia(cliente_id,chave):
    if chave not in familias.FAMILIAS:raise ValidationError('Selecione uma família comercial cadastrada; não é possível bloquear categorias ou Família a revisar.')
    prods=list(Produto.objects.filter(pk__in=familias.FAMILIAS[chave][1],categoria=familias.CATEGORIA,
                                     ativo=True,excluido=False).order_by('nome','pk').values('id','nome'))
    assinatura=hashlib.sha256(json.dumps([chave,prods],sort_keys=True).encode()).hexdigest()
    versoes,_=fotografia(cliente_id)
    return dict(chave=chave,nome=familias.FAMILIAS[chave][0],token=assinatura,
                produtos=[dict(p,versao=versoes.get(str(p['id']),0)) for p in prods])


def listar(cliente_id, *, busca='',pagina=1):
    from django.core.paginator import Paginator
    agora=timezone.now()
    qs=Preferencia.objects.filter(cliente_id=cliente_id).exclude(estado='liberado')
    if busca:qs=qs.filter(produto__nome__icontains=busca[:100])
    page=Paginator(qs.select_related('produto','usuario').order_by('produto__nome','pk'),20).get_page(pagina)
    return dict(total=page.paginator.count,pagina=page.number,paginas=page.paginator.num_pages,
        produtos=[dict(produto_id=p.produto_id,produto=p.produto.nome,**_estado(p),
                       expirado=p.estado=='suspenso' and p.expira_em<=agora,
                       autor=p.usuario.get_username() if p.usuario else 'Autor preservado na auditoria',
                       atualizado_em=p.atualizado_em.isoformat(),ativo=p.produto.ativo and not p.produto.excluido) for p in page])


def _validar_ids(ids,versoes):
    if not isinstance(ids,list) or not 1<=len(ids)<=200 or any(type(pk) is not int or not 0<pk<2**63 for pk in ids) or len(set(ids))!=len(ids):
        raise ValidationError('Selecione de 1 a 200 produtos, sem duplicidades.')
    if not isinstance(versoes,dict) or set(versoes)!={str(pk) for pk in ids} or any(type(v) is not int or v<0 for v in versoes.values()):
        raise ValidationError('A versão dos produtos precisa ser conferida antes de salvar.')


@transaction.atomic
def salvar(cliente_id, *, usuario, produtos, versoes, acao, solicitacao, contexto, dias=None,
           motivo='',origem_decisao='operador',operador_id=None,familia=None):
    if not habilitado():raise ValidationError('Preferências ainda não habilitadas neste ambiente.')
    if not usuario.is_authenticated or not usuario.is_active or not usuario.has_perm(EDITAR):raise PermissionDenied
    _validar_ids(produtos,versoes)
    if acao not in ('suspender','nao_oferecer','reativar') or contexto not in ('venda','pedido'):
        raise ValidationError('Ação ou contexto inválido.')
    if acao=='suspender' and (type(dias) is not int or dias not in PRAZOS):raise ValidationError('Escolha 15, 30, 60 ou 90 dias.')
    if acao!='suspender' and dias is not None:raise ValidationError('Somente suspensão admite prazo.')
    if not isinstance(motivo,str) or len(motivo)>240 or origem_decisao not in ('cliente','operador'):
        raise ValidationError('Confira o motivo (até 240 caracteres) e a origem da decisão.')
    try:uid=UUID(str(solicitacao))
    except (ValueError,TypeError,AttributeError):raise ValidationError('Identificador de envio inválido.')
    if operador_id is not None and type(operador_id) is not int:raise ValidationError('Operador inválido.')
    if familia is not None and (not isinstance(familia,dict) or set(familia)!={'chave','token'} or not all(isinstance(v,str) for v in familia.values())):
        raise ValidationError('Família inválida.')
    conteudo=dict(cliente=cliente_id,produtos=sorted(produtos),versoes=versoes,acao=acao,dias=dias,
                  motivo=motivo.strip(),origem_decisao=origem_decisao,contexto=contexto,operador=operador_id,familia=familia)
    assinatura=hashlib.sha256(json.dumps(conteudo,sort_keys=True).encode()).hexdigest()
    # NO KEY UPDATE serializa decisões do cliente sem bloquear inserções por FK em vendas.
    Cliente.objects.select_for_update(no_key=True).get(pk=cliente_id)
    eventos=list(Evento.objects.filter(solicitacao=uid))
    if eventos:
        if {e.produto_referencia for e in eventos}!=set(produtos) or any(e.assinatura!=assinatura or e.cliente_referencia!=cliente_id or e.usuario_id!=usuario.pk for e in eventos):
            raise ValidationError('O identificador de envio já foi utilizado com outros dados.',code='conflito')
        vs,bloqueados=fotografia(cliente_id)
        return dict(reenvio=True,aplicados=[e.produto_referencia for e in eventos if e.acao!='preservar'],
                    preservados=[e.produto_referencia for e in eventos if e.acao=='preservar'],versoes=vs,bloqueados=sorted(bloqueados))
    operador=None
    if operador_id is not None:
        operador=Funcionario.objects.filter(pk=operador_id,ativo=True,pode_operar_sistema=True).first()
        if not operador:raise ValidationError('Operador de atendimento indisponível.')
    qs=Produto.objects.filter(pk__in=produtos)
    if acao!='reativar':qs=qs.filter(ativo=True,excluido=False)
    if set(qs.values_list('pk',flat=True))!=set(produtos):raise ValidationError('Há produto não localizado ou indisponível. Nenhuma decisão foi salva.')
    lote={}
    if familia:
        previa=previa_familia(cliente_id,familia['chave'])
        if familia['token']!=previa['token'] or not set(produtos)<={p['id'] for p in previa['produtos']}:
            raise ValidationError('A família mudou; confira novamente os produtos antes de salvar.',code='conflito')
        lote=dict(chave=previa['chave'],nome=previa['nome'],token=previa['token'],produtos=sorted(produtos))
    atuais={p.produto_id:p for p in Preferencia.objects.select_for_update().filter(cliente_id=cliente_id,produto_id__in=produtos)}
    if any(versoes[str(pk)]!=(atuais[pk].versao if pk in atuais else 0) for pk in produtos):
        raise ValidationError('Outro atendimento alterou as preferências. Atualize o painel e confira antes de salvar.',code='conflito')
    agora=timezone.now();novos=[];alterados=[];logs=[];preservados=[]
    for pk in sorted(produtos):
        p=atuais.get(pk);antes=_estado(p)
        estado={'suspender':'suspenso','nao_oferecer':'nao_oferecer','reativar':'liberado'}[acao]
        expira=agora+timedelta(days=dias) if acao=='suspender' else None
        preservar=bool(lote and p and (p.estado=='nao_oferecer' and estado=='suspenso' or p.estado=='suspenso' and estado=='suspenso' and p.expira_em>expira))
        if preservar:preservados.append(pk)
        else:
            if acao=='reativar' and (not p or p.estado=='liberado'):
                raise ValidationError('O produto já está liberado. Atualize a relação de preferências.',code='conflito')
            if not p:p=Preferencia(cliente_id=cliente_id,produto_id=pk,versao=0);novos.append(p)
            else:alterados.append(p)
            p.estado=estado;p.expira_em=expira;p.motivo=motivo.strip();p.origem_decisao=origem_decisao
            p.usuario=usuario;p.versao+=1;p.atualizado_em=agora
        logs.append(Evento(cliente_id=cliente_id,produto_id=pk,usuario=usuario,cliente_referencia=cliente_id,
            produto_referencia=pk,autor=usuario.get_username(),operador=operador,operador_nome=operador.nome if operador else '',
            solicitacao=uid,assinatura=assinatura,acao='preservar' if preservar else acao,contexto=contexto,motivo=motivo.strip(),origem_decisao=origem_decisao,
            antes=antes,depois=_estado(p),familia=lote,criado_em=agora))
    Preferencia.objects.bulk_create(novos)
    Preferencia.objects.bulk_update(alterados,['estado','expira_em','motivo','origem_decisao','usuario','versao','atualizado_em'])
    Evento.objects.bulk_create(logs)
    vs,bloqueados=fotografia(cliente_id)
    return dict(reenvio=False,aplicados=[e.produto_referencia for e in logs if e.acao!='preservar'],preservados=preservados,
                versoes=vs,bloqueados=sorted(bloqueados))

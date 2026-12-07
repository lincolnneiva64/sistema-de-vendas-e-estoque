import json
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from .models import Produto
from .services import produtos_destaque as svc


@login_required(login_url='sistema_login')
@require_http_methods(['GET','POST'])
def administrar(request):
    if not request.user.has_perm(svc.VER):raise PermissionDenied
    editar=request.user.has_perm(svc.EDITAR)
    if request.method=='POST' and not editar:raise PermissionDenied
    disponivel=svc.disponivel()
    if request.method=='GET' and request.GET.get('busca') is not None:
        if not disponivel:return JsonResponse({'erro':'Migration 0145 ainda não autorizada/aplicada.'},status=503)
        busca=request.GET.get('busca','').strip()[:120]
        produtos=[]
        if len(busca)>=2:
            qs=Produto.objects.filter(ativo=True,excluido=False)
            for termo in busca.split():qs=qs.filter(Q(nome__icontains=termo)|Q(codigo__icontains=termo)|Q(pk=int(termo) if termo.isascii() and termo.isdecimal() and len(termo)<=18 else 0))
            produtos=[svc.apresentar(p) for p in qs.order_by('nome','pk')[:15]]
        resposta=JsonResponse({'produtos':produtos});resposta['Cache-Control']='private, no-store';return resposta
    if request.method=='POST':
        if not disponivel:return JsonResponse({'erro':'A configuração aguarda a migration 0145.'},status=503)
        try:
            dados=json.loads(request.body)
            if not isinstance(dados,dict):raise ValidationError('Configuração inválida.')
            resultado=svc.salvar(usuario=request.user,token=dados.get('versao',''),produtos=dados.get('produtos'))
            return JsonResponse({'ok':True,'mensagem':'Produtos em destaque salvos com sucesso.',**resultado})
        except (ValueError,TypeError):return JsonResponse({'erro':'Dados inválidos. As alterações não foram gravadas.'},status=400)
        except IntegrityError:return JsonResponse({'erro':'O cadastro mudou durante o salvamento. As alterações não foram gravadas; recarregue e confira.'},status=409)
        except ValidationError as e:
            return JsonResponse({'erro':' '.join(e.messages)},status=409 if getattr(e,'code',None)=='conflito' else 400)
    resposta=render(request,'estoque/produtos_destaque.html',dict(disponivel=disponivel,pode_editar=editar,
        configuracao=svc.configuracao() if disponivel else {'produtos':[],'versao':''}))
    resposta['Cache-Control']='private, no-store';return resposta

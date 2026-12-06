"""API explícita de preferências. Não participa da gravação de vendas/pedidos."""
import json
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_protect
from django.core.exceptions import ValidationError,PermissionDenied,ObjectDoesNotExist
from estoque.services import preferencias_comerciais as svc


@require_http_methods(['GET','POST'])
@csrf_protect
def preferencias(request,cliente_id):
    def resposta(dados,status=200):
        r=JsonResponse(dados,status=status);r['Cache-Control']='no-store, private';return r
    if not request.user.is_authenticated or not request.user.is_active:return resposta({'mensagem':'Entre novamente para gerenciar preferências.'},401)
    if not svc.habilitado():return resposta({'mensagem':'Preferências ainda não habilitadas neste ambiente.'},503)
    editar=request.user.has_perm(svc.EDITAR)
    if not editar and (request.method=='POST' or not request.user.has_perm(svc.VER)):
        return resposta({'mensagem':'Sem permissão para esta ação.'},403)
    if not 0<cliente_id<2**63:return resposta({'mensagem':'Cliente inválido.'},400)
    try:
        if request.method=='GET':
            familia=request.GET.get('familia')
            dados=svc.previa_familia(cliente_id,familia) if familia else svc.listar(cliente_id,busca=request.GET.get('busca',''),pagina=request.GET.get('pagina',1))
            return resposta(dict(dados,cliente_id=cliente_id,pode_gerenciar=editar))
        if len(request.body)>65536:raise ValidationError('Solicitação muito grande.')
        dados=json.loads(request.body)
        if not isinstance(dados,dict):raise ValidationError('Solicitação inválida.')
        r=svc.salvar(cliente_id,usuario=request.user,produtos=dados.get('produtos'),versoes=dados.get('versoes'),
            acao=dados.get('acao'),solicitacao=dados.get('solicitacao'),contexto=dados.get('contexto'),dias=dados.get('dias'),
            motivo=dados.get('motivo',''),origem_decisao=dados.get('origem_decisao','operador'),
            operador_id=dados.get('operador_id'),familia=dados.get('familia'))
        return resposta(dict(r,cliente_id=cliente_id,mensagem='Preferências salvas com sucesso.'))
    except ValidationError as e:
        conflito=any(x.code=='conflito' for x in getattr(e,'error_list',[]))
        return resposta({'mensagem':' '.join(e.messages)},409 if conflito else 400)
    except (json.JSONDecodeError,UnicodeDecodeError,TypeError,ValueError):return resposta({'mensagem':'Confira os dados enviados.'},400)
    except ObjectDoesNotExist:return resposta({'mensagem':'Cliente ou produto não localizado.'},404)
    except PermissionDenied:return resposta({'mensagem':'Sem permissão para esta ação.'},403)

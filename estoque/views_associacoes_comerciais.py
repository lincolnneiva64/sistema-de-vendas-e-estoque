import json
import re
import logging
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Case, When, Value, CharField, Q
from django.contrib.postgres.aggregates import ArrayAgg
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from urllib.parse import urlencode

from .models import Categoria, Produto, SegmentoComercial, AssociacaoCategoriaSegmento
from .services import associacoes_comerciais as servico
from .services import familias_comerciais as familias
from .services import revisoes_comerciais as revisoes
from .services import contexto_associacoes as retomada


@login_required(login_url='sistema_login')
@require_http_methods(['GET','POST'])
def administrar(request):
    resposta_json=request.headers.get('X-Associacoes-Vinculos')=='1' and request.POST.get('operacao')=='vinculos'
    if not request.user.has_perm(servico.VER):
        raise PermissionDenied
    pode_configurar = request.user.has_perm(servico.EDITAR)
    if request.method=='POST' and request.POST.get('operacao')=='contexto':
        try:
            sid=request.POST.get('segmento','')
            if not sid.isdigit() or len(sid)>18: raise ValidationError('Segmento inválido.')
            seg=get_object_or_404(SegmentoComercial,pk=sid)
            salvo=retomada.salvar(request.user,seg,request.POST.get('grupo',''))
            return JsonResponse({'ok':salvo,'local':not salvo})
        except ValidationError as exc:
            return JsonResponse({'ok':False,'erro':' '.join(exc.messages)},status=400)
    if request.method == 'POST' and not pode_configurar:
        raise PermissionDenied
    if not servico.schema_disponivel():
        return render(request,'estoque/associacoes_comerciais.html',{'indisponivel':True},status=503)
    if request.method=='GET' and request.GET.get('fragmento')!='1':
        segmentos,contexto_usuario = retomada.segmentos_com_contexto(request.user)
    else:
        segmentos=list(SegmentoComercial.objects.order_by('nome','pk'));contexto_usuario={}
    escolhido = request.POST.get('segmento') if request.method == 'POST' else request.GET.get('segmento')
    if (escolhido and (not escolhido.isdigit() or len(escolhido)>18)) or (request.method=='POST' and not escolhido):
        return HttpResponseBadRequest('Selecione um segmento válido.')
    segmento = get_object_or_404(SegmentoComercial, pk=escolhido) if escolhido else next((s for s in segmentos if str(s.pk)==contexto_usuario.get('segmento') and s.ativo),None) or next((s for s in segmentos if s.ativo),None)
    if segmento is None:
        return render(request,'estoque/associacoes_comerciais.html',{'segmentos':segmentos})
    erro = ''
    if request.method == 'POST':
        try:
            if request.POST.get('operacao') == 'categorias':
                afinidades = {int(k[4:]):v for k,v in request.POST.items() if k.startswith('cat_')}
                if any(a not in dict(servico.AFINIDADES_INTERFACE) for a in afinidades.values()):
                    raise ValidationError('Escolha uma das quatro afinidades comerciais.')
                salvo = servico.salvar(segmento.pk,usuario=request.user,token=request.POST.get('versao',''),afinidades=afinidades)
            elif request.POST.get('operacao') == 'vinculos':
                escolhas=json.loads(request.POST.get('vinculos','{}'))
                if not isinstance(escolhas,dict) or any(not k.isdigit() or len(k)>18 for k in escolhas):
                    raise ValidationError('Alterações de vínculo inválidas.')
                if len({int(k) for k in escolhas})!=len(escolhas):
                    raise ValidationError('Há identificadores duplicados nas alterações.')
                revisao = None
                if request.POST.get('confirmar_revisao')=='1':
                    revisao = (int(request.POST.get('revisao_categoria','')),request.POST.get('revisao_familia',''),request.POST.get('revisao_assinatura',''))
                salvo=servico.salvar_vinculos(segmento.pk,usuario=request.user,
                    token=request.POST.get('versao',''),escolhas={int(k):v for k,v in escolhas.items()},revisao=revisao)
            elif request.POST.get('operacao') in ('produtos','produtos_especificos'):
                acao = request.POST.get('acao')
                ids = [int(v) for v in request.POST.getlist('produto_ids')]
                if request.POST.get('acao_linha'):
                    acao,identificador = request.POST['acao_linha'].split(':')
                    ids = [int(identificador)]  # A ação da linha nunca altera outras seleções.
                salvo,resultado = servico.salvar_produtos_aplicaveis(segmento.pk,usuario=request.user,token=request.POST.get('versao',''),
                    produto_ids=ids,acao=acao,justificativa=request.POST.get('justificativa','').strip(),
                    especifico=request.POST.get('operacao')=='produtos_especificos')
            else:
                raise ValidationError('Operação inválida.')
        except (ValidationError,ValueError) as exc:
            erro = ' '.join(exc.messages) if isinstance(exc,ValidationError) else 'Seleção inválida. Nenhuma alteração foi salva.'
            if resposta_json:
                conflito=getattr(exc,'code',None)=='conflito'
                return JsonResponse({'ok':False,'erro':erro,'recarregar':conflito},status=409 if conflito else 400)
        except PermissionDenied:
            raise
        except Exception:
            if not resposta_json:
                raise
            logging.getLogger(__name__).exception('Falha ao salvar vinculos do segmento %s',segmento.pk)
            return JsonResponse({'ok':False,'erro':'Não foi possível salvar. As marcações foram preservadas; tente novamente.'},status=500)
        else:
            alterou = servico.versao(salvo) != request.POST.get('versao','')
            texto = ('Associações de %s salvas. Lista e contagens atualizadas.' if alterou else
                     'A configuração de %s já estava salva. Nenhuma alteração foi necessária.') % segmento.nome
            if request.POST.get('operacao')=='vinculos' and request.POST.get('confirmar_revisao')=='1':
                texto = '✓ Grupo revisado e salvo em %s. Vínculos e contagens atualizados.' % segmento.nome
            if request.POST.get('operacao') in ('produtos','produtos_especificos'):
                verbo = {'incluir':'vinculados','excluir':'desvinculados','restaurar':'com exceção individual removida'}[acao]
                texto = '%s produto(s) %s em %s. Contagens atualizadas.' % (resultado['aplicados'],verbo,segmento.nome)
                if resultado['ignorados']:
                    texto += ' %s selecionado(s) não exigiam essa ação e foram preservados.' % resultado['ignorados']
            messages.success(request,texto)
            params = {k:request.GET[k] for k in ('mostrar','q','categoria','afinidade','pagina','familia','navegacao') if request.GET.get(k)}
            params['segmento'] = segmento.pk
            if request.POST.get('operacao')=='categorias':
                params['salvo']='1'
            else:
                params['retorno']='produtos'
                recibo=request.POST.get('recibo_vinculos','')
                if request.POST.get('operacao')=='vinculos' and re.fullmatch(r'[a-f0-9]{32}',recibo):
                    params['vinculos_salvos']=recibo
                    params['versao_vinculos']=servico.versao(salvo)
            destino=request.path+'?'+urlencode(params)+('#confirmacaoAssociacoes' if params.get('salvo') else '')
            if resposta_json:
                return JsonResponse({'ok':True,'mensagem':texto,'redirect':destino,
                                     'versao':servico.versao(salvo),'salvos':[int(pk) for pk in escolhas]})
            return redirect(destino)
    categorias = list(Categoria.objects.order_by('nome','pk'))
    cfg = servico.estado(segmento.pk)
    afinidades = {cid:servico.afinidade_interface(a) for cid,a in cfg['categorias']}
    excecoes = {pid:(acao,motivo) for pid,acao,motivo in cfg['produtos']}
    opcoes = servico.AFINIDADES_INTERFACE
    rotulos = dict(opcoes)
    por_nome = {c.nome:c for c in categorias}
    por_id = {str(c.pk):c for c in categorias}
    def afinidade_categoria(nome):
        c = por_nome.get(nome)
        return afinidades.get(c.pk,'sem') if c and c.ativa else 'sem'
    efetivos = servico.produtos_efetivos([segmento.pk] if segmento.ativo else [],
        configuracoes={segmento.pk:cfg},categorias=categorias)
    # Uma consulta alimenta faixas, famílias e contagens do catálogo/vínculos.
    incluidos = [pid for pid,(a,_) in excecoes.items() if a=='incluir']
    catalogo = list(Produto.objects.filter(ativo=True,excluido=False).order_by().annotate(familia=familias.expressao(),origem_associacao=Case(
        When(pk__in=incluidos,then=Value('especifico')),
        When(categoria__in=[c.nome for c in categorias if c.ativa and afinidades.get(c.pk)=='principal'],then=Value('principal')),
        default=Value('complementar'),output_field=CharField()))
        .values('categoria','origem_associacao','familia').annotate(total=Count('pk'),ids=ArrayAgg('pk',order_by='pk'),
            vinculados=Count('pk',filter=Q(pk__in=efetivos.order_by().values('pk')))))
    fotos_revisao = revisoes.fotografias(segmento,categorias,cfg,catalogo)
    estados_revisao = revisoes.situacoes(segmento,fotos_revisao)
    grupos = [{**g,'total':g['vinculados']} for g in catalogo if g['vinculados']]
    total_efetivo = sum(g['total'] for g in grupos)
    resumo = []
    for valor,rotulo in opcoes:
        nomes = [c.nome+(' (inativa)' if not c.ativa else '') for c in categorias if afinidades.get(c.pk,'sem')==valor]
        resumo.append({'valor':valor,'rotulo':rotulo,'nomes':nomes,'quantidade_categorias':len(nomes),
            'quantidade_produtos':sum(g['total'] for g in grupos if afinidade_categoria(g['categoria'])==valor)})
    busca = request.GET.get('q','').strip()[:120]
    modo = request.GET.get('mostrar','associados')
    if modo not in ('associados','catalogo','excecoes','desvinculados','especificos','buscar_especificos'):
        modo = 'associados'
    categoria_filtro = request.GET.get('categoria','')
    afinidade_filtro = request.GET.get('afinidade','')
    if (categoria_filtro and categoria_filtro not in por_id) or (afinidade_filtro and afinidade_filtro not in rotulos):
        return HttpResponseBadRequest('Filtro de categoria ou afinidade inválido.')
    produtos = efetivos
    if modo == 'catalogo':
        produtos = Produto.objects.filter(ativo=True,excluido=False).order_by('nome','pk')
    elif modo == 'excecoes':
        produtos = Produto.objects.filter(pk__in=excecoes).order_by('nome','pk')
    elif modo == 'desvinculados':
        produtos = Produto.objects.filter(pk__in=[pid for pid,(acao,_) in excecoes.items() if acao=='excluir']).order_by('nome','pk')
    elif modo == 'especificos':
        produtos = Produto.objects.filter(pk__in=incluidos).order_by('nome','pk')
    elif modo == 'buscar_especificos':
        produtos = Produto.objects.filter(ativo=True,excluido=False).order_by('nome','pk') if busca or categoria_filtro else Produto.objects.none()
    # Inclusive nos endereços antigos: uma inclusão registrada não torna um
    # produto inativo/excluído elegível para configuração operacional.
    produtos = produtos.filter(ativo=True,excluido=False)
    if categoria_filtro:
        produtos = produtos.filter(categoria=por_id[categoria_filtro].nome)
    if afinidade_filtro:
        if afinidade_filtro=='sem':
            produtos = produtos.exclude(categoria__in=[c.nome for c in categorias if c.ativa and afinidades.get(c.pk,'sem')!='sem'])
        else:
            produtos = produtos.filter(categoria__in=[c.nome for c in categorias if c.ativa and afinidades.get(c.pk,'sem')==afinidade_filtro])
    if busca:
        pesquisa = Q(nome__icontains=busca)|Q(codigo__icontains=busca)|Q(codigo_legado__icontains=busca)
        if busca.isdigit() and len(busca)<=18:
            pesquisa |= Q(pk=int(busca))
        produtos = produtos.filter(pesquisa)
    familia_filtro = request.GET.get('familia','')
    if familia_filtro:
        categoria_familia = por_id[categoria_filtro].nome if categoria_filtro else familias.CATEGORIA
        if familia_filtro not in familias.por_categoria(categoria_familia) and familia_filtro!='revisar':
            return HttpResponseBadRequest('Família inválida.')
        produtos = familias.filtrar(produtos,familia_filtro,categoria_familia)
    paginador = Paginator(produtos.only('id','nome','codigo','categoria','ativo','excluido'),25)
    if modo=='associados' and not busca and not familia_filtro:
        paginador.count = sum(g['total'] for g in grupos
            if (not categoria_filtro or g['categoria']==por_id[categoria_filtro].nome)
            and (not afinidade_filtro or afinidade_categoria(g['categoria'])==afinidade_filtro))
    pagina = paginador.get_page(request.GET.get('pagina'))
    linhas = []
    for p in pagina:
        excecao = excecoes.get(p.pk)
        afinidade = afinidade_categoria(p.categoria)
        motivo = ('Incluído explicitamente' if excecao[0]=='incluir' else 'Excluído deste segmento') if excecao else rotulos[afinidade]
        situacao = servico.situacao_produto(p,afinidade,excecao[0] if excecao else '',segmento_ativo=segmento.ativo)
        if modo in ('especificos','buscar_especificos'):
            situacao['pode_vincular'] = situacao['pode_vincular_especifico']
        linhas.append({'produto':p,'motivo':motivo,'afinidade':afinidade,'rotulo_afinidade':rotulos[afinidade],
            'excecao':excecao[0] if excecao else '', 'justificativa':excecao[1] if excecao else '',
            **situacao,'disponivel':p.ativo and not p.excluido and segmento.ativo,
            'categoria_id':por_nome[p.categoria].pk if p.categoria in por_nome else '',
            'familia_chave':next((ch for ch,(_,ids) in familias.por_categoria(p.categoria).items() if p.pk in ids),'revisar') if familias.por_categoria(p.categoria) else '',
            'marcado':str(p.pk) in request.POST.getlist('produto_ids')})
    params = {'segmento':segmento.pk,'mostrar':modo,'q':busca,'categoria':categoria_filtro,'afinidade':afinidade_filtro,
              'familia':familia_filtro,'navegacao':request.GET.get('navegacao','')}
    contexto = {
        'contexto_usuario':contexto_usuario,'contexto_disponivel':retomada.disponivel(),
        'segmentos':segmentos,'segmento':segmento,'pode_configurar':pode_configurar,'erro':erro,
        'categorias':[{'objeto':c,'afinidade':request.POST.get('cat_'+str(c.pk),afinidades.get(c.pk,'sem')),
                      'salva':afinidades.get(c.pk,'sem')} for c in categorias],
        'opcoes':opcoes,'versao':request.POST.get('versao') if erro else servico.versao(cfg),
        'total_efetivo':total_efetivo,'total_excecoes':len(excecoes),'linhas':linhas,'pagina':pagina,'q':busca,'mostrar':modo,
        'resumo_afinidades':resumo,'categorias_catalogo':categorias,'categoria_filtro':categoria_filtro,
        'afinidade_filtro':afinidade_filtro,'paginacao_parametros':urlencode(params),
        'abrir_categorias':bool(erro and request.POST.get('operacao')=='categorias'),
        'retorno_produtos':request.GET.get('retorno')=='produtos' and not erro,
        'total_desvinculados':sum(a=='excluir' for a,_ in excecoes.values()),
        'url_desvinculados':'?'+urlencode({**params,'mostrar':'desvinculados'})+'#produtosSegmento',
        'total_especificos':len(incluidos),'especificos_ativos':sum(g['total'] for g in grupos if g['origem_associacao']=='especifico'),
        'modo_especificos':modo in ('especificos','buscar_especificos'),
        'vinculos_salvos':request.GET.get('vinculos_salvos','') if not erro else '',
        'versao_vinculos':request.GET.get('versao_vinculos','') if not erro else '',
        'vinculos_confirmados':bool(not erro and re.fullmatch(r'[a-f0-9]{32}',request.GET.get('vinculos_salvos',''))
                                   and request.GET.get('versao_vinculos')==servico.versao(cfg)),
        'url_especificos':'?'+urlencode({'segmento':segmento.pk,'mostrar':'especificos'})+'#produtosSegmento',
    }
    foto_grupo = fotos_revisao.get((int(categoria_filtro),familia_filtro)) if categoria_filtro else None
    contexto.update(revisoes_disponiveis=revisoes.disponivel(),
        revisao_assinatura=servico.versao(foto_grupo) if foto_grupo else '',
        grupo_revisado=estados_revisao.get((int(categoria_filtro),familia_filtro),False) if categoria_filtro else False)
    if request.method=='GET' and request.GET.get('fragmento')=='1':
        contexto['url_acao']=request.path+'?'+urlencode(params)
        return render(request,'estoque/associacoes_produtos_grupo.html',contexto)
    # Contagens agrupadas: não carregar o catálogo em HTML nem consultar por família.
    def url_grupo(**filtros):
        return request.path+'?'+urlencode({'segmento':segmento.pk,'mostrar':'catalogo','fragmento':'1','navegacao':'grupos',**filtros})
    agrupadas=[]
    for c in sorted(categorias,key=lambda c:({'principal':0,'complementar':1,'individual':2,'sem':3}[afinidades.get(c.pk,'sem')],c.nome.casefold(),c.pk)):
        grupos_cat=[g for g in grupos if g['categoria']==c.nome]
        totais=[g for g in catalogo if g['categoria']==c.nome]
        afin=afinidades.get(c.pk,'sem')
        familias_cat=[]
        if familias.por_categoria(c.nome):
            for chave,(nome,_) in sorted(familias.por_categoria(c.nome).items(),key=lambda item:item[1][0].casefold()):
                total=sum(g['total'] for g in totais if g['familia']==chave)
                if total:
                    familias_cat.append({'chave':chave,'nome':nome,'total':total,
                        'vinculados':sum(g['total'] for g in grupos_cat if g['familia']==chave),
                        'url':url_grupo(categoria=c.pk,familia=chave)})
            revisar=sum(g['total'] for g in totais if g['familia']=='revisar')
            if revisar:
                familias_cat.append({'chave':'revisar','nome':'Família a revisar','total':revisar,
                    'vinculados':sum(g['total'] for g in grupos_cat if g['familia']=='revisar'),
                    'url':url_grupo(categoria=c.pk,familia='revisar')})
        agrupadas.append({'categoria':c,'afinidade':afin,'rotulo':rotulos[afin],
            'total':sum(g['total'] for g in totais),'vinculados':sum(g['total'] for g in grupos_cat),
            'familias':familias_cat,'url':url_grupo(categoria=c.pk)})
        agrupadas[-1]['revisado'] = estados_revisao.get((c.pk,''),False)
        agrupadas[-1]['familias_revisadas'] = bool(familias_cat) and all(estados_revisao.get((c.pk,f['chave']),False) for f in familias_cat)
        agrupadas[-1]['assinatura_revisao'] = servico.versao(fotos_revisao[(c.pk,'')])
        for familia in familias_cat:
            familia['revisado'] = estados_revisao.get((c.pk,familia['chave']),False)
            familia['assinatura_revisao'] = servico.versao(fotos_revisao[(c.pk,familia['chave'])])
        agrupadas[-1]['familias_revisadas_qtd'] = sum(f['revisado'] for f in familias_cat)
        agrupadas[-1]['familias_pendentes_qtd'] = len(familias_cat)-agrupadas[-1]['familias_revisadas_qtd']
    contexto.update(grupos_categorias=agrupadas,
        usar_grupos=True,
        url_grupo_especificos=url_grupo(mostrar='especificos'),url_grupo_busca=url_grupo(mostrar='buscar_especificos'),
        url_grupo_desvinculados=url_grupo(mostrar='desvinculados'))
    ordem={g['categoria'].pk:i for i,g in enumerate(agrupadas)}
    contexto['categorias'].sort(key=lambda item:ordem[item['objeto'].pk])
    return render(request,'estoque/associacoes_comerciais.html',contexto)

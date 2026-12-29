from itertools import batched
from django.core.paginator import Paginator
from django.db.models import Prefetch
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal as D

from django import forms
from django.shortcuts import render
from django.utils import timezone, translation

from .models import EventoVenda, AcaoComercial, Atendimento, Venda, Produto, ItemVendaRemovido
from .services.relatorios_produtos_indicadores import validar_custos
from .efetividade import calcular, consolidar, agrupar, FERRAMENTAS, ESP, valida, percentual
from .services import saldos_pedido as saldos
from .views_relatorios import somente_administrador


class Filtro(forms.Form):
    inicio = forms.DateField(label='Início', widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    fim = forms.DateField(widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    vendedor = forms.CharField(required=False,widget=forms.TextInput(attrs={'list':'equipe'}))
    cliente = forms.CharField(required=False,widget=forms.TextInput(attrs={'list':'nomes'}))
    atendimento = forms.CharField(required=False,widget=forms.TextInput(attrs={'placeholder':'Pedido ou venda nº'}))
    produto = forms.CharField(required=False,widget=forms.TextInput(attrs={'list':'produtos'}))
    classe = forms.CharField(required=False,widget=forms.TextInput(attrs={'list':'classes'}))
    origem = forms.ChoiceField(required=False,choices=[('','Todas')]+[(k,k) for k in (*FERRAMENTAS,ESP)])
    ambiente=forms.ChoiceField(required=False, choices=[('','Todos'),('web','Online'),('rua','Modo Rua')])
    canal = forms.CharField(required=False,widget=forms.TextInput(attrs={'list':'canais'}))

    def clean_atendimento(self):
        valor=self.cleaned_data['atendimento'].strip('# ')
        if not valor or (valor.isdecimal() and len(valor)<19):
            return valor
        try:
            return forms.UUIDField().clean(valor)
        except forms.ValidationError:
            raise forms.ValidationError('Informe o número do pedido ou da venda.')


def linhas_pedido(a, eventos):
    atuais = {i.pk:i for i in a.pedido.linhas_relatorio}
    fechados = defaultdict(D)
    motivos = {}
    revisao = a.pedido.status=='cancelado'
    # Uma correção só de cabeçalho conserva todas as linhas originais.
    # Se houve movimentação de saldo, manter a revisão conservadora.
    if any(e['acao']=='Editar' for e in eventos):
        def assinatura(linhas):
            return Counter(tuple(i.get(k) for k in ('id','produto','unidade','quantidade','preco'))
                           for i in linhas)
        original = assinatura(a.linhas)
        revisao = (revisao or assinatura(saldos.fotografia(atuais.values())) != original or
                   any(e['acao'] != 'Editar' or assinatura(e.get('antes', [])) != original
                       for e in eventos))
    faturadas = {}
    for e in eventos:
        if e['acao']=='Encerrar':
            for i in e['encerrados']:
                motivos[i['id']]=e['motivo']
                if e.get('perda_comercial'):
                    fechados[i['id']]+=D(i['quantidade'])
        if e['acao']=='Faturamento':
            faturadas={i['id']:D(e['referencia'][str(i['id'])])-D(str(q))
                       for i,q in zip(e['antes'],e['pendente'])}
    for i in a.linhas:
        pk=i['id']
        atual=atuais.get(pk)
        solicitada=D(i['quantidade'])
        faturada=faturadas.get(pk,D(0))
        perdida=fechados[pk]
        pendente=atual.quantidade if atual and a.pedido.status in saldos.ATIVOS else D(0)
        duvida=(revisao or not atual or atual.produto_id!=i['produto'] or atual.unidade!=i['unidade']
                or solicitada!=faturada+pendente+perdida)
        yield dict(i,solicitada=solicitada,faturada=None if duvida else faturada,
                   pendente=pendente,perdida=None if duvida else perdida,revisao=duvida,
                   motivo=motivos.get(pk,''))


def resumo(f):
    qs=Atendimento.objects.filter(inicio__gte=timezone.make_aware(
        timezone.datetime.combine(f['inicio'],timezone.datetime.min.time()),saldos.BELEM),
        inicio__lt=timezone.make_aware(timezone.datetime.combine(f['fim']+timedelta(days=1),
        timezone.datetime.min.time()),saldos.BELEM))
    for campo,chave in [('vendedor','responsavel__iexact'),('cliente','cliente__nome__icontains'),
                        ('canal','canal__icontains')]:
        if f.get(campo):
            qs=qs.filter(**{chave:f[campo]})
    if f.get('ambiente'):
        qs=qs.filter(rua=f['ambiente']=='rua')
    if f.get('atendimento') and not str(f['atendimento']).isdecimal():
        qs=qs.filter(pk=f['atendimento'])
    for key,field in [('pessoa','responsavel'),('conta','cliente_id'),('visita','pk')]:
        if f.get(key):
            qs=qs.filter(**{field:f[key]})
    if f.get('painel'):
        from .piloto_painel import painel
        def pedidos():
            linhas = qs.filter(pedido_id__isnull=False).select_related('cliente','pedido').prefetch_related(
                Prefetch('acoes',queryset=AcaoComercial.objects.exclude(
                    dados__tipo__in=['Lista','Classe']).only('atendimento_id','produto_id','dados'),
                    to_attr='eventos_relatorio'),
                Prefetch('pedido__itens',to_attr='linhas_relatorio'))
            for lote in batched(linhas.iterator(chunk_size=800),800):
                for a in projetar(lote,f,None):
                    a.nome=a.cliente.nome
                    yield a
        return painel(qs,pedidos())
    qs=qs.select_related('cliente','pedido','venda').prefetch_related(
        Prefetch('acoes',to_attr='eventos_relatorio'),
        Prefetch('pedido__itens',to_attr='linhas_relatorio'),
        Prefetch('venda__itens',to_attr='linhas_relatorio')).order_by('-inicio','pk')
    if f.get('compacto'):
        qs=qs.only('pk','inicio','fim','responsavel','resultado','motivo','retorno','canal','rua','linhas',
                   'cliente__nome','pedido__status','venda__total','venda__cliente_id','venda__tipo_pagamento',
                   'venda__cancelada','venda__data_venda')
    cont=Counter()
    clientes=set()
    compradores=set()
    registros=[]
    recusas=Counter()
    total=None
    procura=defaultdict(set)
    classes=defaultdict(Counter)
    perdas=[]
    for lote in batched(qs.iterator(chunk_size=800),800):
        for a in projetar(lote,f,classes):
            registros.append(a)
            cont[a.resultado]+=1
            if not valida(a):
                if f.get('compacto'):
                    compactar(a)
                continue
            clientes.add(a.cliente_id)
            cont['abastecidos']+=a.motivo=='Cliente abastecido'
            cont['fechados']+=a.motivo=='Estabelecimento fechado'
            if a.valores['faturado']>0:
                compradores.add(a.cliente_id)
            for l in a.demandas:
                procura[l['nome'],l.get('unidade')].add(a.cliente_id)
                if l.get('tipo') or l['perdida'] or l.get('pendente') or l.get('revisao'):
                    perdas.append((a,l))
                if l['perdida'] and l.get('preco'):
                    total=(total or D(0))+l['perdida']*D(l['preco'])
            recusas.update(a.recusas)
            for ev in a.ofertas.values():
                cont[ev['tipo']]+=1
                if ev['tipo'] in ('Recusou','Ofereci','Aceitou','Retirado'):
                    cont['ofertas']+=1
            cont['vendidos']+=a.valores['vinculados']
            if f.get('compacto'):
                compactar(a)
    return consolidado(registros,cont,clientes,compradores,total,recusas,procura,classes,perdas,f)


def compactar(a):
    a.nome=a.cliente.nome
    a._prefetched_objects_cache.clear()
    a._state.fields_cache.clear()
    a.eventos_relatorio=a.iniciais=a.linhas=a.detalhes=a.movimentos=a.ajustes=a.notas=a.ofertas=a.demandas=a.recusas=a.parcelas=a.documentos=()


def projetar(visitas,f,classes):
    logs=defaultdict(list)
    notas=defaultdict(set)
    for pk,quando,texto in saldos.registros([a.pedido_id for a in visitas if a.pedido_id]).order_by('id'):
        e=saldos.dados_log(texto)
        logs[int(pk)].append(e)
        if e.get('venda'):
            notas[int(pk)].add(e['venda'])
    docs=Venda.objects.prefetch_related(Prefetch('itens',to_attr='linhas_relatorio')).in_bulk(set().union(*notas.values()))
    ids={i['produto'] for a in visitas for i in a.linhas if i['produto']}
    notas_ativas={}
    for a in visitas:
        for ac in a.eventos_relatorio:
            if ac.produto_id:
                ids.add(ac.produto_id)
            if ac.dados['tipo']=='Lista':
                ids.update(ac.dados['elegiveis'])
            if not f.get('painel') and ac.dados['tipo']=='Consulta':
                ids.update(i['produto'] for i in ac.dados.get('base',[]))
        for v in ([a.venda] if a.venda_id else [docs[k] for k in notas[a.pedido_id] if k in docs]):
            if not v.cancelada:
                notas_ativas[v.pk]=v
            ids.update(i.produto_id for i in v.linhas_relatorio if i.produto_id)
    itens_ativos=[(v,i) for v in notas_ativas.values() for i in v.linhas_relatorio]
    if itens_ativos:
        dados=[dict(vars(i),pk=i.pk,venda__data_venda=v.data_venda,
                    unidade_comercial=i.unidade.strip().upper()) for v,i in itens_ativos]
        custos=validar_custos(dados)
        for _,item in itens_ativos:
            item.custo_validado=custos[item.pk]['custo']
    remocoes=defaultdict(list)
    if f.get('visita') or not (f.get('compacto') or f.get('painel')):
        for venda_id,produto,status in ItemVendaRemovido.objects.filter(venda_id__in=notas_ativas).values_list(
                'venda_id','produto_nome_snapshot','status'):
            remocoes[venda_id].append((produto,status))
    produtos=Produto.objects.only('pk','nome','categoria').in_bulk(ids)
    def corresponde(p):
        return p and f.get('produto','').casefold() in p.nome.casefold() and f.get('classe','').casefold() in (p.categoria or '').casefold()
    for a in visitas:
        ref=str(f.get('atendimento'))
        if ref.isdecimal() and int(ref) not in (a.venda_id,a.pedido_id,*notas[a.pedido_id]):
            continue
        a.hora=a.inicio.astimezone(saldos.BELEM)
        a.notas=[docs[k] for k in sorted(notas[a.pedido_id]) if k in docs]
        a.ajustes=[(v.pk,nome,status) for v in (a.notas or ([a.venda] if a.venda_id else []))
                   for nome,status in remocoes[v.pk]]
        if f.get('visita'):
            a.operador_visita=next((x.dados['vendedor'] for x in a.eventos_relatorio
                if x.dados['tipo']=='Adesão'), None)
            notas_visita=[a.venda_id] if a.venda_id else [v.pk for v in a.notas]
            a.autoria=EventoVenda.objects.filter(venda_id__in=notas_visita,tipo_evento__in=(
                'venda_gravada','item_adicionado_na_nota','item_removido_da_nota',
                'quantidade_item_alterada','cabecalho_nota_alterado')).exclude(usuario='').order_by(
                'criado_em','pk').values_list('venda_id','tipo_evento','usuario','criado_em')
            a.conferencias=[(e['venda'],e.get('usuario')) for e in logs[a.pedido_id] if e.get('acao')=='Faturamento' and e.get('venda')]
        a.demandas=[]
        saldos_atuais=list(linhas_pedido(a,logs[a.pedido_id])) if a.pedido_id else []
        if f.get('painel'):
            from .piloto_painel import calcular_painel
            calcular_painel(a,((ac.produto_id,ac.dados) for ac in a.eventos_relatorio),
                            produtos,logs[a.pedido_id],saldos_atuais)
            yield a
            continue
        calcular(a,logs[a.pedido_id],saldos_atuais,produtos,corresponde,f)
        if f.get('adesao'):
            from .adesao import projetar_adesao
            a.adesao = projetar_adesao(a, f.get('origem'))
        consultas=[]
        a.movimentos=[]
        for ac in a.eventos_relatorio:
            e=ac.dados
            if ac.produto_id in produtos:
                ac.produto=produtos[ac.produto_id]
            tipo=e['tipo']
            if f.get('origem') and e.get('origem')!=f['origem']:
                continue
            if (f.get('produto') or f.get('classe')) and not corresponde(produtos.get(ac.produto_id)):
                continue
            if tipo in ('Consulta','Classe'):
                consultas.append(e)
            if ac.produto_id:
                a.movimentos.append(ac)
                if tipo in ('Procura','Perda confirmada','Substituição','Substituição recusada') and not ac.linha_vinculada:
                    q=D(e['qtd']) if e.get('qtd') else None
                    a.demandas.append(dict(nome=ac.produto.nome,produto=ac.produto_id,
                        solicitada=q,perdida=q if tipo=='Perda confirmada' else None,
                        unidade=e.get('unidade'),preco=e.get('preco'),motivo=e['motivo'],tipo=tipo))
        if a.pedido_id and not f.get('origem'):
            for linha in saldos_atuais:
                prod=produtos.get(linha['produto'])
                if corresponde(prod):
                    a.demandas.append(dict(linha,nome=prod.nome))
        if any(f.get(k) for k in ('produto','classe','origem')) and not (a.demandas or a.movimentos or consultas or a.detalhes or any(r["elegiveis"] for r in a.ferramentas)):
            continue
        if not valida(a):
            yield a
            continue
        for l in a.detalhes:
            grupo=classes[l['classe'] or 'Sem classe']
            grupo['valor']+=l['valor']
            grupo['associado']+=l['associada']
        for pk,ev in a.ofertas.items():
            classes[produtos[pk].categoria or 'Sem classe'][ev['tipo']]+=1
        yield a


def consolidado(registros,cont,clientes,compradores,total,recusas,procura,classes,perdas,f):
    geral=consolidar(registros)
    ativos=[a for a in registros if valida(a) or a.valores['notas']]
    outros=[a for a in registros if not a.fim or a.resultado=='Cancelado']
    grupos=defaultdict(Counter)
    for a in ativos:
        if valida(a):
            for chave,metricas in a.grupos.items():
                grupos[chave].update(metricas)
    for m in grupos.values():
        m['aceitacao']=percentual(m['aceitos'],m['trabalhados'])
    indicadores={'Clientes atendidos':len(clientes),'Com venda ativa':len(compradores),
        'Sem compra declarada':cont['Sem compra'],'Abastecidos':cont['abastecidos'],
        'Fechados':cont['fechados'],'Sem contato':cont['Sem contato'],'Em andamento':cont['Em andamento'],
        'Ofertas únicas':cont['ofertas'],'Aceitas':cont['Aceitou'],'Recusas':cont['Recusou'],
        'Pulados':cont['Pulei'],'Vendidos com vínculo':cont['vendidos'],'Aceitação':geral['aceitacao'],
        'Conversão identificada':geral['conversao']}
    periodo=f.get('periodo')
    return dict(registros=registros,outros=outros,grupos_classe=sorted(grupos.items()),classes=sorted(classes.items()),perdas=perdas,indicadores=indicadores,total=total,geral=geral,
                vendedores=agrupar(ativos,lambda a:a.responsavel),
                semanas=agrupar(ativos,lambda a:a.hora.strftime('%G · S%V')),
                meses=agrupar(ativos,lambda a:a.hora.strftime('%Y-%m')) if periodo in (None,'meses') else [],
                recusas=recusas.most_common(),
                procura=[(n,u,len(cs)) for (n,u),cs in procura.items()])


@somente_administrador
def consulta(request):
    hoje=saldos.hoje()
    dados=request.GET.copy()
    dados.setdefault('inicio',(hoje-timedelta(days=119)).isoformat())
    dados.setdefault('fim',hoje.isoformat())
    form=Filtro(dados)
    ctx={}
    if form.is_valid():
        if form.cleaned_data['fim']<form.cleaned_data['inicio'] or form.cleaned_data['fim'].year==9999:
            form.add_error('fim','Confira o período.')
        else:
            from django.http import Http404
            from django.core.exceptions import ValidationError
            pessoa=dados.get('pessoa')
            conta=dados.get('conta')
            visita=dados.get('visita')
            if conta and (not conta.isdecimal() or len(conta)>18):
                raise Http404
            try:
                if visita:
                    visita=forms.UUIDField().clean(visita)
            except ValidationError:
                raise Http404
            painel=not (pessoa or conta or visita or dados.get('detalhe') or
                        any(k.startswith('pag_') for k in dados) or
                        any(form.cleaned_data.get(k) for k in ('atendimento','produto','classe','origem')))
            ctx=resumo(dict(form.cleaned_data,pessoa=pessoa,conta=conta,visita=visita,
                            compacto=not visita,painel=painel,adesao=dados.get('detalhe')=='adesao',periodo=dados.get('periodo','')))
            registros=[] if painel else ctx['registros']
            if dados.get('detalhe')=='adesao':
                from .adesao import consolidar_adesao
                ctx['adesao']=consolidar_adesao(registros,dados.get('operador',''),dados.get('periodo')=='meses')
            if pessoa and not conta and not visita:
                grupos=defaultdict(list)
                for a in registros:
                    if valida(a) or a.valores['notas']:
                        grupos[a.nome,a.cliente_id].append(a)
                clientes=[(nome,pk,grupo[0].hora,consolidar(grupo)) for (nome,pk),grupo in sorted(grupos.items())]
                ctx['clientes']=Paginator(clientes,20).get_page(dados.get('pagina'))
            if conta:
                ctx['visitas']=Paginator([a for a in registros if valida(a) or a.valores['notas']],15).get_page(dados.get('pg'))
            ctx.update(pessoa=pessoa,conta=conta,visita=visita,primeiro=registros[0] if registros else None,
                       sem=[a for a in registros if a.resultado in ('Sem compra','Sem contato')],
                       ativos=sum(bool(form.cleaned_data[k]) for k in list(form.fields)[3:]))
            mes=hoje.replace(day=1)
            ontem=hoje-timedelta(days=1)
            anterior=mes-timedelta(days=1)
            ctx['periodos']=[('Hoje',hoje,hoje),('Ontem',ontem,ontem),
                ('Esta semana',hoje-timedelta(days=hoje.weekday()),hoje),('Este mês',mes,hoje),
                ('Mês anterior',anterior.replace(day=1),anterior)]
            ctx['intervalo'] = (form.cleaned_data['inicio'],form.cleaned_data['fim'])
            ctx['atalho'] = next((nome for nome,de,ate in ctx['periodos'] if (de,ate)==ctx['intervalo']), '')
            if not painel:
                for key in ('sem','perdas','recusas','procura','outros'):
                    ctx[key]=Paginator(ctx[key],20).get_page(dados.get('pag_'+key))
    ctx['frequencias']=(('semanas','Semanal'),('meses','Mensal'))
    ctx['request']=request
    if ctx.get('painel'):
        with translation.override('pt-br'):
            return render(request,'estoque/relatorios/piloto.html',dict(form=form,corte=timezone.now(),**ctx))
    registros=ctx.get('registros',[])
    ctx['equipe']=sorted({a.responsavel for a in registros})
    ctx['canais']=sorted({a.canal for a in registros})
    ctx['nomes']=sorted({a.nome for a in registros if hasattr(a,'nome')})[:100]
    ctx['produtos']=sorted({n for n,_ in ctx.get('recusas',[])}|{n for n,_,_ in ctx.get('procura',[])})
    with translation.override('pt-br'):
        return render(request,'estoque/relatorios/piloto.html',dict(form=form,corte=timezone.now(),**ctx))

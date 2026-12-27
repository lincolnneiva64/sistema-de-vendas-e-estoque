"""Listas e referências comerciais privadas da carga."""
from datetime import timedelta
from decimal import Decimal
from collections import defaultdict
from django.db.models import F, Prefetch, prefetch_related_objects
from django.urls import reverse

from estoque import models as m, views as v
from estoque.services import reposicao_fornecedor as reposicao
from .rua_listas import versao, unidade, selo

from estoque.models import ItemListaCompraFornecedor, ListaCompraFornecedor as Lista
from estoque.services.compras_origem_consulta import anotar_compras_listas_desktop
from estoque.views import _ultimas_compras_produtos_para_lista_fornecedor


def periodo(lista):
    return f'{lista.data_inicio_periodo}/{lista.data_fim_periodo}'


def catalogo(produtos, listas, historicos, hoje):
    fornecedores = {}
    dias = {7, 14, 15, 21, 28, 30, 60, 90}
    for f in m.Fornecedor.objects.filter(ativo=True).order_by('nome', 'pk'):
        ciclo = int(v._ciclo_fornecedor_sugestao_compra(f) or 0)
        if 0 < ciclo <= 366:
            dias.add(ciclo)
        fornecedores[f.pk] = dict(nome=f.nome, ciclo=ciclo, produtos=[])
    for fid, pid in m.ProdutoFornecedor.objects.filter(
            ativo=True, fornecedor_id__in=fornecedores, produto_id__in=produtos).values_list('fornecedor_id','produto_id'):
        fornecedores[fid]['produtos'].append(pid)
    periodos = {f'{hoje-timedelta(days=n-1)}/{hoje}': n for n in sorted(dias)}
    intervalos = {(hoje-timedelta(days=n-1), hoje) for n in dias}
    intervalos.update((l.data_inicio_periodo, l.data_fim_periodo) for l in listas)
    vendas = {f'{i}/{f}': defaultdict(Decimal) for i,f in sorted(intervalos)}
    itens = m.ItemVenda.objects.filter(produto_id__in=produtos, venda__cancelada=False,
        venda__data_venda__range=(min(i for i,f in intervalos),max(f for i,f in intervalos))
    ).annotate(dia=F('venda__data_venda')).only('produto_id','quantidade','unidade').order_by()
    por_dia = {}
    for item in itens.iterator():
        if item.dia not in por_dia:
            por_dia[item.dia] = [vendas[f'{i}/{f}'] for i,f in intervalos if i <= item.dia <= f]
        qtd = v._quantidade_vendida_base(item, produtos[item.produto_id])
        for totais in por_dia[item.dia]:
            totais[item.produto_id] += qtd
    pedidos = v._quantidades_pedidos_abertos_por_produto_em_unidade_base(
        list(produtos), [m.Pedido.STATUS_ABERTO, m.Pedido.STATUS_PARCIAL], produtos=produtos)
    atividades = reposicao.atividades_comerciais(produtos, hoje=hoje)
    catalogo = {}
    for pk,p in produtos.items():
        abertos = pedidos.get(pk,0)
        faixa = reposicao.classificar_reposicao(p, atividades.get(pk,{}), abertos, hoje=hoje)
        analise = {}
        for chave,totais in vendas.items():
            qtd = totais.get(pk,Decimal(0)).quantize(Decimal('.001'))
            incluir,sug = reposicao.quantidade_reposicao(p.quantidade,p.estoque_minimo,qtd,abertos)
            analise[chave] = [qtd,sug if incluir else 0]
        catalogo[pk] = dict(nome=p.nome, estoque=p.quantidade, minimo=p.estoque_minimo, pedidos=abertos,
            preco=p.preco_compra, fator=p.fator_conversao, unidade=p.unidade_compra or p.unidade_venda_1, assinatura=unidade(p),
            auto=faixa['faixa_reposicao']=='automatica', analise=analise, historico=historicos[pk])
    bases = {}
    for lista in listas:
        coleta = (lista.coleta_mobile or {}).get('itens',{})
        linhas = []
        for i in lista.itens_rua:
            prod = catalogo.get(i.produto_id)
            if prod:
                i.pedidos_atuais = prod['pedidos']
                i.vendas_atuais = prod['analise'][periodo(lista)][0]
            linhas.append(dict(id=i.pk, produto=i.produto_id, nome=i.produto.nome if i.produto else 'Produto indisponível',
                qtd=i.quantidade_final, preco=i.preco_compra, unidade=i.unidade, sugestao=i.quantidade_sugerida,
                estado=coleta.get(str(i.produto_id),'pendente'), estoque_original=i.estoque_atual))
        if lista.status in (Lista.STATUS_ABERTA, Lista.STATUS_ENVIADA):
            bases[lista.pk] = dict(id=lista.pk, fornecedor=lista.fornecedor_id, periodo=periodo(lista),
                legada=lista.coleta_mobile is None, dia=lista.data_lista, chegada=lista.data_chegada_prevista,
                original=lista.total_sugerido_original, versao=versao(lista,lista.itens_rua), itens=linhas)
    return dict(fornecedores=fornecedores,produtos=catalogo,periodos=periodos,bases=bases,hoje=hoje)


def preparar_compras(user, produtos, render, data, hoje):
    # As três views de consulta não estão na lista de exceções de sistema.acesso.
    if not (user.is_active and user.is_superuser):
        return False

    candidatas = Lista.objects.filter(
        status__in=(Lista.STATUS_ABERTA, Lista.STATUS_ENVIADA, Lista.STATUS_FINALIZADA)
    ).select_related('fornecedor').order_by('-data_lista', '-pk')
    listas = [lista for lista in anotar_compras_listas_desktop(candidatas) if not lista.compra_gerada]
    # Finalizadas sem compra podem ser reabertas online. Exibir por último, com o estado original.
    listas.sort(key=lambda lista: lista.status == Lista.STATUS_FINALIZADA)

    # Manter inclusive linhas antigas sem produto ou fora do catálogo ativo.
    prefetch_related_objects(listas, Prefetch(
        'itens', queryset=ItemListaCompraFornecedor.objects.select_related('produto'),
        to_attr='itens_rua',
    ))
    ids = set(produtos)
    ids.update(i.produto_id for lista in listas for i in lista.itens_rua if i.produto_id)
    historicos = _ultimas_compras_produtos_para_lista_fornecedor(ids, limitar_no_banco=True)
    for produto in produtos.values():
        produto.compras_rua = historicos[produto.pk]

    data['listas_rua'] = catalogo(produtos, listas, historicos, hoje)
    data['listas_rua']['selo'] = selo(user.pk, data['environment_id'],data['device_id'],data['carga_id'])
    render(reverse('estoque:sugestao_compra_fornecedor'), 'estoque/compras_sugestao_fornecedor.html')
    render(reverse('estoque:compras_listas_fornecedor'), 'estoque/compras_listas_fornecedor.html',
           listas_mobile=listas, listas_desktop=listas)
    for lista in listas:
        for item in lista.itens_rua:
            item.historico_ultimas_compras = historicos.get(item.produto_id, [])
        render(reverse('estoque:compras_lista_fornecedor_ver', args=[lista.pk]),
               'estoque/compras_lista_fornecedor_ver.html', lista=lista, itens_lista=lista.itens_rua)
    return True

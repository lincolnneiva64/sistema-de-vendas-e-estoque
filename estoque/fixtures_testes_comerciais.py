"""Fixtures internas dos testes de integração comercial."""
from datetime import timedelta
from uuid import uuid4

from django.db import connection, transaction
from django.utils import timezone

from estoque import models as m
from estoque.piloto import registrar
from estoque.efetividade import FERRAMENTAS
from estoque.services.saldos_pedido import hoje


def acao(tipo,**dados):
    return dict(id=str(uuid4()),versao=2,tipo=tipo,**dados)


def exemplo(usuario,cliente,produtos,dias=0,*,pedido=False,extras=3,rua=False):
    momento=timezone.now()-timedelta(days=dias)
    dia=hoje()-timedelta(days=dias)
    valores=[120,35,25,20][:extras+1]
    total=sum(valores)
    if pedido:
        doc=m.Pedido.objects.create(cliente=cliente,data_pedido=dia,total=total,operador=usuario.username)
    else:
        doc=m.Venda.objects.create(cliente=cliente,data_venda=dia,tipo_pagamento='Pix',total=total,operador=usuario.username)
    eventos=[acao('Início')]
    for idx,valor in enumerate(valores):
        p=produtos[idx]
        dados=dict(produto=p,quantidade=1,unidade='UN',preco_unitario=valor,valor_total=valor)
        if pedido:
            m.ItemPedido.objects.create(pedido=doc,**dados)
        else:
            m.ItemVenda.objects.create(venda=doc,custo_total_snapshot=p.preco_compra,
                custo_unitario_snapshot=p.preco_compra,custo_origem_snapshot='preco_compra_atual',custo_unidade_snapshot='UN',**dados)
        if idx:
            origem=FERRAMENTAS[idx-1]
            eventos.append(acao('Consulta',origem=origem,**(dict(base=[dict(produto=produtos[0].pk,qtd='1',unidade='UN',preco='120')]) if idx==1 else {})))
            grupo=[p,*produtos[4*idx:4*idx+4]]
            eventos.append(acao('Lista',origem=origem,elegiveis=[x.pk for x in grupo],jaIncluidos=[produtos[0].pk]))
            eventos.append(acao('Classe',origem=origem,classe=p.categoria or 'Sem classe'))
            eventos.append(acao('Aceitou',origem=origem,produto=p.pk,qtd='1',preco=str(valor),unidade='UN'))
            if len(grupo)>1:
                eventos.append(acao('Recusou',origem=origem,produto=grupo[-1].pk,unidade='UN'))
    a=registrar(usuario,dict(versao=2,id=str(uuid4()),usuario=usuario.pk,cliente=cliente.pk,
        inicio=momento.isoformat(),canal='Presencial' if rua else 'Balcão',acoes=eventos),documento=doc,rua=rua)
    m.Atendimento.objects.filter(pk=a.pk).update(fim=momento)
    return a


@transaction.atomic
def popular(ireno,usuarios):
    if (connection.settings_dict['HOST']!='127.0.0.1' or connection.settings_dict['USER']!='inventario_fixture'
            or connection.settings_dict['NAME']!='inventario_confiabilidade'):
        raise RuntimeError('Base de avaliação não confirmada')
    segmento=m.SegmentoComercial.objects.create(nome='Mercado piloto')
    classes={'Mercearia':['Arroz','Feijão','Açúcar','Café','Farinha','Leite','Sal','Macarrão'],
             'Bebidas':['Suco','Água','Refrigerante','Chá'],
             'Limpeza':['Sabão','Detergente','Desinfetante','Amaciante'],
             'Descartáveis':['Copo','Tampa','Prato','Pote'],
             'Biscoitos':['Rosquinha','Biscoito','Sequilho','Wafer'],
             'Temperos':['Cominho','Pimenta','Colorau','Orégano']}
    produtos=[]
    for nome,nomes in classes.items():
        categoria,_=m.Categoria.objects.get_or_create(nome=nome)
        m.AssociacaoCategoriaSegmento.objects.create(segmento=segmento,categoria=categoria,afinidade='principal')
        for i in range(40):
            produto=nomes[i%len(nomes)]
            if i>=len(nomes):
                produto+=f' · pacote {1+i//len(nomes)}'
            preco=5+i%12
            produtos.append(m.Produto(nome=produto,categoria=nome,quantidade=500,unidade_compra='UN',
                unidade_venda_1='UN',preco_venda=preco,preco_venda_1=preco,preco_vista=preco,
                preco_prazo=preco+1,preco_compra=3))
    m.Produto.objects.bulk_create(produtos)
    m.ProdutoDestaque.objects.bulk_create([m.ProdutoDestaque(produto=p,ordem=i) for i,p in enumerate(produtos[24:32])])
    clientes=[ireno]
    for nome in ('Mercado Piloto','Cantina Horizonte','Mercearia da Praça','Empório Vila Nova','Lanchonete Central','Exemplo 120 a 200'):
        clientes.append(m.Cliente.objects.create(nome=nome,vende_a_prazo=True))
    for cliente in clientes:
        cliente.segmentos_comerciais.add(segmento)
    for cliente in clientes[:2]:
        nota=m.Venda.objects.create(cliente=cliente,data_venda=hoje()-timedelta(days=1),tipo_pagamento='Pix',
                                     total=sum(p.preco_vista for p in produtos[:20]),operador='Lincoln')
        m.ItemVenda.objects.bulk_create([m.ItemVenda(venda=nota,produto=p,quantidade=1,
            unidade='UN',preco_unitario=p.preco_vista,valor_total=p.preco_vista) for p in produtos[:20]])
    for i in range(36):
        exemplo(usuarios[i%2],clientes[2+i%4],produtos,2+i*3,extras=(i//3)%4,rua=i%3==0)
    from estoque.services.vendas import criar_ou_atualizar_venda
    visita=exemplo(usuarios[0],clientes[-1],produtos,pedido=True)
    itens=[dict(produto_id=p.pk,produto_nome=p.nome,quantidade='1',unidade='UN',preco_unitario=str(preco))
           for p,preco in zip(produtos,(120,35,25,20))]
    criar_ou_atualizar_venda(usuario=usuarios[1],dados=dict(cliente_id=visita.cliente_id,
        data_venda=str(hoje()),tipo_pagamento='A prazo',data_vencimento=str(hoje()+timedelta(days=10)),
        operador=usuarios[1].username,pedido_id=visita.pedido_id,itens=itens))
    return produtos

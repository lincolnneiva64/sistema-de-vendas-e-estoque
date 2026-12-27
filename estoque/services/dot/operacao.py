import re

from django.db.models import F, Q, Sum
from inventario.models import MovimentoObservado
from locacoes.models import Locacao, ItemLocacao, PagamentoLocacao
from estoque import models as m
from estoque.services import saldos_pedido as sp
from .pacote import agregados


def estoque(p):
    p.detalhes('estoque_atual',m.Produto.objects.filter(ativo=True,excluido=False),
        'produto_id=id quantidade estoque_minimo preco_compra preco_vista preco_prazo unidade_venda_1 unidade_compra',
        'Saldo cadastrado na geração, na unidade principal. Preços atuais. Não é o saldo na data final do filtro.')
    mov = MovimentoObservado.objects.all()
    p.detalhes('movimentos_estoque',p.filtrar(mov,'registrado_em__date'),
        'movimento_id=id produto_id sequencia registrado_em antes depois origem',
        'Trilha do observador pela hora de gravação. Ordenar por produto e sequência. Ausência de eventos não prova saldo zero.')
    p.grupos('movimentos_estoque',mov,'registrado_em__date','produto_id origem',
        dict(variacao=Sum(F('depois')-F('antes'))),'Soma das diferenças observadas. Não é saldo final nem prova de disponibilidade diária.')
    p.detalhes('ajustes_estoque',p.filtrar(m.MovimentacaoEstoqueManual.objects.all(),'criado_em__date'),
        'ajuste_id=id produto_id criado_em tipo estoque_antes estoque_depois diferenca',
        'Conferências e ajustes manuais. Não somar novamente à trilha.')


def vinculos(p, pedidos):
    # Um pedido pode ter mais de uma nota e dois eventos para a mesma nota.
    ids = set(pedidos.values_list('pk',flat=True))
    eventos = m.EventoVenda.objects.filter(
        Q(tipo_evento='venda_gravada',descricao__startswith=sp.ORIGEM) |
        Q(tipo_evento='pedido_parcial',descricao__startswith=sp.PARCIAL)
    ).order_by('venda_id','pk').values_list('venda_id','descricao','venda__data_venda','venda__cancelada')
    ultimo = None
    for venda,texto,data,cancelada in agregados(eventos):
        for prefixo in (sp.ORIGEM,sp.PARCIAL):
            match = re.fullmatch(re.escape(prefixo)+r'(\d+)\.',texto.splitlines()[0].strip())
            if match:
                pedido = int(match[1])
                if pedido in ids and ultimo != (pedido,venda):
                    ultimo = pedido,venda
                    yield pedido,venda,data,cancelada


def pedidos(p):
    ativos = Q(status__in=sp.ATIVOS)
    base = m.Pedido.objects.all()
    recorte = p.filtrar(base,'data_pedido') | base.filter(ativos)
    p.detalhes('pedidos',recorte,'pedido_id=id cliente_id data_pedido data_prevista_entrega status total atualizado_em',
        'Por data do pedido, mais todos os ativos atuais. Total armazenado pode representar saldo ou valor original, conforme situação.')
    itens = m.ItemPedido.objects.filter(pedido__in=recorte)
    def linhas():
        for pk,pedido,cliente,produto,status,q,un,preco,total in agregados(itens.order_by('id').values_list(
                'id','pedido_id','pedido__cliente_id','produto_id','pedido__status','quantidade','unidade',
                'preco_unitario','valor_total')):
            aberto = status in sp.ATIVOS and q>0
            yield pk,pedido,cliente,produto,status,q,un,preco,total,q if aberto else 0,total if aberto else 0
    p.tabela('pedidos_itens','item_pedido_id pedido_id cliente_id produto_id status quantidade_registrada unidade preco_unitario valor_registrado quantidade_pendente valor_pendente',
        linhas(),'Pendência atual usa somente quantidades positivas de abertos e parciais. Frações antigas são preservadas. Quantidade original não é inferida.')
    p.tabela('pedidos_vendas','pedido_id venda_id data_venda cancelada',vinculos(p,recorte),
        'Vínculos explícitos dos eventos. Notas fora do intervalo podem aparecer aqui. Sem vínculo comprovado não se presume atendimento.')
    p.grupos('pedidos',base,'data_pedido','cliente_id status',{},'Contagem por mês de solicitação e situação atual.')
    p.grupos('demanda_pendente',m.ItemPedido.objects.filter(pedido__status__in=sp.ATIVOS,quantidade__gt=0),
         'pedido__data_pedido','cliente_id=pedido__cliente_id produto_id unidade',
         dict(quantidade=Sum('quantidade'),valor=Sum('valor_total')),
         'Saldo ainda ativo hoje, agrupado pelo mês do pedido. Não é fotografia do fechamento mensal.')
    encerrados = m.PendenciaPedidoEncerrada.objects.all()
    p.detalhes('demanda_encerrada',p.filtrar(encerrados,'criado_em__date'),
        'encerramento_id=id pedido_id item_pedido_id cliente_id=pedido__cliente_id produto_id criado_em quantidade unidade preco_unitario valor_total',
        'Saldo encerrado explicitamente sem atendimento, por data da decisão. Motivo livre omitido por privacidade.')
    p.grupos('demanda_encerrada',encerrados,'criado_em__date','cliente_id=pedido__cliente_id produto_id unidade',
        dict(quantidade=Sum('quantidade'),valor=Sum('valor_total')),'Encerramentos documentados por mês da decisão. Não inclui simples cancelamentos.')


def locacoes(p):
    base = Locacao.objects.exclude(status=Locacao.STATUS_CANCELADA)
    contratos = p.filtrar(base,'data_entrega')
    p.detalhes('locacoes',contratos,'locacao_id=id cliente_id data_entrega data_prevista_devolucao data_vencimento_saldo status total total_pago saldo_devedor status_financeiro',
        'Contratos não cancelados pela data de entrega. Saldos atuais. Avulsos sem cadastro ficam sem identificação.')
    p.detalhes('locacoes_itens',ItemLocacao.objects.filter(locacao__in=contratos),
        'item_locacao_id=id locacao_id tipo quantidade diarias preco_diaria_snapshot valor_total devolvida_boa quebrada perdida descartada',
        'Materiais dos contratos selecionados, com estado atual das devoluções.')
    p.grupos('locacoes',base,'data_entrega','cliente_id',dict(faturamento=Sum('total')),
        'Valor contratual por cliente e mês de entrega. Não equivale a pagamentos.')
    pagamentos = PagamentoLocacao.objects.filter(locacao__in=base)
    p.detalhes('locacoes_pagamentos',p.filtrar(pagamentos,'data_hora__date'),
        'pagamento_locacao_id=id locacao_id cliente_id=locacao__cliente_id data_hora forma_pagamento valor movimento_id=movimento_financeiro_id',
        'Por data do pagamento, inclusive de contratos de outros períodos. Não somar ao caixa.')
    p.grupos('locacoes_pagamentos',pagamentos,'data_hora__date','cliente_id=locacao__cliente_id',
             dict(total_pago=Sum('valor')),'Por cliente e mês de pagamento.')


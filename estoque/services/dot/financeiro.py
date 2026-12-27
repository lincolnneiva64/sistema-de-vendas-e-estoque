from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth

from estoque import models as m
from .pacote import DIA

ZERO = Decimal('0.00')


def despesas(p):
    qs = m.DespesaDiaria.objects.all()
    p.detalhes('despesas',p.filtrar(qs,'data_hora__date'),
        'despesa_id=id data_hora categoria catalogo_id tipo=catalogo__tipo valor forma_pagamento venda_origem_id',
        'Por data do lançamento. Categoria e tipo do catálogo separam despesas pessoais. Sem texto de observações.')
    p.grupos('despesas',qs,'data_hora__date','categoria tipo=catalogo__tipo',
             dict(valor=Sum('valor')),'Por mês, categoria e tipo do catálogo. Sem somar pagamentos de fornecedores.')


def abertas(model):
    return model.objects.filter(status__in=[model.STATUS_ABERTA,model.STATUS_PARCIAL],valor_em_aberto__gt=0)


def contas(p, receber):
    if receber:
        modelo, nome, pessoa, origem = m.ContaReceber,'receber','cliente_id','venda_id'
        baixas = m.RecebimentoContaReceber.objects.all()
        data, arquivo, extras = 'data_recebimento','recebimentos',''
    else:
        modelo, nome, pessoa, origem = m.ContaPagar,'pagar','fornecedor_id','compra_id'
        baixas = m.PagamentoContaPagar.objects.filter(cancelado=False)
        data, arquivo, extras = 'data_pagamento','pagamentos',' juros_bancarios'
    qs = modelo.objects.exclude(status=modelo.STATUS_CANCELADA)
    campos = f'conta_{nome}_id=id {pessoa} {origem} data_emissao data_vencimento valor_original valor_em_aberto status'
    p.detalhes('contas_'+nome,p.filtrar(qs,'data_emissao'),campos,
               'Títulos não cancelados pela emissão. Valor em aberto e situação são atuais.')
    p.detalhes('abertas_'+nome,abertas(modelo),campos,
               'Posição atual completa, incluindo vencidos ou emitidos fora do recorte. Não somar aos títulos.')
    p.grupos('contas_'+nome,qs,'data_emissao',pessoa,dict(valor_emitido=Sum('valor_original')),
             'Por mês de emissão e titular. Não representa recebimento nem pagamento.')
    p.detalhes(arquivo,p.filtrar(baixas,data),
               f'baixa_id=id conta_{nome}_id=conta_id {pessoa}=conta__{pessoa} {data} forma_pagamento valor'+extras,
               'Baixas pela data efetiva, inclusive de contas emitidas antes. Pagamentos cancelados excluídos.')
    p.grupos(arquivo,baixas,data,f'{pessoa}=conta__{pessoa}',dict(valor=Sum('valor')),
             'Por mês da baixa e titular do título.')


def receber(p):
    contas(p, True)


def pagar(p):
    contas(p, False)


def fluxo(hoje, inicial):
    def vencimentos(modelo):
        return dict(abertas(modelo).filter(data_vencimento__range=(hoje,hoje+7*DIA))
            .order_by().values('data_vencimento').annotate(soma=Sum('valor_em_aberto'))
            .values_list('data_vencimento','soma'))
    r, s = vencimentos(m.ContaReceber), vencimentos(m.ContaPagar)
    saldo = inicial
    for n in range(8):
        dia = hoje+n*DIA
        entrada, saida = r.get(dia,ZERO), s.get(dia,ZERO)
        if saldo is not None:
            saldo += entrada-saida
        yield dia,n,entrada,saida,entrada-saida,saldo


def caixa(p):
    from estoque.views import _saldos_contas_financeiras
    qs = m.MovimentoFinanceiro.objects.all()
    p.detalhes('caixa',p.filtrar(qs,'data'),
        'movimento_id=id data conta_id conta_destino_id tipo valor origem compra_id pagamento_id=pagamento_conta_pagar_id',
        'Pela data financeira. Entrada e ajuste somam, saída subtrai. Transferência debita origem e credita destino.')
    p.grupos('caixa',qs,'data','conta_id conta_destino_id tipo',dict(valor=Sum('valor')),
             'Por mês, contas e tipo de fluxo. Aplicar a direção uma vez.')
    contas = list(m.ContaFinanceira.objects.order_by('id'))
    saldos = _saldos_contas_financeiras(contas)
    # O seletor operacional de contas cria cadastros ausentes. Aqui só lemos.
    aliases = [('Caixa em espécie','Caixa em especie'),
               ('Sangria / Reserva em mãos','Sangria / Reserva em maos','Reserva em mãos','Reserva em maos'),
               ('Banco/Pix',)]
    ids = [next((c.id for c in contas if c.ativo and c.nome in nomes),None) for nomes in aliases]
    inicial = sum((saldos[i] for i in ids),ZERO) if None not in ids else None
    p.tabela('saldos_atuais','conta_id tipo ativo saldo_inicial saldo_atual disponivel_painel',
        ((c.pk,c.tipo,c.ativo,c.saldo_inicial,saldos[c.pk],c.pk in ids) for c in contas),
        'Posição de todos os lançamentos na geração. Disponível do painel considera caixa, reserva e Banco/Pix, sem cartões.')
    p.tabela('projecao_caixa_7d','data dia receber pagar fluxo_liquido saldo_projetado',
        fluxo(p.agora.date(),inicial),
        'Hoje (0) e dias 1 a 7 por vencimento, em aberto. Painel soma 0 a 7. Fluxo = receber menos pagar. Saldo acumulado inclui disponível atual quando identificado. Sem atrasados ou previsão de novas vendas.')


def resultado(p):
    # Mesma base do Painel de Resultado, inclusive consumo próprio e CMV congelado.
    meses = defaultdict(dict)
    def somar(qs,campo,**medidas):
        dados = p.filtrar(qs,campo,True).order_by().annotate(
            mes_dot=TruncMonth(campo.removesuffix('__date'))).values('mes_dot').annotate(**medidas)
        for r in dados:
            meses[r.pop('mes_dot').strftime('%Y-%m')].update(r)
    somar(m.Venda.objects.filter(cancelada=False),'data_venda',notas=Count('pk'),faturamento=Sum('total'))
    somar(m.ItemVenda.objects.filter(venda__cancelada=False),'venda__data_venda',
          itens=Count('pk'),cobertos=Count('custo_total_snapshot'),cmv=Sum('custo_total_snapshot'))
    pessoal = Q(catalogo__tipo=m.CatalogoDespesa.TIPO_PESSOAL)
    somar(m.DespesaDiaria.objects.all(),'data_hora__date',
          pessoais=Sum('valor',filter=pessoal),operacionais=Sum('valor',filter=~pessoal))
    somar(m.PagamentoContaPagar.objects.filter(cancelado=False,juros_bancarios__gt=0),
          'data_pagamento',juros=Sum('juros_bancarios'))
    def linhas():
        for mes,r in sorted(meses.items()):
            total = r.get('faturamento')
            custo = r.get('cmv')
            itens = r.get('itens',0)
            cobertos = r.get('cobertos',0)
            desp = (r.get('operacionais') or ZERO)+(r.get('juros') or ZERO)
            margem = total-custo if itens and itens==cobertos and total is not None else None
            yield (mes,r.get('notas',0),total,itens,cobertos,custo,margem,r.get('juros'),desp,
                   r.get('pessoais'),margem-desp if margem is not None else None)
    p.tabela('resultado_mensal','mes notas faturamento itens itens_com_custo cmv_conhecido margem_bruta juros despesas_com_juros pessoais resultado',
        linhas(),'Painel de Resultado Gerencial. Inclui consumo, exclui vendas canceladas e locações. Margem = notas menos CMV registrado se completo. Resultado desconta despesas operacionais e juros positivos uma vez. Pessoais à parte.')


"""Escrita sequencial em arquivo temporário, sem pacote permanente no servidor."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal
from io import TextIOWrapper
import re

from django.db.models import Count
from django.db.models.functions import TruncMonth

from estoque.forms_relatorios import BELEM

DIA = timedelta(days=1)
# Evitar dados de contato digitados informalmente em nomes comerciais.
CONTATO = re.compile(r'(?<!\d)(?:\+?55[\s.-]?)?(?:\(?\d{2}\)?[\s.-]?)?\d{4,5}[\s.-]?\d{4}(?!\d)|\d{3}\.\d{3}\.\d{3}-\d{2}|\S+@\S+')


def celula(v):
    if isinstance(v, datetime):
        return v.astimezone(BELEM).isoformat(timespec='seconds')
    if isinstance(v, Decimal):
        return format(v,'f')
    if isinstance(v,str):
        v = CONTATO.sub('[omitido]', v.replace('\x00',''))
        if v.lstrip().startswith(('=', '+', '-', '@')) or v.startswith(('\t','\r','\n')):
            return "'" + v
    return v


def por_id(qs, campos):
    """Uma viagem por lote, paginação estável na mesma fotografia do banco."""
    tem_id = campos[0] == 'id'
    selecao = campos if tem_id else ['pk', *campos]
    ultimo = None
    while True:
        parte = qs if ultimo is None else qs.filter(pk__gt=ultimo)
        lote = list(parte.order_by('pk').values_list(*selecao)[:5000])
        for linha in lote:
            yield linha if tem_id else linha[1:]
        if len(lote) < 5000:
            break
        ultimo = lote[-1][0]


def agregados(qs):
    # Consultas pequenas não precisam de viagens extras de cursor no Neon.
    # Acima do limite, o restante usa um único cursor com ordem determinística.
    inicio = list(qs[:5000])
    yield from inicio
    if len(inicio) == 5000:
        yield from qs[5000:].iterator(5000)


class Pacote:
    def __init__(self, arquivo, instante, inicio, fim, mensal):
        self.zip = arquivo
        self.agora = instante
        self.inicio, self.fim, self.mensal = inicio, fim, mensal
        self.indice = []
        self.clientes = set()
        self.produtos = set()
        self.fornecedores = set()

    def filtrar(self, qs, campo, mensal=False):
        inicio = self.mensal if mensal else self.inicio
        return qs.filter(**{campo+'__lte':self.fim, **({campo+'__gte':inicio} if inicio else {})})

    def tabela(self, nome, colunas, linhas, descricao, *, incluir_cadastros=True):
        campos = colunas.split()
        refs = [(campos.index(k), ids) for k,ids in (
            ('cliente_id',self.clientes),('produto_id',self.produtos),('fornecedor_id',self.fornecedores)
        ) if incluir_cadastros and k in campos]
        n = 0
        with self.zip.open(nome+'.csv','w',force_zip64=True) as binario:
            with TextIOWrapper(binario, encoding='utf-8-sig',newline='') as texto:
                gravar = csv.writer(texto,delimiter=';').writerow
                gravar(campos)
                for n, linha in enumerate(linhas,1):
                    if len(linha) != len(campos):
                        raise ValueError('Colunas incompatíveis em '+nome)
                    for idx, ids in refs:
                        if linha[idx] is not None:
                            ids.add(linha[idx])
                    gravar([celula(v) for v in linha])
        self.indice.append(f'{nome}.csv ({n} linhas) — {descricao}\n  '+', '.join(campos))

    def detalhes(self, nome, qs, campos, descricao):
        # Cada expressão é campo ORM ou cabeçalho=campo ORM. Sem campos livres por padrão.
        pares = [k.split('=') for k in campos.split()]
        valores = por_id(qs,[p[-1] for p in pares])
        self.tabela(nome,' '.join(p[0] for p in pares),valores,descricao)

    def grupos(self, nome, qs, campo, dimensoes, medidas, descricao):
        pares = [k.split('=') for k in dimensoes.split()]
        chaves = [p[-1] for p in pares]
        base = self.filtrar(qs, campo, mensal=True)
        linhas = (base.annotate(mes_dot=TruncMonth(campo.removesuffix('__date')))
                  .values('mes_dot', *chaves).annotate(linhas_dot=Count('pk'), **medidas)
                  .order_by('mes_dot', *chaves).values_list('mes_dot',*chaves,'linhas_dot',*medidas))
        self.tabela(nome+'_mensal',' '.join(['mes',*[p[0] for p in pares],'registros',*medidas]),
                    ((mes.strftime('%Y-%m'),*r) for mes,*r in agregados(linhas)),descricao)

    def cadastros(self):
        from estoque import models as m
        if self.clientes:
            clientes = m.Cliente.objects.filter(pk__in=self.clientes).order_by('pk').values_list(
                'pk','codigo_legado','nome','apelido_nome_conhecido')
            self.tabela('clientes','cliente_id codigo_legado nome nome_fantasia apelido_nome_conhecido',
                        ((pk,c,n,None,a) for pk,c,n,a in agregados(clientes)),
                        'Código interno, código antigo e identificação atual. Sem campo próprio de nome fantasia. Apelido separado.')
        if self.produtos:
            self.detalhes('produtos',m.Produto.objects.filter(pk__in=self.produtos),
                'produto_id=id codigo codigo_legado nome categoria ativo excluido unidade_compra unidade_venda_1 unidade_venda_2 fator_conversao',
                'Cadastro atual. Não aplicar o fator atual a uma venda antiga sem evidência.')
        if self.fornecedores:
            self.detalhes('fornecedores',m.Fornecedor.objects.filter(pk__in=self.fornecedores),
                'fornecedor_id=id codigo_legado nome nome_fantasia ativo','Identificação atual do fornecedor.')

    def guia(self, modulos, *, listas=False):
        texto = f"""DOT GERENCIAL 1.0 | Dados privados de uso administrativo
Geração em Belém {self.agora.isoformat(timespec='seconds')}
Módulos — {', '.join(modulos)}
Detalhes — {self.inicio or 'primeiro registro disponível'} até {self.fim}, inclusive.
Mensais — {self.mensal or 'primeiro registro disponível'} até {self.fim}, inclusive.
CSV UTF-8 com BOM, separador ponto e vírgula, decimal com ponto, moeda BRL. Datas ISO. Importar códigos como texto.
Texto potencialmente interpretável como fórmula recebe apóstrofo. Contatos numéricos em nomes podem ser ocultados.
Célula vazia indica informação ausente ou inaplicável. Sem linha não significa zero. Meses extremos podem ser parciais.
Chaves *_id ligam registros pelo código interno, nunca pelo nome. IDs de documentos fora do período podem não ter linha no pacote.
Cadastros e saldos são atuais. Documentos refletem edições vigentes. Não representam uma fotografia histórica anterior.
Meses agrupam pela data indicada em cada tabela. registros conta linhas da fonte. Quantidades só são somáveis na mesma unidade.
Não somar resumos com detalhes, notas com itens, contas com baixas, contratos com pagamentos ou caixa com resultado.
Faturamento comercial exclui consumo próprio. Painel de resultado inclui consumo e não inclui locações. Custos ausentes não são estimados.
Pedidos são intenção comercial. Faturamento não comprova entrega física. Pendência, encerramento e cancelamento têm sentidos diferentes.
Não há atribuição automática de demanda perdida, equivalência de produtos ou decisões comerciais.
Para volumes grandes, exporte por módulo ou intervalo. Margens exige conciliação documental adicional.

COMO CRUZAR AS TABELAS
cliente_id, produto_id e fornecedor_id apontam para clientes, produtos e fornecedores. Os cadastros contêm os IDs citados nos arquivos selecionados.
venda_id liga vendas a vendas_itens, margens, pedidos_vendas e contas_receber. item_venda_id identifica uma linha. Consumo possui tabelas próprias.
compra_id liga compras a compras_itens e contas_pagar. lista_fornecedor_id indica a lista de origem quando registrada.
pedido_id liga pedidos, pedidos_itens, pedidos_vendas e demanda_encerrada. item_pedido_id identifica uma linha de pedido.
conta_receber_id e conta_pagar_id ligam títulos às respectivas baixas. conta_id é conta financeira. pagamento_id em caixa corresponde a baixa_id em pagamentos.
locacao_id une contrato, materiais e pagamentos. movimento_id em locacoes_pagamentos aponta para caixa. Movimentos de estoque têm numeração própria.
Os arquivos mensais podem incluir documentos anteriores ao detalhe. Se precisar de todas as linhas, escolha o intervalo ou o histórico completo.

LEITURA DAS COLUNAS
data_* é a data comercial indicada no nome. criado_em e registrado_em são instantes de registro. mes usa ano-mês.
quantidade é expressa na unidade da linha. preco_unitario é o preço por unidade. valor_total é o subtotal registrado. total é o valor do documento.
valor_original é o valor emitido. valor_em_aberto é o saldo atual. status reflete a situação atual. valor é o montante da operação.
tipo identifica a natureza, origem identifica a rotina. *_snapshot é um valor registrado na operação. antes e depois são saldos por movimento.
ativo e excluido são indicadores de cadastro. True significa sim e False significa não. Não agrupe IDs diferentes pela semelhança de nomes.
A projeção supõe liquidação integral nas datas de vencimento. Não é garantia de recebimento nem compromisso bancário.

"""
        if listas:
            texto += f"""LISTAS DE COMPRAS | Atualização em Belém {self.agora.isoformat(timespec='seconds')}
Use sempre a exportação mais recente das listas pela data e hora de geração, independentemente da ordem de envio.
Ao receber um pacote individual, substitua somente o módulo Listas de compras inteiro. Preserve os demais dados gerenciais.
Nunca some listas de exportações diferentes. Informe a data e hora da última atualização das listas quando consultada.
O módulo é integral, inclusive para listas antigas e canceladas, independentemente do período. Os nomes estão nas próprias
tabelas listas_compras*, mesmo sem cadastros auxiliares. Por privacidade, somente a existência de observações é indicada.
Relacione pelo lista_id. Para consultas por nome, confira fornecedor, data e número. Os nomes vêm do cadastro atual.
Use situacao_operacional para as pendências. Apenas ativa entra na fila. Exclua finalizadas, canceladas e convertidas em compras,
mesmo quando status_cadastral for aberta ou enviada. Uma compra cancelada não encerra sozinha a lista.
Convertida indica um vínculo válido. Confira status_compra, pois um rascunho ainda não é uma compra finalizada.
Planejamento não é despesa realizada. Preserve os preços, subtotais e totais registrados. Não recalcule nem some unidades diferentes.
Os itens planejados estão em listas_compras_itens. Unidade de origem cadastro é uma referência atual.
Coleta pego significa separado. Somente pendente indica pendência de coleta. Sem controle, não iniciada, removido ou
sem registro não significam produto pendente. Quantidade recebida vazia não significa zero. Consulte a conferência separadamente.
Use listas_compras_realizadas para os itens efetivamente comprados nas notas finalizadas válidas, inclusive extras.
Compare por lista_id e produto_id identificado, preservando unidades. Não deduza compra por coleta ou conferência.
Essas linhas repetem itens de compras_itens quando presentes. Nunca some as duas fontes nem trate uma nota como pagamento.
O horário de geração prevalece sobre atualizado_em, que pode não refletir a última movimentação da coleta.

"""
        texto += 'ARQUIVOS E COLUNAS\n'
        self.zip.writestr('GUIA.txt',texto+'\n\n'.join(self.indice)+'\n')


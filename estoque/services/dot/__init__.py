"""Exportação administrativa independente da consulta leve de compras."""
from tempfile import SpooledTemporaryFile
from time import perf_counter
from zipfile import ZipFile, ZIP_DEFLATED

from django.db import connection, transaction
from django.utils import timezone
from estoque.forms_relatorios import BELEM
from . import comercial, financeiro, operacao
from .pacote import Pacote, DIA

MODULOS = {
    'vendas': ('Vendas por cliente e produto', comercial.vendas),
    'compras': ('Compras e fornecedores', comercial.compras),
    'listas_compras': ('Listas de compras', comercial.listas_compras),
    'faturamento': ('Faturamento', comercial.faturamento),
    'estoque': ('Estoque e movimentos', operacao.estoque),
    'pedidos': ('Pedidos e demanda não atendida', operacao.pedidos),
    'despesas': ('Despesas', financeiro.despesas),
    'receber': ('Contas a receber', financeiro.receber),
    'pagar': ('Contas a pagar', financeiro.pagar),
    'caixa': ('Caixa e projeção de sete dias', financeiro.caixa),
    'margens': ('Margens e custos validados', comercial.margens),
    'consumo': ('Consumo próprio', comercial.consumo),
    'locacoes': ('Locações', operacao.locacoes),
    'resultado': ('Resultado gerencial', financeiro.resultado),
}


def limites(hoje, periodo, inicio=None, fim=None):
    if periodo == 'completo':
        return None, hoje, None
    if periodo == 'escolhido':
        if not inicio or not fim or not inicio <= fim <= hoje:
            raise ValueError('Escolha uma data inicial e uma final até hoje, em ordem.')
        return inicio, fim, inicio
    if periodo != 'padrao':
        raise ValueError('Escolha um período disponível.')
    mes = hoje.replace(day=1)
    for _ in range(11):
        mes = (mes-DIA).replace(day=1)
    return hoje-89*DIA, hoje, mes


def gerar(modulo, periodo, inicio=None, fim=None):
    instante = timezone.localtime(timezone.now(),BELEM)
    datas = limites(instante.date(),periodo,inicio,fim)
    selecionar = list(MODULOS) if modulo == 'todos' else [modulo]
    if modulo not in MODULOS and modulo != 'todos':
        raise ValueError('Módulo desconhecido.')
    tempos = {}
    arquivo = SpooledTemporaryFile(max_size=8*1024*1024,mode='w+b')
    try:
        with timezone.override(BELEM), transaction.atomic(durable=True):
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            with ZipFile(arquivo,'w',ZIP_DEFLATED,compresslevel=4) as zipado:
                pacote = Pacote(zipado,instante,*datas)
                for chave in selecionar:
                    t = perf_counter()
                    MODULOS[chave][1](pacote)
                    tempos[chave] = round((perf_counter()-t)*1000)
                pacote.cadastros()
                pacote.guia([MODULOS[k][0] for k in selecionar], listas='listas_compras' in selecionar)
        arquivo.seek(0)
        return arquivo, instante, tempos
    except BaseException:
        arquivo.close()
        raise


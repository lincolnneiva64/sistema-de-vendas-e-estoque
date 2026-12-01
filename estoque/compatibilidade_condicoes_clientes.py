"""Compatibilidade do runserver local com a migration mensal ainda não aplicada.

A escolha dos campos precede os models do servidor, mas a introspecção só pode
ocorrer com as aplicações prontas. Uma sondagem curta em processo separado
preserva essa ordem sem consultas durante django.setup() de nenhum processo.
Os demais lançadores e o estado das migrations mantêm os models completos.
"""
import os
from pathlib import Path
import subprocess
import sys

from django.apps import apps
from django.conf import settings
from django.db import connections


CAMPOS_CONDICOES_HABITUAIS = frozenset({
    'frequencia_compra', 'acerto_mensal', 'dia_acerto_mensal',
})


def _campos_condicoes_clientes_disponiveis():
    if not apps.ready:
        raise RuntimeError('A inspeção do cadastro exige aplicações inicializadas.')
    connection = connections['default']
    try:
        with connection.cursor() as cursor:
            tabelas = connection.introspection.table_names(cursor)
            colunas = ({col.name for col in connection.introspection.get_table_description(cursor, 'estoque_cliente')}
                       if 'estoque_cliente' in tabelas else set())
    finally:
        connection.close()
    return CAMPOS_CONDICOES_HABITUAIS.issubset(colunas)


def configurar_condicoes_clientes_locais():
    if apps.ready:
        disponiveis = _campos_condicoes_clientes_disponiveis()
    else:
        # The server's models still need the result before they are imported.
        # The probe initializes its own registry first and only then reads schema.
        codigo = (
            'import django; django.setup(); '
            'from estoque.compatibilidade_condicoes_clientes import '
            '_campos_condicoes_clientes_disponiveis; '
            'import sys; sys.exit(0 if _campos_condicoes_clientes_disponiveis() else 2)'
        )
        resultado = subprocess.run(
            [sys.executable, '-B', '-c', codigo],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, 'DJANGO_SETTINGS_MODULE': settings.SETTINGS_MODULE},
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            check=False,
        )
        if resultado.returncode not in (0, 2):
            resultado.check_returncode()
        disponiveis = resultado.returncode == 0
    settings.CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS = disponiveis
    if not disponiveis:
        print('Cadastro mensal: migration pendente; preservando o cadastro e os vencimentos habituais. Nenhuma migration executada.', flush=True)
    return disponiveis

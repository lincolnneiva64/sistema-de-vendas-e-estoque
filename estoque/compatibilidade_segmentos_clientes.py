"""Ativação aditiva do cadastro: nenhuma leitura das tabelas novas antes do schema."""
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.db import connections

TABELAS = frozenset({'estoque_segmentocomercial', 'estoque_cliente_segmentos_comerciais'})


@lru_cache(maxsize=4)
def _schema_disponivel(alias='default'):
    if not apps.ready:
        raise RuntimeError('A inspeção dos segmentos exige aplicações inicializadas.')
    connection = connections[alias]
    with connection.cursor() as cursor:
        return TABELAS.issubset(connection.introspection.table_names(cursor))


def segmentos_disponiveis():
    valor = getattr(settings, 'CLIENTES_SEGMENTOS_COMERCIAIS_DISPONIVEIS', None)
    return bool(valor) if valor is not None else _schema_disponivel()


def configurar_segmentos_clientes_locais():
    # Reutiliza o padrão do lançador local das condições habituais. O processo
    # auxiliar inicializa o Django antes da leitura e nunca executa migrations.
    if apps.ready:
        disponivel = _schema_disponivel()
    else:
        codigo = ('import django; django.setup(); '
                  'from estoque.compatibilidade_segmentos_clientes import _schema_disponivel; '
                  'import sys; sys.exit(0 if _schema_disponivel() else 2)')
        resultado = subprocess.run(
            [sys.executable, '-B', '-c', codigo],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, 'DJANGO_SETTINGS_MODULE': settings.SETTINGS_MODULE},
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            check=False,
        )
        if resultado.returncode not in (0, 2):
            resultado.check_returncode()
        disponivel = resultado.returncode == 0
    settings.CLIENTES_SEGMENTOS_COMERCIAIS_DISPONIVEIS = disponivel
    return disponivel

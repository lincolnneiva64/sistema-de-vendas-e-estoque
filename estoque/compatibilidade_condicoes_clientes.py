"""Compatibilidade do runserver local com a migration mensal ainda não aplicada.

Executar antes de carregar os models. Apenas introspecção; não altera o esquema.
Os demais lançadores e o estado das migrations mantêm os models completos.
"""
from django.conf import settings
from django.db import connections


CAMPOS_CONDICOES_HABITUAIS = frozenset({
    'frequencia_compra', 'acerto_mensal', 'dia_acerto_mensal',
})


def configurar_condicoes_clientes_locais():
    connection = connections['default']
    try:
        with connection.cursor() as cursor:
            tabelas = connection.introspection.table_names(cursor)
            colunas = ({col.name for col in connection.introspection.get_table_description(cursor, 'estoque_cliente')}
                       if 'estoque_cliente' in tabelas else set())
    finally:
        connection.close()
    disponiveis = CAMPOS_CONDICOES_HABITUAIS.issubset(colunas)
    settings.CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS = disponiveis
    if not disponiveis:
        print('Cadastro mensal: migration pendente; preservando o cadastro e os vencimentos habituais. Nenhuma migration executada.', flush=True)
    return disponiveis

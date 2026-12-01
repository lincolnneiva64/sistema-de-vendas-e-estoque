"""A inicialização local não exige migration nem altera o banco selecionado."""
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from estoque.compatibilidade_condicoes_clientes import (
    CAMPOS_CONDICOES_HABITUAIS, configurar_condicoes_clientes_locais,
)


class CompatibilidadeCondicoesClientesTests(SimpleTestCase):
    def test_antes_dos_models_sondagem_ocorre_em_processo_com_apps_prontos(self):
        from subprocess import CompletedProcess
        registro = SimpleNamespace(ready=False)
        db = MagicMock()
        with override_settings(CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS=False), \
                patch('estoque.compatibilidade_condicoes_clientes.apps', registro), \
                patch('estoque.compatibilidade_condicoes_clientes.connections', {'default': db}), \
                patch('estoque.compatibilidade_condicoes_clientes.subprocess.run',
                      return_value=CompletedProcess([], 0)) as executar:
            self.assertTrue(configurar_condicoes_clientes_locais())
            self.assertTrue(settings.CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS)
        db.cursor.assert_not_called()
        comando = executar.call_args.args[0]
        self.assertLess(comando[-1].index('django.setup()'),
                        comando[-1].rindex('_campos_condicoes_clientes_disponiveis()'))

    def test_falha_da_sondagem_nao_e_tratada_como_esquema_antigo(self):
        from subprocess import CompletedProcess, CalledProcessError
        with patch('estoque.compatibilidade_condicoes_clientes.apps', SimpleNamespace(ready=False)), \
                patch('estoque.compatibilidade_condicoes_clientes.subprocess.run',
                      return_value=CompletedProcess(['sondagem'], 1)), \
                self.assertRaises(CalledProcessError):
            configurar_condicoes_clientes_locais()

    @override_settings(CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS=True)
    def test_esquema_antigo_ou_parcial_nao_habilita_campos_novos(self):
        for nomes in (set(), {'acerto_mensal'}):
            db = MagicMock()
            db.introspection.table_names.return_value = ['estoque_cliente']
            db.introspection.get_table_description.return_value = [SimpleNamespace(name=n) for n in nomes]
            with patch('estoque.compatibilidade_condicoes_clientes.connections', {'default': db}):
                self.assertFalse(configurar_condicoes_clientes_locais())
                self.assertFalse(settings.CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS)
            db.close.assert_called_once()
            db.schema_editor.assert_not_called()

    @override_settings(CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS=False)
    def test_esquema_completo_preserva_implementacao_mensal(self):
        db = MagicMock()
        db.introspection.table_names.return_value = ['estoque_cliente']
        db.introspection.get_table_description.return_value = [
            SimpleNamespace(name=n) for n in CAMPOS_CONDICOES_HABITUAIS]
        with patch('estoque.compatibilidade_condicoes_clientes.connections', {'default': db}):
            self.assertTrue(configurar_condicoes_clientes_locais())
            self.assertTrue(settings.CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS)
        db.schema_editor.assert_not_called()

    def test_processo_sem_colunas_nao_consulta_nem_expoe_campos_novos(self):
        script = '''
from django.conf import settings
settings.CLIENTES_CONDICOES_HABITUAIS_DISPONIVEIS=False
import django
django.setup()
from estoque.models import Cliente
from estoque.forms import ClienteForm
novos={'acerto_mensal','dia_acerto_mensal','frequencia_compra'}
assert not novos & {f.name for f in Cliente._meta.fields}
assert not novos & set(ClienteForm().fields)
assert all(n not in str(Cliente.objects.all().query) for n in novos)
assert not Cliente._meta.constraints
assert Cliente().acerto_mensal is False
assert Cliente().dia_acerto_mensal is None
print('compatibilidade anterior ao esquema confirmada')
'''
        env = dict(os.environ, DJANGO_SETTINGS_MODULE='inventario.test_settings_confiabilidade', PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-B', '-c', script], env=env,
            cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_lancamento_antigo_sem_consultas_antes_das_apps_nos_dois_processos(self):
        script = '''
from django.apps import apps
from django.db.backends.utils import CursorWrapper
original = CursorWrapper.execute
def executar(self, sql, params=None):
    assert apps.ready, 'Consulta antes de django.setup()'
    return original(self, sql, params)
CursorWrapper.execute = executar
from estoque.compatibilidade_condicoes_clientes import configurar_condicoes_clientes_locais
assert not apps.ready
assert configurar_condicoes_clientes_locais() is False
assert not apps.ready
import django
django.setup()
from estoque.models import Cliente
assert 'acerto_mensal' not in {f.name for f in Cliente._meta.fields}
from django.core.management import call_command
call_command('check')
'''
        env = dict(os.environ, DJANGO_SETTINGS_MODULE='inventario.test_settings_confiabilidade',
                   PYTHONDONTWRITEBYTECODE='1', PYTHONWARNINGS='error::RuntimeWarning')
        result = subprocess.run([sys.executable, '-B', '-c', script], env=env,
            cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('RuntimeWarning', result.stderr)
        self.assertNotIn('urls.W005', result.stderr)

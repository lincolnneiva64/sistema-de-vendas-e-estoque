"""Falhas de publicacao simuladas sem tocar no indice ou nos dados reais."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from tools import publicacao_integridade as gate


class IntegridadePublicacaoTests(SimpleTestCase):
    def test_bateria_obrigatoria_rejeita_omissao_duplicacao_e_skip(self):
        from unittest import TestResult
        resultado = TestResult()
        resultado.testsRun = 2
        gate.conferir_bateria(['a', 'b'], resultado, {'a', 'b'})
        for ids in (['a'], ['a', 'a'], ['a', 'b', 'b'], ['a', 'c']):
            with self.assertRaises(RuntimeError):
                gate.conferir_bateria(ids, resultado, {'a', 'b'})
        resultado.skipped.append(('b', 'navegador ausente'))
        with self.assertRaises(RuntimeError):
            gate.conferir_bateria(['a', 'b'], resultado, {'a', 'b'})

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.path = 'estoque/regra.py'
        self.write(self.path, b'publicado\n')
        self.published = {self.path: b'publicado\n'}
        self.tracked = {self.path, gate.MANIFEST}
        self.others = set()
        self.staged = []
        self.manifest = {'published_commit': 'publicado', 'reviewed_changes': {}}
        self.mock = patch.object(gate, 'git', side_effect=self.git)
        self.mock.start()
        self.addCleanup(self.mock.stop)
        contents = patch.object(gate, 'published_contents', return_value=self.published)
        contents.start()
        self.addCleanup(contents.stop)

    def write(self, name, content):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def git(self, root, *args):
        if args[0] == 'ls-tree':
            return '\n'.join(self.published).encode()
        if args[0] == 'show':
            return self.published[args[1].split(':', 1)[1]]
        if args[0] == 'ls-files':
            return '\0'.join(self.others if '--others' in args else self.tracked).encode()
        if args[:2] == ('diff', '--cached'):
            return '\n'.join(self.staged).encode()
        if args[0] == 'diff':
            return b''
        raise AssertionError(args)

    def errors(self, prepare=False):
        with patch.object(gate.subprocess, 'run') as run:
            run.return_value.returncode = 0
            return gate.inspect_tree(self.root, self.manifest, prepare=prepare)

    def test_base_identica_e_fim_de_linha_windows_preservados(self):
        self.write(self.path, b'publicado\r\n')
        self.assertEqual(self.errors(prepare=True), [])

    def test_exclusao_ou_reversao_da_melhoria_bloqueia(self):
        (self.root / self.path).unlink()
        self.assertIn('ausente/excluido', ' '.join(self.errors()))
        self.write(self.path, b'antigo\n')
        self.assertIn('sem revisao', ' '.join(self.errors()))

    def test_melhoria_local_revisada_obrigatoria(self):
        self.write(self.path, b'consolidado\n')
        self.manifest['reviewed_changes'][self.path] = gate.digest(b'consolidado\n')
        self.assertEqual(self.errors(), [])
        self.write(self.path, b'publicado\n')
        self.assertIn('melhoria consolidada perdida', ' '.join(self.errors()))

    def test_fonte_novo_ou_revisado_nao_rastreado_bloqueia_preparacao(self):
        name = 'estoque/servico_novo.py'
        self.write(name, b'necessario\n')
        self.others.add(name)
        self.assertIn('fora da revisao', ' '.join(self.errors()))
        self.manifest['reviewed_changes'][name] = gate.digest(b'necessario\n')
        self.assertEqual(self.errors(), [])
        self.assertIn('nao rastreado', ' '.join(self.errors(prepare=True)))

    def test_template_com_dependencia_esquecida_bloqueia(self):
        name = 'estoque/templates/estoque/teste.html'
        content = b"{% include 'estoque/esquecido.html' %}{% static 'estoque/ausente.js' %}"
        self.write(name, content)
        self.manifest['reviewed_changes'][name] = gate.digest(content)
        self.assertEqual(sum('Dependencia ausente' in e for e in self.errors()), 2)

    def test_fonte_novo_adicionado_ao_indice_nao_dispensa_revisao(self):
        self.tracked.add('estoque/novo.py')
        self.write('estoque/novo.py', b'novo')
        self.assertIn('rastreado novo fora da revisao', ' '.join(self.errors()))

    def test_arquivo_ja_publicado_nao_rastreado_localmente_exige_inclusao_no_candidato(self):
        self.tracked.remove(self.path)
        self.others.add(self.path)
        self.assertEqual(self.errors(), [])
        self.assertIn('nao rastreado', ' '.join(self.errors(prepare=True)))

    def test_backup_local_preservado_e_segredo_selecionado_bloqueado(self):
        self.others.add('estoque/views.py.backup-antes')
        self.assertEqual(self.errors(), [])
        self.staged = ['.env', 'artifacts/dados.zip']
        self.assertEqual(sum('Artefato/segredo' in e for e in self.errors()), 2)

    def test_falha_de_teste_interrompe_gate_sem_corrigir_arquivos(self):
        with patch.object(gate, 'inspect_tree', return_value=[]), \
             patch.object(gate.subprocess, 'run') as run:
            from subprocess import CompletedProcess
            run.side_effect = [CompletedProcess([], 0), CompletedProcess([], 0), CompletedProcess([], 1)]
            manifest = self.root / gate.MANIFEST
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text('{"published_commit":"base","reviewed_changes":{}}')
            self.assertEqual(gate.main(['--root', str(self.root), '--auditar']), 1)
            self.assertEqual(run.call_count, 3)
            self.assertEqual((self.root / self.path).read_bytes(), b'publicado\n')

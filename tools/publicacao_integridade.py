"""Gate somente de leitura; nunca prepara indice, commit, migration ou deploy."""
import argparse
import ast
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import posixpath
from pathlib import Path

BRANCH = 'preparacao/publicacao-marco-zero'
MANIFEST = 'docs/publicacao-integridade.manifest'
SOURCE_DIRS = {'estoque', 'sistema', 'static', 'inventario', 'locacoes', 'offline', 'produtos', 'compat', 'tools'}
BASE = [
    'estoque.tests_localidades_comerciais', 'estoque.tests_localidades_cobranca',
    'estoque.tests_localidades_copia_cobranca', 'estoque.tests_cobranca_whatsapp',
    'estoque.tests_copia_vendas_nota',
    'estoque.tests_dot_gerencial',
    'estoque.tests_vencimento_conta', 'estoque.tests_compatibilidade_condicoes_clientes',
    'estoque.tests_textos_clientes', 'sistema.tests_urls',
    'sistema.tests_publicacao_integridade',
]
RUA = [
    'offline.tests_modo_rua', 'offline.tests_compras_rua', 'offline.tests_listas_rua',
    'offline.tests_descarga_rua', 'offline.tests_checklists_rua',
    'offline.tests_recebimentos_rua', 'offline.tests_preparacao_rua',
    'offline.tests_permissoes.ConfiguracaoTests', 'offline.tests_permissoes.TelaTests',
]
VENDAS = [
    'offline.tests_recuperacao_vendas', 'offline.tests_suspension_js', 'offline.tests_suspension',
    'offline.tests_sale_creation.SaleCreationPostgreSQLTests',
]
LOCACOES = [
    'locacoes.tests_recuperacao_reserva.Recuperacao',
    'locacoes.tests_recuperacao_reserva.Incidente',
]
SUITES = BASE + RUA + VENDAS + LOCACOES
ESSENCIAIS = [
    'offline.tests_modo_rua.ModoRuaTests.' + nome for nome in (
        'test_no_sql_bloqueia_consulta_implicita_na_renderizacao',
        'test_carga_nota_alterada_depois_da_conferencia_fora_das_cinco',
        'test_incremental_versoes_indiretas_remocao_e_escopo',
        'test_historicos_sem_consultas_por_locacao_e_integridade_dos_destinos',
    )
] + [
    'offline.tests_compras_rua.ComprasTests',
    'offline.tests_listas_rua.ListasTests',
    'offline.tests_descarga_rua.DescargaRuaTests.test_pedido_idempotente_concorrente_sem_estoque_ou_financeiro',
    'offline.tests_recuperacao_vendas.RecoveryTests',
    'offline.tests_suspension_js.SuspensionJavaScriptTests.test_envio_online_sem_fila_e_resposta_perdida',
]


def conferir_bateria(descobertos, resultado, obrigatorios):
    if not obrigatorios or len(descobertos) != len(set(descobertos)) or set(descobertos) != obrigatorios:
        faltantes = sorted(obrigatorios - set(descobertos))
        novos = sorted(set(descobertos) - obrigatorios)
        raise RuntimeError(f'Bateria divergente. Ausentes={faltantes}, novos={novos}. Revisar inventário.')
    if (resultado.testsRun != len(obrigatorios) or resultado.skipped
            or resultado.expectedFailures or not resultado.wasSuccessful()):
        raise RuntimeError(f'Bateria incompleta ou com falha. Executados={resultado.testsRun}, '
                           f'obrigatórios={len(obrigatorios)}, pulados={len(resultado.skipped)}')


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], stderr=subprocess.PIPE, timeout=30)


def digest(data):
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def published_contents(root, revision):
    # Um unico processo Git, em vez de abrir um processo por arquivo.
    with tarfile.open(fileobj=io.BytesIO(git(root, 'archive', '--format=tar', revision))) as archive:
        return {entry.name: archive.extractfile(entry).read()
                for entry in archive if entry.isfile() and source(entry.name)}


def source(path):
    return (path.split('/')[0] in SOURCE_DIRS or
            path in {'manage.py', 'requirements.txt', 'Dockerfile', 'build.sh', 'apt.txt', 'AGENTS.md', MANIFEST})


def local_artifact(path):
    parts = Path(path).parts
    return (any(p in {'.git', '.worktrees', 'artifacts', 'diagnostics', 'secrets', 'media', 'venv', '__pycache__'} for p in parts)
            or '.backup' in path or path.endswith(('.pyc', '.log', '.sqlite3', '.zip'))
            or Path(path).name == '.env')


def reviewed_deletions(manifest, contents, changes):
    """Retirada explícita de templates, vinculada ao conteúdo da base publicada."""
    retired = manifest.get('reviewed_deletions', {})
    errors = []; valid = set()
    if not isinstance(retired, dict):
        return valid, ['Registro de exclusoes revisadas invalido.']
    for path, review in retired.items():
        if (not isinstance(path, str) or not path.endswith('.html') or '/templates/' not in path
                or not source(path) or local_artifact(path) or path not in contents):
            errors.append('Exclusao revisada fora dos templates da base publicada: ' + str(path))
            continue
        if (not isinstance(review, dict) or set(review) != {'sha256', 'reason'}
                or not isinstance(review['reason'], str) or not review['reason'].strip()
                or not isinstance(review['sha256'], str)
                or re.fullmatch('[0-9a-f]{64}', review['sha256']) is None):
            errors.append('Exclusao sem hash/justificativa de revisao: ' + path)
            continue
        if review['sha256'] != digest(contents[path]):
            errors.append('Hash da base diverge da exclusao revisada: ' + path)
            continue
        if path in changes:
            errors.append('Arquivo consta como alterado e excluido: ' + path)
            continue
        valid.add(path)
    return valid, errors


def retired_dependencies(root, paths, retired):
    names = {p.split('/templates/', 1)[1] for p in retired}
    if not names:
        return []
    errors = []
    for path in sorted(paths):
        file = root / path
        if not source(path) or local_artifact(path) or not file.is_file():
            continue
        if path.endswith('.html'):
            content = file.read_text(encoding='utf-8-sig')
            dependencies = re.findall(r"{%\s*(?:include|extends)\s+['\"]([^'\"]+)['\"]", content)
            for dependency in dependencies:
                if dependency.startswith(('./', '../')) and '/templates/' in path:
                    parent = posixpath.dirname(path.split('/templates/', 1)[1])
                    dependency = posixpath.normpath(posixpath.join(parent, dependency))
                if dependency in names:
                    errors.append(f'Dependencia de template retirado: {path} -> {dependency}')
        elif path.endswith('.py') and not Path(path).name.startswith(('test', 'conftest')):
            try:
                tree = ast.parse(file.read_text(encoding='utf-8-sig'), filename=path)
            except SyntaxError:
                errors.append('Fonte nao analisavel para validar retirada: ' + path)
                continue
            for call in ast.walk(tree):
                if not isinstance(call, ast.Call):
                    continue
                name = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, 'attr', '')
                if name not in {'render', 'render_to_string', 'get_template', 'select_template', 'TemplateResponse'}:
                    continue
                for arg in [*call.args, *(k.value for k in call.keywords)]:
                    for literal in ast.walk(arg):
                        if isinstance(literal, ast.Constant) and isinstance(literal.value, str) and literal.value in names:
                            errors.append(f'Dependencia de template retirado: {path} -> {literal.value}')
    return errors


def inspect_tree(root, manifest, *, prepare):
    """Compare todos os fontes publicados e as excecoes explicitamente revisadas."""
    errors = []
    published = manifest['published_commit']
    tracked = set(filter(None, git(root, 'ls-files', '-z').decode().split('\0')))
    contents = published_contents(root, published)
    published_paths = set(contents)
    exceptions = manifest['reviewed_changes']
    retired, retirement_errors = reviewed_deletions(manifest, contents, exceptions)
    errors.extend(retirement_errors)
    for path in sorted(published_paths | set(exceptions)):
        if not source(path) or path == MANIFEST:
            continue
        file = root / path
        if path in retired:
            if file.exists() or file.is_symlink():
                errors.append('Template retirado reapareceu: ' + path)
            if prepare and path in tracked:
                errors.append('Exclusao revisada ainda nao versionada: ' + path)
            continue
        if not file.is_file():
            errors.append('Arquivo necessario ausente/excluido: ' + path)
            continue
        expected = exceptions.get(path)
        if expected is None:
            expected = digest(contents[path])
        if digest(file.read_bytes()) != expected:
            errors.append('Diferenca sem revisao ou melhoria consolidada perdida: ' + path)
        if prepare and path not in tracked:
            errors.append('Arquivo necessario nao rastreado: ' + path)
    others = set(filter(None, git(root, 'ls-files', '--others', '--exclude-standard', '-z').decode().split('\0')))
    for path in sorted(tracked - published_paths - set(exceptions) - {MANIFEST}):
        if source(path) and not local_artifact(path):
            errors.append('Fonte rastreado novo fora da revisao: ' + path)
    for path in sorted(others):
        if source(path) and not local_artifact(path):
            if path not in exceptions and path not in published_paths and path != MANIFEST:
                errors.append('Fonte novo fora da revisao: ' + path)
            elif prepare:
                errors.append('Fonte revisado ainda nao rastreado: ' + path)
    errors.extend(retired_dependencies(root, tracked | others | published_paths | set(exceptions), retired))
    # Dependencias literais dos templates alterados/novos; Django e os testes
    # verificam imports, urls e inclusoes dinamicas com dados ficticios.
    for path in exceptions:
        file = root / path
        if not path.endswith('.html') or not file.is_file():
            continue
        content = file.read_text(encoding='utf-8')
        for kind, dependency in re.findall(r"{%\s*(include|extends|static)\s+['\"]([^'\"]+)['\"]", content):
            if kind == 'static':
                candidates = [root / 'static' / dependency] + list(root.glob('*/static/' + dependency))
            else:
                candidates = list(root.glob('*/templates/' + dependency))
            if not any(p.is_file() for p in candidates):
                errors.append(f'Dependencia ausente: {path} -> {dependency}')
    staged = git(root, 'diff', '--cached', '--name-only').decode().splitlines()
    for path in staged:
        if local_artifact(path):
            errors.append('Artefato/segredo selecionado para publicacao: ' + path)
    if prepare:
        # Um teste de pasta suja nao aprova o commit que sera enviado.
        if git(root, 'diff', '--name-only') or staged:
            errors.append('Candidato possui alteracoes sem commit; exige revisao e autorizacao do usuario.')
        if MANIFEST not in tracked:
            errors.append('Manifesto de integridade ainda nao rastreado.')
        if subprocess.run(['git', '-C', str(root), 'merge-base', '--is-ancestor', published, 'HEAD'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            errors.append('HEAD candidato nao descende da ultima publicacao; integrar sobre a base publicada.')
    return sorted(set(errors))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--auditar', action='store_true', help='Diagnostico local; NAO aprova preparacao/publicacao.')
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        manifest = json.loads((root / MANIFEST).read_text(encoding='utf-8'))
        errors = inspect_tree(root, manifest, prepare=not args.auditar)
        if not args.auditar:
            # Sem rede ou ponta atual desconhecida: falha fechada. Nao usa cache
            # origin/*, pois o fetch habitual deste repositorio e restrito.
            try:
                remote = git(root, 'ls-remote', '--exit-code', 'origin', 'refs/heads/' + BRANCH).decode().split()[0]
                if remote != manifest['published_commit']:
                    errors.append('Publicacao avancou: revisar/integrar a nova ponta antes de atualizar o manifesto.')
            except (OSError, subprocess.SubprocessError, IndexError):
                errors.append('Ponta remota nao confirmada; rede indisponivel ou branch ausente.')
            if git(root, 'branch', '--show-current').decode().strip() != BRANCH:
                errors.append('Preparacao permitida apenas na branch fixa de publicacao.')
        if errors:
            print('\n'.join('BLOQUEADO: ' + e for e in errors))
            return 1
        commands = [
            [sys.executable, '-B', '-m', 'pip', 'check'],
            [sys.executable, '-B', '-W', 'error::RuntimeWarning', 'manage.py', 'check',
             '--settings=inventario.test_settings_confiabilidade', '--fail-level=WARNING'],
            [sys.executable, '-B', '-m', 'inventario.validar_confiabilidade_postgresql', '--gate-publicacao'],
        ]
        for command in commands:
            if subprocess.run(command, cwd=root).returncode:
                print('BLOQUEADO: dependencias, check ou regressao falhou.')
                return 1
        print('AUDITORIA LOCAL OK; nao autoriza publicacao.' if args.auditar else
              'INTEGRIDADE OK. Exige autorizacao explicita do SHA. Seguir a referencia do Render em docs/git-publicacao.md e confirmar o SHA Live apos o deploy.')
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print('BLOQUEADO: nao foi possivel comprovar integridade:', type(exc).__name__)
        return 1


if __name__ == '__main__':
    sys.exit(main())

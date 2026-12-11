"""Exclusões revisadas não autorizam perdas, restaurações ou dependências órfãs."""
from django.test import SimpleTestCase
from sistema import tests_publicacao_integridade as base
from tools import publicacao_integridade as gate


class ExclusoesRevisadasTests(SimpleTestCase):
    write=base.IntegridadePublicacaoTests.write
    git=base.IntegridadePublicacaoTests.git
    errors=base.IntegridadePublicacaoTests.errors

    def setUp(self):
        base.IntegridadePublicacaoTests.setUp(self)
        self.path='estoque/templates/estoque/aposentado.html'
        self.published.clear();self.published[self.path]=b'publicado\n'
        self.tracked.clear();self.tracked.update({self.path,gate.MANIFEST})
        self.write(self.path,b'publicado\n')

    def retirar(self):
        self.manifest['reviewed_deletions']={self.path:dict(sha256=gate.digest(self.published[self.path]),
            reason='Editor aposentado; URLs redirecionam ao editor atual e POST antigo é recusado.')}
        (self.root/self.path).unlink()

    def test_retirada_exige_revisao_hash_e_commit(self):
        self.retirar()
        self.assertEqual(self.errors(),[])
        self.assertIn('nao versionada',' '.join(self.errors(prepare=True)))
        self.tracked.remove(self.path)
        self.assertEqual(self.errors(prepare=True),[])

    def test_exclusao_sem_registro_continua_bloqueada(self):
        (self.root/self.path).unlink()
        self.assertIn('ausente/excluido',' '.join(self.errors()))

    def test_hash_de_outra_base_continua_bloqueado(self):
        self.retirar();self.manifest['reviewed_deletions'][self.path]['sha256']='0'*64
        self.assertIn('Hash da base diverge',' '.join(self.errors()))

    def test_justificativa_obrigatoria(self):
        self.retirar();self.manifest['reviewed_deletions'][self.path]['reason']=' '
        self.assertIn('sem hash/justificativa',' '.join(self.errors()))

    def test_template_reaparecido_continua_bloqueado(self):
        self.retirar();self.write(self.path,b'publicado\n')
        self.assertIn('reapareceu',' '.join(self.errors()))

    def test_nao_permite_apagar_python_ou_arquivo_fora_da_base(self):
        self.retirar()
        for path in ['estoque/regra.py','estoque/templates/estoque/desconhecido.html','../fora.html']:
            self.manifest['reviewed_deletions']={path:dict(sha256='0'*64,reason='Não autorizado')}
            self.assertIn('fora dos templates da base',' '.join(self.errors()))

    def test_nao_permite_registrar_alteracao_e_exclusao_juntas(self):
        self.retirar();self.manifest['reviewed_changes'][self.path]=gate.digest(b'novo')
        self.assertIn('alterado e excluido',' '.join(self.errors()))

    def dependencia(self,path,content):
        self.write(path,content);self.published[path]=content;self.tracked.add(path)

    def test_include_e_extends_ativos_continuam_bloqueados(self):
        self.retirar()
        self.dependencia('estoque/templates/estoque/pai.html',b"{% include 'estoque/aposentado.html' %}")
        self.assertIn('Dependencia de template retirado',' '.join(self.errors()))

    def test_include_relativo_ativo_continua_bloqueado(self):
        self.retirar()
        self.dependencia('estoque/templates/estoque/pai.html',b"{% extends './aposentado.html' %}")
        self.assertIn('Dependencia de template retirado',' '.join(self.errors()))

    def test_render_python_ativo_continua_bloqueado(self):
        self.retirar()
        self.dependencia('estoque/entrada.py',b"def tela(request):\n return render(request, 'estoque/aposentado.html')\n")
        self.assertIn('Dependencia de template retirado',' '.join(self.errors()))

    def test_lista_de_templates_python_continua_bloqueada(self):
        self.retirar()
        self.dependencia('estoque/entrada.py',b"def tela():\n return select_template(['estoque/aposentado.html'])\n")
        self.assertIn('Dependencia de template retirado',' '.join(self.errors()))

    def test_comentario_historico_nao_e_dependencia_runtime(self):
        self.retirar()
        self.dependencia('estoque/entrada.py',b"# render(request, 'estoque/aposentado.html')\nvalor = 1\n")
        self.assertEqual(self.errors(),[])

    def test_registro_malformado_continua_bloqueado(self):
        self.manifest['reviewed_deletions']=[]
        self.assertIn('Registro de exclusoes revisadas invalido',' '.join(self.errors()))

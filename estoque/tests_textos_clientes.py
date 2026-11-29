"""Preventive customer formatting; real writes only in guarded isolated PostgreSQL."""
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model

from estoque.forms import ClienteForm
from estoque.models import Cliente
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque.textos_clientes import (
    capitalizar_texto, catalogo_localidades, padronizar_texto, validar_localidade,
)


class TextosClientesTests(SimpleTestCase):
    def test_javascript_real_paridade_blur_digitacao_e_bloqueio_submit(self):
        import json
        from pathlib import Path
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        from estoque.textos_clientes import configuracao_frontend
        casos = [('nome', '  JOÃO DA SILVA '), ('nome', "MARIA D'ÁVILA"),
                 ('nome', 'McDonald e iPhone'), ('nome', 'ANA-MARIA DOS SANTOS'),
                 ('cidade', 'santa barbara do para'), ('cidade', 'MOSQUEIRO'),
                 ('bairro', 'CAICAUA'), ('bairro', 'FURO DA MARINHA'),
                 ('bairro', 'chapeu virado'), ('bairro', 'vila nova do rio'),
                 ('bairro', 'genipaúba'),
                 ('logradouro', 'AV. JOÃO DE DEUS, BR-316 KM 12'),
                 ('complemento', 'bloco II'), ('referencia', 'defesa civil')]
        catalogo = catalogo_localidades([('Mosqueiro', 'Furo da Marinha'),
            ('Mosqueiro', 'Centro'), ('Santa Bárbara do Pará', 'Centro'),
            ('Mosqueiro', 'Chapéu Virado'), ('Santa Bárbara do Pará', 'Genipauba')])
        configuracao = configuracao_frontend(catalogo)
        casos = [(c, v, padronizar_texto(c, v, catalogo)) for c, v in casos]
        script = (Path(__file__).parents[1] / 'static/estoque/clientes-textos.js').read_text(encoding='utf-8')
        setup = '''
document.body.innerHTML='<form id="formCliente" novalidate></form><datalist id="localidades-cidades"></datalist><datalist id="localidades-bairros"></datalist><div id="cidade-localidade-erro"></div><div id="bairro-localidade-erro"></div><script id="padronizacao-clientes-config" type="application/json"><'+'/script>';
const form=document.querySelector('form');
''' + 'const config=' + json.dumps(configuracao) + ';' + '''
document.getElementById('padronizacao-clientes-config').textContent=JSON.stringify(config);
for(const name of [...config.campos,'email','cpf_cnpj','cep','whatsapp','numero','uf']){
 const e=document.createElement('input');e.id='id_'+name;e.name=name;
 if(config.campos.includes(name))e.dataset.padronizarCliente=name;
 form.append(e);
}
'''
        scenario = 'const cases=' + json.dumps(casos) + ';' + '''
for(const [name,value,expected] of cases){
 const e=document.getElementById('id_'+name);e.value=value;e.focus();
 e.dispatchEvent(new Event('input',{bubbles:true}));
 if(e.value!==value || document.activeElement!==e)throw Error('Typing interrupted');
 e.dispatchEvent(new Event('blur'));
 if(e.value!==expected)throw Error(name+': '+e.value+' != '+expected);
}
const protectedField=document.getElementById('id_email');protectedField.value='MiXeD@Example.com';
protectedField.dispatchEvent(new Event('blur'));
if(protectedField.value!=='MiXeD@Example.com')throw Error('Protected field changed');
const bairro=document.getElementById('id_bairro');bairro.value='|Centro';bairro.dispatchEvent(new Event('blur'));
if(bairro.value!=='|Centro'||bairro.getAttribute('aria-invalid')!=='true')throw Error('Invalid locality changed or accepted');
const event=new Event('submit',{cancelable:true,bubbles:true});form.dispatchEvent(event);
if(!event.defaultPrevented || document.activeElement!==bairro)throw Error('Invalid submission accepted');
bairro.value='vila nova';bairro.dispatchEvent(new Event('input',{bubbles:true}));
if(bairro.hasAttribute('aria-invalid'))throw Error('Error not cleared');
document.getElementById('id_cidade').value='MOSQUEIRO';document.getElementById('id_cidade').dispatchEvent(new Event('blur'));
if([...document.querySelectorAll('#localidades-bairros option')].some(e=>e.value==='Centro'))throw Error('Mixed locality suggestion');
return true;
'''
        self.assertTrue(SuspensionJavaScriptTests().evaluate(setup + script + scenario))

    def test_particulas_acentos_nomes_compostos_e_grafias_especiais(self):
        for original, esperado in [
            ('  JOÃO   DA SILVA ', 'João da Silva'),
            ('ana-maria DOS santos', 'Ana-Maria dos Santos'),
            ("MARIA D'ÁVILA", "Maria d'Ávila"),
            ('McDonald e iPhone', 'McDonald e iPhone'),
            ('AV. joão DE DEUS, BR-316 KM 12', 'Av. João de Deus, BR-316 KM 12'),
            ('residencial II bloco a', 'Residencial II Bloco A'),
            ('defesa civil', 'Defesa Civil'), ('Liv', 'Liv'),
        ]:
            with self.subTest(original=original):
                self.assertEqual(capitalizar_texto(original), esperado)

    def test_canonicas_sem_inventar_acentos_ou_transferir_localidades(self):
        for campo, original, esperado in [
            ('cidade', ' santa   barbara do para ', 'Santa Bárbara do Pará'),
            ('cidade', 'MOSQUEIRO', 'Mosqueiro'),
            ('bairro', 'CAICAUA', 'Caiçaua'), ('bairro', 'centro', 'Centro'),
            ('bairro', 'FURO DA MARINHA', 'Furo da Marinha'),
            ('bairro', 'vila nova do rio', 'Vila Nova do Rio'),
            ('nome', 'JOAO', 'Joao'),
        ]:
            self.assertEqual(padronizar_texto(campo, original), esperado)
        catalogo = catalogo_localidades([
            ('MOSQUEIRO', 'FURO DA MARINHA'), ('Mosqueiro', 'Centro'),
            ('Santa Bárbara do Pará', 'Centro'), ('Mosqueiro', '|Centro'),
            ('Mosqueiro', 'Chapéu Virado'),
        ])
        self.assertEqual(padronizar_texto('bairro', 'chapeu virado', catalogo), 'Chapéu Virado')
        self.assertNotIn('centro', catalogo['bairros_por_cidade']['mosqueiro'])
        self.assertIn('centro', catalogo['bairros_por_cidade']['santa barbara do para'])
        self.assertNotIn('|centro', catalogo['bairro'])
        antigos = catalogo_localidades([('Santa Bárbara do Pará', 'Genipauba')])
        self.assertEqual(padronizar_texto('bairro', 'genipaúba', antigos), 'Genipaúba')
        variantes = catalogo_localidades([('Cidade Teste', 'CHAPEU VIRADO'),
                                         ('Cidade Teste', 'Chapéu Virado')])
        self.assertEqual(padronizar_texto('bairro', 'chapeu virado', variantes), 'Chapéu Virado')

    def test_campos_nao_textuais_nao_sao_alterados(self):
        for campo in ['email', 'cpf_cnpj', 'cep', 'whatsapp', 'telefone_alternativo',
                      'numero', 'uf', 'chave_pix', 'senha', 'codigo_legado']:
            self.assertEqual(padronizar_texto(campo, '  AbC123  '), '  AbC123  ')

    def test_caracteres_invalidos_sao_rejeitados_sem_remocao_silenciosa(self):
        for valor in ['|Centro', 'Centro|', '<bairro>', 'Centro\x00', 'Vila\u200b Nova',
                      'Bairro\\Outro', 'Vila 🏠', 'Vila\nNova']:
            with self.subTest(valor=valor), self.assertRaises(ValidationError):
                padronizar_texto('bairro', valor)
        for valor in ["Pau D’Arco", 'Vila São João II', 'Km 12,5', 'Área Rural / Sede', '']:
            validar_localidade(valor, 'bairro')


class TextosClientesBancoTests(PostgreSQLIsoladoTests, TestCase):
    def test_formulario_cria_e_edita_sem_javascript(self):
        form = ClienteForm({'nome': '  MARIA DA SILVA ', 'cidade': 'santa barbara do para',
                            'bairro': 'CAICAUA', 'status_credito': 'liberado',
                            'logradouro': 'rua DAS flores', 'complemento': 'bloco II',
                            'referencia': 'ao LADO DA escola', 'ativo': 'on'})
        self.assertTrue(form.is_valid(), form.errors)
        cliente = form.save()
        self.assertEqual((cliente.nome, cliente.cidade, cliente.bairro),
                         ('Maria da Silva', 'Santa Bárbara do Pará', 'Caiçaua'))
        self.assertEqual(cliente.logradouro, 'Rua das Flores')
        self.assertEqual(cliente.complemento, 'Bloco II')
        form = ClienteForm({'nome': cliente.nome, 'cidade': 'MOSQUEIRO',
                            'bairro': 'FURO DA MARINHA', 'status_credito': 'liberado'},
                           instance=cliente)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        cliente.refresh_from_db()
        self.assertEqual((cliente.cidade, cliente.bairro), ('Mosqueiro', 'Furo da Marinha'))

    def test_formulario_e_modelo_rejeitam_localidade_invalida(self):
        for campo in ['cidade', 'bairro']:
            form = ClienteForm({'nome': 'Teste isolado', campo: '|Centro',
                                'status_credito': 'liberado'})
            self.assertFalse(form.is_valid())
            self.assertIn(campo, form.errors)
            self.assertEqual(len(form.errors[campo]), 1)
            with self.assertRaises(ValidationError) as erro:
                Cliente.objects.create(nome='Teste isolado', **{campo: '|Centro'})
            self.assertIn(campo, erro.exception.message_dict)

    def test_salvamento_direto_padroniza_sem_alterar_campos_protegidos(self):
        cliente = Cliente.objects.create(nome='MARIA DE SOUZA', cidade='MOSQUEIRO',
            bairro='centro', email='Nome.Sobrenome@Example.com', uf='pA',
            numero=' 12 A ', cep='66000-000', whatsapp='(91) 99999-1234')
        self.assertEqual(cliente.nome, 'Maria de Souza')
        self.assertEqual(cliente.cidade, 'Mosqueiro')
        self.assertEqual(cliente.bairro, 'Centro')
        self.assertEqual(cliente.email, 'Nome.Sobrenome@Example.com')
        self.assertEqual(cliente.uf, 'pA')
        self.assertEqual(cliente.numero, ' 12 A ')
        self.assertEqual(cliente.whatsapp, '(91) 99999-1234')

    def test_status_e_edicao_de_outro_campo_preservam_grafias_legadas(self):
        cliente = Cliente.objects.create(nome='Cadastro isolado', cidade='Mosqueiro', bairro='Centro')
        Cliente.objects.filter(pk=cliente.pk).update(nome='NOME LEGADO', cidade='MOSQUEIRO', bairro='|Centro')
        cliente.refresh_from_db()
        cliente.ativo = False
        cliente.save(update_fields=['ativo'])
        cliente.refresh_from_db()
        self.assertEqual((cliente.nome, cliente.cidade, cliente.bairro),
                         ('NOME LEGADO', 'MOSQUEIRO', '|Centro'))
        # Existing valid spellings also stay untouched when a different field is saved.
        Cliente.objects.filter(pk=cliente.pk).update(bairro='centro')
        cliente.refresh_from_db()
        cliente.observacoes = 'Observação atualizada'
        cliente.save()
        cliente.refresh_from_db()
        self.assertEqual((cliente.nome, cliente.cidade, cliente.bairro),
                         ('NOME LEGADO', 'MOSQUEIRO', 'centro'))

    def test_catalogo_usa_uma_consulta_e_nao_cria_localidades(self):
        from estoque.textos_clientes import localidades_existentes
        Cliente.objects.create(nome='Cliente isolado', cidade='Vila Teste', bairro='Área Nova')
        with self.assertNumQueries(1):
            catalogo = localidades_existentes()
        self.assertIn('vila teste', catalogo['cidade'])
        self.assertEqual(catalogo['bairros_por_cidade']['vila teste']['area nova'], 'Área Nova')

    def test_view_cadastro_exibe_configuracao_erros_e_preserva_token_duplicidade(self):
        admin = get_user_model().objects.create_superuser('textos-isolado', '', 'teste')
        self.client.force_login(admin)
        response = self.client.get('/estoque/clientes/')
        self.assertContains(response, 'padronizacao-clientes-config')
        self.assertContains(response, 'localidades-bairros')
        response = self.client.post('/estoque/clientes/', {'nome': 'Nome isolado',
            'cidade': '|Centro', 'status_credito': 'liberado', 'form_token': 'textos-token'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'caractere não permitido')
        self.assertFalse(Cliente.objects.filter(nome='Nome Isolado').exists())

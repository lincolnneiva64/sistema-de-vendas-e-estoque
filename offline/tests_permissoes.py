from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import IntegrityError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from estoque.models import Cliente, Funcionario
from .browser_support import Chrome
from .models import ClienteVendedor, ConfiguracaoVendedor, HistoricoVendedor
from .permissoes import PERMISSOES_INICIAIS
from .tests_sales_browser import CHROME

User = get_user_model()


class Cenario:
    def setUp(self):
        super().setUp()
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        self.assertEqual(connection.settings_dict['NAME'], 'inventario_confiabilidade')
        self.assertEqual(connection.settings_dict['USER'], 'inventario_fixture')
        self.admin = User.objects.create_superuser('admin-configuracao')
        self.client.force_login(self.admin)
        self.pessoa = Funcionario.objects.create(nome='Funcionária isolada')
        self.cliente = Cliente.objects.create(nome='Cliente isolado')
        self.url = reverse('rua_permissoes')
        self.ficha = self.url + '?funcionario=' + str(self.pessoa.pk)
        self.busca = reverse('rua_clientes') + '?q=isolado'
        self.dados = dict(funcionario=self.pessoa.pk, revisao=0, abrangencia='selecionados',
                          ativo='on', inicio='2027-01-04', fim='2027-01-31', dias=[0,2,4],
                          entrada='08:00', saida='17:00',
                          clientes=[self.cliente.pk], permissoes=PERMISSOES_INICIAIS)


class ConfiguracaoTests(Cenario, TestCase):
    def test_nova_ficha_belem_perfil_e_bloqueio(self):
        instante = datetime(2027, 1, 3, 16, 42, 59, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=instante):
            r = self.client.get(self.ficha)
        self.assertContains(r, 'value="2027-01-03"', count=2)
        self.assertContains(r, 'value="13:42"')
        self.assertContains(r, 'value="16:42"')
        self.assertEqual(r.context['selecionados'], [6])
        self.assertCountEqual(r.context['marcados'], [
            'clientes','atendimento','produtos','precos','disponibilidade',
            'sugestoes','oportunidades','destaques','pedidos','vendas','debitos','recebimentos'])
        self.assertFalse(r.context['plano'].ativo)
        self.assertIsNone(r.context['plano'].conta_id)
        self.assertFalse(r.context['carteira'])
        self.assertFalse(r.context['todos'])
        self.assertFalse(ConfiguracaoVendedor.objects.exists())
        self.assertFalse(HistoricoVendedor.objects.exists())

    def test_virada_em_belem_e_reabertura(self):
        for minuto, entrada, saida in [(0, '21:00','00:00'), (179,'23:59','02:59')]:
            with self.subTest(entrada=entrada):
                instante = datetime(2027,1,1,minuto//60,minuto%60,tzinfo=timezone.utc)
                with patch('django.utils.timezone.now', return_value=instante):
                    r = self.client.get(self.ficha)
                self.assertContains(r, 'value="2026-12-31"', count=2)
                self.assertContains(r, f'value="{entrada}"')
                self.assertContains(r, f'value="{saida}"')
                self.assertEqual(r.context['selecionados'], [3])
        dados = dict(self.dados, inicio='2026-12-31', fim='2026-12-31', dias=[3],
                     entrada='23:59', saida='01:59', permissoes=['clientes'])
        self.assertEqual(self.client.post(self.url, dict(dados, saida='23:59')).status_code,400)
        self.assertEqual(self.client.post(self.url, dados).status_code,200)
        r = self.client.get(self.ficha)
        self.assertContains(r, 'value="2026-12-31"', count=2)
        self.assertContains(r, 'value="01:59"')
        self.assertEqual(r.context['marcados'], ['clientes'])
        self.assertIsNone(r.context['plano'].conta_id)
        self.assertEqual(HistoricoVendedor.objects.count(),1)

    def test_valores_vazios_gravados_nao_recebem_padrao(self):
        dados = dict(funcionario=self.pessoa.pk, revisao=0, abrangencia='selecionados')
        self.assertEqual(self.client.post(self.url,dados).status_code,200)
        r = self.client.get(self.ficha)
        for campo in ('inicio','fim','entrada','saida'):
            self.assertIsNone(getattr(r.context['plano'],campo))
        self.assertEqual(r.context['selecionados'],[])
        self.assertEqual(r.context['marcados'],[])
        self.assertFalse(r.context['todos'])
        self.assertEqual(HistoricoVendedor.objects.count(),1)

    def test_todos_explicito_preserva_vinculos_e_historico(self):
        self.assertEqual(self.client.post(self.url,self.dados).json()['revisao'],1)
        vinculo = ClienteVendedor.objects.get()
        dados = dict(self.dados,revisao=1,abrangencia='todos',clientes=[])
        self.assertEqual(self.client.post(self.url,dados).json()['revisao'],2)
        r = self.client.get(self.ficha)
        self.assertTrue(r.context['todos'])
        self.assertEqual(ClienteVendedor.objects.get().pk,vinculo.pk)
        self.assertEqual([h['todos'] for h in r.context['historico']], [True,False])
        self.assertEqual(self.client.post(self.url,dict(dados,revisao=2)).json()['revisao'],2)
        self.assertEqual(self.client.post(self.url,dict(self.dados,revisao=2)).json()['revisao'],3)
        r = self.client.get(self.ficha)
        self.assertFalse(r.context['todos'])
        self.assertEqual([h['todos'] for h in r.context['historico']], [False,True,False])
        self.assertEqual(ClienteVendedor.objects.get().pk,vinculo.pk)
        for h in HistoricoVendedor.objects.all():
            self.assertEqual(h.dados['clientes'], [self.cliente.pk])
            self.assertEqual('todos_clientes' in h.dados['permissoes'], h.revisao==2)

    def test_vazio_nunca_autoriza_todos_automaticamente(self):
        for mudanca in (dict(abrangencia=''),dict(abrangencia='invalida'),
                        dict(abrangencia=['selecionados','todos']),dict(permissoes=['todos_clientes'])):
            self.assertEqual(self.client.post(self.url,dict(self.dados,**mudanca)).status_code,400)
        dados = dict(self.dados,clientes=[])
        for i, modo in enumerate(('selecionados','todos','selecionados')):
            r = self.client.post(self.url,dict(dados,revisao=i,abrangencia=modo))
            self.assertEqual(r.json()['revisao'],i+1)
            self.assertEqual(self.client.get(self.ficha).context['todos'],modo=='todos')
            self.assertFalse(ClienteVendedor.objects.exists())

    def test_acesso_exclusivo_e_shell_publico(self):
        self.assertContains(self.client.get('/modo-rua/'), self.url)
        self.assertNotContains(self.client.get('/modo-rua/shell/'), self.url)
        self.assertContains(self.client.get(self.ficha), self.pessoa.nome)
        self.assertEqual(self.client.get(self.busca).json()['clientes'][0]['id'], self.cliente.pk)
        sem_csrf = Client(enforce_csrf_checks=True)
        sem_csrf.force_login(self.admin)
        self.assertEqual(sem_csrf.post(self.url,self.dados).status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get(self.ficha).status_code,302)
        for staff, superuser in ((True,False),(False,True),(False,False)):
            u = User.objects.create_user(str(staff)+str(superuser),is_staff=staff,is_superuser=superuser)
            self.client.force_login(u)
            for url in (self.ficha, self.busca):
                self.assertEqual(self.client.get(url).status_code,403)
            self.assertEqual(self.client.post(self.url,self.dados).status_code,403)
        self.assertFalse(ConfiguracaoVendedor.objects.exists())

    @patch('offline.permissoes.instalado',return_value=False)
    def test_previa_sem_gravacao(self, _):
        self.assertContains(self.client.get(self.ficha),'Prévia sem gravação')
        self.assertEqual(self.client.post(self.url,self.dados).status_code,409)
        self.assertFalse(User.objects.filter(username='treinamento').exists())
        self.assertFalse(ConfiguracaoVendedor.objects.exists())

    def test_conta_inativa_carteira_bloqueio_e_historico(self):
        self.assertEqual(self.client.post(self.url,self.dados).json()['revisao'],1)
        plano = ConfiguracaoVendedor.objects.get()
        self.assertIsNone(plano.conta_id)
        self.assertTrue(plano.ativo)
        self.assertFalse(plano.aparelho)
        self.assertIsNone(plano.dispositivo)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(plano.funcionario,self.pessoa)
        self.assertEqual(ClienteVendedor.objects.get().cliente,self.cliente)
        self.assertContains(self.client.get(self.ficha),self.cliente.nome)
        self.assertEqual(self.client.post(self.url,self.dados).status_code,409)
        editar = dict(self.dados,revisao=1,ativo='',
                      clientes=[],permissoes=['clientes'])
        self.assertEqual(self.client.post(self.url,editar).json()['revisao'],2)
        self.assertFalse(ClienteVendedor.objects.exists())
        self.assertFalse(ConfiguracaoVendedor.objects.get().ativo)
        antes,depois = HistoricoVendedor.objects.order_by('revisao')
        self.assertEqual(antes.dados['clientes'],[self.cliente.pk])
        self.assertEqual(depois.dados['permissoes'],['clientes'])
        self.assertEqual(depois.administrador,self.admin)
        self.assertEqual(self.client.post(self.url,dict(editar,revisao=2)).json()['revisao'],2)

    def test_validacoes_e_rollback(self):
        for mudanca in (dict(fim='2026-12-31'),dict(saida='07:00'),dict(dias=[7]),dict(dias=[]),
                        dict(permissoes=['admin']),dict(dispositivo='inválido'),dict(clientes=[999999]),
                        dict(nova_conta='',conta=self.admin.pk),dict(nova_conta=self.admin.username)):
            with self.subTest(mudanca=mudanca):
                r = self.client.post(self.url,dict(self.dados,**mudanca))
                self.assertIn(r.status_code,(400,409))
        self.assertFalse(ConfiguracaoVendedor.objects.exists())
        self.assertFalse(User.objects.filter(username='treinamento').exists())

    def test_vinculos_existentes_preservados_e_ocultos(self):
        conta = User.objects.create_user('vinculo-privado',is_active=False)
        dispositivo = uuid4()
        plano = ConfiguracaoVendedor.objects.create(
            funcionario=self.pessoa, conta=conta, aparelho='Celular reservado',
            dispositivo=dispositivo, revisao=1, permissoes=['produtos'])
        anterior = dict(login=conta.username, conta=conta.pk, aparelho=plano.aparelho,
                        dispositivo=str(dispositivo), permissoes=['produtos'])
        h = HistoricoVendedor.objects.create(configuracao=plano, revisao=1,
                                            administrador=self.admin, dados=anterior)
        dados = dict(self.dados, revisao=1)
        for chave,valor in [('conta',self.admin.pk), ('conta_id',self.admin.pk),
                            ('nova_conta','outra'), ('aparelho','outro'), ('dispositivo',str(uuid4()))]:
            self.assertEqual(self.client.post(self.url,dict(dados, **{chave:valor})).status_code,400)
        self.assertEqual(self.client.post(self.url,dados).json()['revisao'],2)
        plano.refresh_from_db()
        self.assertEqual((plano.conta_id,plano.aparelho,plano.dispositivo),
                         (conta.pk,'Celular reservado',dispositivo))
        self.assertFalse(plano.conta.is_active)
        self.assertFalse(plano.conta.has_usable_password())
        self.assertFalse(plano.conta.get_all_permissions())
        self.assertFalse(self.client.login(username=conta.username,password=''))
        h.refresh_from_db()
        self.assertEqual(h.dados,anterior)
        atual = HistoricoVendedor.objects.get(revisao=2).dados
        html = self.client.get(self.ficha)
        for k in ('aparelho','dispositivo','login'):
            self.assertEqual(atual[k],anterior[k])
            self.assertNotContains(html, anterior[k])
        for texto in ('Conta individual','Criar login','Aparelho autorizado','Vendedor em treinamento',
                      'name="conta"', 'name="nova_conta"', 'name="aparelho"', 'name="dispositivo"'):
            self.assertNotContains(html, texto)
        self.assertEqual(User.objects.count(),2)

    def test_exclusividade_aparelho_e_conta(self):
        u = User.objects.create_user('inativo',is_active=False)
        aparelho = uuid4()
        ConfiguracaoVendedor.objects.create(funcionario=self.pessoa,conta=u,dispositivo=aparelho,revisao=1)
        outra = Funcionario.objects.create(nome='Outra')
        for vinculo in (dict(conta=u),dict(dispositivo=aparelho)):
            with self.assertRaises(IntegrityError), transaction.atomic():
                ConfiguracaoVendedor.objects.create(funcionario=outra,revisao=1,**vinculo)
        self.assertEqual(ConfiguracaoVendedor.objects.count(),1)

    def test_administradores_independentes_da_ficha(self):
        for nome in ('Lincoln','Roseli'):
            admin = User.objects.create_superuser(nome,password='teste')
            pessoa = Funcionario.objects.create(nome=nome)
            self.client.force_login(admin)
            antes = User.objects.values().get(pk=admin.pk)
            for revisao,ativo in enumerate(('on','')):
                dados = dict(self.dados,funcionario=pessoa.pk,revisao=revisao,ativo=ativo)
                self.assertEqual(self.client.post(self.url,dados).status_code,200)
                self.assertEqual(User.objects.values().get(pk=admin.pk),antes)
                self.assertTrue(self.client.get(self.url).wsgi_request.user.is_superuser)
                self.assertContains(self.client.get('/modo-rua/'), self.url)
                self.assertIsNone(ConfiguracaoVendedor.objects.get(funcionario=pessoa).conta_id)


class EstruturaTests(Cenario, TransactionTestCase):
    def test_migration_em_esquema_descartavel(self):
        loader = MigrationLoader(None)
        migration = loader.get_migration('offline','0007_configuracao_vendedor')
        state = loader.project_state([('offline', migration.name)], at_end=False)
        with transaction.atomic(), connection.cursor() as c:
            c.execute('CREATE SCHEMA teste_vendedores')
            c.execute('SET LOCAL search_path TO teste_vendedores, public')
            try:
                with connection.schema_editor() as editor:
                    migration.apply(state,editor)
                c.execute("SELECT tablename FROM pg_tables WHERE schemaname='teste_vendedores'")
                self.assertEqual({r[0] for r in c.fetchall()}, {m._meta.db_table for m in
                    (ConfiguracaoVendedor,ClienteVendedor,HistoricoVendedor)})
                self.assertEqual(self.client.post(self.url,self.dados).status_code,200)
                self.assertEqual(HistoricoVendedor.objects.count(),1)
            finally:
                transaction.set_rollback(True)


class TelaTests(Cenario, StaticLiveServerTestCase):
    @patch('offline.permissoes.instalado',return_value=False)
    def test_previa_no_navegador(self, _):
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = Chrome(CHROME,perfil).start()
            try:
                t = chrome.tab()
                cookie = settings.SESSION_COOKIE_NAME
                t.call('Network.setCookie',dict(name=cookie,value=self.client.cookies[cookie].value,
                                                url=self.live_server_url))
                t.call('Page.navigate',dict(url=self.live_server_url+'/modo-rua/'))
                t.wait("!!document.querySelector('a[href=\"/modo-rua/funcionarios/\"]')")
                t.evaluate("document.querySelector('a[href=\"/modo-rua/funcionarios/\"]').click()")
                t.wait("document.readyState==='complete' && !!document.querySelector('#funcionario')")
                t.evaluate("const f=document.querySelector('#funcionario');f.selectedIndex=1;f.dispatchEvent(new Event('change'))")
                t.wait("document.readyState==='complete' && !!document.querySelector('#plano')")
                t.evaluate("document.querySelector('#ativo').click();document.querySelector('[value=vendas]').click()")
                self.assertTrue(t.evaluate("document.querySelector('#salvar').disabled"))
                self.assertTrue(t.evaluate("document.body.innerText.includes('Prévia sem gravação')"))
                self.assertFalse(ConfiguracaoVendedor.objects.exists())
            finally:
                chrome.stop()

    def test_alternar_abrangencia_no_navegador(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = Chrome(CHROME,perfil).start()
            try:
                t = chrome.tab()
                cookie = settings.SESSION_COOKIE_NAME
                t.call('Network.setCookie',dict(name=cookie,value=self.client.cookies[cookie].value,
                                                url=self.live_server_url))
                t.call('Page.navigate',dict(url=self.live_server_url+self.ficha))
                t.wait("document.readyState==='complete' && !!document.querySelector('#plano')")
                t.evaluate("window.el=id=>document.getElementById(id);true")
                self.assertTrue(t.evaluate("el('selecionados').checked && !el('carteira').children.length"))
                t.evaluate("el('todos').click()")
                self.assertTrue(t.evaluate("!el('pesquisa').getClientRects().length && !el('salvar').disabled"))
                t.evaluate("el('salvar').click()")
                t.wait("document.querySelector('[name=revisao]')?.value==='1' && document.readyState==='complete'")
                t.evaluate("window.el=id=>document.getElementById(id);true")
                self.assertTrue(t.evaluate("el('todos').checked && !el('pesquisa').getClientRects().length"))
                t.evaluate("el('selecionados').click()")
                self.assertTrue(t.evaluate("!!el('pesquisa').getClientRects().length && !el('carteira').children.length"))
                t.evaluate("el('salvar').click()")
                t.wait("document.querySelector('[name=revisao]')?.value==='2'")
                self.assertTrue(t.evaluate("document.querySelector('#selecionados').checked"))
            finally:
                chrome.stop()

    def test_tela(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = Chrome(CHROME,perfil).start()
            try:
                t = chrome.tab()
                t.call('Network.enable')
                t.call('Network.setBlockedURLs',dict(urls=['https://*']))
                cookie = settings.SESSION_COOKIE_NAME
                t.call('Network.setCookie',dict(name=cookie,value=self.client.cookies[cookie].value,
                                                url=self.live_server_url))
                t.call('Page.navigate',dict(url=self.live_server_url+self.url))
                t.wait("document.readyState==='complete' && !!document.querySelector('#funcionario')")
                t.evaluate("const f=document.querySelector('#funcionario');f.selectedIndex=1;f.dispatchEvent(new Event('change'))")
                t.wait("document.readyState==='complete' && !!document.querySelector('#plano')")
                t.evaluate("""window.el=id=>document.getElementById(id);
                    el('pesquisa').value='isolado';el('pesquisa').dispatchEvent(new Event('input'));true""")
                t.wait("!!document.querySelector('#resultados button')")
                t.evaluate("""document.querySelector('#resultados button').click();
                    document.querySelector('[value=vendas]').click();true""")
                self.assertTrue(t.evaluate("""!el('historico').open && !el('treinar') && !el('perfil') &&
                    !document.querySelector('[value=vendas]').checked &&
                    el('situacao').textContent==='Acesso bloqueado' && el('situacao').classList.contains('text-danger')"""))
                t.evaluate("el('ativo').click();true")
                self.assertTrue(t.evaluate("""el('situacao').textContent==='Acesso autorizado' &&
                    el('situacao').classList.contains('text-success')"""))
                for w in (1280,390):
                    t.call('Emulation.setDeviceMetricsOverride',dict(width=w,height=840,deviceScaleFactor=1,mobile=w<500))
                    self.assertTrue(t.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                t.evaluate("""el('salvar').click();true""")
                t.wait("document.querySelector('#status')?.textContent.includes('salva')")
                t.wait("!!document.querySelector('#historico details')")
                self.assertTrue(t.evaluate("""!document.querySelector('#historico').open &&
                    document.querySelector('#ativo').checked && !document.querySelector('[value=vendas]').checked"""))
                self.assertEqual(ClienteVendedor.objects.get().cliente,self.cliente)
                self.assertEqual(User.objects.count(),1)
                self.assertTrue(t.evaluate("document.getElementById('salvar').disabled"))
            finally:
                chrome.stop()

"""Classificação opcional; gravações e migration apenas em PostgreSQL descartável."""
import importlib
import json
import time
import os
import subprocess
import sys
import base64
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection, transaction, IntegrityError
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline.browser_support import Chrome

from .compatibilidade_segmentos_clientes import _schema_disponivel, segmentos_disponiveis
from .forms import ClienteForm
from .models import Cliente, SegmentoComercial, Produto, Compra, Venda, ContaReceber

MIGRATION = 'estoque.migrations.0140_cliente_segmentos_comerciais'


class SegmentosFixture:
    def setUp(self):
        super().setUp()
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'], 'inventario_fixture')
        _schema_disponivel.cache_clear()
        self.usuario = get_user_model().objects.create_superuser('segmentos-teste', '', 'teste')
        self.client.force_login(self.usuario)
        SegmentoComercial.objects.bulk_create([
            SegmentoComercial(nome=n) for n in importlib.import_module(MIGRATION).SEGMENTOS_INICIAIS])
        self.bar = SegmentoComercial.objects.get(nome='Bar')
        self.lanchonete = SegmentoComercial.objects.get(nome='Lanchonete')
        self.cliente = Cliente.objects.create(nome='Cliente de teste', ativo=True)

    def tearDown(self):
        _schema_disponivel.cache_clear()
        super().tearDown()

    def dados(self, **extra):
        return dict(nome='Cliente novo de teste', status_credito='liberado', ativo='on',
                    segmentos_presentes='1', **extra)


class SegmentosClienteTests(SegmentosFixture, TestCase):
    def test_criar_multiplos_editar_e_remover_todos(self):
        url=reverse('estoque:clientes')
        dados=self.dados(segmentos=[self.bar.pk,self.lanchonete.pk])
        self.assertEqual(self.client.post(url,dados).status_code,302)
        cliente=Cliente.objects.exclude(pk=self.cliente.pk).get()
        self.assertEqual(set(cliente.segmentos_comerciais.all()),{self.bar,self.lanchonete})
        dados.update(cliente_id=cliente.pk,segmentos=[self.bar.pk])
        self.assertEqual(self.client.post(url,dados).status_code,302)
        self.assertEqual(list(cliente.segmentos_comerciais.all()),[self.bar])
        dados.pop('segmentos')
        self.assertEqual(self.client.post(url,dados).status_code,302)
        self.assertFalse(cliente.segmentos_comerciais.exists())

    def test_opcional_cliente_sem_classificacao_e_post_antigo_preserva(self):
        dados=self.dados();self.client.post(reverse('estoque:clientes'),dados)
        cliente=Cliente.objects.exclude(pk=self.cliente.pk).get()
        self.assertFalse(cliente.segmentos_comerciais.exists())
        cliente.segmentos_comerciais.add(self.bar)
        dados.update(cliente_id=cliente.pk);dados.pop('segmentos_presentes')
        self.client.post(reverse('estoque:clientes'),dados)
        self.assertEqual(list(cliente.segmentos_comerciais.all()),[self.bar])

    def test_ids_invalidos_nao_salvam_cliente(self):
        antes=Cliente.objects.count()
        r=self.client.post(reverse('estoque:clientes'),self.dados(segmentos=['99999999']))
        self.assertEqual(r.status_code,200)
        self.assertIn('segmentos',r.context['form'].errors)
        self.assertEqual(Cliente.objects.count(),antes)

    def test_formulario_duplicado_nao_duplica_cliente_ou_vinculos(self):
        dados=self.dados(segmentos=[self.bar.pk,self.bar.pk],form_token='segmento-token')
        for _ in range(2):self.assertEqual(self.client.post(reverse('estoque:clientes'),dados).status_code,302)
        self.assertEqual(Cliente.objects.count(),2)
        self.assertEqual(Cliente.segmentos_comerciais.through.objects.count(),1)

    def test_salvar_vinculos_falha_reverte_cadastro(self):
        antes=Cliente.objects.count()
        self.client.raise_request_exception=False
        with patch.object(ClienteForm,'_save_m2m',side_effect=RuntimeError('falha descartavel')):
            r=self.client.post(reverse('estoque:clientes'),self.dados(segmentos=[self.bar.pk]))
        self.assertEqual(r.status_code,500)
        self.assertEqual(Cliente.objects.count(),antes)

    def test_filtros_multiplos_sem_inflar_vendas_e_nao_classificados(self):
        self.cliente.segmentos_comerciais.add(self.bar,self.lanchonete)
        outro=Cliente.objects.create(nome='Sem segmento')
        for _ in range(2):Venda.objects.create(cliente=self.cliente,data_venda='2026-12-04',total=10)
        url=reverse('estoque:clientes_consulta')
        r=self.client.get(url,{'segmento':self.bar.pk})
        self.assertEqual([c.pk for c in r.context['clientes']],[self.cliente.pk])
        self.assertEqual(r.context['clientes'][0].total_vendas,2)
        self.assertContains(r,'Bar');self.assertContains(r,'Lanchonete')
        r=self.client.get(url,{'segmento':'sem'})
        self.assertEqual([c.pk for c in r.context['clientes']],[outro.pk])
        r=self.client.post(url+'?segmento='+str(self.bar.pk),{'acao':'alternar_status','cliente_id':self.cliente.pk,'ativo':'0'})
        self.assertEqual(r.status_code,302);self.assertIn('segmento=',r['Location'])

    def test_novos_segmentos_sem_codigo_inativos_preservados_e_nome_unico(self):
        novo=SegmentoComercial.objects.create(nome='  Loja de   variedades ')
        self.assertEqual(novo.nome,'Loja de variedades')
        with transaction.atomic(),self.assertRaises(IntegrityError):
            SegmentoComercial.objects.create(nome='BAR')
        novo.ativo=False;novo.save(update_fields=['ativo'])
        self.cliente.segmentos_comerciais.add(novo)
        form=ClienteForm(instance=self.cliente)
        self.assertIn(novo.pk,list(form.fields['segmentos'].queryset.values_list('pk',flat=True)))
        outro=ClienteForm();self.assertNotIn(novo.pk,list(outro.fields['segmentos'].queryset.values_list('pk',flat=True)))

    def test_cobranca_so_altera_whatsapp(self):
        self.cliente.segmentos_comerciais.add(self.bar)
        url=reverse('estoque:clientes')+f'?origem=cobranca&cliente={self.cliente.pk}'
        r=self.client.post(url,dict(cliente_id=self.cliente.pk,whatsapp='91988887777',segmentos=[self.lanchonete.pk],segmentos_presentes='1'))
        self.assertEqual(r.status_code,302)
        self.assertEqual(list(self.cliente.segmentos_comerciais.all()),[self.bar])

    def test_autenticacao_permissoes_e_csrf_preservados(self):
        from django.test import Client
        anon=Client();self.assertNotEqual(anon.get(reverse('estoque:clientes')).status_code,200)
        protegido=Client(enforce_csrf_checks=True);protegido.force_login(self.usuario)
        self.assertEqual(protegido.post(reverse('estoque:clientes'),self.dados(segmentos=[self.bar.pk])).status_code,403)
        comum=get_user_model().objects.create_user('sem-permissao',password='teste')
        anon.force_login(comum)
        self.assertNotEqual(anon.get(reverse('admin:estoque_segmentocomercial_add')).status_code,200)
        self.assertEqual(self.client.get(reverse('admin:estoque_segmentocomercial_add')).status_code,200)

    @override_settings(CLIENTES_SEGMENTOS_COMERCIAIS_DISPONIVEIS=False)
    def test_sem_migration_formulario_e_consulta_permanecem_funcionais(self):
        self.assertNotIn('segmentos',ClienteForm(instance=self.cliente).fields)
        r=self.client.get(reverse('estoque:clientes_consulta'))
        self.assertEqual(r.status_code,200);self.assertNotContains(r,'id="filtroSegmentoClientes"')

    def test_consultas_constantes_e_sem_alterar_financeiro_ou_estoque(self):
        medidas=[];url=reverse('estoque:clientes_consulta')
        self.cliente.segmentos_comerciais.add(self.bar,self.lanchonete)
        self.client.get(url)
        for n in (1,50):
            if n>1:
                for i in range(49):
                    c=Cliente.objects.create(nome=f'Cliente lote {i:02}')
                    c.segmentos_comerciais.add(self.bar,self.lanchonete)
            inicio=time.perf_counter()
            with CaptureQueriesContext(connection) as sql:r=self.client.get(url)
            medidas.append(dict(clientes=n,sql=len(sql),ms=round((time.perf_counter()-inicio)*1000,2)))
            self.assertEqual(r.status_code,200)
        self.assertEqual(medidas[0]['sql'],medidas[1]['sql'])
        self.assertFalse(Produto.objects.exists());self.assertFalse(Compra.objects.exists());self.assertFalse(ContaReceber.objects.exists())
        pasta=Path('artifacts/segmentos-clientes-20261204');pasta.mkdir(parents=True,exist_ok=True)
        (pasta/'consultas.json').write_text(json.dumps(medidas,indent=2),encoding='utf8')


class MigrationSegmentosTests(TransactionTestCase):
    def test_migration_aditiva_seed_sem_classificar_e_compatibilidade_anterior(self):
        self.assertEqual(connection.settings_dict['HOST'],'127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'],'inventario_fixture')
        from django.db.migrations.executor import MigrationExecutor
        from django.db.migrations.recorder import MigrationRecorder
        cliente=Cliente.objects.create(nome='Cliente preservado',limite_credito=123)
        Produto.objects.create(nome='Estoque preservado',quantidade=7,preco_compra=10,preco_vista=12,preco_prazo=13)
        antes=list(Cliente.objects.values());estoque=list(Produto.objects.values())
        with connection.schema_editor() as editor:
            editor.remove_field(Cliente,Cliente._meta.get_field('segmentos_comerciais'))
            editor.delete_model(SegmentoComercial)
        _schema_disponivel.cache_clear()
        self.assertFalse(segmentos_disponiveis())
        self.assertNotIn('segmentos',ClienteForm(instance=cliente).fields)
        # O lançador real deve omitir o relacionamento antes da migration,
        # inclusive para manter exclusões antigas sem consultar tabela ausente.
        codigo = (
            'from estoque.compatibilidade_segmentos_clientes import configurar_segmentos_clientes_locais; '
            'assert configurar_segmentos_clientes_locais() is False; '
            'import django; django.setup(); '
            'from estoque.models import Cliente; '
            'from estoque.forms import ClienteForm; '
            'assert not hasattr(Cliente,"segmentos_comerciais"); '
            'c=Cliente.objects.create(nome="Compatibilidade descartavel"); '
            'assert "segmentos" not in ClienteForm(instance=c).fields; '
            'c.delete(); print("COMPATIBILIDADE SEM MIGRATION OK")'
        )
        resultado=subprocess.run([sys.executable,'-B','-c',codigo],capture_output=True,text=True,
                                 env=os.environ.copy(),check=True)
        self.assertIn('COMPATIBILIDADE SEM MIGRATION OK',resultado.stdout)
        executor=MigrationExecutor(connection)
        anteriores=[('estoque','0139_estoque_fisico_indivisivel') if n==('estoque','0140_cliente_segmentos_comerciais') else n
                    for n in executor.loader.graph.leaf_nodes()]
        estado=executor.loader.project_state(anteriores)
        estado_anterior=estado.clone()
        from django.contrib.auth.models import Group, Permission
        from django.contrib.contenttypes.models import ContentType
        antigos_sem_metadados={('estoque','conciliacaocompra'),('estoque','estoquefisicoindivisivel'),
            ('estoque','eventoestoquefisico'),('inventario','detalhemovimentoestoque'),
            ('locacoes','correcaopagamentolocacao')}
        # Reproduz a ausência preexistente sem qualquer escrita no banco real.
        for app_label,model in antigos_sem_metadados | {('estoque','segmentocomercial')}:
            ContentType.objects.filter(app_label=app_label,model=model).delete()
        usuario=get_user_model().objects.create_user('permissoes-preservadas',password='teste')
        grupo=Group.objects.create(name='Grupo preservado')
        permissao=Permission.objects.filter(content_type__app_label='auth',codename='change_user').get()
        grupo.permissions.add(permissao);usuario.groups.add(grupo)
        usuario.user_permissions.add(permissao)
        def metadados():
            dados={}
            with connection.cursor() as cursor:
                for tabela in ('django_content_type','auth_permission','auth_user','auth_group',
                               'auth_user_groups','auth_user_user_permissions','auth_group_permissions'):
                    cursor.execute('SELECT * FROM '+tabela+' ORDER BY id')
                    dados[tabela]=set(cursor.fetchall())
            return dados
        metadados_antes=metadados()
        Antigo=estado.apps.get_model('estoque','Cliente')
        self.assertFalse(any(f.name=='segmentos_comerciais' for f in Antigo._meta.get_fields()))
        migration=importlib.import_module(MIGRATION).Migration('0140_cliente_segmentos_comerciais','estoque')
        executor.apply_migration(estado,migration)
        metadados_depois=metadados()
        for tabela,linhas in metadados_antes.items():
            self.assertTrue(linhas.issubset(metadados_depois[tabela]))
            if tabela not in {'django_content_type','auth_permission'}:
                self.assertEqual(linhas,metadados_depois[tabela])
        novos_tipos=metadados_depois['django_content_type']-metadados_antes['django_content_type']
        self.assertEqual(len(novos_tipos),1)
        tipo=next(iter(novos_tipos))
        self.assertEqual(tipo[1:],('estoque','segmentocomercial'))
        novas_permissoes=metadados_depois['auth_permission']-metadados_antes['auth_permission']
        self.assertEqual(len(novas_permissoes),4)
        self.assertEqual({r[2] for r in novas_permissoes},{tipo[0]})
        self.assertEqual({r[3] for r in novas_permissoes},{a+'_segmentocomercial' for a in ('add','change','delete','view')})
        for app_label,model in antigos_sem_metadados:
            self.assertFalse(ContentType.objects.filter(app_label=app_label,model=model).exists())
        _schema_disponivel.cache_clear()
        self.assertTrue(segmentos_disponiveis())
        self.assertEqual(SegmentoComercial.objects.count(),13)
        self.assertEqual(Cliente.segmentos_comerciais.through.objects.count(),0)
        self.assertEqual(list(Cliente.objects.values()),antes)
        self.assertEqual(list(Produto.objects.values()),estoque)
        Antigo.objects.filter(pk=cliente.pk).update(observacoes='Gravado pelo modelo anterior')
        self.assertEqual(Antigo.objects.get(pk=cliente.pk).limite_credito,123)
        self.assertEqual(Cliente.segmentos_comerciais.through.objects.count(),0)
        # A FK nova deve remover somente vínculos, também para escritores antigos.
        with connection.cursor() as cursor:
            cursor.execute("SELECT confdeltype FROM pg_constraint WHERE conrelid='estoque_cliente_segmentos_comerciais'::regclass AND confrelid='estoque_cliente'::regclass AND contype='f'")
            self.assertEqual(cursor.fetchone()[0],'c')
        bar=SegmentoComercial.objects.get(nome='Bar')
        lanche=SegmentoComercial.objects.get(nome='Lanchonete')
        novo=Cliente.objects.create(nome='Exclusao nova descartavel')
        novo.segmentos_comerciais.set([bar,lanche])
        self.assertEqual(novo.segmentos_comerciais.count(),2)
        novo.segmentos_comerciais.remove(lanche)
        self.assertEqual(novo.segmentos_comerciais.count(),1)
        novo_pk=novo.pk;novo.delete()
        self.assertFalse(Cliente.segmentos_comerciais.through.objects.filter(cliente_id=novo_pk).exists())
        legado=Cliente.objects.create(nome='Exclusao antiga descartavel')
        legado.segmentos_comerciais.set([bar,lanche]);legado_pk=legado.pk
        with transaction.atomic():
            Antigo.objects.get(pk=legado_pk).delete()
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        self.assertFalse(Cliente.objects.filter(pk=legado_pk).exists())
        self.assertFalse(Cliente.segmentos_comerciais.through.objects.filter(cliente_id=legado_pk).exists())
        # Dependências financeiras continuam impedindo DELETE direto no banco.
        from .models import OperacaoRecebimentoCliente,RecebimentoContaReceber
        protegido=Cliente.objects.create(nome='Cliente protegido descartavel')
        protegido.segmentos_comerciais.add(bar)
        venda=Venda.objects.create(cliente=protegido,data_venda='2026-12-04',total=20)
        conta=ContaReceber.objects.create(cliente=protegido,venda=venda,data_emissao='2026-12-04',valor_original=20,valor_em_aberto=10)
        operacao=OperacaoRecebimentoCliente.objects.create(cliente=protegido,cliente_nome_snapshot=protegido.nome,
            valor_recebido=10,valor_aplicado=10,saldo_anterior=20,saldo_atual=10,data_recebimento='2026-12-04',forma_pagamento='avista')
        RecebimentoContaReceber.objects.create(conta=conta,operacao=operacao,data_recebimento='2026-12-04',valor=10)
        modelos=[Cliente,Venda,ContaReceber,OperacaoRecebimentoCliente,RecebimentoContaReceber,Produto]
        preservar=lambda:{m._meta.db_table:list(m.objects.order_by('pk').values()) for m in modelos}
        financeiro=preservar()
        with self.assertRaises(IntegrityError),transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('DELETE FROM estoque_cliente WHERE id=%s',[protegido.pk])
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        self.assertEqual(preservar(),financeiro)
        self.assertEqual(protegido.segmentos_comerciais.count(),1)
        # A mesma proteção de vendas da consulta continua nas duas versões.
        import ast,types
        from . import views
        from django.test import RequestFactory
        from django.contrib.messages.storage.fallback import FallbackStorage
        fonte=subprocess.check_output(['git','show','275fdc2a:estoque/views.py']).decode('utf8')
        arvore=ast.parse(fonte);funcao=next(n for n in arvore.body if isinstance(n,ast.FunctionDef) and n.name=='clientes_consulta')
        globais=dict(views.__dict__);globais['Cliente']=Antigo
        exec(compile(ast.Module(body=[funcao],type_ignores=[]),'<consulta-publicada>','exec'),globais)
        for view in (views.clientes_consulta,globais['clientes_consulta']):
            request=RequestFactory().post('/clientes/consulta/',{'acao':'excluir','cliente_id':protegido.pk})
            request.session={};request._messages=FallbackStorage(request)
            self.assertEqual(view(request).status_code,302)
            self.assertEqual(preservar(),financeiro)
            self.assertEqual(protegido.segmentos_comerciais.count(),1)
        with self.assertRaisesRegex(RuntimeError,'Reversão bloqueada'):
            executor.unapply_migration(estado_anterior.clone(),migration)
        self.assertEqual(protegido.segmentos_comerciais.count(),1)
        self.assertEqual(preservar(),financeiro)
        # Reversão sem classificações mantém todos os registros anteriores.
        Cliente.segmentos_comerciais.through.objects.all().delete()
        executor.unapply_migration(estado_anterior.clone(),migration)
        self.assertNotIn('estoque_segmentocomercial',connection.introspection.table_names())
        self.assertNotIn('estoque_cliente_segmentos_comerciais',connection.introspection.table_names())
        self.assertEqual(preservar(),financeiro)
        executor.apply_migration(estado_anterior.clone(),migration)
        self.assertEqual(metadados(),metadados_depois)
        self.assertEqual(SegmentoComercial.objects.count(),13)
        self.assertEqual(Cliente.segmentos_comerciais.through.objects.count(),0)
        MigrationRecorder(connection).record_unapplied('estoque','0140_cliente_segmentos_comerciais')
        _schema_disponivel.cache_clear()



class SegmentosClienteBrowserTests(SegmentosFixture, StaticLiveServerTestCase):
    def test_cadastro_e_consulta_desktop_e_celular(self):
        self.verificar(False)

    def test_edicao_preserva_e_remove_segmentos_desktop_e_celular(self):
        self.verificar(True)

    def verificar(self, edicao):
        pasta=Path('artifacts/segmentos-clientes-20261204');pasta.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(prefix='segmentos-browser-',ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=chrome.tab()
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.errosSegmentos=[];addEventListener('error',e=>errosSegmentos.push(e.message));"})
                tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                for largura in (1366,390,320):
                    with self.subTest(edicao=edicao,largura=largura):
                        tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=844,deviceScaleFactor=1,mobile=largura<700))
                        if edicao:self.cliente.segmentos_comerciais.set([self.bar])
                        url=reverse('estoque:clientes')+(f'?cliente={self.cliente.pk}' if edicao else '')
                        tab.call('Page.navigate',{'url':self.live_server_url+url})
                        tab.wait("document.readyState==='complete'&&!!document.getElementById('clienteSegmentos')&&performance.now()>2200")
                        self.assertEqual(tab.evaluate('errosSegmentos'),[])
                        self.assertFalse(tab.evaluate("clienteSegmentos.querySelector('details').open"))
                        # A verificação de nome no blur já existe no cadastro e
                        # não faz parte da interação com o seletor de segmentos.
                        tab.evaluate('document.activeElement.blur()')
                        tab.evaluate("window.reqsSegmentos=[];const fetchOriginal=fetch;window.fetch=(url,...args)=>{reqsSegmentos.push(String(url));return fetchOriginal(url,...args)};const sendOriginal=XMLHttpRequest.prototype.send;XMLHttpRequest.prototype.send=function(...args){reqsSegmentos.push('XHR');return sendOriginal.apply(this,args)};clienteSegmentos.querySelector('summary').click();")
                        for segmento in (self.bar,self.lanchonete):
                            seletor=json.dumps(f'input[name="segmentos"][value="{segmento.pk}"]')
                            tab.evaluate("(()=>{const c=document.querySelector("+seletor+");if(!c.checked)c.click()})()")
                        self.assertEqual(tab.evaluate("document.querySelectorAll('.cliente-segmentos-tag').length"),2)
                        tab.evaluate("document.querySelector('.cliente-segmentos-tag button').click()")
                        self.assertEqual(tab.evaluate("document.querySelectorAll('.cliente-segmentos-tag').length"),1)
                        tab.evaluate("window.desmarcado=[...clienteSegmentos.querySelectorAll('input[name=segmentos]')].find(c=>!c.checked&&c.value==="+json.dumps(str(self.bar.pk))+");desmarcado.focus({preventScroll:true})")
                        tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key=' ',code='Space',windowsVirtualKeyCode=32))
                        tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key=' ',code='Space',windowsVirtualKeyCode=32))
                        self.assertEqual(tab.evaluate("document.querySelectorAll('.cliente-segmentos-tag').length"),2)
                        tab.evaluate("clienteSegmentos.scrollIntoView({block:'center',behavior:'instant'})")
                        (pasta/f'{"edicao" if edicao else "cadastro"}-{largura}-aberto.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                        tab.evaluate("clienteSegmentos.querySelector('summary').click()")
                        self.assertFalse(tab.evaluate("clienteSegmentos.querySelector('details').open"))
                        self.assertEqual(tab.evaluate('reqsSegmentos'),[])
                        self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                        (pasta/f'{"edicao" if edicao else "cadastro"}-{largura}-fechado.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                        if not edicao:tab.evaluate("document.getElementById('id_nome').value="+json.dumps(f'Cliente segmentos {largura}')+";")
                        tab.evaluate('formCliente.requestSubmit()')
                        tab.wait("location.pathname.endsWith('/clientes/consulta/')&&document.readyState==='complete'")
                        c=self.cliente if edicao else Cliente.objects.exclude(pk=self.cliente.pk).latest('pk')
                        self.assertEqual(set(c.segmentos_comerciais.all()),{self.bar,self.lanchonete})
                        tab.evaluate('filtroSegmentoClientes.value='+json.dumps(str(self.bar.pk))+";filtroSegmentoClientes.form.requestSubmit()")
                        tab.wait('new URLSearchParams(location.search).get("segmento")==='+json.dumps(str(self.bar.pk))+"&&document.readyState==='complete'")
                        self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                        self.assertEqual(tab.evaluate('errosSegmentos'),[])
            finally:chrome.stop()
        self.assertFalse(Produto.objects.exists());self.assertFalse(Compra.objects.exists());self.assertFalse(ContaReceber.objects.exists())

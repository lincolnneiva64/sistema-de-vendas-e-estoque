"""Testes administrativos e migration exclusivamente no PostgreSQL descartável."""
import base64
import importlib
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import connection,transaction,IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase,TransactionTestCase,Client
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from offline.browser_support import Chrome
from estoque.models import (Categoria,SegmentoComercial,Produto,Cliente,Venda,ItemVenda,
    AssociacaoCategoriaSegmento as A,ExcecaoProdutoSegmento as E)
from estoque.services import associacoes_comerciais as svc
from estoque.services import carga_associacoes_comerciais as carga


def produto(nome='Produto',categoria='Bebidas',**kw):
    return Produto.objects.create(nome=nome,categoria=categoria,unidade_compra='UN',quantidade=10,
        preco_compra=5,preco_vista=8,preco_prazo=9,**kw)


class Base:
    def setUp(self):
        super().setUp()
        assert connection.vendor=='postgresql' and connection.settings_dict['HOST']=='127.0.0.1'
        assert connection.settings_dict['USER']=='inventario_fixture'
        svc.schema_disponivel.cache_clear()
        self.user=get_user_model().objects.create_superuser('administrador',password='teste')
        self.client.force_login(self.user)
        self.bar=SegmentoComercial.objects.create(nome='Bar')
        self.sorv=SegmentoComercial.objects.create(nome='Sorveteria')
        self.beb=Categoria.objects.create(nome='Bebidas')
        self.desc=Categoria.objects.create(nome='Descartáveis')
        self.p1=produto('Bebida')
        self.p2=produto('Copo',categoria='Descartáveis')
        self.p3=produto('Pote',categoria='Descartáveis')
        self.url=reverse('estoque:associacoes_comerciais')

    def salvar(self,segmento=None,**kw):
        sid=(segmento or self.bar).pk
        return svc.salvar(sid,usuario=self.user,token=svc.versao(svc.estado(sid)),**kw)


class AssociacoesTests(Base,TestCase):
    def test_padrao_sem_associacao_e_novo_segmento_sem_codigo(self):
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).exists())
        novo=SegmentoComercial.objects.create(nome='Novo segmento configurável')
        self.salvar(novo,afinidades={self.beb.pk:'principal'})
        self.assertEqual(list(svc.produtos_efetivos([novo.pk])),[self.p1])

    def test_quatro_afinidades_e_restauracao_da_categoria(self):
        for afin,quantidade in [('principal',2),('complementar',2),('individual',0),('sem',0)]:
            self.salvar(afinidades={self.desc.pk:afin})
            self.assertEqual(svc.produtos_efetivos([self.bar.pk]).count(),quantidade)
        self.salvar(produto_ids=[self.p2.pk],acao='incluir')
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).count(),1)
        self.salvar(produto_ids=[self.p2.pk],acao='restaurar')
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).count(),0)

    def test_multiplos_segmentos_exclusao_local_sem_duplicidade(self):
        for seg in (self.bar,self.sorv):self.salvar(seg,afinidades={self.desc.pk:'principal'})
        self.salvar(produto_ids=[self.p2.pk],acao='excluir')
        self.assertEqual(list(svc.produtos_efetivos([self.bar.pk])),[self.p3])
        self.assertEqual(set(svc.produtos_efetivos([self.bar.pk,self.sorv.pk])),{self.p2,self.p3})

    def test_lote_auditoria_e_preservacao_cadastral(self):
        antes=list(Produto.objects.order_by('pk').values())
        self.salvar(produto_ids=[self.p2.pk,self.p3.pk],acao='incluir',justificativa='Atendimento')
        self.assertEqual(E.objects.count(),2)
        self.assertEqual(LogEntry.objects.count(),1)
        log=LogEntry.objects.get();d=json.loads(log.change_message)
        self.assertEqual(log.user_id,self.user.pk)
        self.assertEqual(d['antes']['produtos'],[])
        self.assertEqual(len(d['depois']['produtos']),2)
        self.assertEqual(list(Produto.objects.order_by('pk').values()),antes)

    def test_falha_da_auditoria_reverte_todo_lote(self):
        with patch.object(LogEntry.objects,'log_actions',side_effect=RuntimeError('falha')):
            with self.assertRaises(RuntimeError):self.salvar(produto_ids=[self.p2.pk,self.p3.pk],acao='incluir')
        self.assertFalse(E.objects.exists())

    def test_concorrencia_token_antigo_recusado(self):
        token=svc.versao(svc.estado(self.bar.pk))
        self.salvar(afinidades={self.beb.pk:'principal'})
        with self.assertRaisesRegex(ValidationError,'outro operador'):
            svc.salvar(self.bar.pk,usuario=self.user,token=token,afinidades={self.beb.pk:'sem'})
        self.assertEqual(A.objects.get().afinidade,'principal')

    def test_invalidos_rejeitados_sem_gravacao_parcial(self):
        for ids,acao in [([], 'incluir'),([self.p1.pk,99999],'incluir'),([self.p1.pk],'inventada')]:
            with self.assertRaises(ValidationError):self.salvar(produto_ids=ids,acao=acao)
        with self.assertRaises(ValidationError):self.salvar(afinidades={self.beb.pk:'invalida'})
        self.assertFalse(A.objects.exists());self.assertFalse(E.objects.exists())

    def test_inativos_excluidos_e_categorias_inativas(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        Produto.objects.filter(pk=self.p2.pk).update(ativo=False)
        Produto.objects.filter(pk=self.p3.pk).update(excluido=True)
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).exists())
        self.salvar(afinidades={self.beb.pk:'principal'})
        self.beb.ativa=False;self.beb.save()
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).exists())

    def test_unicidade_e_valores_no_banco(self):
        A.objects.create(segmento=self.bar,categoria=self.beb,afinidade='principal')
        with self.assertRaises(IntegrityError),transaction.atomic():A.objects.create(segmento=self.bar,categoria=self.beb,afinidade='complementar')
        with self.assertRaises(IntegrityError),transaction.atomic():E.objects.create(segmento=self.bar,produto=self.p1,acao='outra')

    def test_permissoes_leitura_edicao_csrf_e_sem_schema(self):
        anon=Client();self.assertEqual(anon.get(self.url).status_code,302)
        leitor=get_user_model().objects.create_user('leitor',password='teste')
        self.client.force_login(leitor)
        self.assertEqual(self.client.get(self.url).status_code,403)
        leitor.user_permissions.add(Permission.objects.get(codename='view_associacaocategoriasegmento'))
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.assertEqual(self.client.post(self.url,{'segmento':self.bar.pk}).status_code,403)
        with self.assertRaises(PermissionDenied):svc.salvar(self.bar.pk,usuario=leitor,token='',afinidades={})
        leitor.user_permissions.add(Permission.objects.get(codename='configurar_associacoescomerciais'))
        r=self.client.get(self.url)
        r=self.client.post(self.url,{'segmento':self.bar.pk,'versao':r.context['versao'],
            'operacao':'categorias','cat_'+str(self.beb.pk):'principal'})
        self.assertEqual(r.status_code,302)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url,{'segmento':self.bar.pk}).status_code,403)
        self.client.force_login(self.user)
        with patch.object(svc,'schema_disponivel',return_value=False):
            r=self.client.get(self.url);self.assertEqual(r.status_code,503);self.assertContains(r,'aguardando',status_code=503)
        self.assertEqual(self.client.get(self.url,{'segmento':'x'}).status_code,400)

    def test_interface_lote_contagem_e_busca_paginada(self):
        self.salvar(afinidades={self.beb.pk:'principal'})
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(r.context['total_efetivo'],1)
        self.assertContains(r,'Bebida')
        r=self.client.post(self.url,{'segmento':self.bar.pk,'versao':r.context['versao'],
            'operacao':'produtos','produto_ids':[self.p2.pk,self.p3.pk],'acao':'incluir'})
        self.assertEqual(r.status_code,302)
        r=self.client.get(r.url);self.assertEqual(r.context['total_efetivo'],3)
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'excecoes','q':'Copo'})
        self.assertEqual(r.context['pagina'].paginator.count,1)

    def test_consultas_constantes_com_catalogo_maior(self):
        self.salvar(afinidades={self.beb.pk:'principal'})
        self.client.get(self.url)
        medidas=[]
        tempos=[]
        for n in (0,80):
            for i in range(n):produto('Bebida lote %03d'%i)
            inicio=time.perf_counter()
            with CaptureQueriesContext(connection) as queries:r=self.client.get(self.url,{'segmento':self.bar.pk})
            medidas.append(len(queries))
            tempos.append(round((time.perf_counter()-inicio)*1000,2))
            self.assertEqual(len(r.context['linhas']),min(25,n+1))
        self.assertEqual(medidas[0],medidas[1]);self.assertLessEqual(medidas[1],12)
        pasta=Path('artifacts/associacoes-comerciais-20261205');pasta.mkdir(parents=True,exist_ok=True)
        (pasta/'desempenho.json').write_text(json.dumps({'produtos_associados':[1,81],'sql':medidas,'ms_locais':tempos}),encoding='utf8')

    def test_recomendacoes_operacionais_nao_alteradas(self):
        from estoque.services.recomendacoes_clientes import recomendar_produtos_cliente
        cliente=Cliente.objects.create(nome='Cliente')
        venda=Venda.objects.create(cliente=cliente,data_venda='2026-12-04',total=8)
        ItemVenda.objects.create(venda=venda,produto=self.p1,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
        with CaptureQueriesContext(connection) as antes_sql:
            antes=recomendar_produtos_cliente(cliente.pk)
        self.salvar(produto_ids=[self.p1.pk],acao='excluir')
        with CaptureQueriesContext(connection) as depois_sql:
            depois=recomendar_produtos_cliente(cliente.pk)
        self.assertEqual(depois,antes)
        self.assertEqual(len(antes_sql),len(depois_sql))


class CargaTests(TestCase):
    def setUp(self):
        assert connection.settings_dict['USER']=='inventario_fixture'
        self.user=get_user_model().objects.create_superuser('carga',password='teste')
        data=json.loads((Path(__file__).parent/'dados/associacoes_comerciais_iniciais.json').read_text(encoding='utf8'))
        for c in data['segmentos'][0]['categorias']:Categoria.objects.create(nome=c)
        ps={}
        for seg in data['segmentos']:
            SegmentoComercial.objects.create(nome=seg['nome'])
            for e in seg['excecoes']:ps[e['produto_id']]=e
        for pk,e in ps.items():produto(e['nome_esperado'],categoria=e['categoria_esperada'],id=pk)

    def test_previa_matriz_15_por_20_e_sem_escrita(self):
        plano,digest=carga.preparar()
        self.assertEqual(len(plano),15);self.assertEqual(sum(len(p['afinidades']) for p in plano),300)
        self.assertFalse(A.objects.exists());self.assertFalse(E.objects.exists());self.assertFalse(LogEntry.objects.exists())
        bal=next(p for p in plano if p['nome']=='Balneário')
        frios=Categoria.objects.get(nome='Frios e Embutidos')
        self.assertEqual(bal['afinidades'][frios.pk],'principal')

    def test_carga_explicitamente_aplicada_e_recusa_reenvio(self):
        plano,digest=carga.preparar()
        produtos_antes=list(Produto.objects.order_by('pk').values())
        carga.aplicar(usuario=self.user,hash_confirmado=digest)
        self.assertEqual(E.objects.count(),46)
        self.assertTrue(A.objects.exists());self.assertTrue(LogEntry.objects.exists())
        self.assertEqual(list(Produto.objects.order_by('pk').values()),produtos_antes)
        with self.assertRaisesRegex(ValidationError,'já existem'):carga.aplicar(usuario=self.user,hash_confirmado=digest)

    def test_hash_produto_divergente_e_rollback(self):
        _,digest=carga.preparar()
        with self.assertRaises(ValidationError):carga.aplicar(usuario=self.user,hash_confirmado='errado')
        self.assertFalse(A.objects.exists())
        Produto.objects.all().update(ativo=False)
        with self.assertRaises(ValidationError):carga.preparar()

    def test_falha_intermediaria_reverte_carga_e_auditoria(self):
        _,digest=carga.preparar()
        original=carga.salvar
        chamadas=[]
        def falhar(*args,**kwargs):
            chamadas.append(1)
            if len(chamadas)==3:raise RuntimeError('falha intermediária')
            return original(*args,**kwargs)
        with patch.object(carga,'salvar',side_effect=falhar),self.assertRaises(RuntimeError):
            carga.aplicar(usuario=self.user,hash_confirmado=digest)
        self.assertFalse(A.objects.exists());self.assertFalse(E.objects.exists());self.assertFalse(LogEntry.objects.exists())


class MigrationAssociacoesTests(TransactionTestCase):
    def test_aplicar_reverter_compatibilidade_sem_modificar_metadados_antigos(self):
        assert connection.settings_dict['USER']=='inventario_fixture'
        MigrationRecorder(connection).ensure_schema()  # Na implantação real já existe desde as migrations anteriores.
        with connection.schema_editor() as editor:
            editor.delete_model(E);editor.delete_model(A)
        # Antes da migration o código novo não deve consultar as tabelas ausentes.
        p=produto('Exclusão antes da migration');p.delete()
        for nome in ('associacaocategoriasegmento','excecaoprodutosegmento','conciliacaocompra'):
            ContentType.objects.filter(app_label='estoque',model=nome).delete()
        c=Categoria.objects.create(nome='Bebidas');s=SegmentoComercial.objects.create(nome='Teste')
        p=produto('Preservado')
        before=list(Produto.objects.values());permissoes=set(Permission.objects.values_list('pk','codename','name','content_type_id'))
        def restricoes_anteriores():
            with connection.cursor() as cursor:
                cursor.execute("SELECT c.conname,c.conrelid,pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public' AND t.relname NOT IN ('estoque_associacaocategoriasegmento','estoque_excecaoprodutosegmento') ORDER BY c.conname,c.conrelid")
                return cursor.fetchall()
        restricoes=restricoes_anteriores()
        ex=MigrationExecutor(connection)
        targets=[('estoque','0140_cliente_segmentos_comerciais') if n[0]=='estoque' else n for n in ex.loader.graph.leaf_nodes()]
        state=ex.loader.project_state(targets);old=state.clone()
        migration=importlib.import_module('estoque.migrations.0141_associacoes_comerciais').Migration('0141_associacoes_comerciais','estoque')
        ex.apply_migration(state,migration)
        self.assertEqual(restricoes_anteriores(),restricoes)
        self.assertEqual(list(Produto.objects.values()),before)
        self.assertFalse(A.objects.exists());self.assertFalse(E.objects.exists())
        depois=set(Permission.objects.values_list('pk','codename','name','content_type_id'))
        self.assertTrue(permissoes.issubset(depois));self.assertEqual(len(depois-permissoes),9)
        self.assertFalse(ContentType.objects.filter(app_label='estoque',model='conciliacaocompra').exists())
        with connection.cursor() as cursor:
            cursor.execute("SELECT confdeltype,convalidated FROM pg_constraint WHERE contype='f' AND conrelid IN ('estoque_associacaocategoriasegmento'::regclass,'estoque_excecaoprodutosegmento'::regclass)")
            self.assertEqual(cursor.fetchall(),[('c',True)]*4)
        A.objects.create(segmento=s,categoria=c,afinidade='principal')
        E.objects.create(segmento=s,produto=p,acao='incluir')
        with self.assertRaisesRegex(RuntimeError,'Reversão bloqueada'):ex.unapply_migration(old.clone(),migration)
        # A versão publicada ignora os modelos novos: CASCADE deve ser do banco.
        Antigo=old.apps.get_model('estoque','Produto')
        with transaction.atomic():
            Antigo.objects.get(pk=p.pk).delete()
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        self.assertFalse(E.objects.exists());self.assertTrue(A.objects.exists())
        with transaction.atomic():
            old.apps.get_model('estoque','Categoria').objects.get(pk=c.pk).delete()
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        self.assertFalse(A.objects.exists())
        c2=Categoria.objects.create(nome='Descartáveis');p2=produto('Produto mantido')
        A.objects.create(segmento=s,categoria=c2,afinidade='principal')
        E.objects.create(segmento=s,produto=p2,acao='incluir')
        with transaction.atomic():
            old.apps.get_model('estoque','SegmentoComercial').objects.get(pk=s.pk).delete()
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        self.assertFalse(A.objects.exists());self.assertFalse(E.objects.exists())
        self.assertTrue(Produto.objects.filter(pk=p2.pk).exists())
        ex.unapply_migration(old.clone(),migration)
        self.assertNotIn(A._meta.db_table,connection.introspection.table_names())
        ex.apply_migration(old.clone(),migration)
        MigrationRecorder(connection).record_unapplied('estoque','0141_associacoes_comerciais')


class AssociacoesBrowserTests(Base,StaticLiveServerTestCase):
    def test_checkbox_efetivo_salvar_cancelar_e_restaurar_heranca(self):
        output=Path('artifacts/associacoes-checkbox-browser');output.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(prefix='associacoes-checkbox-',ignore_cleanup_errors=True) as perfil:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil).start()
            try:
                tab=chrome.tab()
                tab.call('Network.setCookie',{'name':'sessionid','value':self.client.cookies['sessionid'].value,'url':self.live_server_url})
                for width in (1366,390,320):
                    with self.subTest(width=width):
                        A.objects.all().delete();E.objects.all().delete()
                        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'individual'})
                        cadastros=list(Produto.objects.order_by('pk').values())
                        tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=900,deviceScaleFactor=1,mobile=width<700))
                        tab.call('Page.navigate',{'url':self.live_server_url+self.url+'?segmento='+str(self.bar.pk)})
                        tab.wait("document.readyState==='complete'&&!!document.getElementById('gruposComerciais')")
                        select="document.querySelector('[data-chave=\"familia-"+str(self.desc.pk)+"-revisar\"]')"
                        tab.evaluate("(()=>{let d="+select+";while(d){if(d.tagName==='DETAILS')d.open=true;d=d.parentElement;}})()")
                        tab.wait(select+".querySelectorAll('.vinculo-produto').length===2")
                        self.assertEqual(tab.evaluate(select+".querySelectorAll('.vinculo-produto:checked').length"),0)
                        tab.evaluate(select+".querySelector('[data-marcar=\"1\"]').click()")
                        self.assertEqual(tab.evaluate(select+".querySelectorAll('.vinculo-produto:checked').length"),2)
                        self.assertEqual(E.objects.count(),0)
                        tab.evaluate(select+".querySelector('.grupo-produtos-form').requestSubmit()")
                        tab.wait("document.readyState==='complete'&&document.getElementById('totalEfetivo')?.textContent.includes('3 efetivamente')&&"+select+"?.querySelectorAll('.vinculo-produto:checked').length===2")
                        self.assertEqual(E.objects.filter(acao='incluir').count(),2)
                        tab.evaluate(select+".querySelector('[data-marcar=\"0\"]').click()")
                        tab.evaluate(select+".querySelector('[data-cancelar-vinculos]').click()")
                        self.assertEqual(tab.evaluate(select+".querySelectorAll('.vinculo-produto:checked').length"),2)
                        tab.evaluate(select+".querySelector('[data-marcar=\"0\"]').click()")
                        tab.evaluate(select+".querySelector('.grupo-produtos-form').requestSubmit()")
                        tab.wait("document.readyState==='complete'&&document.getElementById('totalEfetivo')?.textContent.includes('1 efetivamente')&&"+select+"?.querySelectorAll('.vinculo-produto').length===2")
                        self.assertEqual(E.objects.count(),0)
                        tab.evaluate("editarCategorias.click();const campo=document.querySelector('[name=cat_"+str(self.desc.pk)+"]');campo.value='complementar';campo.dispatchEvent(new Event('change',{bubbles:true}));categoriasForm.requestSubmit()")
                        tab.wait("document.readyState==='complete'&&document.getElementById('totalEfetivo')?.textContent.includes('3 efetivamente')&&"+select+"?.querySelectorAll('.vinculo-produto:checked').length===2")
                        self.assertEqual(E.objects.count(),0)
                        self.assertEqual(list(Produto.objects.order_by('pk').values()),cadastros)
                        self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                        (output/('vinculos-'+str(width)+'.png')).write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
            finally:chrome.stop()

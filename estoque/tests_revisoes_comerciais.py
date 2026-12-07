"""Revisões somente no PostgreSQL descartável; nenhum dado operacional."""
import importlib,json
from unittest.mock import patch
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import connection,transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase,TransactionTestCase
from django.test.utils import CaptureQueriesContext
from .tests_associacoes_comerciais import Base,produto
from .models import RevisaoAssociacaoComercial as R,Produto
from .services import associacoes_comerciais as svc,revisoes_comerciais as rev


class RevisoesTests(Base,TestCase):
    def setUp(self):
        super().setUp();rev.disponivel.cache_clear()
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'complementar'})

    def fragmento(self,categoria=None,familia='',q=''):
        return self.client.get(self.url,dict(segmento=self.bar.pk,mostrar='catalogo',fragmento=1,
            categoria=(categoria or self.beb).pk,familia=familia,q=q))

    def conferir(self,categoria=None,familia='',escolhas=None):
        categoria=categoria or self.beb
        r=self.fragmento(categoria,familia)
        return svc.salvar_vinculos(self.bar.pk,usuario=self.user,token=r.context['versao'],
            escolhas=escolhas or {},revisao=(categoria.pk,familia,r.context['revisao_assinatura']))

    def test_revisao_sem_alteracao_persistencia_autor_e_auditoria(self):
        antes=svc.estado(self.bar.pk);self.conferir()
        self.assertEqual(svc.estado(self.bar.pk),antes)
        r=R.objects.get();self.assertEqual(r.usuario,self.user);self.assertTrue(r.revisado_em)
        self.assertTrue(self.fragmento().context['grupo_revisado'])
        self.client.get(self.url,{'segmento':self.sorv.pk})
        self.assertTrue(self.fragmento().context['grupo_revisado'])
        self.assertEqual(json.loads(LogEntry.objects.latest('pk').change_message)['tipo'],'revisao_associacoes_comerciais')
        self.assertFalse(self.client.get(self.url,{'segmento':self.sorv.pk}).context['grupos_categorias'][0]['revisado'])

    def test_categoria_vazia_pode_ser_revisada_e_novo_produto_invalida(self):
        from .models import Categoria
        vazia=Categoria.objects.create(nome='Categoria vazia')
        self.conferir(vazia);self.assertTrue(self.fragmento(vazia).context['grupo_revisado'])
        produto('Primeiro produto',categoria=vazia.nome)
        self.assertFalse(self.fragmento(vazia).context['grupo_revisado'])

    def test_revisao_apos_salvar_todos_alguns_nenhum_e_filtros(self):
        p=produto('Outro')
        for escolhas in ({self.p1.pk:False,p.pk:False},{p.pk:True},{self.p1.pk:True}):
            r=self.fragmento(q='Bebida')
            response=self.client.post(self.url+'?segmento='+str(self.bar.pk),dict(segmento=self.bar.pk,
                operacao='vinculos',versao=r.context['versao'],vinculos=json.dumps(escolhas),confirmar_revisao='1',
                revisao_categoria=self.beb.pk,revisao_familia='',revisao_assinatura=r.context['revisao_assinatura']),HTTP_X_ASSOCIACOES_VINCULOS='1')
            self.assertEqual(response.status_code,200,response.content)
            self.assertTrue(response.json()['ok']);self.assertTrue(self.fragmento().context['grupo_revisado'])
        self.assertEqual(R.objects.count(),1)

    def test_composicao_nova_inativo_mudanca_categoria_invalidam_sem_apagar_historico(self):
        self.conferir();produto('Novo')
        self.assertFalse(self.fragmento().context['grupo_revisado'])
        self.conferir();Produto.objects.filter(pk=self.p1.pk).update(ativo=False)
        self.assertFalse(self.fragmento().context['grupo_revisado'])
        self.assertEqual(R.objects.count(),1)

    def test_configuracao_relevante_invalida_preco_estoque_nao(self):
        self.conferir();Produto.objects.filter(pk=self.p1.pk).update(preco_vista=18,quantidade=4)
        self.assertTrue(self.fragmento().context['grupo_revisado'])
        self.salvar(produto_ids=[self.p1.pk],acao='excluir')
        self.assertFalse(self.fragmento().context['grupo_revisado'])
        self.conferir();self.salvar(afinidades={self.beb.pk:'complementar'})
        self.assertFalse(self.fragmento().context['grupo_revisado'])

    def test_remocao_integral_familia_exige_confirmacao_da_nova_composicao(self):
        p=produto('Pote que sai',categoria=self.desc.nome,pk=512)
        self.conferir(self.desc,'potes');self.conferir(self.desc,'revisar')
        Produto.objects.filter(pk=p.pk).update(ativo=False)
        response=self.client.get(self.url,{'segmento':self.bar.pk})
        g=next(g for g in response.context['grupos_categorias'] if g['categoria']==self.desc)
        self.assertFalse(g['revisado']);self.assertTrue(g['familias_revisadas'])
        self.assertContains(response,'data-revisao-categoria="1"')
        self.conferir(self.desc)
        self.assertTrue(self.fragmento(self.desc).context['grupo_revisado'])

    def test_familias_parciais_e_categoria_composta(self):
        produto('Pote auditado',categoria=self.desc.nome,pk=512)
        produto('Fio auditado',categoria=self.desc.nome,pk=509)
        self.conferir(self.desc,'potes')
        g=next(g for g in self.client.get(self.url,{'segmento':self.bar.pk}).context['grupos_categorias'] if g['categoria']==self.desc)
        self.assertFalse(g['revisado']);self.assertTrue(next(f for f in g['familias'] if f['chave']=='potes')['revisado'])
        for f in g['familias']:
            if not f['revisado']:self.conferir(self.desc,f['chave'])
        g=next(g for g in self.client.get(self.url,{'segmento':self.bar.pk}).context['grupos_categorias'] if g['categoria']==self.desc)
        self.assertTrue(g['revisado'])
        produto('Pote novo',categoria=self.desc.nome,pk=513)
        self.assertFalse(next(g for g in self.client.get(self.url,{'segmento':self.bar.pk}).context['grupos_categorias'] if g['categoria']==self.desc)['revisado'])

    def test_concorrencia_composicao_e_token_impedem_falsa_confirmacao(self):
        r=self.fragmento();produto('Concorrente')
        with self.assertRaisesRegex(ValidationError,'composição'):
            svc.salvar_vinculos(self.bar.pk,usuario=self.user,token=r.context['versao'],escolhas={},revisao=(self.beb.pk,'',r.context['revisao_assinatura']))
        self.assertFalse(R.objects.exists())

    def test_permissao_falha_auditoria_e_escopo_revertem_tudo(self):
        r=self.fragmento()
        with self.assertRaises(ValidationError):
            svc.salvar_vinculos(self.bar.pk,usuario=self.user,token=r.context['versao'],escolhas={self.p2.pk:True},revisao=(self.beb.pk,'',r.context['revisao_assinatura']))
        with patch.object(LogEntry.objects,'log_actions',side_effect=RuntimeError('falha')):
            with self.assertRaises(RuntimeError):self.conferir(escolhas={self.p1.pk:False})
        self.assertFalse(R.objects.exists());self.assertTrue(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.p1.pk).exists())
        self.user.is_active=False
        with self.assertRaises(PermissionDenied):self.conferir()

    def test_consultas_constantes_sem_consultas_por_grupo(self):
        rev.disponivel()
        self.client.get(self.url,{'segmento':self.bar.pk})  # Aquecer schema/permissões igualmente.
        with CaptureQueriesContext(connection) as antes:self.client.get(self.url,{'segmento':self.bar.pk})
        from .models import Categoria
        for i in range(20):Categoria.objects.create(nome='Categoria '+str(i))
        with CaptureQueriesContext(connection) as depois:self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(len(antes),len(depois))
        with patch.object(rev,'disponivel',return_value=False),CaptureQueriesContext(connection) as sem_revisoes:
            self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(len(depois),len(sem_revisoes)+1)
        from pathlib import Path
        pasta=Path('artifacts/revisoes-comerciais-20261206');pasta.mkdir(parents=True,exist_ok=True)
        (pasta/'consultas-isoladas.json').write_text(json.dumps({'com_revisoes':len(depois),'sem_leitura_revisoes':len(sem_revisoes),'apos_20_categorias':len(depois),'antes_20_categorias':len(antes)}),encoding='utf-8')

    def test_schema_ausente_preserva_configuracao_sem_falsa_revisao(self):
        with patch.object(rev,'disponivel',return_value=False):
            r=self.fragmento();self.assertEqual(r.status_code,200)
            self.assertNotContains(r,'name="confirmar_revisao"');self.assertFalse(r.context['grupo_revisado'])

    def test_salvar_afinidades_nao_confirma_revisao_de_produtos(self):
        response=self.client.post(self.url,{'segmento':self.bar.pk,'operacao':'categorias',
            'versao':svc.versao(svc.estado(self.bar.pk)),'cat_'+str(self.beb.pk):'complementar',
            'confirmar_revisao':'1'},follow=True)
        self.assertEqual(response.status_code,200);self.assertFalse(R.objects.exists())
        self.assertNotContains(response,'Grupo revisado e salvo')


class MigrationRevisoesTests(TransactionTestCase):
    def test_migration_aditiva_fk_legado_reversao_e_permissoes(self):
        assert connection.settings_dict['USER']=='inventario_fixture'
        rev.disponivel.cache_clear()
        with connection.schema_editor() as editor:editor.delete_model(R)
        ex=MigrationExecutor(connection)
        alvos=[('estoque','0142_preferencias_comerciais') if a=='estoque' else (a,n) for a,n in ex.loader.graph.leaf_nodes()]
        antigo=ex.loader.project_state(alvos)
        mig=importlib.import_module('estoque.migrations.0143_revisao_associacoes_comerciais').Migration('0143_revisao_associacoes_comerciais','estoque')
        perms=list(Permission.objects.order_by('pk').values())
        ex.apply_migration(antigo.clone(),mig)
        self.assertEqual(list(Permission.objects.order_by('pk').values()),perms);self.assertFalse(R.objects.exists())
        s=antigo.apps.get_model('estoque','SegmentoComercial').objects.create(nome='Legado')
        c=antigo.apps.get_model('estoque','Categoria').objects.create(nome='Legado')
        u=get_user_model().objects.create_user('autor')
        R.objects.create(segmento_id=s.pk,categoria_id=c.pk,usuario=u,assinatura='a'*64,fotografia={})
        with self.assertRaisesRegex(RuntimeError,'Existem revisões'):ex.unapply_migration(antigo.clone(),mig)
        with connection.cursor() as cursor:
            cursor.execute("SELECT confdeltype,convalidated FROM pg_constraint WHERE contype='f' AND conrelid='estoque_revisaoassociacaocomercial'::regclass")
            fks=cursor.fetchall()
        self.assertEqual(sorted(a for a,v in fks),['c','c','n']);self.assertTrue(all(v for a,v in fks))
        u.delete();self.assertIsNone(R.objects.get().usuario_id)
        s.delete();self.assertFalse(R.objects.exists())
        ex.unapply_migration(antigo.clone(),mig);ex.apply_migration(antigo.clone(),mig)

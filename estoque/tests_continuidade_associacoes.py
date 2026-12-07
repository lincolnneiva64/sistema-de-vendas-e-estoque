"""Continuidade e revisão rápida, exclusivamente em PostgreSQL descartável."""
import importlib,json
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.admin.models import LogEntry
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase,TransactionTestCase,Client
from django.test.utils import CaptureQueriesContext
from .tests_associacoes_comerciais import Base,produto
from .models import ContextoAssociacoesUsuario as Contexto,RevisaoAssociacaoComercial as Revisao,ExcecaoProdutoSegmento
from .services import contexto_associacoes as ctx,associacoes_comerciais as svc,revisoes_comerciais as rev,familias_comerciais as fam


class ContinuidadeTests(Base,TestCase):
    def setUp(self):
        super().setUp();ctx.disponivel.cache_clear();rev.disponivel.cache_clear()
        self.salvar(afinidades={self.desc.pk:'principal',self.beb.pk:'complementar'})
        produto('Pote para revisar',categoria=self.desc.nome,pk=512)

    def contexto(self,cliente=None,segmento=None,grupo=None):
        return (cliente or self.client).post(self.url,{'operacao':'contexto','segmento':(segmento or self.bar).pk,'grupo':grupo or 'cat-'+str(self.beb.pk)})

    def test_persistencia_por_usuario_nova_sessao_e_outro_computador(self):
        antes=svc.estado(self.bar.pk);self.assertTrue(self.contexto(segmento=self.sorv).json()['ok'])
        self.client.logout();novo=Client();novo.force_login(self.user)
        r=novo.get(self.url);self.assertEqual(r.context['segmento'],self.sorv)
        self.assertEqual(r.context['contexto_usuario']['grupo'],'cat-'+str(self.beb.pk))
        self.assertEqual(svc.estado(self.bar.pk),antes);self.assertFalse(Revisao.objects.exists())
        self.assertEqual(LogEntry.objects.count(),1)  # Só a configuração inicial de setUp.

    def test_isolamento_de_usuario_e_segmento(self):
        self.contexto(segmento=self.sorv)
        outro=get_user_model().objects.create_superuser('outro');cliente=Client();cliente.force_login(outro)
        self.assertEqual(cliente.get(self.url).context['segmento'],self.bar)
        self.contexto(cliente,segmento=self.bar)
        self.assertEqual(Contexto.objects.get(usuario=self.user).segmento,self.sorv)
        self.assertEqual(Contexto.objects.get(usuario=outro).segmento,self.bar)
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(r.context['segmento'],self.bar)
        self.assertEqual(r.context['contexto_usuario']['segmento'],str(self.sorv.pk))

    def test_permissoes_csrf_contexto_nao_concede_configuracao(self):
        leitor=get_user_model().objects.create_user('leitor')
        leitor.user_permissions.add(Permission.objects.get(codename='view_associacaocategoriasegmento'))
        self.client.force_login(leitor);self.assertTrue(self.contexto().json()['ok'])
        self.assertEqual(self.client.post(self.url,{'segmento':self.bar.pk,'operacao':'vinculos'}).status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(leitor)
        self.assertEqual(self.contexto(csrf).status_code,403)
        self.assertFalse(Revisao.objects.exists())

    def test_contexto_ausente_fallback_sem_alterar_0143(self):
        with patch.object(ctx,'disponivel',return_value=False):
            self.assertTrue(self.contexto().json()['local'])
            r=self.client.get(self.url,{'segmento':self.bar.pk})
            self.assertFalse(r.context['contexto_disponivel']);self.assertTrue(r.context['revisoes_disponiveis'])
        self.assertFalse(Contexto.objects.exists())

    def test_cabecalho_familia_revisao_sem_vinculos_e_categoria_independente(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk});g=next(g for g in r.context['grupos_categorias'] if g['categoria']==self.desc)
        pote=next(f for f in g['familias'] if f['chave']=='potes');antes=svc.estado(self.bar.pk)
        dados=dict(segmento=self.bar.pk,operacao='vinculos',versao=r.context['versao'],vinculos='{}',
            confirmar_revisao=1,revisao_categoria=self.desc.pk,revisao_familia='potes',revisao_assinatura=pote['assinatura_revisao'])
        salvo=self.client.post(self.url,dados,HTTP_X_ASSOCIACOES_VINCULOS='1')
        self.assertEqual(salvo.status_code,200);self.assertEqual(svc.estado(self.bar.pk),antes)
        r=self.client.get(self.url,{'segmento':self.bar.pk});g=next(g for g in r.context['grupos_categorias'] if g['categoria']==self.desc)
        self.assertEqual(g['familias_revisadas_qtd'],1);self.assertFalse(g['revisado'])
        dados.update(versao=r.context['versao'],revisao_familia='',revisao_assinatura=g['assinatura_revisao'])
        recusado=self.client.post(self.url,dados,HTTP_X_ASSOCIACOES_VINCULOS='1')
        self.assertEqual(recusado.status_code,400);self.assertEqual(Revisao.objects.count(),1)

    def test_estrutura_reutilizavel_para_outra_categoria_sem_mudar_vinculos(self):
        with patch.dict(fam.POR_CATEGORIA,{self.beb.nome:{'bebida-teste':('Família de teste',[self.p1.pk])}}):
            r=self.client.get(self.url,{'segmento':self.bar.pk});g=next(g for g in r.context['grupos_categorias'] if g['categoria']==self.beb)
            self.assertEqual(g['familias'][0]['chave'],'bebida-teste')
            self.assertContains(r,'data-familia="bebida-teste"')
            f=self.client.get(self.url,{'segmento':self.bar.pk,'categoria':self.beb.pk,'familia':'bebida-teste','mostrar':'catalogo','fragmento':1})
            self.assertEqual(f.status_code,200);self.assertEqual([l['produto'].pk for l in f.context['linhas']],[self.p1.pk])

    def test_consultas_constantes_independentemente_do_numero_de_familias(self):
        self.client.get(self.url,{'segmento':self.bar.pk})
        with CaptureQueriesContext(connection) as antes:self.client.get(self.url,{'segmento':self.bar.pk})
        with patch.dict(fam.POR_CATEGORIA[self.desc.nome],{'mais-familias':('Mais famílias',[self.p2.pk])}):
            with CaptureQueriesContext(connection) as depois:self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(len(antes),len(depois))
        with patch.object(ctx,'disponivel',return_value=False),CaptureQueriesContext(connection) as sem_contexto:
            self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(len(antes),len(sem_contexto))


class MigrationContextoTests(TransactionTestCase):
    def test_aditiva_vazia_fk_legado_permissoes_e_reversao(self):
        assert connection.settings_dict['USER']=='inventario_fixture'
        with connection.schema_editor() as editor:editor.delete_model(Contexto)
        ex=MigrationExecutor(connection)
        alvos=[('estoque','0143_revisao_associacoes_comerciais') if a=='estoque' else (a,n) for a,n in ex.loader.graph.leaf_nodes()]
        old=ex.loader.project_state(alvos)
        mig=importlib.import_module('estoque.migrations.0144_contexto_associacoes_usuario').Migration('0144_contexto_associacoes_usuario','estoque')
        perms=list(Permission.objects.order_by('pk').values())
        ex.apply_migration(old.clone(),mig)
        self.assertFalse(Contexto.objects.exists());self.assertEqual(list(Permission.objects.order_by('pk').values()),perms)
        s=old.apps.get_model('estoque','SegmentoComercial').objects.create(nome='Legado contexto')
        u=old.apps.get_model('auth','User').objects.create(username='autor-contexto')
        Contexto.objects.create(usuario_id=u.pk,segmento_id=s.pk,grupo='cat-1')
        with self.assertRaisesRegex(RuntimeError,'Existem contextos'):ex.unapply_migration(old.clone(),mig)
        s.delete();self.assertIsNone(Contexto.objects.get().segmento_id)
        u.delete();self.assertFalse(Contexto.objects.exists())
        ex.unapply_migration(old.clone(),mig);ex.apply_migration(old.clone(),mig)

"""Destaques: escritas exclusivamente no PostgreSQL descartável protegido."""
import importlib,json,time
from pathlib import Path
from unittest.mock import patch
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase,TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from .tests_associacoes_comerciais import Base
from . import tests_motor_oportunidades as suporte
from .models import Cliente,ProdutoDestaque as Destaque
from .services import produtos_destaque as svc,recomendacoes_clientes as motor,associacoes_comerciais as associacoes
produto=suporte.produto


class ProdutosDestaqueTests(Base,TestCase):
    def setUp(self):
        super().setUp();svc.disponivel.cache_clear()
        self.url=reverse('estoque:produtos_destaque')
        self.cli=Cliente.objects.create(nome='Cliente destaques');self.cli.segmentos_comerciais.add(self.bar)
        self.cliente=self.cli
        from django.utils import timezone
        self.hoje=timezone.localdate()
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'principal'})

    nota=suporte.MotorOportunidadesTests.nota

    def configurar(self,rows,token=None):
        return svc.salvar(usuario=self.user,token=token if token is not None else svc.versao(svc.estado()),produtos=rows)

    def oportunidades(self,**kw):return motor.oportunidades_produtos_cliente(self.cli.pk,hoje=self.hoje,completo=True,**kw)['sugestoes']

    def test_persistencia_ordem_ativacao_remocao_auditoria_sem_mudar_produtos(self):
        from .models import Produto
        antes=list(Produto.objects.order_by('pk').values());cfg=associacoes.estado(self.bar.pk)
        self.configurar([{'id':self.p1.pk,'ativo':True},{'id':self.p2.pk,'ativo':False}])
        self.assertEqual(list(Destaque.objects.values_list('produto_id','ativo')) ,[(self.p1.pk,True),(self.p2.pk,False)])
        self.configurar([{'id':self.p2.pk,'ativo':True},{'id':self.p1.pk,'ativo':False}])
        self.assertEqual(list(Destaque.objects.values_list('produto_id',flat=True)),[self.p2.pk,self.p1.pk])
        self.configurar([{'id':self.p2.pk,'ativo':True}]);self.assertEqual(Destaque.objects.count(),1)
        self.assertEqual(list(Produto.objects.order_by('pk').values()),antes);self.assertEqual(associacoes.estado(self.bar.pk),cfg)
        self.assertEqual(json.loads(LogEntry.objects.latest('pk').change_message)['tipo'],'produtos_em_destaque')

    def test_duplicidade_conflito_reenvio_sem_duplicar_auditoria(self):
        foto=svc.versao(svc.estado());rows=[{'id':self.p1.pk,'ativo':True}]
        with self.assertRaises(ValidationError):self.configurar(rows+rows)
        self.assertFalse(Destaque.objects.exists())
        self.configurar(rows,token=foto);n=LogEntry.objects.count()
        self.assertFalse(self.configurar(rows,token=foto)['alterado']);self.assertEqual(LogEntry.objects.count(),n)
        with self.assertRaises(ValidationError):self.configurar([],token=foto)
        self.assertEqual(Destaque.objects.count(),1)

    def test_falha_auditoria_reverte_configuracao(self):
        with patch.object(LogEntry.objects,'create',side_effect=RuntimeError('falha')):
            with self.assertRaises(RuntimeError):self.configurar([{'id':self.p1.pk,'ativo':True}])
        self.assertFalse(Destaque.objects.exists())

    def test_interface_autocomplete_permissoes_csrf_e_ausencia_schema(self):
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.assertContains(self.client.get(reverse('estoque:home')),'Produtos em destaque')
        r=self.client.get(self.url,{'busca':'Bebida'});self.assertTrue(r.json()['produtos']);self.assertIn('no-store',r['Cache-Control'])
        inativo=produto('Produto oculto',ativo=False)
        self.assertEqual(self.client.get(self.url,{'busca':'oculto'}).json()['produtos'],[])
        leitor=get_user_model().objects.create_user('leitor-destaques')
        leitor.user_permissions.add(Permission.objects.get(codename='view_associacaocategoriasegmento'))
        self.client.force_login(leitor)
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.assertEqual(self.client.post(self.url,data='{}',content_type='application/json').status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url,data='{}',content_type='application/json').status_code,403)
        self.client.force_login(self.user)
        with patch.object(svc,'disponivel',return_value=False):
            self.assertContains(self.client.get(self.url),'aguarda autorização')
            self.assertEqual(self.client.post(self.url,data='{}',content_type='application/json').status_code,503)
            self.assertTrue(self.oportunidades())
        with self.assertRaises(ValidationError):self.configurar([{'id':inativo.pk,'ativo':True}])

    def test_motor_precedencia_ordem_sem_duplicar_e_retorno_categoria(self):
        sacola=produto('Sacola',pk=132,categoria=self.desc.nome)
        self.configurar([{'id':self.p1.pk,'ativo':True},{'id':sacola.pk,'ativo':True},{'id':self.p2.pk,'ativo':True}])
        for contexto in ('venda','pedido'):
            r=self.oportunidades(contexto=contexto);ids=[p['produto_id'] for p in r]
            self.assertEqual(ids[:3],[sacola.pk,self.p1.pk,self.p2.pk]);self.assertEqual(len(ids),len(set(ids)))
            self.assertEqual(r[0]['caminho_comercial'],['Sacos e sacolas','Sacolas'])
            self.assertEqual(r[1]['caminho_comercial'],['Produtos em destaque'])
        self.configurar([])
        r={p['produto_id']:p for p in self.oportunidades()}
        self.assertNotIn('caminho_comercial',r[self.p1.pk]);self.assertEqual(r[self.p1.pk]['categoria'],self.p1.categoria)

    @override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
    def test_destaque_dispensa_associacao_mas_preserva_historico_preferencias_regularidade_estoque(self):
        from uuid import uuid4
        from .services import preferencias_comerciais as prefs
        recente=produto('Recente');restrito=produto('Suspenso');incompativel=produto('Incompatível',categoria='Sem associação')
        semsaldo=produto('Zerado',quantidade=0);sacola=produto('Sacola regular',pk=132,categoria=self.desc.nome)
        novo=produto('Outro tamanho',pk=133,categoria=self.desc.nome)
        for dias in (1,8,15):self.nota([(sacola,'UN')],dias)
        self.nota([(recente,'UN')])
        prefs.salvar(self.cli.pk,usuario=self.user,produtos=[restrito.pk],versoes={str(restrito.pk):0},acao='suspender',dias=15,
            solicitacao=str(uuid4()),contexto='venda')
        self.configurar([{'id':p.pk,'ativo':True} for p in (recente,restrito,incompativel,semsaldo,novo)])
        ids={p['produto_id'] for p in self.oportunidades()}
        self.assertIn(incompativel.pk,ids)  # Curadoria aprovada: não exige associação.
        self.assertFalse({p.pk for p in (recente,restrito,semsaldo,novo)}&ids)
        self.configurar([{'id':self.p1.pk,'ativo':False}]);r={p['produto_id']:p for p in self.oportunidades()}
        self.assertNotIn('caminho_comercial',r[self.p1.pk])

    def test_destaque_sem_individual_sem_segmento_veto_explicito_e_retirada(self):
        from .models import Categoria,ExcecaoProdutoSegmento as E,Produto
        cat=Categoria.objects.create(nome='Variedades')
        self.salvar(afinidades={cat.pk:'individual'})
        incenso=produto('Incenso',categoria=cat.nome)
        sem=produto('Categoria sem associacao',categoria='Outra categoria')
        antes=list(E.objects.values());cadastros=list(Produto.objects.order_by('pk').values())
        self.configurar([{'id':p.pk,'ativo':True} for p in (incenso,sem)])
        for contexto in ('venda','pedido'):
            for condicao in ('vista','prazo'):
                rows={r['produto_id']:r for r in self.oportunidades(contexto=contexto,condicao=condicao)}
                for p in (incenso,sem):self.assertEqual(rows[p.pk]['caminho_comercial'],['Produtos em destaque'])
        self.assertEqual(list(E.objects.values()),antes)
        self.assertEqual(list(Produto.objects.order_by('pk').values()),cadastros)
        self.cli.segmentos_comerciais.clear()
        self.assertIn(incenso.pk,{r['produto_id'] for r in self.oportunidades()})
        self.cli.segmentos_comerciais.add(self.bar,self.sorv)
        E.objects.create(segmento=self.bar,produto=incenso,acao='incluir')
        E.objects.create(segmento=self.sorv,produto=incenso,acao='excluir')
        self.assertNotIn(incenso.pk,{r['produto_id'] for r in self.oportunidades()})
        # A retirada elimina somente a fonte de curadoria; volta a elegibilidade normal.
        self.configurar([])
        self.assertNotIn(sem.pk,{r['produto_id'] for r in self.oportunidades()})

    def test_destaque_com_compra_antiga_isolada_nao_exige_abandono_inferido(self):
        p=produto('Comprado uma vez',categoria='Sem associacao')
        self.nota([(p,'UN')],dias=50)
        for dias in range(10):self.nota([(self.p1,'UN')],dias=dias)
        self.assertNotIn(p.pk,{r['produto_id'] for r in self.oportunidades()})
        self.configurar([{'id':p.pk,'ativo':True}])
        self.assertEqual(next(r for r in self.oportunidades() if r['produto_id']==p.pk)['tipo_oportunidade'],'destaque')
        self.nota([(p,'UN')])
        self.assertNotIn(p.pk,{r['produto_id'] for r in self.oportunidades()})

    def test_desempenho_consultas_agrupadas_sem_carregamento_na_abertura(self):
        novos=[produto('Escala %d'%n) for n in range(40)];svc.disponivel()
        medidas=[]
        for n in (0,40):
            self.configurar([{'id':p.pk,'ativo':True} for p in novos[:n]])
            for modo in (False,True):
                with patch.object(svc,'disponivel',return_value=modo),CaptureQueriesContext(connection) as q:
                    t=time.perf_counter();self.oportunidades();ms=(time.perf_counter()-t)*1000
                medidas.append(dict(produtos_destaque=n,feature=modo,sql=len(q),ms=round(ms,3)))
        self.assertEqual(len({m['sql'] for m in medidas}),1)
        with patch.object(svc,'disponivel',side_effect=AssertionError('Destaques na abertura normal')):
            for rota in ('estoque:vendas','estoque:pedido_criar'):self.assertEqual(self.client.get(reverse(rota)).status_code,200)
        pasta=Path('artifacts/produtos-destaque-20261207');pasta.mkdir(parents=True,exist_ok=True)
        (pasta/'desempenho-isolado.json').write_text(json.dumps(medidas,indent=2),encoding='utf8')


class MigrationDestaquesTests(TransactionTestCase):
    def test_aditiva_vazia_compatibilidade_exclusao_legado_reversao_sem_permissoes_antigas(self):
        assert connection.settings_dict['USER']=='inventario_fixture'
        with connection.schema_editor() as editor:editor.delete_model(Destaque)
        ex=MigrationExecutor(connection)
        alvos=[('estoque','0144_contexto_associacoes_usuario') if a=='estoque' else (a,n) for a,n in ex.loader.graph.leaf_nodes()]
        antigo=ex.loader.project_state(alvos)
        mig=importlib.import_module('estoque.migrations.0145_produtodestaque').Migration('0145_produtodestaque','estoque')
        perms=list(Permission.objects.order_by('pk').values())
        ex.apply_migration(antigo.clone(),mig)
        self.assertFalse(Destaque.objects.exists());self.assertEqual(list(Permission.objects.order_by('pk').values()),perms)
        p=antigo.apps.get_model('estoque','Produto').objects.create(nome='Legado destaque',unidade_compra='UN',quantidade=0)
        Destaque.objects.create(produto_id=p.pk,ordem=1)
        with self.assertRaisesRegex(RuntimeError,'Existem destaques'):ex.unapply_migration(antigo.clone(),mig)
        with connection.cursor() as c:
            c.execute("SELECT confdeltype,convalidated FROM pg_constraint WHERE contype='f' AND conrelid='estoque_produtodestaque'::regclass")
            self.assertEqual(c.fetchall(),[('c',True)])
        p.delete();self.assertFalse(Destaque.objects.exists())
        ex.unapply_migration(antigo.clone(),mig);ex.apply_migration(antigo.clone(),mig)
        from django.apps import apps
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.state import ProjectState
        self.assertFalse(MigrationAutodetector(ex.loader.project_state(),ProjectState.from_apps(apps)).changes(graph=ex.loader.graph))


class ConcorrenciaDestaquesTests(Base,TransactionTestCase):
    def test_duas_gravacoes_concorrentes_da_lista_vazia_nao_se_sobrescrevem(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        svc.disponivel.cache_clear();self.assertTrue(svc.disponivel())
        barreira=Barrier(2);token=svc.versao(svc.estado())
        def gravar(pid):
            try:
                barreira.wait(timeout=10)
                svc.salvar(usuario=self.user,token=token,produtos=[{'id':pid,'ativo':True}]);return 'salvo'
            except ValidationError as e:return e.code
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:resultados=list(executor.map(gravar,[self.p1.pk,self.p2.pk]))
        self.assertCountEqual(resultados,['salvo','conflito']);self.assertEqual(Destaque.objects.count(),1)
        self.assertEqual(LogEntry.objects.filter(content_type__model='produtodestaque').count(),1)

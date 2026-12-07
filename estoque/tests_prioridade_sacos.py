"""Campanha comercial; gravações somente no PostgreSQL descartável protegido."""
from django.test import TestCase, override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.urls import reverse
from unittest.mock import patch
from .models import Cliente
from .tests_associacoes_comerciais import Base
from . import tests_motor_oportunidades as suporte
produto=suporte.produto
from .services import recomendacoes_clientes as svc


class PrioridadeSacosTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.cliente=Cliente.objects.create(nome='Cliente prioridade')
        self.cliente.segmentos_comerciais.add(self.bar,self.sorv)
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'individual'})
        self.salvar(self.sorv,afinidades={self.beb.pk:'complementar',self.desc.pk:'principal'})
        self.hoje=timezone.localdate()
    nota=suporte.MotorOportunidadesTests.nota
    oportunidades=suporte.MotorOportunidadesTests.oportunidades
    ids=suporte.MotorOportunidadesTests.ids

    def test_abertura_normal_de_vendas_e_pedidos_nao_calcula_oportunidades(self):
        with patch.object(svc,'oportunidades_produtos_cliente',side_effect=AssertionError('Consulta automática indevida')) as motor:
            for rota in ('estoque:vendas','estoque:pedido_criar'):
                self.assertEqual(self.client.get(reverse(rota)).status_code,200)
            motor.assert_not_called()

    def test_ordem_caminhos_sem_categoria_nova_duplicidade_ou_efeito_nas_habituais(self):
        a=produto('Sacola nova',pk=132,categoria=self.desc.nome)
        b=produto('Saco novo',pk=238,categoria=self.desc.nome)
        c=produto('Descartável geral',pk=560,categoria=self.desc.nome)
        self.nota([(self.p1,'UN')])
        antes=svc.recomendar_produtos_cliente(self.cliente.pk)
        for contexto in ('venda','pedido'):
            r=self.oportunidades(contexto=contexto,completo=True)['sugestoes'];ids=[s['produto_id'] for s in r]
            self.assertEqual(ids[:2],[a.pk,b.pk]);self.assertEqual(r[2]['categoria'],self.desc.nome)
            descartaveis=[s for s in r if s['categoria']==self.desc.nome]
            self.assertEqual(r[:len(descartaveis)],descartaveis);self.assertIn(c.pk,ids)
            self.assertEqual(len(ids),len(set(ids)))
            self.assertEqual(r[0]['caminho_comercial'],['Sacos e sacolas','Sacolas'])
            self.assertEqual(r[1]['caminho_comercial'],['Sacos e sacolas','Sacos','Sacos para acondicionamento'])
            self.assertEqual(r[0]['categoria'],self.desc.nome)
        self.assertEqual(antes,svc.recomendar_produtos_cliente(self.cliente.pk))

    def test_regularidade_familia_bloqueia_outros_tamanhos_nao_outras_finalidades(self):
        a=produto('Sacola habitual',pk=132,categoria=self.desc.nome)
        novo=produto('Outro tamanho',pk=133,categoria=self.desc.nome)
        saco=produto('Outra finalidade',pk=238,categoria=self.desc.nome)
        for dias in (1,8,15,22):self.nota([(a,'UN')],dias)
        for contexto in ('venda','pedido'):
            r=self.ids(contexto=contexto,completo=True)
            self.assertNotIn(novo.pk,r);self.assertNotIn(a.pk,r);self.assertIn(saco.pk,r)

    def test_recuperacao_observa_ciclo_da_familia_e_mascara_dez_notas(self):
        a=produto('Sacola anterior',pk=132,categoria=self.desc.nome)
        for dias in (60,50,40):self.nota([(a,'UN')],dias)
        for dias in range(10):self.nota([(self.p1,'UN')],dias)
        r={s['produto_id']:s for s in self.oportunidades(completo=True)['sugestoes']}
        self.assertEqual(r[a.pk]['tipo_oportunidade'],'recuperacao')
        self.nota([(a,'UN')])
        self.assertNotIn(a.pk,self.ids(completo=True))

    def test_uso_especifico_exige_pertinencia_e_lixo_e_sondagem(self):
        self.cliente.segmentos_comerciais.set([self.bar])
        self.salvar(afinidades={self.desc.pk:'principal'})
        polpa=produto('Saco polpa',pk=543,categoria=self.desc.nome)
        lixo=produto('Saco lixo',pk=553,categoria=self.desc.nome)
        r={s['produto_id']:s for s in self.oportunidades(completo=True)['sugestoes']}
        self.assertNotIn(polpa.pk,r);self.assertTrue(r[lixo.pk]['sondagem_comercial'])
        self.salvar(produto_ids=[polpa.pk],acao='incluir')
        self.assertIn(polpa.pk,self.ids(completo=True))

    @override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
    def test_preferencias_estoque_e_associacoes_continuam_obrigatorios(self):
        from uuid import uuid4
        from .services import preferencias_comerciais as pref
        a=produto('Sacola restrita',pk=132,categoria=self.desc.nome)
        b=produto('Saco suspenso',pk=238,categoria=self.desc.nome)
        zerado=produto('Sacola zerada',pk=133,categoria=self.desc.nome,quantidade=0)
        for p,acao in ((a,'nao_oferecer'),(b,'suspender')):
            pref.salvar(self.cliente.pk,usuario=self.user,produtos=[p.pk],versoes={str(p.pk):0},
                acao=acao,solicitacao=str(uuid4()),contexto='venda',**({'dias':15} if acao=='suspender' else {}))
        for contexto in ('venda','pedido'):
            self.assertFalse({a.pk,b.pk,zerado.pk}&self.ids(contexto=contexto,completo=True))

    def test_consultas_limitadas_e_campanha_expira_sem_mudar_habituais(self):
        a=produto('Sacola',pk=132,categoria=self.desc.nome)
        for dias in (1,8,15):self.nota([(a,'UN')],dias)
        with CaptureQueriesContext(connection) as consultas:self.oportunidades(completo=True)
        for n in range(40):produto('Demais %d'%n)
        with self.assertNumQueries(len(consultas)):self.oportunidades(completo=True)
        depois=svc.oportunidades_produtos_cliente(
            self.cliente.pk,hoje=svc.PRIORIDADE_SACOS_FIM,completo=True)
        self.assertTrue(all('caminho_comercial' not in s for s in depois['sugestoes']))

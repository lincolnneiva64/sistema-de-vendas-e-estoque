"""Contrato do salvamento assíncrono; somente PostgreSQL descartável."""
import json
from unittest.mock import patch
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission
from django.test import TestCase,Client
from .tests_associacoes_comerciais import Base
from .models import ExcecaoProdutoSegmento as E,Produto
from .services import associacoes_comerciais as svc


class SalvamentoVinculosJsonTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.salvar(afinidades={self.desc.pk:'principal'})

    def payload(self,**extra):
        return {'segmento':self.bar.pk,'operacao':'vinculos','versao':svc.versao(svc.estado(self.bar.pk)),
                'vinculos':json.dumps({str(self.p2.pk):False,str(self.p1.pk):True}),
                'recibo_vinculos':'a'*32,**extra}

    def post(self,payload):
        return self.client.post(self.url+'?segmento='+str(self.bar.pk)+'&navegacao=grupos',payload,
                                HTTP_X_ASSOCIACOES_VINCULOS='1')

    def test_resposta_somente_apos_commit_com_ids_versao_e_destino(self):
        cadastros=list(Produto.objects.order_by('pk').values())
        r=self.post(self.payload())
        self.assertEqual(r.status_code,200)
        data=r.json();self.assertTrue(data['ok'])
        self.assertEqual(set(data['salvos']),{self.p1.pk,self.p2.pk})
        self.assertEqual(data['versao'],svc.versao(svc.estado(self.bar.pk)))
        self.assertEqual(E.objects.get(produto=self.p1).acao,'incluir')
        self.assertEqual(E.objects.get(produto=self.p2).acao,'excluir')
        pagina=self.client.get(data['redirect'])
        self.assertContains(pagina,'id="confirmacaoAssociacoes"',count=1)
        self.assertEqual(list(Produto.objects.order_by('pk').values()),cadastros)

    def test_conflito_responde_409_sem_gravacao_parcial(self):
        payload=self.payload()
        self.salvar(afinidades={self.beb.pk:'complementar'})
        antes=svc.estado(self.bar.pk)
        r=self.post(payload)
        self.assertEqual(r.status_code,409)
        self.assertFalse(r.json()['ok']);self.assertTrue(r.json()['recarregar'])
        self.assertIn('outro operador',r.json()['erro'])
        self.assertEqual(svc.estado(self.bar.pk),antes)

    def test_erro_transacional_claro_reverte_e_permite_reenvio(self):
        payload=self.payload();antes=svc.estado(self.bar.pk)
        with patch.object(LogEntry.objects,'log_actions',side_effect=RuntimeError('falha controlada')):
            r=self.post(payload)
        self.assertEqual(r.status_code,500)
        self.assertFalse(r.json()['ok']);self.assertIn('marcações',r.json()['erro'])
        self.assertEqual(svc.estado(self.bar.pk),antes)
        self.assertTrue(self.post(payload).json()['ok'])

    def test_json_invalido_e_csrf_nao_gravam(self):
        antes=svc.estado(self.bar.pk)
        r=self.post(self.payload(vinculos='[]'))
        self.assertEqual(r.status_code,400);self.assertFalse(r.json()['ok'])
        self.assertEqual(svc.estado(self.bar.pk),antes)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url,self.payload(),HTTP_X_ASSOCIACOES_VINCULOS='1').status_code,403)
        self.assertEqual(svc.estado(self.bar.pk),antes)

    def test_protocolo_json_preserva_permissao_de_escrita(self):
        self.user.is_superuser=False;self.user.save(update_fields=['is_superuser'])
        self.user.user_permissions.add(Permission.objects.get(codename='view_associacaocategoriasegmento'))
        antes=svc.estado(self.bar.pk)
        self.assertEqual(self.post(self.payload()).status_code,403)
        self.assertEqual(svc.estado(self.bar.pk),antes)

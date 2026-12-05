"""Checkbox = vínculo efetivo; gravações somente no PostgreSQL descartável."""
import json
from html.parser import HTMLParser
from unittest.mock import patch
from django.contrib.admin.models import LogEntry
from django.core.exceptions import ValidationError,PermissionDenied
from django.test import TestCase,Client
from django.test.utils import CaptureQueriesContext
from django.db import connection
from .tests_associacoes_comerciais import Base,produto
from .models import ExcecaoProdutoSegmento as E
from .services import associacoes_comerciais as svc
from .services import familias_comerciais


class Inputs(HTMLParser):
    def __init__(self,html):
        super().__init__();self.checks={};self.feed(html)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='input' and attrs.get('name')=='vinculo_produto':self.checks[int(attrs['value'])]=attrs


class VinculosEfetivosTests(Base,TestCase):
    def salvar_escolhas(self,escolhas,token=None,usuario=None):
        return svc.salvar_vinculos(self.bar.pk,usuario=usuario or self.user,
            token=token or svc.versao(svc.estado(self.bar.pk)),escolhas=escolhas)

    def test_24_vinculados_mantem_13_cria_somente_11_exclusoes(self):
        produtos=[self.p2,self.p3]+[produto('Limpeza %02d'%i,categoria=self.desc.nome) for i in range(22)]
        self.salvar(afinidades={self.desc.pk:'complementar'})
        antes=LogEntry.objects.count()
        self.salvar_escolhas({p.pk:False for p in produtos[13:]})
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).count(),13)
        self.assertEqual(E.objects.count(),11)
        self.assertEqual(set(E.objects.values_list('acao',flat=True)),{'excluir'})
        self.assertEqual(LogEntry.objects.count(),antes+1)
        self.assertEqual(json.loads(LogEntry.objects.latest('pk').change_message)['origem'],'checkboxes')
        self.assertFalse(E.objects.filter(produto_id__in=[p.pk for p in produtos[:13]]).exists())
        r=self.client.get(self.url,{'segmento':self.bar.pk,'categoria':self.desc.pk,'mostrar':'catalogo','fragmento':1})
        checks=Inputs(r.content.decode()).checks
        self.assertEqual(sum('checked' in a for a in checks.values()),13)
        self.assertEqual(len(checks),24)
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        g=next(g for g in r.context['grupos_categorias'] if g['categoria']==self.desc)
        self.assertEqual((g['vinculados'],g['total']),(13,24))

    def test_voltar_a_regra_remove_excecao_sem_inclusao_redundante(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        self.salvar(produto_ids=[self.p2.pk],acao='excluir')
        self.salvar_escolhas({self.p2.pk:True,self.p1.pk:True})
        self.assertFalse(E.objects.filter(produto=self.p2).exists())
        self.assertEqual(E.objects.get(produto=self.p1).acao,'incluir')
        self.salvar_escolhas({self.p1.pk:False})
        self.assertFalse(E.objects.exists())

    def test_restauracao_explicita_remove_excecao_e_respeita_categoria(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        self.salvar(produto_ids=[self.p2.pk],acao='excluir')
        self.salvar(produto_ids=[self.p1.pk],acao='incluir')
        self.salvar_escolhas({self.p2.pk:'categoria',self.p1.pk:'categoria'})
        self.assertFalse(E.objects.exists())
        self.assertEqual(set(svc.produtos_efetivos([self.bar.pk]).values_list('pk',flat=True)),{self.p2.pk,self.p3.pk})

    def test_nao_regrava_iguais_nem_remove_vinculo_especifico_preexistente(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        self.salvar(produto_ids=[self.p2.pk],acao='incluir',justificativa='Escolha individual existente')
        antes=svc.estado(self.bar.pk);logs=LogEntry.objects.count()
        self.salvar_escolhas({self.p2.pk:True,self.p3.pk:True,self.p1.pk:False})
        self.assertEqual(svc.estado(self.bar.pk),antes)

        self.assertEqual(LogEntry.objects.count(),logs)

    def test_ocultos_pela_busca_e_outras_paginas_nao_sao_desvinculados(self):
        self.salvar(afinidades={self.desc.pk:'complementar'})
        produtos=[produto('Pagina %02d'%i,categoria=self.desc.nome) for i in range(30)]
        url=self.url+'?segmento=%s&categoria=%s&mostrar=catalogo&q=Pagina&pagina=2&navegacao=grupos'%(self.bar.pk,self.desc.pk)
        r=self.client.post(url,{'segmento':self.bar.pk,'operacao':'vinculos',
            'versao':svc.versao(svc.estado(self.bar.pk)),'vinculos':json.dumps({str(produtos[-1].pk):False}),
            'recibo_vinculos':'a'*32},follow=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.context['vinculos_salvos'],'a'*32)
        self.assertEqual(r.context['versao_vinculos'],svc.versao(svc.estado(self.bar.pk)))
        self.assertContains(r,'salvas. Lista e contagens atualizadas.')
        self.assertEqual(E.objects.count(),1)
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).count(),31)
        self.assertIn('pagina=2',r.redirect_chain[0][0])
        self.assertIn('q=Pagina',r.redirect_chain[0][0])

    def test_token_antigo_permissoes_csrf_e_lote_invalido_nao_gravam(self):
        token=svc.versao(svc.estado(self.bar.pk))
        self.salvar(afinidades={self.desc.pk:'principal'})
        antes=svc.estado(self.bar.pk)
        with self.assertRaises(ValidationError):self.salvar_escolhas({self.p2.pk:False},token=token)
        self.user.is_active=False
        with self.assertRaises(PermissionDenied):self.salvar_escolhas({self.p2.pk:False})
        self.user.is_active=True
        for invalid in ({self.p2.pk:False,999999999:True},{self.p2.pk:'false'},{}, {True:False}):
            with self.assertRaises(ValidationError):self.salvar_escolhas(invalid)
        self.assertEqual(svc.estado(self.bar.pk),antes)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url,{'segmento':self.bar.pk,'operacao':'vinculos','vinculos':'{}'}).status_code,403)

    def test_falha_auditoria_reverte_lote_inteiro(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        antes=svc.estado(self.bar.pk)
        with patch.object(LogEntry.objects,'log_actions',side_effect=RuntimeError('falha simulada')):
            with self.assertRaises(RuntimeError):self.salvar_escolhas({self.p2.pk:False,self.p1.pk:True})
        self.assertEqual(svc.estado(self.bar.pk),antes)

    def test_consultas_agrupadas_sem_n_mais_um(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        pequenos=[self.p2]
        grandes=[produto('Lote %02d'%i,categoria=self.desc.nome) for i in range(24)]
        consultas=[]
        for produtos in (pequenos,grandes):
            token=svc.versao(svc.estado(self.bar.pk))
            with CaptureQueriesContext(connection) as captured:
                svc.salvar_vinculos(self.bar.pk,usuario=self.user,token=token,escolhas={p.pk:False for p in produtos})
            consultas.append(len(captured))
        self.assertLessEqual(consultas[1],consultas[0])

    def test_inativo_em_lote_reverte_todas_as_marcacoes(self):
        self.salvar(afinidades={self.desc.pk:'principal'})
        inativo=produto('Inativo',ativo=False)
        antes=svc.estado(self.bar.pk)
        with self.assertRaises(ValidationError):self.salvar_escolhas({self.p2.pk:False,inativo.pk:True})
        self.assertEqual(svc.estado(self.bar.pk),antes)


class SalvamentoPotesTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.potes=[produto('Pote caso %d'%i,categoria=self.desc.nome) for i in range(6)]
        mapa=patch.dict(familias_comerciais.FAMILIAS,{'potes':('Potes e tampas',[p.pk for p in self.potes])},clear=True)
        mapa.start();self.addCleanup(mapa.stop)
        self.salvar(afinidades={self.desc.pk:'principal'})
        self.filtro={'segmento':self.bar.pk,'categoria':self.desc.pk,'familia':'potes',
                     'mostrar':'catalogo','q':'Pote','navegacao':'grupos'}

    def gravar(self,marcados):
        from urllib.parse import urlencode
        dados={'segmento':self.bar.pk,'operacao':'vinculos','versao':svc.versao(svc.estado(self.bar.pk)),
               'vinculos':json.dumps({str(p.pk):i<marcados for i,p in enumerate(self.potes)}),
               'recibo_vinculos':'f'*32}
        resposta=self.client.post(self.url+'?'+urlencode(self.filtro),dados)
        self.assertEqual(resposta.status_code,302)
        return resposta.url

    def test_pesquisa_todos_parcial_nenhum_salvamentos_consecutivos_e_recarregar(self):
        for quantidade in (6,3,0,6,0):
            with self.subTest(marcados=quantidade):
                destino=self.gravar(quantidade)
                for recarga in range(2):
                    r=self.client.get(destino)
                    self.assertTrue(r.context['vinculos_confirmados'])
                    self.assertContains(r,'id="confirmacaoAssociacoes"',count=1)
                    grupo=next(g for g in r.context['grupos_categorias'] if g['categoria']==self.desc)
                    familia=next(f for f in grupo['familias'] if f['chave']=='potes')
                    self.assertEqual((familia['vinculados'],familia['total']),(quantidade,6))
                r=self.client.get(self.url,{**self.filtro,'fragmento':'1'})
                checks=Inputs(r.content.decode()).checks
                self.assertEqual(len(checks),6)
                self.assertEqual(sum('checked' in c for c in checks.values()),quantidade)
                self.assertEqual(E.objects.filter(produto_id__in=[p.pk for p in self.potes]).count(),6-quantidade)
                self.assertFalse(E.objects.exclude(produto_id__in=[p.pk for p in self.potes]).exists())

    def test_reenvio_zero_nao_duplica_excecoes_nem_auditoria(self):
        self.gravar(0)
        logs=LogEntry.objects.count()
        self.gravar(0)
        self.assertEqual(E.objects.count(),6)
        self.assertEqual(LogEntry.objects.count(),logs)

    def test_recibo_antigo_nao_confirma_configuracao_alterada_posteriormente(self):
        destino=self.gravar(0)
        self.client.get(destino)  # Consumir a mensagem transitória.
        self.salvar(produto_ids=[self.p1.pk],acao='incluir')
        r=self.client.get(destino)
        self.assertFalse(r.context['vinculos_confirmados'])
        self.assertNotContains(r,'id="confirmacaoAssociacoes"')

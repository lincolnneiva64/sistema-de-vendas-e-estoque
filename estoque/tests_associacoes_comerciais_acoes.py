"""Ações administrativas: testes sem servidor HTTP e sem gravações no Neon."""
from django.contrib.admin.models import LogEntry
from django.test import TestCase
from .tests_associacoes_comerciais import Base
from .models import AssociacaoCategoriaSegmento as A,ExcecaoProdutoSegmento as E
from .services import associacoes_comerciais as svc


class AcoesProdutosTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.salvar(afinidades={self.beb.pk:'principal',self.desc.pk:'individual'})

    def post(self,**dados):
        dados.setdefault('segmento',self.bar.pk)
        dados.setdefault('versao',svc.versao(svc.estado(self.bar.pk)))
        dados.setdefault('operacao','produtos')
        return self.client.post(self.url+'?segmento='+str(self.bar.pk)+'&mostrar=catalogo&categoria='+str(self.desc.pk)+'&afinidade=individual&pagina=2',dados,follow=True)

    def test_acao_linha_ignora_outras_selecoes_e_preserva_filtros_pagina(self):
        r=self.post(acao_linha='incluir:'+str(self.p2.pk),produto_ids=[self.p3.pk])
        self.assertEqual(r.status_code,200)
        self.assertEqual(list(E.objects.values_list('produto_id',flat=True)),[self.p2.pk])
        url=r.redirect_chain[0][0]
        for esperado in ('mostrar=catalogo','categoria='+str(self.desc.pk),'afinidade=individual','pagina=2','retorno=produtos'):
            self.assertIn(esperado,url)
        self.assertNotIn('#confirmacaoAssociacoes',url)
        self.assertTrue(r.context['retorno_produtos'])
        self.assertEqual(r.context['segmento'],self.bar)
        self.assertContains(r,'produto(s) vinculados')

    def test_lote_misto_altera_apenas_aplicaveis(self):
        self.post(acao='incluir',produto_ids=[self.p1.pk,self.p2.pk])
        self.assertFalse(E.objects.filter(produto=self.p1).exists())
        self.assertEqual(E.objects.get(produto=self.p2).acao,'incluir')
        r=self.post(acao='excluir',produto_ids=[self.p1.pk,self.p2.pk,self.p3.pk])
        self.assertEqual(set(E.objects.values_list('produto_id','acao')),{(self.p1.pk,'excluir'),(self.p2.pk,'excluir')})
        self.assertContains(r,'1 selecionado(s) não exigiam essa ação')

    def test_remover_excecao_respeita_afinidade_atual(self):
        self.salvar(produto_ids=[self.p1.pk],acao='excluir')
        self.salvar(produto_ids=[self.p2.pk],acao='incluir')
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'excecoes'})
        linhas={l['produto'].pk:l for l in r.context['linhas']}
        self.assertTrue(linhas[self.p1.pk]['restauracao_vincula'])
        self.assertFalse(linhas[self.p2.pk]['restauracao_vincula'])
        self.post(acao='restaurar',produto_ids=[self.p1.pk,self.p2.pk,self.p3.pk])
        self.assertFalse(E.objects.exists())
        self.assertEqual(list(svc.produtos_efetivos([self.bar.pk])),[self.p1])

    def test_desvinculados_localizaveis_e_revinculo_na_linha(self):
        self.salvar(produto_ids=[self.p1.pk],acao='excluir')
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'desvinculados'})
        self.assertEqual([l['produto'].pk for l in r.context['linhas']],[self.p1.pk])
        linha=r.context['linhas'][0]
        self.assertTrue(linha['pode_vincular']);self.assertFalse(linha['pode_desvincular']);self.assertTrue(linha['pode_restaurar'])
        r=self.client.post(self.url+'?mostrar=desvinculados&segmento='+str(self.bar.pk),{
            'operacao':'produtos','segmento':self.bar.pk,'versao':r.context['versao'],'acao_linha':'incluir:'+str(self.p1.pk)},follow=True)
        self.assertEqual(r.context['total_desvinculados'],0)
        self.assertEqual(r.context['pagina'].paginator.count,0)
        self.assertEqual(E.objects.get().acao,'incluir')
        self.assertEqual(list(svc.produtos_efetivos([self.bar.pk])),[self.p1])

    def test_acao_nao_aplicavel_nao_grava_nem_audita(self):
        antes=LogEntry.objects.count()
        r=self.post(acao='incluir',produto_ids=[self.p1.pk])
        self.assertContains(r,'não se aplica')
        self.assertEqual(LogEntry.objects.count(),antes)
        self.assertFalse(E.objects.exists())
        r=self.post(acao='excluir',produto_ids=[self.p1.pk,999999])
        self.assertContains(r,'não localizado')
        self.assertFalse(E.objects.exists())

    def test_token_antigo_preserva_configuracao_e_auditoria(self):
        token=svc.versao(svc.estado(self.bar.pk))
        self.salvar(afinidades={self.desc.pk:'complementar'})
        antes=LogEntry.objects.count()
        r=self.post(versao=token,acao_linha='excluir:'+str(self.p1.pk))
        self.assertContains(r,'outro operador')
        self.assertFalse(E.objects.exists());self.assertEqual(LogEntry.objects.count(),antes)

    def test_botoes_textos_aplicabilidade_e_get_sem_alteracoes(self):
        antes=(list(A.objects.order_by('pk').values()),list(E.objects.order_by('pk').values()))
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'catalogo','fragmento':1})
        for texto in ('Marcar todos','Desmarcar todos','Salvar alterações','Cancelar alterações','Seleção individual'):
            self.assertContains(r,texto)
        self.assertContains(r,'data-salvar-vinculos disabled',count=1)
        self.assertNotContains(r,'name="acao_linha"')
        flags={l['produto'].pk:l for l in r.context['linhas']}
        self.assertFalse(flags[self.p1.pk]['pode_vincular']);self.assertTrue(flags[self.p1.pk]['pode_desvincular'])
        self.assertTrue(flags[self.p2.pk]['pode_vincular']);self.assertFalse(flags[self.p2.pk]['pode_restaurar'])
        self.assertEqual(antes,(list(A.objects.order_by('pk').values()),list(E.objects.order_by('pk').values())))

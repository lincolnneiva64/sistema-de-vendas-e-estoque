from django.test import TestCase
from .tests_associacoes_comerciais import Base, produto
from .models import AssociacaoCategoriaSegmento as A
from .services import associacoes_comerciais as svc, familias_comerciais as familias


class GruposComerciaisTests(Base, TestCase):
    def setUp(self):
        super().setUp()
        self.bandeja=produto('Bandeja auditada',categoria=self.desc.nome,pk=521)
        self.novo=produto('Produto novo sem familia',categoria=self.desc.nome,pk=9990)
        self.salvar(afinidades={self.desc.pk:'principal',self.beb.pk:'complementar'})
        self.salvar(produto_ids=[self.bandeja.pk],acao='excluir')

    def test_mapa_explicito_sem_duplicidade_e_sem_classificar_produtos_novos(self):
        ids=[pk for _,produtos in familias.FAMILIAS.values() for pk in produtos]
        self.assertEqual(len(familias.FAMILIAS),18)
        self.assertEqual(len(ids),91)  # #868 incorporado à família de papéis, por autorização.
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(list(familias.filtrar(type(self.p1).objects.all(),'bandejas')),[self.bandeja])
        self.assertTrue(familias.filtrar(type(self.p1).objects.all(),'revisar').filter(pk=self.novo.pk).exists())

    def test_papel_868_na_familia_de_papeis_oculta_residual_vazio_e_preserva_outras_revisoes(self):
        from unittest.mock import patch
        from .services import revisoes_comerciais as rev
        papel=produto('Papel Toalha Scala 12/2Un',categoria=self.desc.nome,pk=868)
        guardanapo=produto('Guardanapo auditado',categoria=self.desc.nome,pk=557)
        type(self.p1).objects.filter(pk__in=[self.p2.pk,self.p3.pk,self.novo.pk]).update(ativo=False)
        cfg=svc.estado(self.bar.pk)
        with patch.dict(familias.FAMILIAS,{'lencos':('Lenços e guardanapos',[557,558,517,511])}):
            for chave in ('bandejas','lencos','revisar'):
                r=self.client.get(self.url,{'segmento':self.bar.pk,'categoria':self.desc.pk,'familia':chave,'mostrar':'catalogo','fragmento':1})
                svc.salvar_vinculos(self.bar.pk,usuario=self.user,token=r.context['versao'],escolhas={},
                    revisao=(self.desc.pk,chave,r.context['revisao_assinatura']))
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        g=next(g for g in r.context['grupos_categorias'] if g['categoria']==self.desc)
        self.assertNotIn('revisar',[f['chave'] for f in g['familias']])
        self.assertTrue(next(f for f in g['familias'] if f['chave']=='bandejas')['revisado'])
        alvo=next(f for f in g['familias'] if f['chave']=='lencos')
        self.assertEqual(alvo['nome'],'Lenços, guardanapos e papéis absorventes')
        self.assertEqual(alvo['total'],2);self.assertFalse(alvo['revisado'])
        self.assertEqual(set(familias.filtrar(type(self.p1).objects.all(),'lencos')),{papel,guardanapo})
        self.assertFalse(familias.filtrar(type(self.p1).objects.filter(ativo=True),'revisar').exists())
        self.assertEqual(svc.estado(self.bar.pk),cfg)

    def test_pagina_agrupada_prioridade_contagens_sem_renderizar_catalogo(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.context['usar_grupos'])
        self.assertContains(r,'id="gruposComerciais"')
        self.assertNotContains(r,'id="produtosForm"')
        grupos=r.context['grupos_categorias']
        self.assertEqual([g['categoria'].pk for g in grupos],[self.desc.pk,self.beb.pk])
        desc=grupos[0]
        self.assertEqual((desc['vinculados'],desc['total']),(3,4))
        bandejas=next(f for f in desc['familias'] if f['chave']=='bandejas')
        self.assertEqual((bandejas['vinculados'],bandejas['total']),(0,1))
        self.assertFalse(r.context['abrir_categorias'])

    def test_fragmento_familia_inclui_excluido_para_restauracao_e_categoria_correta(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'catalogo','fragmento':1,
                                   'categoria':self.desc.pk,'familia':'bandejas'})
        self.assertEqual(r.status_code,200)
        self.assertEqual([l['produto'].pk for l in r.context['linhas']],[self.bandeja.pk])
        self.assertContains(r,'Excluído individualmente')
        self.assertContains(r,'grupo-produtos-form')
        self.assertNotContains(r,'id="categoriasForm"')
        self.assertEqual(self.client.get(self.url,{'segmento':self.bar.pk,'familia':'inventada'}).status_code,400)

    def test_salvar_categorias_retorna_consulta_salva_sem_edicao_automatica(self):
        r=self.client.post(self.url,{'segmento':self.bar.pk,'versao':svc.versao(svc.estado(self.bar.pk)),
            'operacao':'categorias','cat_'+str(self.beb.pk):'sem'},follow=True)
        self.assertFalse(r.context['abrir_categorias'])
        self.assertTrue(r.context['usar_grupos'])
        self.assertContains(r,'Configuração salva')
        self.assertContains(r,'Editar categorias')
        self.assertFalse(A.objects.filter(segmento=self.bar,categoria=self.beb).exists())

    def test_inclusao_preserva_grupo_familia_e_filtros_e_atualiza_contagens(self):
        url=self.url+'?segmento=%s&mostrar=catalogo&categoria=%s&familia=bandejas&navegacao=grupos'%(self.bar.pk,self.desc.pk)
        r=self.client.post(url,{'segmento':self.bar.pk,'versao':svc.versao(svc.estado(self.bar.pk)),
            'operacao':'produtos','acao_linha':'restaurar:'+str(self.bandeja.pk)},follow=True)
        self.assertTrue(r.context['usar_grupos'])
        self.assertIn('familia=bandejas',r.redirect_chain[0][0])
        bandejas=next(f for g in r.context['grupos_categorias'] if g['categoria']==self.desc for f in g['familias'] if f['chave']=='bandejas')
        self.assertEqual((bandejas['vinculados'],bandejas['total']),(1,1))

    def test_fragmentos_get_nao_alteram_configuracoes(self):
        antes=svc.estado(self.bar.pk)
        for modo in ('catalogo','especificos','desvinculados','buscar_especificos'):
            r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':modo,'fragmento':1})
            self.assertEqual(r.status_code,200)
        self.assertEqual(svc.estado(self.bar.pk),antes)

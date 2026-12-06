"""Quatro afinidades e vínculos individuais preservados dentro das categorias."""
from django.test import TestCase
from django.contrib.admin.models import LogEntry
from .tests_associacoes_comerciais import Base, produto
from .models import AssociacaoCategoriaSegmento as A, ExcecaoProdutoSegmento as E
from .services import associacoes_comerciais as svc


class ProdutosEspecificosTests(Base, TestCase):
    def post(self, **dados):
        return self.client.post(self.url+'?segmento='+str(self.bar.pk), {
            'segmento':self.bar.pk,'versao':svc.versao(svc.estado(self.bar.pk)), **dados},follow=True)

    def test_quatro_opcoes_preservam_registro_individual_e_exclusoes(self):
        self.salvar(afinidades={self.beb.pk:'individual',self.desc.pk:'principal'})
        self.salvar(produto_ids=[self.p2.pk],acao='excluir')
        antes=svc.estado(self.bar.pk)
        logs=LogEntry.objects.count()
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertEqual([v for v,_ in r.context['opcoes']],['principal','complementar','individual','sem'])
        r=self.post(operacao='categorias',**{'cat_'+str(self.beb.pk):'individual','cat_'+str(self.desc.pk):'principal'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(svc.estado(self.bar.pk),antes)
        self.assertEqual(LogEntry.objects.count(),logs)
        self.assertEqual(A.objects.get(segmento=self.bar,categoria=self.beb).afinidade,'individual')

    def test_busca_por_codigo_nome_id_categoria_e_sem_carga_integral(self):
        self.p1.codigo='7891234567890';self.p1.save(update_fields=['codigo'])
        for busca in ('7891234567890','Bebida',str(self.p1.pk)):
            r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'buscar_especificos','q':busca})
            self.assertIn(self.p1.pk,[l['produto'].pk for l in r.context['linhas']])
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'buscar_especificos'})
        self.assertEqual(r.context['pagina'].paginator.count,0)
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'buscar_especificos','categoria':self.desc.pk})
        self.assertEqual({l['produto'].pk for l in r.context['linhas']},{self.p2.pk,self.p3.pk})

    def test_vinculo_especifico_independe_categoria_sem_duplicar(self):
        self.salvar(afinidades={self.beb.pk:'principal'})
        self.post(operacao='produtos_especificos',acao='incluir',produto_ids=[self.p1.pk])
        self.assertTrue(E.objects.filter(segmento=self.bar,produto=self.p1,acao='incluir').exists())
        self.assertEqual(svc.produtos_efetivos([self.bar.pk]).count(),1)
        self.post(operacao='produtos_especificos',acao='incluir',produto_ids=[self.p1.pk])
        self.assertEqual(E.objects.filter(segmento=self.bar,produto=self.p1).count(),1)
        self.post(operacao='categorias',**{'cat_'+str(self.beb.pk):'sem'})
        self.assertEqual(list(svc.produtos_efetivos([self.bar.pk])),[self.p1])
        self.post(operacao='produtos_especificos',acao='restaurar',produto_ids=[self.p1.pk])
        self.assertFalse(E.objects.filter(segmento=self.bar,produto=self.p1).exists())
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).exists())

    def test_retirar_vinculo_especifico_restaura_categoria_e_exclusao_continua_valida(self):
        self.salvar(afinidades={self.desc.pk:'complementar'})
        self.post(operacao='produtos_especificos',acao='incluir',produto_ids=[self.p2.pk])
        self.post(operacao='produtos_especificos',acao='restaurar',produto_ids=[self.p2.pk])
        self.assertTrue(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.p2.pk).exists())
        self.post(operacao='produtos',acao='excluir',produto_ids=[self.p2.pk])
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.p2.pk).exists())
        self.assertTrue(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.p3.pk).exists())

    def test_busca_exclui_inativos_e_get_preserva_configuracoes(self):
        produto('Indisponivel',ativo=False)
        self.salvar(afinidades={self.beb.pk:'individual'})
        antes=svc.estado(self.bar.pk)
        for modo in ('buscar_especificos','especificos','desvinculados','catalogo'):
            r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':modo,'q':'Indisponivel'})
            self.assertEqual(r.context['pagina'].paginator.count,0)
        self.assertEqual(svc.estado(self.bar.pk),antes)

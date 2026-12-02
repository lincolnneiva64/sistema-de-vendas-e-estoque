"""Correct synthetic actor only; original business assertions remain inherited."""
from django.contrib.auth import get_user_model
from estoque.tests_correcao_compra import CorrecaoCompraSemMovimentoTests,CorrecaoCompraPreviewTests
from estoque.models import Produto,MovimentoFinanceiro
from estoque.tests_edicao_compra import EdicaoFixture,EdicaoCompraTests
from django.test import TestCase
from django.test import override_settings,RequestFactory
from unittest.mock import patch
from functools import wraps
from estoque.tests_decisoes_precos_browser import DecisoesBrowserTests
from django.urls import reverse


def produto_un_valido(method):
    @wraps(method)
    def test(self):
        create=Produto.objects.create
        def fixture(**kwargs):
            # These three old cases intend an UN purchase but omit the product's
            # unit. Supply only missing fixture metadata; keep all assertions.
            kwargs.setdefault('unidade_compra','UN')
            return create(**kwargs)
        with patch.object(Produto.objects,'create',side_effect=fixture):
            method(self)
    return test


class EdicaoComCadastroValidoTests(EdicaoFixture,TestCase):
    test_adicao_remocao_e_troca_aplicam_apenas_diferencas=produto_un_valido(EdicaoCompraTests.test_adicao_remocao_e_troca_aplicam_apenas_diferencas)
    test_novo_item_e_remocao_com_auditoria=produto_un_valido(EdicaoCompraTests.test_novo_item_e_remocao_com_auditoria)
    test_snapshot_de_preco_impede_remocao_e_troca=produto_un_valido(EdicaoCompraTests.test_snapshot_de_preco_impede_remocao_e_troca)

    def test_anonimo_vai_ao_login_e_nao_pode_alterar_estoque(self):
        self.client.logout()
        before=list(Produto.objects.values_list('pk','quantidade'))
        response=self.client.get(self.url)
        self.assertEqual(response.status_code,302)
        self.assertIn('/entrar/',response['Location'])
        self.assertEqual(self.client.post(self.url,{'acao_compra':'salvar_edicao_finalizada'}).status_code,401)
        self.assertEqual(before,list(Produto.objects.values_list('pk','quantidade')))


class CorrecaoCompraAutorizadaTests(CorrecaoCompraSemMovimentoTests):
    def setUp(self):
        super().setUp()
        # The legacy fixture calls owner-only correction routes but creates an
        # unprivileged actor. Change the fictitious actor, never application policy.
        self.user.is_superuser=True
        self.user.is_staff=True
        self.user.save(update_fields=['is_superuser','is_staff'])

    def test_controle_negativo_usuario_comum_continua_sem_acesso(self):
        outro=get_user_model().objects.create_user('sem-permissao-ficticio')
        self.client.force_login(outro)
        antes=list(Produto.objects.values_list('pk','quantidade').order_by('pk'))
        financeiros=MovimentoFinanceiro.objects.count()
        self.assertEqual(self.client.get(self.url,secure=True).status_code,403)
        self.assertEqual(self.client.post(self.url,self.dados(),secure=True).status_code,403)
        self.assertEqual(antes,list(Produto.objects.values_list('pk','quantidade').order_by('pk')))
        self.assertEqual(financeiros,MovimentoFinanceiro.objects.count())


class PreviaCompraAutorizadaTests(CorrecaoCompraPreviewTests):
    def setUp(self):
        super().setUp()
        self.user.is_superuser=True
        self.user.is_staff=True
        self.user.save(update_fields=['is_superuser','is_staff'])


class ReenvioCompraSemDuplicacaoTests(DecisoesBrowserTests):
    def test_reenvio_retorna_comprovacao_sem_duplicar_entrada_ou_financeiro(self):
        from inventario.models import MovimentoObservado
        t=self.navegador();self.abrir(t);self.revisar(t)
        self.tocar(t,'#btnRevisarPrecosAgoraCompra')
        t.evaluate("window.fetchAntesPerda=fetch;window.fetch=async(...args)=>{const resposta=await fetchAntesPerda(...args);if(args[1]?.headers?.['X-Compra-Decisao']==='1')throw new TypeError('Resposta fictícia perdida');return resposta};true")
        self.tocar(t,'#btnContinuarSemAtualizarPrecosCompra')
        t.wait("!!document.querySelector('#erroSalvarPreRevisaoCompra') && !document.querySelector('#erroSalvarPreRevisaoCompra').hidden && !document.querySelector('#btnSalvarCompra').disabled")
        self.assertIn('Sem confirmação',t.evaluate("document.querySelector('#erroSalvarPreRevisaoCompra').textContent"))
        self.compra.refresh_from_db();self.produto.refresh_from_db()
        self.assertEqual(self.compra.status,'finalizada')
        self.assertEqual(self.produto.quantidade,25)
        financeiros=MovimentoFinanceiro.objects.filter(compra=self.compra).count()
        movimentos=MovimentoObservado.objects.filter(produto=self.produto,origem='compra').count()
        self.assertEqual(financeiros,1)
        self.assertEqual(movimentos,1)
        t.evaluate("window.fetch=fetchAntesPerda;true")
        self.tocar(t,'#btnSalvarCompra')
        t.wait('location.pathname === '+__import__('json').dumps(reverse('estoque:compras_detalhe',args=[self.compra.pk])))
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.quantidade,25)
        self.assertEqual(MovimentoFinanceiro.objects.filter(compra=self.compra).count(),financeiros)
        self.assertEqual(MovimentoObservado.objects.filter(produto=self.produto,origem='compra').count(),movimentos)


class EntradaLegadaIsoladaTests(TestCase):
    def test_ramo_legado_sem_controle_e_com_controle_fisico(self):
        import ast
        import inspect
        from pathlib import Path
        from decimal import Decimal
        from django.contrib.messages.storage.fallback import FallbackStorage
        from estoque import views
        from estoque.models import Fornecedor,Compra
        from estoque.services import estoque_fisico as f
        source=ast.parse((Path(__file__).resolve().parents[1]/'estoque/views.py').read_text(encoding='utf-8'))
        definitions=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='compras_nova']
        self.assertGreaterEqual(len(definitions),2)
        self.assertGreater(inspect.unwrap(views.compras_nova).__code__.co_firstlineno,definitions[0].lineno)
        namespace=vars(views).copy()
        exec(compile(ast.Module(body=[definitions[0]],type_ignores=[]),'entrada_legada_isolada','exec'),namespace)
        user=get_user_model().objects.create_superuser('entrada-ficticia','','teste')
        fornecedor=Fornecedor.objects.create(nome='Fornecedor fictício')
        for active in (False,True):
            with self.subTest(controle=active),override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=active):
                p=Produto.objects.create(nome='Pacote fictício',unidade_compra='FD',unidade_venda_2='KG',
                    vende_fracionado=True,fator_conversao=30,quantidade=0,preco_compra=10,preco_vista=15,preco_prazo=16)
                if active:
                    f.autorizar(p.pk,user,'Embalagem fictícia fechada de 1 KG.')
                    f.escrever(p.pk,saldo=2,evidencia={'teste':'entrada'})
                request=RequestFactory().post('/somente-teste-isolado/',dict(
                    fornecedor_id=fornecedor.pk,data_compra='2026-12-02',tipo_pagamento='aprazo',
                    data_vencimento='2027-01-02',**{'produto_id[]':[str(p.pk)],'quantidade[]':['1'],
                        'unidade[]':['FD'],'preco_unitario[]':['10'],'observacao_item[]':['']}))
                request.user=user;request.session={};request._messages=FallbackStorage(request)
                response=namespace['compras_nova'](request)
                self.assertEqual(response.status_code,302)
                p.refresh_from_db()
                self.assertEqual(p.quantidade,f.projetar(32,30) if active else Decimal(1))
                self.assertEqual(Compra.objects.latest('pk').contas_pagar.get().valor_original,10)

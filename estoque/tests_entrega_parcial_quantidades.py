"""Entregas fictícias: quantidades conferidas não alteram a nota ou o financeiro."""
from decimal import Decimal
from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from estoque import models as m, views
from estoque.tests_pendencias_entrega_500 import PendenciasEntregaFixtures
from estoque.services.checklist_entrega import salvar_fase, preparar_quantidades, CORRECAO_PARCIAL
from estoque.services import pendencias_operacionais as fila, gestao_pendencias_entrega as gestao
from estoque.services.andamento_entregas import preparar_andamento
from estoque.services.vendas import criar_ou_atualizar_venda, ErroGravarVenda


class QuantidadesEntregaTests(PendenciasEntregaFixtures, TestCase):
    def preparar(self, unidade='UN', quantidade='4'):
        b,c=self.criar(dias=2)
        c.item_venda.quantidade=Decimal(quantidade);c.item_venda.unidade=unidade
        c.item_venda.valor_total=Decimal(quantidade)*10;c.item_venda.save()
        b.venda.total=c.item_venda.valor_total;b.venda.tipo_pagamento='A prazo';b.venda.save()
        return b,c

    def conferir(self,b,c,quantidade):
        salvar_fase(b,[c],'entrega',{c.item_venda_id:False},conferido=True,concluida=True,
            usuario=self.user,quantidades={c.item_venda_id:quantidade})

    def dados(self,b,c,quantidade='3'):
        iv=c.item_venda
        return dict(venda_id=b.venda_id,cliente_id=b.venda.cliente_id,data_venda=str(b.venda.data_venda),
            tipo_pagamento='A prazo',operador='Funcionário fictício',pendencia_entrega=fila.contexto_editor(b.venda,c.pk),
            itens=[dict(item_id=iv.pk,produto_id=iv.produto_id,produto_nome=iv.produto.nome,quantidade=quantidade,
                unidade=iv.unidade,preco_unitario=str(iv.preco_unitario))])

    def test_parcial_registra_quantidades_sem_mudar_nota_estoque_financeiro(self):
        b,c=self.preparar();antes=b.venda.total;estoque=c.item_venda.produto.quantidade
        self.conferir(b,c,'3')
        ps=views.listar_pendencias_entrega();self.assertEqual(len(ps),1)
        self.assertTrue(ps[0]['entrega_parcial']);self.assertEqual(ps[0]['quantidade_original'],4)
        self.assertEqual(ps[0]['quantidade_entregue'],3);self.assertEqual(ps[0]['quantidade_faltante'],1)
        self.assertEqual(views.pendencias_sugeriveis_entrega(),[])
        c.refresh_from_db();self.assertFalse(c.entregue);self.assertTrue(c.carregado)
        b.venda.refresh_from_db();self.assertEqual(b.venda.total,antes)
        c.item_venda.produto.refresh_from_db();self.assertEqual(c.item_venda.produto.quantidade,estoque)
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())
        r=self.client.get('/entregas/pendencias/')
        self.assertContains(r,'Retirar da nota:');self.assertNotContains(r,'data-decisao="reprogramar"')

    def test_integral_e_zero_preservam_alternativas_e_legado_nao_inventa_quantidade(self):
        b,c=self.preparar()
        self.assertIsNone(views.listar_pendencias_entrega()[0]['quantidade_entregue'])
        self.conferir(b,c,'0');self.assertFalse(views.listar_pendencias_entrega()[0]['entrega_parcial'])
        self.assertEqual(len(views.pendencias_sugeriveis_entrega()),1)
        self.conferir(b,c,'4');self.assertEqual(views.listar_pendencias_entrega(),[])

    def test_rejeita_negativos_superiores_precisao_e_unidade_inteira_sem_efeitos(self):
        b,c=self.preparar();antes=self.retrato()
        for q in ['-1','5','0.0001','NaN','Infinity','2.5']:
            with self.subTest(q=q),self.assertRaises(ValueError):self.conferir(b,c,q)
            self.assertEqual(antes,self.retrato())

    def test_peso_e_conversao_de_embalagem(self):
        b,c=self.preparar('KG','4.125');self.conferir(b,c,'3.075')
        self.assertEqual(views.listar_pendencias_entrega()[0]['quantidade_faltante'],Decimal('1.050'))
        outro,ck=self.preparar('PCT','4');self.conferir(outro,ck,'3.5')
        self.assertTrue(all(p['entrega_parcial'] for p in views.listar_pendencias_entrega()))

    def test_correcao_confirmada_resolve_sem_falsear_checklist_historico(self):
        b,c=self.preparar();self.conferir(b,c,'3')
        contexto=self.dados(b,c)
        self.client.get('/vendas/',{'editar':b.venda_id,'pendencia':c.pk})
        self.assertEqual(len(views.listar_pendencias_entrega()),1)
        with self.assertRaises(ErroGravarVenda):criar_ou_atualizar_venda(usuario=self.user,dados={**contexto,'itens':[]})
        self.assertEqual(len(views.listar_pendencias_entrega()),1)
        resultado=criar_ou_atualizar_venda(usuario=self.user,dados=contexto)
        self.assertEqual(resultado.venda.total,30)
        self.assertEqual(m.ContaReceber.objects.get(venda_id=b.venda_id).valor_em_aberto,30)
        self.assertEqual(views.listar_pendencias_entrega(),[])
        c.refresh_from_db();self.assertFalse(c.entregue)
        self.assertEqual(m.EventoVenda.objects.filter(tipo_evento=CORRECAO_PARCIAL).count(),1)
        rota=m.EntregaRota.objects.prefetch_related('itens__venda__cliente','itens__checklist_itens__item_venda').get(pk=b.rota_id)
        preparar_andamento([rota]);gestao.preparar_cards([rota])
        self.assertEqual(rota.andamento['corrigidas_documentalmente'],1)
        self.assertEqual(rota.andamento['pendentes'],0)
        self.assertTrue(any(p.get('documental') for p in views.listar_pendencias_resolvidas_entrega()))
        historico=self.client.get('/entregas/pendencias/?status=resolvidas')
        self.assertEqual(historico.status_code,200)
        self.assertNotContains(historico,'origem=pendencias_resolvidas')

    def test_misto_corrige_parcial_e_reentrega_somente_o_totalmente_nao_entregue(self):
        b,c=self.preparar()
        produto=m.Produto.objects.create(nome='Outro produto fictício',quantidade=20,unidade_compra='UN',unidade_venda_1='UN',preco_compra=5,preco_vista=10,preco_prazo=10)
        item=m.ItemVenda.objects.create(venda=b.venda,produto=produto,quantidade=2,unidade='UN',preco_unitario=10,valor_total=20)
        outro=m.EntregaChecklistItem.objects.create(rota_item=b,item_venda=item)
        b.venda.total=60;b.venda.save()
        salvar_fase(b,[c,outro],'entrega',{c.item_venda_id:False,item.pk:False},usuario=self.user,
            conferido=True,concluida=True,quantidades={c.item_venda_id:'3',item.pk:'0'})
        dados=self.dados(b,c)
        dados['itens'].append(dict(item_id=item.pk,produto_id=produto.pk,produto_nome=produto.nome,quantidade='2',unidade='UN',preco_unitario='10'))
        criar_ou_atualizar_venda(usuario=self.user,dados=dados)
        ps=views.listar_pendencias_entrega();self.assertEqual([p['item_venda_id'] for p in ps],[item.pk])
        bloco=fila.grupos()[0]['blocos'][0]['bloco']
        resultado=gestao.executar(usuario=self.user,post=dict(bloco_id=str(b.pk),acao_gestao='reprogramar',
            operacao_pendencia=str(uuid4()),versao_entrega=bloco.gestao_versao,modalidade='data',nova_data=str(timezone.localdate()),motivo='Cliente ausente'))
        futuro=m.EntregaRotaItem.objects.get(rota_id=resultado['rota_destino_id'])
        self.assertEqual(list(futuro.checklist_itens.values_list('item_venda_id',flat=True)),[item.pk])
        c.refresh_from_db();self.assertFalse(c.entregue)

    def test_correcao_para_quantidade_diferente_nao_resolve_e_reverte(self):
        b,c=self.preparar();self.conferir(b,c,'3');antes=self.retrato()
        with self.assertRaises(ErroGravarVenda):criar_ou_atualizar_venda(usuario=self.user,dados=self.dados(b,c,'2'))
        self.assertEqual(antes,self.retrato())

    def test_notas_com_recebimentos_preservam_bloqueio_e_pagamentos_originais(self):
        for pago in [Decimal('10'),Decimal('40'),Decimal('35')]:
            with self.subTest(pago=pago):
                b,c=self.preparar();self.conferir(b,c,'3')
                conta=m.ContaReceber.objects.create(venda=b.venda,cliente=self.cliente,data_emissao=b.venda.data_venda,
                    valor_original=40,valor_em_aberto=40-pago,status='paga' if pago==40 else 'parcial')
                recebimento=m.RecebimentoContaReceber.objects.create(conta=conta,data_recebimento=timezone.localdate(),valor=pago)
                antes=self.retrato()
                with self.assertRaises(ErroGravarVenda):criar_ou_atualizar_venda(usuario=self.user,dados=self.dados(b,c))
                self.assertEqual(antes,self.retrato());recebimento.refresh_from_db();self.assertEqual(recebimento.valor,pago)
                self.assertFalse(m.CreditoCliente.objects.exists())

    def test_parcial_nao_pode_ser_confirmada_ou_reprogramada_pelo_card(self):
        b,c=self.preparar();self.conferir(b,c,'3')
        for acao in ['confirmar','reprogramar']:
            p=fila.grupos()[0]['blocos'][0];bloco=p['bloco']
            with self.assertRaisesMessage(ValueError,'entrega parcial'):
                gestao.executar(usuario=self.user,post=dict(bloco_id=str(b.pk),acao_gestao=acao,
                    operacao_pendencia=str(uuid4()),versao_entrega=bloco.gestao_versao,modalidade='proxima',motivo='Cliente ausente',confirmacao='sim'))

    def test_referencia_online_desatualizada_nao_sobrescreve_ou_duplica_conferencia(self):
        b,c=self.preparar();preparar_quantidades([b])
        referencias={i.item_venda_id:i.referencia_entrega for i in b.checklist_itens.all()}
        salvar_fase(b,[c],'entrega',{c.item_venda_id:False},usuario=self.user,quantidades={c.item_venda_id:'3'},referencias=referencias)
        antes=self.retrato()
        with self.assertRaisesMessage(ValueError,'mudou'):
            salvar_fase(b,[c],'entrega',{c.item_venda_id:False},usuario=self.user,quantidades={c.item_venda_id:'2'},referencias=referencias)
        self.assertEqual(antes,self.retrato())
        self.assertEqual(m.EventoVenda.objects.filter(tipo_evento='conferencia_entrega_registrada').count(),1)

    def test_rodape_cliente_so_promete_correcao_para_parcial(self):
        b,c=self.preparar();self.conferir(b,c,'3')
        r=self.client.get(f'/entregas/{b.rota_id}/checklist/cliente/{b.venda_id}/')
        if r.status_code==404:
            from django.urls import reverse
            r=self.client.get(reverse('estoque:entrega_rota_checklist_cliente',kwargs=dict(rota_id=b.rota_id,venda_id=b.venda_id)))
        self.assertContains(r,'Produtos com entrega parcial')

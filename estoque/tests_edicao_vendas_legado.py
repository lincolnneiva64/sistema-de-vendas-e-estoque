"""Retirada das interfaces antigas, com dados fictícios e histórico preservado."""
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from django.test import TestCase, Client
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse

from estoque import models as m
from estoque.tests_pendencias_entrega_500 import PendenciasEntregaFixtures


class EdicaoLegadaRetiradaTests(PendenciasEntregaFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.bloco, self.checklist = self.criar()
        self.venda = self.bloco.venda
        self.item = self.checklist.item_venda
        m.EventoVenda.objects.create(venda=self.venda, tipo_evento='registro_historico',
            descricao='Registro fictício anterior, preservado integralmente.', usuario='responsável anterior')

    def urls(self):
        return [reverse('estoque:'+nome, args=args) for nome,args in [
            ('venda_editar_revisao',[self.venda.pk]),
            ('venda_editar_cabecalho',[self.venda.pk]),
            ('venda_adicionar_produto_item',[self.venda.pk]),
            ('venda_editar_quantidade_item',[self.venda.pk,self.item.pk]),
            ('venda_revisar_remocao_item',[self.venda.pk,self.item.pk]),
            ('revisar_remocao_pendencia_da_nota',[self.checklist.pk])]]

    def test_seis_entradas_abrem_somente_editor_atual_e_nao_gravam(self):
        antes=self.retrato()
        with CaptureQueriesContext(connection) as qs:
            for url in self.urls():
                with self.subTest(url=url):
                    r=self.client.get(url,{'next':'/entregas/pendencias/'})
                    self.assertEqual(r.status_code,302)
                    destino=urlsplit(r.url)
                    self.assertEqual(destino.path,'/vendas/')
                    self.assertEqual(parse_qs(destino.query)['editar'],[str(self.venda.pk)])
        self.assertEqual(antes,self.retrato())
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in qs))

    def test_post_antigo_nao_pode_movimentar_venda_estoque_ou_financeiro(self):
        antes=self.retrato()
        for url in self.urls():
            with self.subTest(url=url):
                r=self.client.post(url,{'nova_quantidade':'0','confirmar':'sim','acao':'remover',
                    'produto_id':self.item.produto_id,'quantidade':'10','preco_unitario':'1'})
                self.assertEqual(r.status_code,405)
                self.assertEqual(antes,self.retrato())

    def test_item_pendente_mantem_contexto_exato_e_destaque_no_editor(self):
        url=reverse('estoque:venda_editar_quantidade_item',args=[self.venda.pk,self.item.pk])
        r=self.client.get(url)
        query=parse_qs(urlsplit(r.url).query)
        self.assertEqual(query['pendencia'],[str(self.checklist.pk)])
        self.assertEqual(query['item_foco'],[str(self.item.pk)])
        antes=self.retrato()
        pagina=self.client.get(r.url)
        self.assertEqual(pagina.status_code,200)
        contexto=pagina.context['venda_edicao']
        self.assertEqual(contexto['pendencia_entrega']['item_id'],self.item.pk)
        self.assertEqual(contexto['item_foco'],self.item.pk)
        self.assertEqual(antes,self.retrato())

    def test_item_de_outra_venda_e_retorno_externo_nao_sao_aceitos(self):
        outro,c=self.criar()
        url=reverse('estoque:venda_editar_quantidade_item',args=[self.venda.pk,c.item_venda_id])
        self.assertEqual(self.client.get(url).status_code,404)
        r=self.client.get(self.urls()[0],{'next':'https://externo.invalid/'})
        self.assertNotIn('next',parse_qs(urlsplit(r.url).query))

    def test_cancelada_nao_e_reativada_pela_entrada_antiga(self):
        m.Venda.objects.filter(pk=self.venda.pk).update(cancelada=True)
        antes=self.retrato()
        r=self.client.get(self.urls()[0],follow=True)
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.context['venda_edicao']['cancelada'])
        self.assertEqual(antes,self.retrato())

    def test_historico_resolvido_continua_disponivel_sem_painel_antigo(self):
        m.EventoVenda.objects.create(venda=self.venda, tipo_evento='pendencia_removida_da_nota',
            descricao='Pendencia da rota #9999 resolvida por edicao da nota. Item removido: Produto anterior - 2 UN (R$ 20.00).')
        antes=self.retrato()
        r=self.client.get('/entregas/pendencias/?status=resolvidas')
        self.assertContains(r,'Produto anterior')
        self.assertContains(r,'Rota #9999')
        self.assertNotContains(r,'Tratar pendência')
        self.assertNotContains(r,'remover-da-nota/')
        self.assertNotContains(r,'pend-tratar-toggle')
        self.assertEqual(antes,self.retrato())

    def test_nota_preserva_acoes_financeiras_nao_substituidas(self):
        m.ContaReceber.objects.create(venda=self.venda,cliente=self.cliente,
            data_emissao=self.venda.data_venda,valor_original=10,valor_em_aberto=0,status='paga')
        r=self.client.get(reverse('estoque:venda_detalhe',args=[self.venda.pk]))
        self.assertContains(r,reverse('estoque:venda_ajuste_item_quitado',args=[self.venda.pk]))
        self.assertContains(r,'/vendas/?editar='+str(self.venda.pk))
        for url in self.urls()[:5]:self.assertNotContains(r,url+'"')

    def test_permissoes_e_csrf_continuam_no_servidor(self):
        self.client.logout()
        for url in self.urls():
            self.assertIn(self.client.get(url).status_code,(302,403))
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.urls()[0],{}).status_code,403)

    def test_templates_aposentados_nao_sao_dependencias_de_execucao(self):
        root=Path(__file__).resolve().parents[1]
        aposentados=['venda_editar_revisao.html','venda_editar_cabecalho.html',
            'venda_editar_quantidade_item.html','venda_adicionar_produto_item.html',
            'venda_revisar_remocao_item.html','revisar_remocao_pendencia_da_nota.html','vendas.html']
        for nome in aposentados:
            self.assertFalse((root/'estoque/templates/estoque'/nome).exists())
            for source in (root/'estoque/views.py',root/'offline/rua_paginas.py',root/'offline/rua_entregas.py'):
                self.assertNotIn('"estoque/'+nome+'"',source.read_text(encoding='utf-8'))

"""Auditoria funcional final; todas as escritas são no PostgreSQL descartável."""
from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from django.test import override_settings
from . import tests_preferencias_comerciais as dominio
from . import tests_preferencias_browser as navegador
from .models import Produto,PreferenciaComercialCliente as P,EventoPreferenciaComercial as E,Venda,Pedido
from .services import preferencias_comerciais as preferencias


class ExpiracaoMotorTests(dominio.PreferenciasTests):
    def test_expiracao_na_consulta_real_do_motor_em_ambos_modulos(self):
        agora=timezone.now()
        for dias in preferencias.PRAZOS:
            with patch.object(preferencias.timezone,'now',return_value=agora):self.decisao(acao='suspender',dias=dias)
            fim=agora+timedelta(days=dias)
            for modulo in ('venda','pedido'):
                with patch.object(preferencias.timezone,'now',return_value=fim-timedelta(microseconds=1)):
                    self.assertNotIn(self.p1.pk,{s['produto_id'] for s in self.oportunidades(contexto=modulo)})
                with patch.object(preferencias.timezone,'now',return_value=fim):
                    self.assertIn(self.p1.pk,{s['produto_id'] for s in self.oportunidades(contexto=modulo)})
        self.assertEqual(E.objects.count(),4);self.assertEqual(P.objects.get().estado,'suspenso')


@override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class AuditoriaBrowserTests(navegador.PreferenciasBrowserTests):
    def restantes(self,tab):return int(tab.evaluate("document.querySelector('.oc-resumo').textContent.match(/^\\d+/)[0]"))

    def test_persistencia_entre_paginas_modulos_contadores_e_venda_manual(self):
        self.outro.categoria=self.cat.nome;self.outro.save(update_fields=['categoria'])
        vendas=Venda.objects.count();pedidos=Pedido.objects.count()
        v=self.navegador();self.abrir_modulo(v,'venda',1366);antes=self.restantes(v)
        v.evaluate(f"document.querySelector('[data-nao-oferecer=\"{self.outro.pk}\"]').click();document.querySelector('[data-confirmar-preferencia]').click()")
        v.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(self.restantes(v),antes-1)
        self.assertEqual(P.objects.get(produto=self.outro).estado,'nao_oferecer')
        # A restrição comercial não pode impedir o lançamento manual desse produto.
        v.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")
        self.lancar_manual(v)
        v.wait("document.querySelectorAll('#tabelaProdutos tr').length===1")
        self.assertEqual(int(v.evaluate("document.querySelector('#tabelaProdutos tr').dataset.produtoId")),self.outro.pk)
        p=self.navegador();self.abrir_modulo(p,'pedido',390)
        self.assertEqual(self.restantes(p),antes-1)
        p.evaluate("document.querySelectorAll('.oc-categoria').forEach(c=>c.open=true)")
        while p.evaluate("document.querySelector('[data-mais]')!==null"):p.evaluate("document.querySelector('[data-mais]').click()")
        self.assertFalse(p.evaluate(f"document.querySelector('article[data-produto-id=\"{self.outro.pk}\"]')!==null"))
        self.conferir_painel(p)
        p.call('Page.reload');p.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
        p.evaluate("document.getElementById('btn-oportunidades-cliente').click()")
        p.wait("document.querySelector('#oportunidadesComerciais article')!==null")
        self.assertEqual(self.restantes(p),antes-1)
        p.evaluate("document.querySelector('[data-preferencias]').click()")
        p.wait(f"document.querySelector('[data-reativar=\"{self.outro.pk}\"]')!==null")
        p.evaluate(f"document.querySelector('[data-reativar=\"{self.outro.pk}\"]').click();document.querySelector('[data-confirmar-preferencia]').click()")
        p.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(self.restantes(p),antes)
        self.assertEqual(P.objects.get(produto=self.outro).estado,'liberado')
        self.conferir_painel(p)
        self.assertEqual(E.objects.count(),2)
        self.assertEqual((Venda.objects.count(),Pedido.objects.count()),(vendas,pedidos))
        self.outro.refresh_from_db();self.assertEqual(self.outro.quantidade,10)

    def test_exclusao_parcial_e_total_da_familia_atualiza_apenas_contadores_aplicaveis(self):
        self.novo('Sacola adicional',pk=134,categoria=self.desc.nome)
        t=self.navegador();self.abrir_modulo(t,'pedido',320);antes=self.restantes(t)
        def abrir_lote():
            t.evaluate("document.querySelectorAll('.oc-categoria').forEach(c=>c.open=true);document.querySelector('[data-nao-oferecer=\"132\"]').click();document.querySelector('.oc-pref-familia').click()")
            t.wait("document.querySelectorAll('.oc-pref-produtos input').length===3")
        abrir_lote()
        t.evaluate("document.querySelectorAll('.oc-pref-produtos input').forEach(c=>{c.checked=c.dataset.prefProduto==='134';c.dispatchEvent(new Event('change',{bubbles:true}))});document.querySelector('[data-confirmar-preferencia]').click()")
        t.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(set(P.objects.filter(estado='nao_oferecer').values_list('produto_id',flat=True)),{134})
        self.assertEqual(self.restantes(t),antes-1)
        abrir_lote();t.evaluate("document.querySelector('.oc-pref-produtos button').click();document.querySelector('[data-confirmar-preferencia]').click()")
        t.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(set(P.objects.filter(estado='nao_oferecer').values_list('produto_id',flat=True)),{132,133,134})
        # #133 já era compra recente: a segunda seleção remove só #132 da lista.
        self.assertEqual(self.restantes(t),antes-2)
        self.assertIn('0 dispensadas',t.evaluate("document.querySelector('.oc-resumo').textContent"))
        self.conferir_painel(t)

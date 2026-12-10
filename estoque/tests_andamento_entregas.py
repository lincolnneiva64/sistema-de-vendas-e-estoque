"""Andamento visual: banco descartável e navegador sem rede, sem servidor paralelo."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from offline.browser_support import Chrome
from . import models as m
from .services.andamento_entregas import preparar_andamento

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


class AndamentoEntregasTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('andamento-ficticio', password='teste')
        self.client.force_login(self.user)
        self.cliente = m.Cliente.objects.create(nome='Cliente fictício do andamento')
        self.produto = m.Produto.objects.create(nome='Produto fictício do andamento', unidade_compra='UN',
            quantidade=10, preco_compra=5, preco_vista=8, preco_prazo=9)
        self.rota = m.EntregaRota.objects.create(tipo='rota')
        self.venda = m.Venda.objects.create(cliente=self.cliente, data_venda=timezone.localdate(), tipo_pagamento='Pix')
        self.item = m.ItemVenda.objects.create(venda=self.venda, produto=self.produto, quantidade=1,
            unidade='UN', preco_unitario=8, valor_total=8)
        self.bloco = m.EntregaRotaItem.objects.create(rota=self.rota, venda=self.venda)
        self.check = m.EntregaChecklistItem.objects.create(rota_item=self.bloco, item_venda=self.item)

    def consulta(self):
        rotas = list(m.EntregaRota.objects.prefetch_related('itens__venda__cliente',
            'itens__checklist_itens__item_venda__produto'))
        with self.assertNumQueries(1):
            preparar_andamento(rotas)
        return next(r.andamento for r in rotas if r.pk == self.rota.pk)

    def salvar_entrega(self, *, entregue=True, concluida=True):
        m.EntregaChecklistItem.objects.filter(pk=self.check.pk).update(entregue=entregue)
        m.EntregaRotaItem.objects.filter(pk=self.bloco.pk).update(
            observacao='[checklist_entrega_salva]', conferido_cliente=True, entrega_concluida=concluida)

    def test_cinza_na_criacao_ou_somente_carregamento(self):
        self.assertEqual(self.consulta()['codigo'], 'aguardando')
        m.EntregaChecklistItem.objects.filter(pk=self.check.pk).update(carregado=True)
        self.assertEqual(self.consulta()['codigo'], 'aguardando')

    def test_conclusao_exige_conferencia_salva_e_todos_os_produtos(self):
        m.EntregaChecklistItem.objects.filter(pk=self.check.pk).update(entregue=True)
        self.assertEqual(self.consulta()['codigo'], 'parcial')
        self.salvar_entrega()
        self.assertEqual(self.consulta(), dict(codigo='concluida', texto='Entregas concluídas e conferidas', total=1, concluidas=1))
        self.rota.refresh_from_db()
        self.assertEqual(self.rota.status, 'aberta')
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.quantidade, 10)
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_flag_concluida_nao_esconde_mercadoria_ou_checklist_ausente(self):
        self.salvar_entrega(entregue=False)
        self.assertEqual(self.consulta()['codigo'], 'parcial')
        self.salvar_entrega()
        m.ItemVenda.objects.create(venda=self.venda, produto=self.produto, quantidade=2,
            unidade='UN', preco_unitario=8, valor_total=16)
        self.assertEqual(self.consulta()['concluidas'], 0)
        self.assertEqual(self.consulta()['codigo'], 'parcial')

    def test_status_parcial_vazio_e_cancelamento_da_venda(self):
        self.salvar_entrega()
        m.EntregaRotaItem.objects.filter(pk=self.bloco.pk).update(status='parcial')
        self.assertEqual(self.consulta()['codigo'], 'parcial')
        m.Venda.objects.filter(pk=self.venda.pk).update(cancelada=True)
        self.assertEqual(self.consulta()['total'], 0)
        self.assertEqual(self.consulta()['codigo'], 'aguardando')

    def test_6_de_6_e_uma_consulta_adicional_por_pagina(self):
        self.salvar_entrega()
        for _ in range(5):
            venda = m.Venda.objects.create(cliente=self.cliente, data_venda=timezone.localdate())
            item = m.ItemVenda.objects.create(venda=venda, produto=self.produto, quantidade=1,
                unidade='UN', preco_unitario=8, valor_total=8)
            bloco = m.EntregaRotaItem.objects.create(rota=self.rota, venda=venda,
                conferido_cliente=True, entrega_concluida=True, observacao='[checklist_entrega_salva]')
            m.EntregaChecklistItem.objects.create(rota_item=bloco, item_venda=item, entregue=True)
        self.assertEqual(self.consulta()['concluidas'], 6)
        response = self.client.get(reverse('estoque:entregas_dia'))
        self.assertContains(response, '6 de 6 entregas concluídas')
        self.assertContains(response, 'Entregas concluídas e conferidas')
        self.rota.refresh_from_db()
        self.assertEqual(self.rota.status, 'aberta')

    def test_reentrega_conta_somente_itens_da_pendencia_sem_sql_na_carga(self):
        self.salvar_entrega()
        self.bloco.refresh_from_db(); self.check.refresh_from_db()
        self.bloco.venda = self.venda
        self.rota._prefetched_objects_cache = {'itens':[self.bloco]}
        self.bloco._prefetched_objects_cache = {'checklist_itens':[self.check]}
        with self.assertNumQueries(0):
            preparar_andamento([self.rota], itens_por_venda={self.venda.pk:[self.item]},
                checklists_por_origem={self.bloco.pk:[self.check]})
        self.assertEqual(self.rota.andamento['concluidas'], 1)
        pendencia = m.EntregaRotaItem.objects.create(rota=self.rota, venda=self.venda,
            is_pendencia=True, origem_pendencia=self.bloco, conferido_cliente=True)
        m.EntregaChecklistItem.objects.create(rota_item=pendencia, item_venda=self.item, entregue=True)
        self.assertEqual(self.consulta()['concluidas'], 2)

    def test_descarga_e_reenvio_refletem_estado_confirmado_sem_movimentacao(self):
        from offline.rua_descarga import processar, referencia_bloco
        self.check = m.EntregaChecklistItem.objects.select_related('item_venda__produto').get(pk=self.check.pk)
        base = referencia_bloco(self.bloco, [self.check])
        cmd = dict(operation_id=str(uuid4()), device_id=str(uuid4()), actor_id=str(self.user.pk),
            environment_id='isolado', type='modo_rua.checklist_entrega', schema_version=1,
            aggregate_id=str(self.bloco.pk), sequence=1, created_at=timezone.now().isoformat(),
            payload=dict(rota_id=self.rota.pk, venda_id=self.venda.pk, fase='entrega', base_carga=base,
                depende_de=[], itens=[dict(item_venda_id=self.item.pk, valor=True)],
                conferido_cliente=True, entrega_concluida=True))
        resultado, status = processar(cmd, self.user)
        self.assertEqual(status, 200, resultado)
        self.assertEqual(self.consulta()['codigo'], 'concluida')
        self.assertEqual(processar(cmd, self.user), (resultado, 200))
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    @skipUnless(Path(CHROME).is_file(), 'Chrome indisponível')
    def test_js_offline_estado_local_e_visual_desktop_mobile(self):
        raiz = Path(settings.BASE_DIR)/'static/offline'
        core = (raiz/'rua-checklists-core.js').read_text(encoding='utf-8-sig')
        worker = (raiz/'service-worker.js').read_text(encoding='utf-8-sig')
        dom = (raiz/'rua-checklists-dom.js').read_text(encoding='utf-8-sig')
        self.salvar_entrega()
        html = self.client.get(reverse('estoque:entregas_dia')).content.decode()
        html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S)
        with TemporaryDirectory(prefix='andamento-entregas-',ignore_cleanup_errors=True) as profile:
            chrome = Chrome(CHROME,profile).start()
            try:
                tab = chrome.tab(); tab.call('Network.enable')
                tab.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
                tab.evaluate(core)
                resultado = tab.evaluate('''(async()=>{
                    const base={id:1,status:'pendente',itens:[{campo:'1',entregue:false,carregado:false}],entrega_salva:false};
                    const locais=[{bloco_id:1,itens:{'1':{entregue:true}},entrega_salva:true}];
                    const dados={interface_version:2,entregas_dia_datas:['2026-12-09'],entregas_dia_padrao:'2026-12-09',entregas:[{rota_id:1,rota__data:'2026-12-09'}],checklists_operacionais:{'1':{blocos:[base]}}};
                    const executar=new Function('self','indexedDB','importScripts','caches','dados','locais', '''+json.dumps(worker)+'''+`
                        ruaRecord=async()=>({data:dados}); ruaPage=async()=>new Response('<html><head></head><body></body></html>');
                        ruaChecklistsLocais=async()=>locais;
                        return ruaRequest(new Request('http://isolado/entregas/?data=2026-12-09'),new URL('http://isolado/entregas/?data=2026-12-09'),{});
                    `);
                    const resposta=await executar({addEventListener(){}},undefined,undefined,{open:async()=>({})},dados,locais);
                    const pagina=new DOMParser().parseFromString(await resposta.text(),'text/html');
                    return {cinza:RuaChecklists.progress([base]).codigo,
                        faltante:RuaChecklists.progress([{...base,entrega_concluida:true}]).codigo,
                        confirmada:JSON.parse(pagina.getElementById('rua-andamento-entregas').textContent)['1'].codigo};
                })()''')
                self.assertEqual(resultado,dict(cinza='aguardando',faltante='parcial',confirmada='concluida'))
                for largura in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<500})
                    frame=tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                    tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),largura)
                    self.assertEqual(tab.evaluate('document.querySelector("progress").value'),1)
                    tab.evaluate(dom)
                    tab.evaluate('''const cfg=document.createElement('script');cfg.id='rua-andamento-entregas';cfg.type='application/json';cfg.textContent=JSON.stringify({'''+json.dumps(str(self.rota.pk))+''':{codigo:'parcial',texto:'Parcialmente conferida',concluidas:0,total:1}});document.head.append(cfg);document.dispatchEvent(new Event('DOMContentLoaded'));''')
                    self.assertEqual(tab.evaluate('document.querySelector("[data-rota-andamento]").textContent'),'Parcialmente conferida')
            finally:
                chrome.stop()

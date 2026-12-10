"""Planejamento: somente fixtures no banco descartável dos runners protegidos."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.http import QueryDict
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from estoque import models as m
from estoque.services import planejamento_rotas as p
from estoque.services.checklist_entrega import salvar_fase


class PlanejamentoRotasTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('planejamento-ficticio', password='teste')
        self.client.force_login(self.user)
        self.cliente = m.Cliente.objects.create(nome='Cliente fictício', bairro='Região fictícia')
        self.vendas = [m.Venda.objects.create(cliente=self.cliente, data_venda=timezone.localdate()) for _ in range(3)]
        self.post = QueryDict('', mutable=True)
        self.post['operacao_planejamento'] = str(uuid4())

    def salvar(self, vendas=None, post=None, obs='Rota: Região fictícia'):
        return p.salvar(usuario=self.user, data=timezone.localdate(), tipo='rota', observacao=obs,
            sequencia=[('normal', v, None) for v in (vendas or self.vendas[:1])], post=post if post is not None else self.post)

    def acao(self, rota, acao):
        post = QueryDict('', mutable=True)
        post.update(operacao_planejamento=str(uuid4()), planejamento=acao,
            rota_alvo=str(rota.pk), versao_rota=p.versao(p.carregar_rota(rota.pk)))
        return post

    def test_reenvio_mesmo_uuid_e_outro_uuid_nao_duplica(self):
        primeiro = self.salvar()
        self.assertEqual(self.salvar(), primeiro)
        self.post['operacao_planejamento'] = str(uuid4())
        self.assertEqual(self.salvar()['record_id'], primeiro['record_id'])
        self.assertEqual(m.EntregaRota.objects.count(), 1)

    def test_edicao_tem_uma_rota_vigente_e_versao_anterior_nos_detalhes(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        self.salvar(self.vendas[:2], self.acao(rota, 'editar'), obs='Rota: Nova composição')
        self.assertEqual(m.EntregaRota.objects.count(), 1)
        response = self.client.get(reverse('estoque:entrega_rota_detalhe', args=[rota.pk]))
        self.assertContains(response, 'Histórico de versões anteriores')
        self.assertContains(response, 'Rota: Região fictícia')
        self.assertContains(response, 'Rota: Nova composição')
        self.assertEqual(len(response.context['rota'].historico_edicoes), 1)

    def test_mesma_data_regiao_sem_conflito_permitida(self):
        self.salvar()
        self.post['operacao_planejamento'] = str(uuid4())
        self.salvar(self.vendas[1:])
        self.assertEqual(m.EntregaRota.objects.count(), 2)

    def test_conflito_oferece_atualizar_e_preserva_rota(self):
        self.salvar()
        self.post['operacao_planejamento'] = str(uuid4())
        with self.assertRaises(p.ErroPlanejamento) as erro:
            self.salvar(self.vendas[:2])
        self.assertIsNotNone(erro.exception.candidato)
        self.assertEqual(m.EntregaRotaItem.objects.count(), 1)

    def test_edicao_mantem_rota_e_blocos_comuns(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        bloco = rota.itens.get()
        self.salvar(self.vendas[:2], self.acao(rota, 'editar'))
        self.assertEqual(rota.itens.count(), 2)
        self.assertTrue(rota.itens.filter(pk=bloco.pk).exists())
        self.assertEqual(m.EntregaRota.objects.count(), 1)

    def test_substituicao_preserva_historico_e_consultas(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        post = self.acao(rota, 'substituir')
        resultado = self.salvar(self.vendas[:2], post)
        self.assertEqual(self.salvar(self.vendas[:2], post), resultado)
        rota.refresh_from_db()
        self.assertEqual(rota.status, 'substituida')
        self.assertEqual(rota.itens.count(), 1)
        url = reverse('estoque:entregas_dia')
        response = self.client.get(url)
        self.assertNotContains(response, f'id="rota-{rota.pk}"')
        response = self.client.get(url, {'historico': '1'})
        self.assertContains(response, 'Substituída')
        self.assertContains(response, f'id="rota-{rota.pk}"')
        self.assertNotContains(response, 'data-rota-progresso=')
        self.assertContains(self.client.get(reverse('estoque:entrega_rota_detalhe', args=[rota.pk])), 'histórico preservado')
        self.assertEqual(self.client.post(reverse('estoque:entrega_rota_checklist', args=[rota.pk]), {}).status_code, 302)

    def test_carregamento_checklist_entrega_e_descendentes_bloqueiam(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        bloco = rota.itens.get()
        for campo, valor in [('observacao', '[checklist_carregamento_salvo]'),
                             ('conferido_cliente', True), ('entrega_concluida', True)]:
            post = self.acao(rota, 'substituir')
            m.EntregaRotaItem.objects.filter(pk=bloco.pk).update(**{campo: valor})
            with self.assertRaises(p.ErroPlanejamento): self.salvar(self.vendas[:2], post)
            m.EntregaRotaItem.objects.filter(pk=bloco.pk).update(**{campo: '' if campo == 'observacao' else False})
        outra = m.EntregaRota.objects.create(tipo='rota')
        m.EntregaRotaItem.objects.create(rota=outra, venda=self.vendas[0], is_pendencia=True, origem_pendencia=bloco)
        with self.assertRaises(p.ErroPlanejamento): self.salvar(self.vendas[:2], self.acao(rota, 'editar'))
        self.assertEqual(rota.itens.count(), 1)

    def test_versao_antiga_nao_sobrescreve_novo_planejamento(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        post = self.acao(rota, 'editar')
        self.salvar(self.vendas[:2], post)
        post['operacao_planejamento'] = str(uuid4())
        with self.assertRaises(p.ErroPlanejamento): self.salvar(self.vendas, post)

    def test_post_conflito_preserva_selecao_observacao_e_oferece_acoes(self):
        self.salvar()
        response = self.client.post(reverse('estoque:entregas_dia'), {
            'acao': 'rota', 'vendas_rota': [v.pk for v in self.vendas[:2]],
            'nome_rota': 'Região fictícia', 'observacao': 'Preservar minha anotação',
            'ordem_'+str(self.vendas[0].pk): '1', 'ordem_'+str(self.vendas[1].pk): '2',
            'operacao_planejamento': str(uuid4())})
        self.assertContains(response, 'Preservar minha anotação')
        self.assertContains(response, 'data-planejamento="substituir"')
        self.assertTrue(response.context['vendas'][0].planejamento_selecionada or response.context['vendas'][1].planejamento_selecionada)
        self.assertEqual(m.EntregaRota.objects.count(), 1)

    def test_checklist_antigo_nao_grava_apos_substituicao(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        bloco = rota.itens.get()
        self.salvar(self.vendas[:2], self.acao(rota, 'substituir'))
        with self.assertRaises(ValueError): salvar_fase(bloco, [], 'entrega', {}, concluida=True)
        bloco.refresh_from_db()
        self.assertFalse(bloco.entrega_concluida)

    def test_sem_movimentacao_financeira_estoque_e_permissao_preservada(self):
        from django.core.exceptions import PermissionDenied
        self.salvar()
        self.user.is_superuser = False
        with self.assertRaises(PermissionDenied): self.salvar(self.vendas[1:])
        self.assertFalse(m.MovimentoFinanceiro.objects.exists())

    def test_substituida_fora_da_carga_e_descarga_antiga_preserva_conflito(self):
        from offline.rua_entregas import preparar
        from offline.rua_descarga import processar, referencia_bloco
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        bloco = rota.itens.get()
        produto = m.Produto.objects.create(nome='Produto fictício', unidade_compra='UN',
            quantidade=10, preco_compra=5, preco_vista=8, preco_prazo=9)
        item = m.ItemVenda.objects.create(venda=self.vendas[0], produto=produto,
            quantidade=1, unidade='UN', preco_unitario=8, valor_total=8)
        check = m.EntregaChecklistItem.objects.create(rota_item=bloco, item_venda=item)
        base = referencia_bloco(bloco, [check])
        nova = self.salvar(self.vendas[:2], self.acao(rota, 'substituir'))['record_id']
        dados = {'entregas': [], 'notas': [], 'itens_notas': []}
        preparar(dados, lambda *args, **kwargs: None)
        self.assertNotIn(str(rota.pk), dados['checklists_operacionais'])
        self.assertIn(str(nova), dados['checklists_operacionais'])
        cmd = dict(operation_id=str(uuid4()), device_id=str(uuid4()), actor_id=str(self.user.pk),
            environment_id='isolado', type='modo_rua.checklist_entrega', schema_version=1,
            aggregate_id=str(bloco.pk), sequence=1, created_at=timezone.now().isoformat(),
            payload=dict(rota_id=rota.pk, venda_id=self.vendas[0].pk, fase='entrega', base_carga=base,
                depende_de=[], itens=[dict(item_venda_id=item.pk, valor=True)],
                conferido_cliente=True, entrega_concluida=True))
        resposta, status = processar(cmd, self.user)
        self.assertEqual(status, 409, resposta)
        self.assertIn('substituída', str(resposta))
        repetida, status_repetido = processar(cmd, self.user)
        self.assertEqual(status_repetido, status)
        self.assertEqual(repetida['status'], resposta['status'])
        check.refresh_from_db(); produto.refresh_from_db()
        self.assertFalse(check.entregue)
        self.assertEqual(produto.quantidade, 10)

    def test_marcacao_de_carregamento_bloqueia_mesmo_sem_flag_final(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        bloco = rota.itens.get()
        produto = m.Produto.objects.create(nome='Fictício', unidade_compra='UN', quantidade=1,
            preco_compra=1, preco_vista=2, preco_prazo=3)
        item = m.ItemVenda.objects.create(venda=self.vendas[0], produto=produto, quantidade=1,
            unidade='UN', preco_unitario=1, valor_total=1)
        m.EntregaChecklistItem.objects.create(rota_item=bloco, item_venda=item, carregado=True)
        with self.assertRaises(p.ErroPlanejamento): self.salvar(self.vendas[:2], self.acao(rota, 'substituir'))

    def test_checklist_original_online_grava_e_bloqueia_planejamento(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        bloco = rota.itens.get()
        produto = m.Produto.objects.create(nome='Checklist fictício', unidade_compra='UN', quantidade=10,
            preco_compra=1, preco_vista=2, preco_prazo=3)
        item = m.ItemVenda.objects.create(venda=self.vendas[0], produto=produto, quantidade=1,
            unidade='UN', preco_unitario=2, valor_total=2)
        url = reverse('estoque:entrega_rota_checklist', args=[rota.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        check = bloco.checklist_itens.get(item_venda=item)
        resposta = self.client.post(url, {'salvar_bloco':f'{bloco.pk}:carregamento', f'carregado_{check.pk}':'on'})
        self.assertEqual(resposta.status_code, 302)
        check.refresh_from_db()
        self.assertTrue(check.carregado)
        with self.assertRaises(p.ErroPlanejamento): self.salvar(self.vendas[:2], self.acao(rota, 'substituir'))

    def test_edicao_pelo_formulario_original(self):
        rota = m.EntregaRota.objects.get(pk=self.salvar()['record_id'])
        response = self.client.get(reverse('estoque:entregas_dia'), {'editar_rota': rota.pk})
        self.assertContains(response, f'Editando rota #{rota.pk}')
        self.assertContains(response, 'data-preservar-planejamento="true"')
        self.assertEqual(response.context['dados_planejamento'].getlist('vendas_rota'), [str(self.vendas[0].pk)])

    def test_navegador_formulario_preserva_selecao_e_confirma_uma_vez(self):
        from offline.browser_support import Chrome
        chrome_path = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not Path(chrome_path).is_file(): self.skipTest('Chrome indisponível')
        self.salvar()
        response = self.client.post(reverse('estoque:entregas_dia'), {
            'acao':'rota', 'vendas_rota':[v.pk for v in self.vendas[:2]],
            'nome_rota':'Região fictícia', 'observacao':'Manter anotação',
            'operacao_planejamento':str(uuid4())})
        html = response.content.decode()
        scripts = re.findall(r'<script\b[^>]*>(.*?)</script>', html, flags=re.S)
        script = next(s for s in scripts if 'function resetRouteDraftSelection' in s)
        html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S)
        with TemporaryDirectory(prefix='planejamento-browser-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome(chrome_path, profile).start()
            try:
                tab = chrome.tab(); tab.call('Network.enable')
                tab.call('Network.setBlockedURLs', {'urls':['http://*','https://*']})
                for largura in [1366, 390, 320]:
                    tab.call('Emulation.setDeviceMetricsOverride', {'width':largura,'height':900,'deviceScaleFactor':1,'mobile':largura<500})
                    frame = tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                    tab.call('Page.setDocumentContent', {'frameId':frame, 'html':html})
                    tab.evaluate(script)
                    self.assertEqual(tab.evaluate('document.querySelectorAll("[data-route-checkbox]:checked").length'), 2)
                    self.assertEqual(tab.evaluate('document.getElementById("obsRota").value'), 'Manter anotação')
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                # Intercept only native submission: no HTTP request or real operation.
                resultado = tab.evaluate('''(()=>{
                    const form=document.querySelector('[data-create-form="rota"]');
                    let confirms=0, submits=0;
                    window.confirm=()=>{confirms++;return true;};
                    form.addEventListener('submit',event=>{event.preventDefault();submits++;});
                    document.querySelector('[data-planejamento="substituir"]').click();
                    const dados=new FormData(form);
                    return {confirms,submits,acao:dados.get('planejamento'),
                        alvo:dados.get('rota_alvo'),processando:form.dataset.enviando,
                        disabled:document.querySelector('[data-planejamento="substituir"]').disabled};
                })()''')
                self.assertEqual(resultado['confirms'], 1)
                self.assertEqual(resultado['submits'], 1)
                self.assertEqual(resultado['acao'], 'substituir')
                self.assertEqual(resultado['processando'], 'true')
                self.assertTrue(resultado['disabled'])
            finally: chrome.stop()

    def test_concorrencia_uuid_igual_e_diferente(self):
        if connection.vendor != 'postgresql': self.skipTest('Locks verificados no PostgreSQL descartável')
        for mesmo_uuid in [True, False]:
            barreira = Barrier(2)
            operation = str(uuid4())
            def executar(indice):
                close_old_connections()
                try:
                    post = QueryDict('', mutable=True)
                    post['operacao_planejamento'] = operation if mesmo_uuid else str(uuid4())
                    barreira.wait(timeout=10)
                    return self.salvar(self.vendas[:1], post)['record_id']
                finally: close_old_connections()
            with ThreadPoolExecutor(max_workers=2) as executor:
                ids = list(executor.map(executar, [0, 1]))
            self.assertEqual(ids[0], ids[1])
            self.assertEqual(m.EntregaRota.objects.count(), 1)

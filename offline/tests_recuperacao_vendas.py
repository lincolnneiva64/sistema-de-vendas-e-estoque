"""Somente vendas fictícias. A corrida requer PostgreSQL descartável."""
import json
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings

from estoque.models import Venda, ContaReceber, MovimentoFinanceiro, ItemVenda
from .browser_support import Chrome
from .models import OperacaoSincronizacao
from .services import command_hash, process_operation, commercial_conflict
from .tests_sale_creation import fixtures


class Sample:
    def setUp(self):
        super().setUp()
        self.user, self.customer, self.product, self.command = fixtures()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)

    def send(self, close=False, **headers):
        body = dict(self.command, payload_hash=command_hash(self.command))
        if close:
            body = {"encerrar_sem_gravar": body}
        return self.client.post('/api/vendas/online/', json.dumps(body), content_type='application/json',
                                HTTP_X_ONLINE_ONLY='1', **headers)

    def effects(self, count):
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantidade, 10 - 2 * count)
        self.assertEqual(MovimentoFinanceiro.objects.count(), 0)
        for model in (Venda, ItemVenda, ContaReceber):
            self.assertEqual(model.objects.count(), count)


@override_settings(OFFLINE_SUSPENDED=True, OFFLINE_ENVIRONMENT_ID='offline-isolated-tests')
class RecoveryTests(Sample, TransactionTestCase):
    def test_stop_then_delayed_post(self):
        first = self.send(True).json()['receipt']
        self.assertEqual(first['code'], 'encerrada_sem_venda')
        self.assertEqual(self.send().json()['receipt'], first)
        self.assertFalse(commercial_conflict(OperacaoSincronizacao.objects.get()))
        self.effects(0)

    def test_stop_after_commit(self):
        first = self.send().json()
        self.assertEqual(first['venda_id'], self.send(True).json()['venda_id'])
        self.effects(1)

    def test_invalid_item_final_decision(self):
        self.command['payload']['itens'][0]['quantidade'] = 'abc'
        first = self.send().json()['receipt']
        self.assertEqual(first['code'], 'dados_invalidos')
        self.assertIn('Quantidade', first['erro'])
        self.assertEqual(self.send().json()['receipt'], first)
        self.effects(0)

    def test_hold(self):
        self.command['created_at'] = '2025-01-02T13:00:00.000Z'
        for close in (True, False):
            self.assertEqual(self.send(close).json()['receipt']['code'], 'retida')
        self.assertFalse(OperacaoSincronizacao.objects.exists())
        self.effects(0)

    def test_signed_decision_scope(self):
        from django.core import signing
        self.command['created_at'] = '2025-01-02T13:00:00.000Z'
        cmd = self.command
        url = '/api/vendas/online/' + cmd['operation_id'] + '/'
        params = dict(actor_id=cmd['actor_id'], environment_id=cmd['environment_id'],
                      device_id=cmd['device_id'], type=cmd['type'], hash=command_hash(cmd),
                      recuperar=1, decisao='delivered')
        token = self.client.get(url, params).json()['confirmacao']
        headers = dict(HTTP_X_SALE_DECISION='delivered', HTTP_X_SALE_CONFIRMATION=token)
        with patch.object(signing, 'time') as clock:
            clock.time.return_value = time.time() + 61
            self.assertEqual(self.send(**headers).json()['receipt']['code'], 'retida')
        self.assertEqual(self.send(True, **headers).json()['receipt']['code'], 'retida')
        self.assertEqual(self.send(**dict(headers, HTTP_X_SALE_DECISION='retry')).status_code, 409)
        cmd['payload']['itens'][0]['quantidade'] = '3'
        self.assertEqual(self.send(**headers).status_code, 409)
        self.assertFalse(OperacaoSincronizacao.objects.exists())
        self.effects(0)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL')
    def test_race(self):
        barrier = Barrier(2)

        def run(stop):
            close_old_connections()
            try:
                barrier.wait(10)
                return process_operation(self.command, self.user, sale_stop=stop)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(run, [None, ('encerrada_sem_venda', 'Encerrada')])
        self.assertEqual(first, second)
        self.assertEqual(OperacaoSincronizacao.objects.count(), 1)
        self.effects(int(first[1] == 200))


CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'


@skipUnless(Path(CHROME).exists(), 'Chrome')
@override_settings(OFFLINE_SUSPENDED=True, DEBUG=True, OFFLINE_ENVIRONMENT_ID='offline-isolated-tests')
class BrowserRecovery(Sample, StaticLiveServerTestCase):
    def open_sale(self, chrome):
        tab = chrome.tab()
        tab.call('Network.enable')
        tab.call('Network.setCookie', dict(name='sessionid', value=self.client.cookies['sessionid'].value,
                                           url=self.live_server_url))
        tab.call('Page.navigate', dict(url=self.live_server_url + '/vendas/'))
        tab.wait('!!window.onlineOnlySales?.handles')
        return tab

    def submit(self, tab, fail, *, delayed=False):
        payload = self.command['payload']
        draft = dict(cliente=dict(id=str(self.customer.pk), nome=self.customer.nome, prazo=30),
                     operador='Teste', tipo_venda='A prazo', data_venda=payload['data_venda'],
                     data_vencimento=payload['data_vencimento'], itens=[dict(payload['itens'][0],
                     produto_nome=self.product.nome, subtotal_referencia=str(int(payload['itens'][0]['quantidade'])
                     * int(payload['itens'][0]['preco_unitario'])), fator='0', unidade1=self.product.unidade_venda_1)])
        tab.evaluate("salesDraftBridge.restore(" + json.dumps(draft) + ");true")
        tab.evaluate("""window.originalFetch=window.fetch;
            window.fetch=async (url, options)=>{
                if (url==='/api/vendas/online/' && options.method==='POST') {
                    window.sent=options.body;
                    window.fetch=originalFetch;
                    """ + fail + """
                }
                return originalFetch(url,options);
            };true""")
        tab.evaluate('window.submission=onlineOnlySales.submit(salesDraftBridge.getData());true')
        if delayed:
            tab.wait('!!window.releaseResponse')
        else:
            tab.evaluate('(async()=>{await window.submission;return true})()')
        self.assertTrue(tab.evaluate('!!window.sent && !!onlineOnlySales.pending'))

    def test_lost_commit_and_next_customer(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, "await originalFetch(url,options);throw Error('lost')")
                start = time.monotonic()
                tab.wait("document.querySelector('#vendaGravadaBloco.visivel') !== null")
                print("MEDICAO resposta_perdida", time.monotonic()-start)
                self.effects(1)
                self.submit(tab, "throw Error('network')")
                start = time.monotonic()
                tab.evaluate("""[...document.querySelectorAll('#online-only-sale-status button')]
                    .find(b=>b.textContent==='Atender próximo cliente').click();true""")
                tab.wait("!onlineOnlySales.pending && !btnGravarVenda.disabled && !salesDraftBridge.getData().itens.length")
                print("MEDICAO proximo", time.monotonic()-start)
                tab.evaluate("operadorVenda.add(new Option('Outro','Outro'));operadorVenda.value='Outro';true")
                self.assertEqual(tab.evaluate('operadorVenda.value'), 'Outro')
                tab.wait("document.body.innerText.includes('confirmada!')", 15)
                self.assertEqual(tab.evaluate('operadorVenda.value'), 'Outro')
                self.effects(2)
            finally:
                chrome.stop()

    def test_response_during_another_sale(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, """const result=await originalFetch(url,options);
                    await new Promise(resolve=>window.releaseResponse=resolve);
                    return result;""", delayed=True)
                tab.evaluate("""[...document.querySelectorAll('#online-only-sale-status button')]
                    .find(b=>b.textContent==='Atender próximo cliente').click();true""")
                tab.wait("!onlineOnlySales.pending && !btnGravarVenda.disabled")
                tab.evaluate("clienteBusca.value='Segundo atendimento';window.releaseResponse();true")
                tab.wait("document.body.innerText.includes('confirmada!')")
                self.assertEqual(tab.evaluate('clienteBusca.value'), 'Segundo atendimento')
                self.assertFalse(tab.evaluate("vendaGravadaBloco.classList.contains('visivel')"))
                self.effects(1)
            finally:
                chrome.stop()

    def test_held_browser_submission_is_read_only(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, "throw Error('network')")
                original = json.loads(tab.evaluate('window.sent'))
                from . import views
                lookup = views._operation_result
                def held(request, operation_id, **kwargs):
                    from django.http import JsonResponse
                    result = lookup(request, operation_id, **kwargs)
                    self.assertEqual(str(operation_id), original['operation_id'])
                    return JsonResponse({**json.loads(result.content), 'retida': True})
                with patch('offline.views._operation_result', held):
                    tab.wait("document.body.innerText.includes('Aguarde autorização')")
                    self.assertFalse(OperacaoSincronizacao.objects.exists())
                    self.assertFalse(tab.evaluate("document.body.innerText.includes('Tentar gravar novamente')"))
                    self.assertFalse(tab.evaluate("document.body.innerText.includes('Encerrar sem gravar')"))
                    tab.evaluate("""[...document.querySelectorAll('#online-only-sale-status button')]
                        .find(b=>b.textContent==='Atender próximo cliente').click();true""")
                    self.assertTrue(tab.evaluate("Object.keys(localStorage).some(k=>k.endsWith(JSON.parse(sent).operation_id))"))
                    self.effects(0)
            finally:
                chrome.stop()

    def test_old_sale_manual_confirmation_reuses_command(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                tab.evaluate("Date.prototype.toISOString=()=> '2025-01-02T13:00:00.000Z';true")
                self.submit(tab, "throw Error('network')")
                original = json.loads(tab.evaluate('window.sent'))
                tab.wait("document.body.innerText.includes('Tentar gravar novamente')")
                self.assertFalse(OperacaoSincronizacao.objects.exists())
                tab.evaluate("""window.confirm=()=>true;
                    [...document.querySelectorAll('#online-only-sale-status button')]
                    .find(b=>b.textContent==='Tentar gravar novamente').click();true""")
                tab.wait("!onlineOnlySales.pending")
                saved = OperacaoSincronizacao.objects.get()
                self.assertEqual(saved.payload_hash, original.pop('payload_hash'))
                self.assertEqual(saved.comando, original)
                self.effects(1)
            finally:
                chrome.stop()

    def test_old_sale_requires_decision_and_stop_prevents_late_post(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                tab.evaluate("Date.prototype.toISOString=()=> '2025-01-02T13:00:00.000Z';true")
                self.submit(tab, "throw Error('network')")
                tab.wait("document.body.innerText.includes('Tentar gravar novamente')")
                self.assertFalse(OperacaoSincronizacao.objects.exists())
                tab.evaluate("""window.confirm=()=>true;
                    [...document.querySelectorAll('#online-only-sale-status button')]
                    .find(b=>b.textContent==='Encerrar sem gravar').click();true""")
                tab.wait("!onlineOnlySales.pending")
                self.assertEqual(OperacaoSincronizacao.objects.get().resultado['code'], 'encerrada_sem_venda')
                late = self.client.post('/api/vendas/online/', tab.evaluate('window.sent'),
                                        content_type='application/json', HTTP_X_ONLINE_ONLY='1')
                self.assertEqual(late.json()['receipt']['code'], 'encerrada_sem_venda')
                self.effects(0)
            finally:
                chrome.stop()

    def test_rejected_preserves_assembly(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.product.quantidade = 0
                self.product.save()
                self.submit(tab, "await originalFetch(url,options);throw Error('lost')")
                tab.wait("!onlineOnlySales.pending")
                self.assertIn('estoque', tab.evaluate('vendaErroMensagem.textContent').lower())
                self.assertEqual(tab.evaluate('salesDraftBridge.getData().itens.length'), 1)
                self.assertFalse(tab.evaluate('btnGravarVenda.disabled'))
                self.assertFalse(Venda.objects.exists())
                self.assertFalse(ContaReceber.objects.exists())
            finally:
                chrome.stop()

    def test_delivered_legacy_sale(self):
        from django.http import QueryDict
        from estoque.models import EntregaRotaItem, SeparacaoVenda
        from estoque.services.separacao_vendas import criar_ou_obter_separacao_venda
        from estoque.services.planejamento_rotas import salvar, ErroPlanejamento
        self.product.quantidade = 9
        self.product.unidade_venda_1 = 'PCT'
        self.product.preco_prazo = 19
        self.product.save()
        self.command['payload'].update(data_venda='2026-12-20', data_vencimento='2027-01-19')
        self.command['payload']['itens'][0].update(quantidade='5', unidade='PCT', preco_unitario='19')
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                tab.evaluate("Date.prototype.toISOString=()=> '2026-12-20T14:00:00.000Z';true")
                self.submit(tab, "throw Error('network')")
                original = tab.evaluate('sent')
                def legacy():
                    return self.client.post('/api/vendas/online/', original, content_type='application/json',
                                            HTTP_X_ONLINE_ONLY='1')
                self.assertEqual(legacy().json()['receipt']['code'], 'retida')
                tab.call('Page.reload')
                tab.wait("!!document.body?.innerText.includes('Confirmar venda já entregue') && !onlineOnlySales.pending.busy")
                self.assertFalse(Venda.objects.exists())
                self.assertFalse(OperacaoSincronizacao.objects.exists())
                tab.evaluate("""window.confirm=()=>false; window.choose=()=>[...document.querySelectorAll('button')]
                    .find(b=>b.textContent==='Confirmar venda já entregue').click();choose();true""")
                self.assertFalse(Venda.objects.exists())
                tab.evaluate("window.confirm=msg=>{window.review=msg;return true};choose();true")
                tab.wait("!onlineOnlySales.pending?.busy")
                self.assertTrue(tab.evaluate("!onlineOnlySales.pending && !!document.querySelector('#vendaGravadaBloco.visivel')"))
                self.assertFalse(tab.evaluate("!!document.querySelector('#btnEnviarSeparacaoVendaGravada:enabled')"))
                result = legacy().json()
                self.assertEqual(tab.evaluate("document.querySelector('#notaEntregueRecuperada:not([hidden])').pathname"),
                                 result['visualizar_url'])
                self.assertTrue(result['receipt']['ja_entregue'])
                sale = Venda.objects.get()
                self.assertEqual(sale.pk, result['venda_id'])
                self.assertEqual(sale.total, 95)
                self.assertEqual(str(sale.data_venda), '2026-12-20')
                account = ContaReceber.objects.get(venda=sale)
                self.assertEqual((account.valor_original, account.valor_em_aberto), (95, 95))
                self.assertEqual(str(account.data_vencimento), '2027-01-19')
                self.assertEqual(account.data_emissao, sale.data_venda)
                item = ItemVenda.objects.get()
                self.assertEqual((item.estoque_antes, item.estoque_depois, item.quantidade), (9, 4, 5))
                self.product.refresh_from_db()
                self.assertEqual(self.product.quantidade, 4)
                self.assertFalse(MovimentoFinanceiro.objects.exists())
                saved = OperacaoSincronizacao.objects.get()
                raw = json.loads(original)
                self.assertIn(raw['operation_id'], tab.evaluate('review'))
                self.assertTrue(tab.evaluate("document.getElementById('notaEntregueRecuperada').getClientRects().length>0"))
                self.assertEqual(saved.payload_hash, raw.pop('payload_hash'))
                self.assertEqual(saved.comando, raw)
                self.assertEqual(saved.actor_id, self.user.pk)
                self.assertEqual(sale.eventos.filter(tipo_evento=Venda.EVENTO_ENTREGA_ANTERIOR).count(), 1)
                with self.assertRaisesRegex(ValueError, 'já entregue'):
                    criar_ou_obter_separacao_venda(sale, self.user)
                with self.assertRaisesRegex(ErroPlanejamento, 'já foi entregue'):
                    salvar(usuario=self.user, data=sale.data_venda, tipo='unitaria', observacao='',
                           sequencia=[('normal', sale, None)], post=QueryDict())
                self.assertFalse(EntregaRotaItem.objects.exists())
                self.assertFalse(SeparacaoVenda.objects.exists())
                detail = self.client.get(result['visualizar_url'])
                self.assertContains(detail, 'Mercadoria já entregue')
                self.assertContains(detail, 'id="btnImprimir"')
                self.assertContains(detail, 'data-whatsapp-preparar-link')
                self.assertNotContains(detail, 'Criar entrega/checklist')
            finally:
                chrome.stop()

    def test_immediate_retry(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, """window.releaseResponse=true;
                    return await new Promise((resolve,reject)=>options.signal.addEventListener('abort',
                        ()=>reject(new DOMException('cancelled','AbortError'))));""", delayed=True)
                tab.evaluate("""window.confirm=()=>true;
                    [...document.querySelectorAll('#online-only-sale-status button')]
                    .find(b=>b.textContent==='Tentar gravar novamente' && !b.hidden && !b.disabled).click();true""")
                tab.wait("!onlineOnlySales.pending", 4)
                self.assertEqual(OperacaoSincronizacao.objects.get().payload_hash,
                                 json.loads(tab.evaluate('sent'))['payload_hash'])
                self.effects(1)
            finally:
                chrome.stop()

    def test_close_offline_reconnect(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, "throw Error('network')")
                tab.evaluate("""window.confirm=()=>true;window.fetch=async()=>{throw Error('offline')};
                    [...document.querySelectorAll('#online-only-sale-status button')]
                    .find(b=>b.textContent==='Encerrar sem gravar').click();true""")
                tab.wait("!onlineOnlySales.pending.busy && document.body.innerText.includes('Encerramento solicitado')")
                self.assertFalse(OperacaoSincronizacao.objects.exists())
                tab.evaluate("window.fetch=originalFetch;window.dispatchEvent(new Event('online'));true")
                tab.wait("!onlineOnlySales.pending")
                self.assertEqual(OperacaoSincronizacao.objects.get().resultado['code'], 'encerrada_sem_venda')
                self.effects(0)
            finally:
                chrome.stop()

    def test_late_confirmation_after_window(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, """const result=await originalFetch(url,options);
                    const data=await result.json();
                    await new Promise(resolve=>window.releaseResponse=resolve);
                    return {ok:result.ok,status:result.status,json:async()=>data};""", delayed=True)
                tab.wait("document.body.innerText.includes('Resultado ainda desconhecido')", 20)
                tab.evaluate('window.releaseResponse();true')
                self.assertTrue(tab.evaluate('(async()=> (await window.submission).sucesso)()'))
                self.effects(1)
            finally:
                chrome.stop()

    def test_window_budget_and_restart(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, """window.replays=[];window.fetch=async(u,o)=>{
                    if(u===url && o.method==='POST'){
                        replays.push([Date.now()-Date.parse(JSON.parse(sent).created_at),o.body===sent]);
                        throw Error('lost');
                    }
                    return originalFetch(u,o);
                };throw Error('lost')""")
                tab.wait("replays.length===2", 15)
                samples = tab.evaluate('replays')
                print('MEDICAO reenvios_ms', samples)
                self.assertTrue(all(0 < ms < 15000 and same for ms, same in samples))
                second = self.open_sale(chrome)
                second.wait("document.body.innerText.includes('Resultado ainda desconhecido')", 17)
                self.assertEqual(tab.evaluate('replays.length'), 2)
                self.assertEqual(second.evaluate('JSON.parse(localStorage.getItem(onlineOnlySales.pending.key)).retries'), 2)
                self.assertFalse(OperacaoSincronizacao.objects.exists())
            finally:
                chrome.stop()
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                tab.wait("onlineOnlySales.pending && onlineOnlySales.pending.attempt>0")
                self.assertFalse(OperacaoSincronizacao.objects.exists())
                self.effects(0)
            finally:
                chrome.stop()

    def test_restart_two_tabs(self):
        with tempfile.TemporaryDirectory() as profile:
            chrome = Chrome(CHROME, profile).start()
            try:
                tab = self.open_sale(chrome)
                self.submit(tab, "throw Error('network')")
                original = json.loads(tab.evaluate('window.sent'))
            finally:
                chrome.stop()
            chrome = Chrome(CHROME, profile).start()
            try:
                start = time.monotonic()
                tabs = [self.open_sale(chrome) for _ in range(2)]
                for tab in tabs:
                    tab.wait("document.querySelector('#vendaGravadaBloco.visivel') !== null", 15)
                print("MEDICAO reinicio_duas_abas", time.monotonic()-start)
                self.assertEqual(OperacaoSincronizacao.objects.get().payload_hash, original['payload_hash'])
                self.effects(1)
            finally:
                chrome.stop()

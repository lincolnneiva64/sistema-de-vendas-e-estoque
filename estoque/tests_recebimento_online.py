"""Somente no PostgreSQL descartável do validador de confiabilidade."""
from concurrent.futures import ThreadPoolExecutor
from datetime import time
from decimal import Decimal
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from offline.browser_support import Chrome
from locacoes.models import FaixaPrecoLocacao, ItemLocacao, Locacao
from offline.models import OperacaoSincronizacao
from . import models as m
from .tests_relatorios import PostgreSQLIsoladoTests


class Dados(PostgreSQLIsoladoTests):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser('receber-teste', '', 'fixture')
        self.client.force_login(self.usuario)
        self.cliente = m.Cliente.objects.create(nome='Cliente fictício')
        self.url = reverse('estoque:receber_cliente', args=[self.cliente.pk])
        self.hoje = timezone.localdate()
        self.contas = []
        for valor in (40, 60):
            venda = m.Venda.objects.create(cliente=self.cliente, data_venda=self.hoje,
                                          tipo_pagamento='A prazo', total=valor)
            self.contas.append(m.ContaReceber.objects.create(cliente=self.cliente, venda=venda,
                data_emissao=self.hoje, data_vencimento=self.hoje, valor_original=valor, valor_em_aberto=valor))
        pagina = self.client.get(self.url)
        self.dados = dict(operacao_online=pagina.context['id_recebimento_online'],
            escopo_online=pagina.context['escopo_recebimento_online'], data_recebimento=str(self.hoje),
            valor='55,00', forma_pagamento='Dinheiro', destino_diferenca='troco', selecao_dividas_ativa='1')

    def enviar(self, acao='gravar', **campos):
        return self.client.post(self.url, {**self.dados, **campos}, HTTP_X_RECEBIMENTO=acao)

    def saldos(self):
        return list(m.ContaReceber.objects.filter(cliente=self.cliente).order_by('pk')
                    .values_list('valor_em_aberto', flat=True))

    def efeitos(self):
        return [modelo.objects.count() for modelo in (m.OperacaoRecebimentoCliente,
            m.RecebimentoContaReceber, m.MovimentoFinanceiro, m.CreditoCliente)]


class RecuperacaoTests(Dados, TransactionTestCase):
    def test_ausencia_commit_consulta_repeticao_e_multiplas_dividas(self):
        self.assertEqual(self.enviar('consultar').json()['estado'], 'ausente')
        self.assertFalse(OperacaoSincronizacao.objects.exists())
        self.enviar()  # resposta perdida
        resultado = self.enviar('consultar').json()
        self.assertEqual(resultado['estado'], 'confirmada')
        self.assertEqual(self.enviar().json(), resultado)
        self.assertEqual(self.saldos(), [0, 45])
        self.assertEqual(self.efeitos(), [1, 2, 1, 0])
        self.assertEqual(self.client.get(resultado['url']).context['operacao'].saldo_atual, 45)

    def test_concorrencia_mesmo_uuid_com_credito(self):
        barreira = Barrier(2)
        def enviar():
            try:
                cliente = Client()
                cliente.cookies.update(self.client.cookies)
                barreira.wait(timeout=10)
                return cliente.post(self.url, dict(self.dados, valor='110', confirmar_credito='1',
                                    destino_diferenca='credito'), HTTP_X_RECEBIMENTO='gravar').json()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = [f.result(timeout=30) for f in [pool.submit(enviar), pool.submit(enviar)]]
        self.assertEqual(a, b)
        self.assertEqual(a['estado'], 'confirmada')
        self.assertEqual(self.saldos(), [0, 0])
        self.assertEqual(m.CreditoCliente.objects.get().valor, Decimal('10'))
        self.assertEqual(self.efeitos()[0:2], [1, 2])
        self.assertEqual(m.MovimentoFinanceiro.objects.get().valor, 110)

    def test_uuid_divergente_usuario_ambiente_e_csrf(self):
        self.assertEqual(self.enviar().json()['estado'], 'confirmada')
        antes = self.efeitos()
        for alteracao in [dict(valor='12'), dict(forma_pagamento='PIX'), dict(dividas=['conta:1'])]:
            self.assertEqual(self.enviar(**alteracao).status_code, 409)
        with override_settings(OFFLINE_ENVIRONMENT_ID='outro'):
            self.assertEqual(self.enviar('consultar').status_code, 403)
        self.client.force_login(get_user_model().objects.create_superuser('outro', '', 'fixture'))
        self.assertEqual(self.enviar('consultar').status_code, 403)
        chave = self.client.get(self.url).context['escopo_recebimento_online']
        self.assertEqual(self.enviar(escopo_online=chave).status_code, 409)
        seguro = Client(enforce_csrf_checks=True)
        seguro.force_login(self.usuario)
        self.assertEqual(seguro.post(self.url, self.dados, HTTP_X_RECEBIMENTO='gravar').status_code, 403)
        self.client.force_login(get_user_model().objects.create_user('sem-permissao'))
        self.assertEqual(self.enviar('consultar').status_code, 403)
        self.assertEqual(self.enviar().status_code, 403)
        self.assertEqual(self.efeitos(), antes)

    def test_rollback_antes_de_confirmar_e_retomada(self):
        with patch.object(OperacaoSincronizacao, 'save', autospec=True,
                          side_effect=self.falhar_na_confirmacao):
            with self.assertRaises(ConnectionError):
                self.enviar()
        self.assertEqual(self.efeitos(), [0, 0, 0, 0])
        self.assertEqual(self.saldos(), [40, 60])
        self.assertEqual(self.enviar('consultar').json()['estado'], 'ausente')
        self.assertEqual(self.enviar().json()['estado'], 'confirmada')

    salvar = staticmethod(OperacaoSincronizacao.save)

    def falhar_na_confirmacao(self, registro, **kwargs):
        if registro.status == 'confirmada':
            raise ConnectionError()
        return self.salvar(registro, **kwargs)

    def test_selecao_e_rejeicao_sem_efeitos(self):
        conta = 'conta:' + str(self.contas[1].pk)
        self.assertEqual(self.enviar(dividas=[conta], valor='0').json()['estado'], 'recusada')
        self.assertEqual(self.efeitos(), [0, 0, 0, 0])
        self.assertEqual(self.enviar(dividas=[conta], valor='60', operacao_online=str(uuid4())).json()['estado'], 'confirmada')
        self.assertEqual(self.saldos(), [40, 0])

    def test_pix_confirmado_uma_vez_e_nova_tentativa_bloqueada(self):
        pix = m.PixRecebido.objects.create(cliente=self.cliente, nome_pagador='Fictício', valor=10)
        dados = dict(valor='10', forma_pagamento='PIX', pix_recebido=str(pix.pk))
        confirmado = self.enviar(**dados).json()
        self.assertEqual(confirmado['estado'], 'confirmada')
        self.assertEqual(self.enviar(**dados).json(), confirmado)
        self.assertEqual(self.enviar(operacao_online=str(uuid4()), **dados).json()['estado'], 'recusada')
        pix.refresh_from_db()
        self.assertEqual(pix.status, m.PixRecebido.STATUS_BAIXADO)
        self.assertEqual(self.saldos(), [30, 60])
        self.assertEqual(self.efeitos(), [1, 1, 1, 0])

    def test_locacao_selecionada_com_venda_e_ordem_protegida(self):
        faixa, _ = FaixaPrecoLocacao.objects.get_or_create(codigo='centro_perto',
            defaults={'nome':'Teste', 'preco_jogo_diaria':'10'})
        locacao = Locacao.objects.create(tipo_pessoa='cliente', cliente=self.cliente, endereco_entrega='Teste',
            data_entrega=self.hoje, horario_entrega=time(10), data_evento=self.hoje, horario_evento=time(12),
            data_prevista_devolucao=self.hoje, faixa_preco=faixa, faixa_preco_nome_snapshot=faixa.nome)
        ItemLocacao.objects.create(locacao=locacao, tipo='jogo', quantidade=2,
                                   preco_diaria_snapshot=10, diarias=1, valor_total=20)
        Locacao.objects.filter(pk=locacao.pk).update(total=20, saldo_devedor=20, total_pago=0,
                                                     status_financeiro='pendente')
        selecao = [f'conta:{self.contas[1].pk}', f'locacao:{locacao.pk}']
        resposta = self.enviar(valor='80', dividas=selecao).json()
        self.assertEqual(resposta['estado'], 'confirmada')
        self.assertEqual(self.enviar(valor='80', dividas=selecao).json(), resposta)
        self.assertEqual(self.enviar(valor='80', dividas=selecao[::-1]).status_code, 409)
        locacao.refresh_from_db()
        self.assertEqual(locacao.saldo_devedor, 0)
        self.assertEqual(self.saldos(), [40, 0])


class NavegadorTests(Dados, StaticLiveServerTestCase):
    def abrir(self, chrome, script=''):
        tab = chrome.tab()
        tab.call('Page.addScriptToEvaluateOnNewDocument', {'source': """
            window.falhas=[];
            addEventListener('error', e=>falhas.push(e.message+':'+e.lineno));
            addEventListener('unhandledrejection', e=>falhas.push(String(e.reason)));
        """ + script})
        tab.call('Network.enable')
        tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
            value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
        tab.call('Page.navigate', {'url':self.live_server_url + self.url})
        tab.wait('document.readyState==="complete" && (location.pathname.endsWith("/recebimento-confirmado/") || (window.protegerRecebimentoOnline && !!document.querySelector("#formReceberCliente")))')
        self.assertEqual(tab.evaluate('falhas'), [])
        return tab

    def pagar(self, tab, repetido=False):
        tab.evaluate("""
            const v=document.querySelector('#valorRecebidoCliente');
            v.value='10,00';v.dispatchEvent(new Event('input',{bubbles:true}));
            const b=document.querySelector('#btnConfirmarRecebimentoCliente');b.focus();b.click();true""")
        self.assertTrue(tab.evaluate('!!document.querySelector(".visivel #receberClienteModalPrimary")'),
            tab.evaluate('JSON.stringify([falhas,document.activeElement.id,btnConfirmarRecebimentoCliente.disabled,Array.from(document.querySelectorAll(":invalid"),e=>e.id)])'))
        self.assertEqual(tab.evaluate('document.body.innerText.includes("ja existe um recebimento deste valor")'), repetido)
        tab.evaluate('document.querySelector("#receberClienteModalPrimary").click();true')

    def test_valor_deliberado_calculadora_recibo_e_novo_pagamento(self):
        self.cliente.whatsapp = '91999990000'
        self.cliente.save(update_fields=['whatsapp'])
        with TemporaryDirectory() as perfil:
            chrome = Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe', perfil).start()
            try:
                tab = self.abrir(chrome)
                self.assertTrue(tab.evaluate("valorRecebidoCliente.value==='100,00' && !btnConfirmarRecebimentoCliente.disabled"))
                for invalido in ['0,00', '-1', 'abc', '1,2,3', '0,001']:
                    self.assertTrue(tab.evaluate(f"""valorRecebidoCliente.value='{invalido}';
                        valorRecebidoCliente.dispatchEvent(new Event('input',{{bubbles:true}}));
                        btnConfirmarRecebimentoCliente.disabled"""))
                tab.evaluate("""calculadoraToggle.click();document.querySelector('[data-calc="7"]').click();
                    calculadoraUsarValor.click();true""")
                self.assertTrue(tab.evaluate("valorRecebidoCliente.value==='7,00' && !btnConfirmarRecebimentoCliente.disabled"))
                tab.evaluate("""document.querySelector('input[name=dividas]').click();true""")
                self.assertTrue(tab.evaluate("valorRecebidoCliente.readOnly && !btnConfirmarRecebimentoCliente.disabled"))
                tab.evaluate("""document.querySelector('input[name=dividas]').click();true""")
                self.assertTrue(tab.evaluate("!valorRecebidoCliente.value && btnConfirmarRecebimentoCliente.disabled"))
                self.pagar(tab)
                tab.wait('location.pathname.endsWith("/recebimento-confirmado/")')
                tab.wait("!!document.getElementById('novoRecebimentoCliente')")
                tab.wait("document.getElementById('btn-copiar-comprovante-whatsapp').textContent==='Enviar recibo pelo WhatsApp'")
                self.assertFalse(tab.evaluate("!!document.getElementById('formReceberCliente')"))
                tab.evaluate("window.dispatchEvent(new Event('focus'));novoRecebimentoCliente.click();true")
                tab.wait("!!document.getElementById('valorRecebidoCliente') && document.readyState==='complete'")
                self.assertTrue(tab.evaluate("valorRecebidoCliente.value==='90,00' && !btnConfirmarRecebimentoCliente.disabled"))
                self.assertEqual(self.efeitos(), [1,1,1,0])
                self.pagar(tab, repetido=True)
                tab.wait('location.pathname.endsWith("/recebimento-confirmado/")')
                self.assertEqual(self.efeitos(), [2,2,2,0])
            finally:
                chrome.stop()

    def test_perda_apos_commit_clique_duplo_e_pagamentos_iguais(self):
        with TemporaryDirectory() as perfil:
            chrome = Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe', perfil).start()
            try:
                tab = self.abrir(chrome)
                tab.evaluate("""
                    const real=fetch;window.fetch=async(u,o)=>{
                      const r=await real(u,o);
                      if(o?.headers?.['X-Recebimento']==='gravar'){
                        await r.text();localStorage.setItem('perdida','1');throw TypeError('resposta perdida');
                      }
                      return r;
                    };true""")
                self.pagar(tab)
                tab.wait('localStorage.perdida==="1"')
                tab.evaluate('document.querySelector("#formReceberCliente").requestSubmit();true')
                tab.wait('location.pathname.endsWith("/recebimento-confirmado/")')
                tab.wait('!Object.keys(localStorage).some(k=>k.startsWith("receber-v1:"))')
                self.assertEqual(self.efeitos(), [1, 1, 1, 0])
                tab = self.abrir(chrome)
                self.pagar(tab, repetido=True)
                tab.wait('location.pathname.endsWith("/recebimento-confirmado/")')
                self.assertEqual(self.saldos(), [20, 60])
                self.assertEqual(self.efeitos(), [2, 2, 2, 0])
            finally:
                chrome.stop()

    def test_interrupcao_antes_da_baixa_repete_corpo_identico(self):
        with TemporaryDirectory() as perfil:
            chrome = Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe', perfil).start()
            try:
                tab = self.abrir(chrome, """
                    const original = fetch;
                    window.fetch=async (u,o)=>{
                        if(o?.headers?.['X-Recebimento']==='gravar'){
                            if(!localStorage.primeiro){
                                localStorage.primeiro=o.body;
                                throw TypeError('sem rede');
                            }
                            localStorage.segundo=o.body;
                        }
                        return original(u,o);
                    };
                """)
                self.pagar(tab)
                tab.wait('location.pathname.endsWith("/recebimento-confirmado/")')
                self.assertTrue(tab.evaluate('!!localStorage.segundo && localStorage.primeiro===localStorage.segundo'))
                self.assertEqual(self.efeitos(), [1, 1, 1, 0])
            finally:
                chrome.stop()

    def test_atualizar_e_reabrir_apos_commit_consulta_inconclusiva(self):
        with TemporaryDirectory() as perfil:
            exe = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
            chrome = Chrome(exe, perfil).start()
            try:
                tab = self.abrir(chrome, """
                    const original = fetch;
                    window.fetch=async (u,o)=>{
                        const acao=o?.headers?.['X-Recebimento'];
                        if(acao==='consultar'){
                            localStorage.leituras=Number(localStorage.leituras||0)+1;
                            return new Response('resposta truncada');
                        }
                        const resposta=await original(u,o);
                        if(acao==='gravar'){
                            await resposta.text();
                            localStorage.envios=Number(localStorage.envios||0)+1;
                            throw TypeError('sem resposta');
                        }
                        return resposta;
                    };
                """)
                self.pagar(tab)
                tab.wait('Number(localStorage.leituras)>=1')
                tab.call('Page.reload')
                tab.wait('Number(localStorage.leituras)>=2 && btnConfirmarRecebimentoCliente.disabled')
                self.assertEqual(tab.evaluate('valorRecebidoCliente.value'), '10,00')
                chrome.stop()
                chrome = Chrome(exe, perfil).start()
                tab = self.abrir(chrome)
                tab.wait('location.pathname.endsWith("/recebimento-confirmado/")')
                self.assertEqual(tab.evaluate('localStorage.envios'), '1')
                self.assertEqual(self.efeitos(), [1, 1, 1, 0])
            finally:
                chrome.stop()

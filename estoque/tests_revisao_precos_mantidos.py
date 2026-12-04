"""Price review decisions exercised through the real UI on disposable PostgreSQL."""
import base64
import json
from contextlib import contextmanager
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection

from offline.browser_support import Chrome
from .models import (AlteracaoPrecoVinculado, Compra, ContaPagar, GrupoProdutoVinculado,
                     ItemCompra, MembroGrupoProduto, MovimentoFinanceiro, Produto)
from .services.precos_vinculados import diagnosticar_grupo, regularizar_grupo
from .tests_compra_pre_revisao import CompraPreRevisaoFixture


class RevisaoPrecosMantidosBrowserTests(CompraPreRevisaoFixture, StaticLiveServerTestCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'], 'inventario_fixture')
        self.compra.itens.all().delete()
        self.produtos = []
        for n, custo in enumerate((6, 4, 6, 4)):
            p = Produto.objects.create(nome=f'Produto revisão {n+1}', quantidade=100,
                                       preco_compra=5, preco_vista=10, preco_prazo=12,
                                       unidade_compra='UN', unidade_venda_1='UN')
            self.produtos.append(p)
            ItemCompra.objects.create(compra=self.compra, produto=p, quantidade=1,
                                      unidade='UN', preco_unitario=custo, valor_total=custo)
        self.compra.total = D('20')
        self.compra.tipo_pagamento = 'aprazo'
        self.compra.data_vencimento = date(2027, 1, 4)
        self.compra.save()
        self.out = Path(__file__).resolve().parents[1] / 'artifacts/revisao-precos-20261204'
        self.out.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def navegador(self, largura=1366):
        with TemporaryDirectory(prefix='revisao-mantidos-', ignore_cleanup_errors=True) as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                t = chrome.tab()
                t.call('Network.enable')
                t.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                       value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                t.call('Emulation.setDeviceMetricsOverride', dict(width=largura, height=900,
                       deviceScaleFactor=1, mobile=largura < 700))
                t.call('Page.addScriptToEvaluateOnNewDocument', {'source': """
                    window.errosRevisao=JSON.parse(sessionStorage.getItem('errosRevisao')||'[]');
                    window.chamadasRevisao=JSON.parse(sessionStorage.getItem('chamadasRevisao')||'[]');
                    const erro=m=>{errosRevisao.push(m);sessionStorage.setItem('errosRevisao',JSON.stringify(errosRevisao))};
                    addEventListener('error',e=>erro(e.message));
                    addEventListener('unhandledrejection',e=>erro(String(e.reason)));
                    const originalFetch=window.fetch;
                    window.fetch=(url,...args)=>{
                        chamadasRevisao.push(String(url));
                        sessionStorage.setItem('chamadasRevisao',JSON.stringify(chamadasRevisao));
                        return originalFetch(url,...args);
                    };
                """})
                t.call('Page.navigate', {'url': self.live_server_url + self.editar_url + '?continuar_itens=1'})
                t.wait("document.readyState==='complete' && !!document.getElementById('formCompra')")
                yield t
                self.assertEqual(t.evaluate('errosRevisao'), [])
            finally:
                chrome.stop()

    def abrir_revisao(self, t, mobile=False, total=4):
        t.evaluate("document.getElementById('btnSalvarCompra').click()")
        if mobile and self.compra.tipo_pagamento == 'avista':
            t.wait("document.getElementById('origemDinheiroCompra').classList.contains('visivel')")
            t.evaluate("document.getElementById('origemReservaCompra').value='0,00';"
                       "document.getElementById('origemBancoCompra').value='20,00';"
                       "document.getElementById('origemBancoCompra').dispatchEvent(new Event('input',{bubbles:true}));"
                       "document.getElementById('btnConfirmarFechamentoCompra').click()")
        t.wait("document.getElementById('modalConferenciaPrecosCompra').classList.contains('visivel') && "
               "document.getElementById('formCompra').dataset.salvandoPreRevisao!=='1'")
        if mobile:
            t.evaluate("document.getElementById('btnRevisarPrecosAgoraCompra').click()")
        self.progresso(t, 1, total)

    def progresso(self, t, atual, total=4):
        t.wait("document.querySelector('.compras-preco-progresso')?.textContent===" +
               json.dumps(f'Produto {atual} de {total}'))

    def valores(self, t, vista='10,00', prazo='12,00', custo=True, marcar_vista=True, marcar_prazo=True):
        dados = dict(preco_vista=vista, preco_prazo=prazo)
        t.evaluate("""(()=>{
            const valores=""" + json.dumps(dados) + ";const marcar=" + json.dumps(dict(
                preco_vista=marcar_vista, preco_prazo=marcar_prazo)) + ";" + """
            document.querySelectorAll('#listaConferenciaPrecosCompra .compras-preco-simulador').forEach(s=>{
                const campo=s.dataset.campoPreco;
                if (!(campo in valores)) return;
                const input=s.querySelector('.campoNovoPrecoVendaCompra');
                input.value=valores[campo];input.dispatchEvent(new Event('input',{bubbles:true}));
                s.querySelector('.marcarAtualizarVendaCompra').checked=marcar[campo];
            });
            document.querySelector('#listaConferenciaPrecosCompra .marcarAtualizarCustoCompra').checked=""" +
                   json.dumps(custo) + ";})()")

    def avancar(self, t, manter=False):
        botao = 'btnContinuarSemAtualizarPrecosCompra' if manter else 'btnAtualizarPrecosContinuarCompra'
        t.evaluate(f"document.getElementById('{botao}').click()")

    def concluir(self, t):
        t.wait("location.pathname==='/compras/'", timeout=30)
        self.compra.refresh_from_db()
        self.assertEqual(self.compra.status, Compra.STATUS_FINALIZADA)
        self.assertTrue(self.compra.estoque_entrada_realizada)
        self.assertFalse(self.compra.revisao_precos_pendente)
        self.assertEqual(len([u for u in t.evaluate('chamadasRevisao') if '/salvar-pre-revisao/' in u]), 1)
        for p in self.produtos:
            p.refresh_from_db()
            self.assertEqual(p.quantidade, D('101'))

    def foto(self, t, nome):
        (self.out / (nome + '.png')).write_bytes(base64.b64decode(
            t.call('Page.captureScreenshot', {'format': 'png'})['data']))

    def test_desktop_intermediarios_e_ultimo_iguais_custo_independente(self):
        with self.navegador() as t:
            self.abrir_revisao(t)
            self.valores(t); self.avancar(t); self.progresso(t, 2)
            self.valores(t, vista='11,00', marcar_prazo=False)
            self.avancar(t); self.progresso(t, 3)
            self.valores(t, prazo='13,00', custo=False, marcar_vista=False)
            self.avancar(t); self.progresso(t, 4)
            self.valores(t, custo=False)
            self.foto(t, 'desktop-ultimo-mantido')
            self.avancar(t); self.concluir(t)
        esperados = [(6,10,12), (4,11,12), (5,10,13), (5,10,12)]
        for p, esperado in zip(self.produtos, esperados):
            self.assertEqual((p.preco_compra,p.preco_vista,p.preco_prazo), tuple(map(D,esperado)))
        self.assertEqual(ContaPagar.objects.filter(compra=self.compra).count(), 1)
        self.assertFalse(MovimentoFinanceiro.objects.filter(compra=self.compra).exists())

    def test_mobile_todos_mantidos_e_botao_opcional_pagamento_banco(self):
        self.compra.tipo_pagamento = 'avista'; self.compra.save(update_fields=['tipo_pagamento'])
        with self.navegador(390) as t:
            self.abrir_revisao(t, mobile=True)
            for n in range(4):
                self.valores(t)
                self.foto(t, 'mobile-ultimo-mantido') if n == 3 else None
                self.avancar(t, manter=n == 1)
                if n < 3:
                    self.progresso(t, n+2)
            self.concluir(t)
        for p, custo in zip(self.produtos, (6,4,6,4)):
            self.assertEqual((p.preco_compra,p.preco_vista,p.preco_prazo),(D(custo),D(10),D(12)))
        movimentos = MovimentoFinanceiro.objects.filter(compra=self.compra)
        self.assertEqual(movimentos.count(), 1)
        self.assertEqual(movimentos.get().valor, D('20'))
        self.assertEqual(movimentos.get().conta.nome, 'Banco/Pix')

    def test_erro_visivel_e_decisoes_preservadas_ao_voltar_e_reenviar(self):
        with self.navegador() as t:
            self.abrir_revisao(t)
            self.valores(t, vista='11,00', prazo='13,00'); self.avancar(t); self.progresso(t,2)
            self.valores(t, vista='11,00', marcar_prazo=False); self.avancar(t); self.progresso(t,3)
            self.valores(t, prazo='13,00', marcar_vista=False); self.avancar(t); self.progresso(t,4)
            self.valores(t)
            t.evaluate("""window.fetchRealRevisao=window.fetch;window.falharFinalUmaVez=true;
                window.fetch=(url,...args)=>{
                    if(String(url).includes('/finalizar/')&&window.falharFinalUmaVez){
                        window.falharFinalUmaVez=false;
                        return Promise.resolve(new Response(JSON.stringify({ok:false,erro:'Falha de validação simulada.'}),
                            {status:400,headers:{'Content-Type':'application/json'}}));
                    }
                    return window.fetchRealRevisao(url,...args);
                };
            """)
            self.avancar(t)
            t.wait("!document.getElementById('erroSalvarPreRevisaoCompra').hidden && "
                   "document.getElementById('erroSalvarPreRevisaoCompra').textContent.includes('Falha de validação simulada.')")
            self.assertTrue(t.evaluate("document.getElementById('modalConferenciaPrecosCompra').contains(document.getElementById('erroSalvarPreRevisaoCompra'))"))
            self.assertTrue(t.evaluate("(()=>{const e=document.getElementById('erroSalvarPreRevisaoCompra'),r=e.getBoundingClientRect();return r.height>0&&r.top>=0&&r.bottom<=innerHeight})()"))
            self.foto(t,'erro-dentro-revisao')
            escolhas = t.evaluate("JSON.parse(document.getElementById('decisoesPrecosItensCompra').value)")
            self.assertEqual(escolhas, {f'p:{p.pk}': ('manter' if n == 3 else 'alterar') for n,p in enumerate(self.produtos)})
            self.compra.refresh_from_db(); self.assertEqual(self.compra.status,Compra.STATUS_RASCUNHO)
            self.assertFalse(MovimentoFinanceiro.objects.filter(compra=self.compra).exists())
            for n in (3,2,1):
                t.evaluate("document.getElementById('btnVoltarProdutoPrecoCompra').click()")
                self.progresso(t,n)
            self.assertEqual(t.evaluate("document.querySelector('[data-campo-preco=preco_vista] .campoNovoPrecoVendaCompra').value"),'11,00')
            self.assertEqual(t.evaluate("document.querySelector('[data-campo-preco=preco_prazo] .campoNovoPrecoVendaCompra').value"),'13,00')
            for n in range(3):
                self.avancar(t); self.progresso(t,n+2)
            self.avancar(t); self.concluir(t)
        self.assertEqual((self.produtos[0].preco_vista,self.produtos[0].preco_prazo),(D(11),D(13)))

    def test_grupo_vinculado_mantido_atualiza_somente_custos_individuais(self):
        grupo=GrupoProdutoVinculado.objects.create(nome='Grupo isolado para manter preços')
        for p in self.produtos[:2]:
            MembroGrupoProduto.objects.create(grupo=grupo,produto=p)
        previa=diagnosticar_grupo(list(grupo.produtos.all()))
        regularizar_grupo(grupo.pk,previa['versao_observada'],confirmar=True,operador=self.user)
        eventos=AlteracaoPrecoVinculado.objects.count()
        with self.navegador() as t:
            self.abrir_revisao(t,total=3)
            for n in range(3):
                self.valores(t); self.avancar(t)
                if n < 2:
                    self.progresso(t,n+2,total=3)
            self.concluir(t)
        self.assertEqual(AlteracaoPrecoVinculado.objects.count(),eventos)
        for p,custo in zip(self.produtos,(6,4,6,4)):
            self.assertEqual((p.preco_compra,p.preco_vista,p.preco_prazo),(D(custo),D(10),D(12)))

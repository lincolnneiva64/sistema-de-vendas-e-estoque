"""Expense dates, audit timestamps and linked ledgers on a disposable database."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import views
from .models import (DespesaDiaria, CatalogoDespesa, Funcionario, CartaoCredito,
                     FaturaCartao, LancamentoCartao, MovimentoFinanceiro)


class DespesaRetroativaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser('despesa-validacao', '', 'teste')
        self.client.force_login(self.usuario)
        self.hoje = date(2026, 12, 15)
        # Keep localdate(value) faithful for persisted historical dates.
        self.clock = patch('estoque.views.timezone.localdate', side_effect=lambda value=None, timezone=None: (
            self.hoje if value is None else value.astimezone(timezone or ZoneInfo('America/Belem')).date()))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.operador = Funcionario.objects.create(nome='Operador despesa', pode_operar_sistema=True)
        views._garantir_contas_financeiras_padrao()
        self.caixa = views._conta_financeira_padrao('caixa')
        self.banco = views._conta_financeira_padrao('banco')
        self.catalogo = CatalogoDespesa.objects.create(nome='Almoço', tipo='empresa', grupo='alimentacao', categoria='Almoço')
        self.cartao = CartaoCredito.objects.create(nome='Cartão teste', titular='Empresa', dia_fechamento=20, dia_vencimento=25)
        self.url = reverse('estoque:despesas_diarias')

    def dados(self, **kwargs):
        data = dict(acao='salvar_despesa', valor='35,50', operador=self.operador.nome,
                    categoria='outros', catalogo_id=self.catalogo.pk, conta_saida=self.caixa.pk,
                    modalidade_pagamento='avista', data_lancamento='2026-12-02')
        data.update(kwargs)
        return data

    def test_retroativa_caixa_e_banco_preserva_data_real_da_auditoria(self):
        inicio = timezone.now()
        for conta in (self.caixa, self.banco):
            response = self.client.post(self.url, self.dados(conta_saida=conta.pk))
            self.assertEqual(response.status_code, 302)
        self.assertEqual(DespesaDiaria.objects.count(), 2)
        for despesa in DespesaDiaria.objects.all():
            self.assertEqual(timezone.localtime(despesa.data_hora).date(), date(2026, 12, 2))
            self.assertGreaterEqual(despesa.criado_em, inicio)
        self.assertEqual(set(MovimentoFinanceiro.objects.filter(origem='despesa_diaria').values_list('conta_id', 'data', 'valor')),
                         {(self.caixa.pk, date(2026, 12, 2), Decimal('35.50')), (self.banco.pk, date(2026, 12, 2), Decimal('35.50'))})

    def test_data_futura_ou_invalida_nao_grava_nada(self):
        for valor in ('2026-12-16', '2026-02-31', 'invalida'):
            with self.subTest(data=valor):
                self.client.post(self.url, self.dados(data_lancamento=valor))
                self.assertEqual(DespesaDiaria.objects.count(), 0)
                self.assertEqual(MovimentoFinanceiro.objects.filter(origem='despesa_diaria').count(), 0)

    def test_data_ausente_usa_hoje_e_formulario_retorna_hoje(self):
        self.client.post(self.url, self.dados(data_lancamento=''))
        self.assertEqual(timezone.localtime(DespesaDiaria.objects.get().data_hora).date(), self.hoje)
        response = self.client.get(self.url)
        self.assertContains(response, 'value="2026-12-15" max="2026-12-15"')

    def test_cartao_retroativo_vincula_ciclo_aberto_sem_baixa_imediata(self):
        self.client.post(self.url, self.dados(modalidade_pagamento='cartao', cartao_id=self.cartao.pk))
        lancamento = LancamentoCartao.objects.get()
        self.assertEqual(lancamento.data, date(2026, 12, 2))
        self.assertEqual(lancamento.fatura.data_vencimento, date(2026, 12, 25))
        self.assertEqual(lancamento.valor, Decimal('35.50'))
        self.assertEqual(MovimentoFinanceiro.objects.filter(origem='despesa_diaria').count(), 0)

    def test_fatura_fechada_parcial_ou_paga_nao_e_alterada(self):
        for status in ('fechada', 'parcial', 'paga'):
            fatura = FaturaCartao.objects.create(cartao=self.cartao, data_fechamento=date(2026,12,20), data_vencimento=date(2026,12,25), status=status)
            antes = FaturaCartao.objects.filter(pk=fatura.pk).values().get()
            response = self.client.post(self.url, self.dados(modalidade_pagamento='cartao', cartao_id=self.cartao.pk), follow=True)
            self.assertContains(response, 'fatura fechada ou com pagamento')
            self.assertEqual(DespesaDiaria.objects.count(), 0)
            self.assertEqual(LancamentoCartao.objects.count(), 0)
            self.assertEqual(FaturaCartao.objects.filter(pk=fatura.pk).values().get(), antes)
            fatura.delete()

    def test_ciclo_passado_encerrado_rollback_inclusive_da_fatura_nova(self):
        self.client.post(self.url, self.dados(modalidade_pagamento='cartao', cartao_id=self.cartao.pk, data_lancamento='2026-11-01'))
        self.assertEqual(DespesaDiaria.objects.count(), 0)
        self.assertEqual(FaturaCartao.objects.count(), 0)

    def test_historico_indicadores_e_filtro_conta_usam_data_da_despesa(self):
        self.client.post(self.url, self.dados())
        response = self.client.get(self.url, {'data_inicio':'2026-12-02', 'data_fim':'2026-12-02', 'conta_saida':self.caixa.pk})
        self.assertEqual(response.context['quantidade_periodo'], 1)
        self.assertEqual(response.context['total_periodo'], Decimal('35.50'))
        self.assertEqual(response.context['total_mes_empresa'], Decimal('35.50'))
        response = self.client.get(self.url)
        self.assertEqual(response.context['quantidade_periodo'], 0)
        self.assertEqual(response.context['total_mes_empresa'], Decimal('35.50'))

    def test_edicao_sem_data_nao_desloca_despesa_antiga(self):
        self.client.post(self.url, self.dados())
        despesa = DespesaDiaria.objects.get()
        criado = despesa.criado_em
        data = self.dados(acao='editar_despesa', despesa_id=despesa.pk, valor='36,00')
        data.pop('data_lancamento')
        self.client.post(self.url, data)
        despesa.refresh_from_db()
        self.assertEqual(timezone.localtime(despesa.data_hora).date(), date(2026,12,2))
        self.assertEqual(despesa.criado_em, criado)
        self.assertEqual(MovimentoFinanceiro.objects.get(origem='despesa_diaria').data, date(2026,12,2))


from django.contrib.staticfiles.testing import StaticLiveServerTestCase


class DespesaOperacionalBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        DespesaRetroativaTests.setUp(self)
        self.clock.stop()
        DespesaDiaria.objects.bulk_create([
            DespesaDiaria(data_hora=timezone.now(), valor=Decimal('12.50'), categoria='outros',
                          catalogo=self.catalogo, operador=self.operador.nome)
            for _ in range(40)])

    def test_layout_campos_condicionais_limpeza_e_rolagem(self):
        import json
        import base64
        import tempfile
        from pathlib import Path
        from offline.browser_support import Chrome
        from django.conf import settings
        out = Path(__file__).resolve().parents[1] / 'artifacts/despesa-diaria-20261203'
        medidas = []
        with tempfile.TemporaryDirectory(prefix='despesa-operacional-browser-') as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                t = chrome.tab()
                t.call('Network.enable')
                t.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                t.call('Page.addScriptToEvaluateOnNewDocument', {'source': "window.errosDespesa=[];addEventListener('error',e=>errosDespesa.push(e.message));"})
                for width, height in ((1366,650),(1600,780),(1920,960),(390,844),(320,740)):
                    t.call('Emulation.setDeviceMetricsOverride', dict(width=width,height=height,deviceScaleFactor=1,mobile=width<700))
                    t.call('Page.navigate', {'url':self.live_server_url+reverse('estoque:despesas_diarias')})
                    t.wait("document.readyState==='complete' && !!document.getElementById('dataDespesaDiaria')")
                    m = t.evaluate("(()=>{const h=document.querySelector('.despesa-lista'),f=document.querySelector('.despesa-form');return {width:innerWidth,height:innerHeight,page:document.documentElement.scrollHeight,scrollWidth:document.documentElement.scrollWidth,historyTop:h.getBoundingClientRect().top,historyBottom:h.getBoundingClientRect().bottom,historyHeight:h.clientHeight,historyScroll:h.scrollHeight,routeOpen:document.getElementById('detalhesDespesa').open,formHeight:f.getBoundingClientRect().height}})()")
                    (out/f'layout-debug-{width}-{height}.png').write_bytes(base64.b64decode(t.call('Page.captureScreenshot',{'format':'png'})['data']))
                    m['sections'] = t.evaluate("Array.from(document.querySelector('.despesa-page').children).map(e=>({tag:e.tagName,classe:e.className,height:e.getBoundingClientRect().height,top:e.getBoundingClientRect().top}))")
                    self.assertLessEqual(m['scrollWidth'],width,m)
                    if width>=1100:
                        self.assertLessEqual(m['page'],height+1,m)
                        self.assertLessEqual(m['historyBottom'],height,m)
                        self.assertGreater(m['historyScroll'],m['historyHeight'],m)
                        self.assertEqual(t.evaluate("new Set(Array.from(document.querySelectorAll('#formFiltroDespesaDiaria .despesa-field')).map(e=>Math.round(e.getBoundingClientRect().top))).size"),1)
                        self.assertEqual(t.evaluate("new Set(Array.from(document.querySelectorAll('.despesa-resumo-card')).map(e=>Math.round(e.getBoundingClientRect().top))).size"),1)
                    self.assertFalse(m['routeOpen'])
                    self.assertEqual(t.evaluate("getComputedStyle(document.getElementById('valorDespesaDiaria')).borderWidth"),'0px')
                    self.assertEqual(t.evaluate('window.errosDespesa'),[])
                    (out/f'layout-{width}-{height}.png').write_bytes(base64.b64decode(t.call('Page.captureScreenshot',{'format':'png'})['data']))
                    medidas.append(m)
                # Conditional fields remain usable, and changing date makes no requests.
                t.evaluate("document.querySelector('[data-tipo-despesa=empresa]').click();document.querySelector('[data-grupo-chave=alimentacao]').click()")
                self.assertFalse(t.evaluate("document.getElementById('subcategoriasEmpresa').hidden"))
                t.evaluate("document.querySelector('.despesa-atalho-empresa:not([hidden])').click();document.querySelector('[data-modalidade=cartao]').click()")
                self.assertFalse(t.evaluate("document.getElementById('campoCartaoDespesa').hidden"))
                self.assertFalse(t.evaluate("document.getElementById('contaSaidaDespesaDiaria').required"))
                t.evaluate("document.getElementById('dataDespesaDiaria').value='2026-01-02';document.getElementById('btnLimparDespesaDiaria').click()")
                self.assertEqual(t.evaluate("document.getElementById('dataDespesaDiaria').value"), timezone.localdate().isoformat())
                self.assertFalse(t.evaluate("document.getElementById('detalhesDespesa').open"))
            finally:
                chrome.stop()
        (out/'layout-medidas.json').write_text(json.dumps(medidas,indent=2),encoding='utf-8')

    def test_lancamento_retroativo_cartao_pelo_formulario(self):
        import tempfile
        from datetime import timedelta
        from offline.browser_support import Chrome
        from django.conf import settings
        ontem = timezone.localdate() - timedelta(days=1)
        # Keep yesterday within an open cycle even around month boundaries.
        self.cartao.dia_fechamento = 28
        self.cartao.dia_vencimento = 28
        self.cartao.save()
        with tempfile.TemporaryDirectory(prefix='despesa-envio-browser-') as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe', profile).start()
            try:
                t = chrome.tab()
                t.call('Network.enable')
                t.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                t.call('Emulation.setDeviceMetricsOverride',dict(width=1366,height=650,deviceScaleFactor=1,mobile=False))
                t.call('Page.navigate',{'url':self.live_server_url+reverse('estoque:despesas_diarias')})
                t.wait("document.readyState==='complete' && !!document.getElementById('formDespesaDiaria')")
                t.evaluate("document.querySelector('[data-tipo-despesa=empresa]').click();document.querySelector('[data-grupo-chave=alimentacao]').click();document.querySelector('.despesa-atalho-empresa:not([hidden])').click()")
                self.assertTrue(t.evaluate("document.getElementById('areaEmpresa').hidden"))
                self.assertFalse(t.evaluate("document.getElementById('despesaTipoSelecionado').hidden"))
                self.assertLessEqual(t.evaluate('document.documentElement.scrollHeight'),650)
                t.evaluate("document.querySelector('[data-modalidade=cartao]').click();document.getElementById('cartaoDespesaDiaria').value='"+str(self.cartao.pk)+"';document.getElementById('operadorDespesaDiaria').value='"+self.operador.nome+"';document.getElementById('dataDespesaDiaria').value='"+ontem.isoformat()+"';document.getElementById('valorDespesaDiaria').value='35,50';document.getElementById('btnSalvarDespesaDiaria').click()")
                t.wait("document.readyState==='complete' && !!document.getElementById('confirmacaoLancamentoDespesa') && !document.getElementById('confirmacaoLancamentoDespesa').hidden",timeout=30)
                self.assertEqual(t.evaluate("document.getElementById('dataDespesaDiaria').value"),timezone.localdate().isoformat())
                lancamento = LancamentoCartao.objects.get()
                self.assertEqual(lancamento.data,ontem)
                self.assertEqual(lancamento.valor,Decimal('35.50'))
                self.assertEqual(MovimentoFinanceiro.objects.filter(origem='despesa_diaria').count(),0)
            finally:
                chrome.stop()

    def test_funcionario_obrigatorio_e_troca_para_pessoal(self):
        import tempfile
        from offline.browser_support import Chrome
        from django.conf import settings
        vale = CatalogoDespesa.objects.create(nome='Vale', tipo='empresa', grupo='Funcionarios', categoria='Vale')
        pessoal = CatalogoDespesa.objects.create(nome='Aluguel', tipo='pessoal', grupo='Casa', categoria='Aluguel', pessoa='Lincoln')
        with tempfile.TemporaryDirectory(prefix='despesa-condicionais-') as profile:
            chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                t = chrome.tab()
                t.call('Network.enable')
                t.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                t.call('Page.navigate',{'url':self.live_server_url+reverse('estoque:despesas_diarias')})
                t.wait("document.readyState==='complete' && !!document.getElementById('formDespesaDiaria')")
                t.evaluate("document.querySelector('[data-tipo-despesa=empresa]').click();document.querySelector('[data-grupo-chave=funcionarios]').click();document.querySelector('[data-catalogo-id=\""+str(vale.pk)+"\"]').click()")
                self.assertFalse(t.evaluate("document.getElementById('escolhaFuncionarioEmpresa').hidden"))
                self.assertFalse(t.evaluate("document.getElementById('areaEmpresa').hidden"))
                self.assertEqual(t.evaluate("document.getElementById('funcionarioDespesaId').value"),'')
                t.evaluate("document.querySelector('.despesa-funcionario-empresa').click()")
                self.assertTrue(t.evaluate("document.getElementById('areaEmpresa').hidden"))
                self.assertIn(self.operador.nome,t.evaluate("document.getElementById('despesaTipoSelecionado').textContent"))
                t.evaluate("document.getElementById('trocarSelecaoDespesa').click()")
                self.assertFalse(t.evaluate("document.getElementById('areaEmpresa').hidden"))
                t.evaluate("document.querySelector('[data-tipo-despesa=pessoal]').click();document.querySelector('[data-pessoa=Lincoln]').click();document.querySelector('.despesa-categoria-pessoal[data-grupo-chave=casa]').click();document.querySelector('.despesa-atalho-pessoal:not([hidden])').click()")
                self.assertEqual(t.evaluate("document.getElementById('catalogoDespesaId').value"),str(pessoal.pk))
                self.assertEqual(t.evaluate("document.getElementById('funcionarioDespesaId').value"),'')
                self.assertTrue(t.evaluate("document.getElementById('areaPessoal').hidden"))
            finally:
                chrome.stop()

    def test_faixa_no_quadro_caminho_completo_foco_rolagem_e_rodape(self):
        import tempfile
        import base64
        from pathlib import Path
        from offline.browser_support import Chrome
        from django.conf import settings
        aluguel = CatalogoDespesa.objects.create(nome='Aluguel', tipo='empresa', grupo='Depósito', categoria='Aluguel')
        pessoal = CatalogoDespesa.objects.create(nome='Aluguel', tipo='pessoal', pessoa='Lincoln', grupo='Casa', categoria='Moradia')
        out = Path(__file__).resolve().parents[1] / 'artifacts/despesa-faixa-20261203'
        for width,height in ((1366,650),(1600,780),(1920,960),(390,844),(320,740)):
            with tempfile.TemporaryDirectory(prefix='despesa-faixa-') as profile:
                chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
                try:
                    t = chrome.tab()
                    t.call('Network.enable')
                    t.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                        value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                    t.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=width<700))
                    t.call('Page.navigate',{'url':self.live_server_url+reverse('estoque:despesas_diarias')})
                    t.wait("document.readyState==='complete' && !!document.getElementById('quadroClassificacaoDespesa')")
                    t.evaluate("document.querySelector('[data-tipo-despesa=empresa]').click();document.querySelector('.despesa-categoria-empresa[data-grupo-chave=deposito]').click()")
                    if width<700:
                        t.evaluate("window.scrollTo({top:document.getElementById('quadroClassificacaoDespesa').getBoundingClientRect().top+scrollY-160,behavior:'instant'})")
                    t.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    antes = t.evaluate("({scroll:scrollY,top:document.getElementById('quadroClassificacaoDespesa').getBoundingClientRect().top})")
                    if width<700:
                        self.assertGreater(antes['scroll'],0)
                    estilo = t.evaluate("(()=>{const s=getComputedStyle(document.querySelector('.despesa-categoria-empresa'));return {radius:s.borderRadius,font:s.fontSize,border:s.borderTopStyle}})()")
                    self.assertEqual(estilo,dict(radius='8px',font='14px',border='solid'))
                    t.evaluate("(()=>{const b=document.querySelector('.despesa-atalho-empresa[data-catalogo-id=\""+str(aluguel.pk)+"\"]');b.focus({preventScroll:true});b.click()})()")
                    t.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    self.assertEqual(t.evaluate("document.getElementById('despesaTipoSelecionado').textContent"),'Empresa › Depósito › Aluguel')
                    self.assertFalse(t.evaluate("document.querySelector('.despesa-form-titulo').contains(document.getElementById('despesaTipoSelecionado'))"))
                    self.assertEqual(t.evaluate("getComputedStyle(document.getElementById('confirmacaoClassificacaoDespesa')).backgroundColor"),'rgb(236, 253, 245)')
                    self.assertLessEqual(abs(t.evaluate('scrollY')-antes['scroll']),1)
                    self.assertLessEqual(abs(t.evaluate("document.getElementById('confirmacaoClassificacaoDespesa').getBoundingClientRect().top")-antes['top']),1)
                    self.assertTrue(t.evaluate("document.getElementById('quadroClassificacaoDespesa').contains(document.activeElement)"))
                    self.assertGreaterEqual(t.evaluate("document.getElementById('filtroTipo').getBoundingClientRect().width"),190)
                    (out/f'faixa-empresa-{width}.png').write_bytes(base64.b64decode(t.call('Page.captureScreenshot',{'format':'png'})['data']))
                    t.evaluate("document.getElementById('trocarSelecaoDespesa').click()")
                    self.assertFalse(t.evaluate("document.getElementById('areaEmpresa').hidden"))
                    t.evaluate("document.querySelector('[data-tipo-despesa=pessoal]').click();document.querySelector('.despesa-pessoa[data-pessoa=Lincoln]').click();document.querySelector('.despesa-categoria-pessoal[data-grupo-chave=casa]').click();document.querySelector('.despesa-atalho-pessoal[data-catalogo-id=\""+str(pessoal.pk)+"\"]').click()")
                    self.assertEqual(t.evaluate("document.getElementById('despesaTipoSelecionado').textContent"),'Pessoal › Lincoln › Casa › Moradia › Aluguel')
                    t.evaluate("document.getElementById('detalhesDespesa').open=true;document.getElementById('pagaComDinheiroRota').checked=true;document.getElementById('pagaComDinheiroRota').dispatchEvent(new Event('change'))")
                    t.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    import json
                    geometry = t.evaluate("(()=>{const p=document.querySelector('.despesa-page'),h=document.querySelector('.despesa-lista'),r=document.querySelector('.ambiente-sistema');return {width:innerWidth,scroll:scrollY,altura:p.style.getPropertyValue('--despesa-altura'),pageHeight:p.getBoundingClientRect().height,historyBottom:h.getBoundingClientRect().bottom,footerTop:r.getBoundingClientRect().top,footerPosition:getComputedStyle(r).position,children:Array.from(p.children).map(e=>({classe:e.className,height:e.getBoundingClientRect().height,top:e.getBoundingClientRect().top,margin:getComputedStyle(e).margin,shrink:getComputedStyle(e).flexShrink}))}})()")
                    (out/f'geometria-{width}.json').write_text(json.dumps(geometry,indent=2),encoding='utf-8')
                    self.assertTrue(t.evaluate("document.querySelector('.despesa-lista').getBoundingClientRect().bottom <= document.querySelector('.ambiente-sistema').getBoundingClientRect().top"))
                    self.assertLessEqual(t.evaluate('document.documentElement.scrollWidth'),width)
                finally:
                    chrome.stop()

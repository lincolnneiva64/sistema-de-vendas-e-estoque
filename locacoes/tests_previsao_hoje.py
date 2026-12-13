from datetime import date
from tempfile import TemporaryDirectory
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from offline.browser_support import Chrome
from . import tests_projecao_recolhimentos as fixtures
from .models import Locacao


class PrevisaoHojeTests(TestCase):
    setUp=fixtures.ProjecaoRecolhimentosTests.setUp
    locacao=fixtures.ProjecaoRecolhimentosTests.locacao
    cenario=fixtures.ProjecaoRecolhimentosTests.cenario
    dados=fixtures.ProjecaoRecolhimentosTests.dados
    reservar=fixtures.ProjecaoRecolhimentosTests.reservar

    def quadro(self):
        return Locacao.quadro_disponibilidade(date(2026,12,20),calcular_periodo=False)

    def cadastrar_pela_tela(self, jogos):
        user=get_user_model().objects.create_superuser('cadastro-previsao-ficticio',password='teste')
        self.client.force_login(user)
        dados=self.dados()
        dados.update(faixa_preco=str(self.faixa.pk),jogos=str(jogos),preco_jogo_diaria='10.00',
            modo_valor='unitario',sinal_valor='')
        resposta=self.client.post(reverse('locacoes:nova'),dados)
        self.assertEqual(resposta.status_code,302)
        return Locacao.objects.get(pessoa_avulsa_nome='Teste Isolado')

    def test_saldo_previsto_reutiliza_calculo_e_desconta_reserva_uma_vez(self):
        self.cenario();q=self.quadro()
        self.assertEqual(q['livre_hoje'],dict(jogos=0,mesas=0,cadeiras=3))
        self.assertEqual(q['prevista_hoje'],dict(jogos=67,mesas=67,cadeiras=271))
        self.reservar(30)
        self.assertEqual(self.quadro()['prevista_hoje'],dict(jogos=37,mesas=37,cadeiras=151))
        with self.assertRaises(ValidationError):self.reservar(40)
        self.assertEqual(Locacao.objects.count(),4)

    def test_cadastro_permite_trinta_jogos_hoje_sem_confirmar_recolhimentos(self):
        self.cenario();r=self.cadastrar_pela_tela(30)
        self.assertEqual(r.itens.get().quantidade,30)
        self.assertEqual(r.status,Locacao.STATUS_RESERVADA)

    def test_cadastro_permite_quarenta_jogos_hoje_sem_confirmar_recolhimentos(self):
        self.cenario();r=self.cadastrar_pela_tela(40)
        self.assertEqual(r.itens.get().quantidade,40)
        self.assertEqual(self.quadro()['prevista_hoje']['jogos'],27)

    def test_reserva_amanha_nao_desconta_projecao_hoje(self):
        self.cenario();self.reservar(40,dia=14)
        self.assertEqual(self.quadro()['prevista_hoje']['jogos'],67)


class PrevisaoHojeBrowserTests(StaticLiveServerTestCase):
    setUp=PrevisaoHojeTests.setUp
    locacao=PrevisaoHojeTests.locacao
    cenario=PrevisaoHojeTests.cenario
    dados=PrevisaoHojeTests.dados
    reservar=PrevisaoHojeTests.reservar

    def test_linha_verde_logo_abaixo_do_imediato_e_atualizacao_dinamica(self):
        self.cenario()
        user=get_user_model().objects.create_superuser('previsao-hoje-ficticia',password='teste')
        self.client.force_login(user)
        with TemporaryDirectory(prefix='previsao-hoje-',ignore_cleanup_errors=True) as perfil:
            chrome=Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe',perfil).start()
            try:
                tab=chrome.tab();tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('locacoes:nova')))
                tab.wait("document.getElementById('resumoPrevistaHojeJogos')?.textContent==='67'")
                self.assertEqual(tab.evaluate("document.getElementById('resumoLivreJogos').closest('.disponibilidade-topo-linha').nextElementSibling.querySelector('span').textContent"),'Disponibilidade prevista hoje')
                self.assertEqual(tab.evaluate("getComputedStyle(document.getElementById('resumoPrevistaHojeJogos')).color"),'rgb(22, 101, 52)')
                self.reservar(30)
                tab.evaluate("const c=document.getElementById('id_jogos');c.value='1';c.dispatchEvent(new Event('input',{bubbles:true}));")
                tab.wait("document.getElementById('resumoPrevistaHojeJogos').textContent==='37'")
                for largura in [1366,390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            finally:chrome.stop()

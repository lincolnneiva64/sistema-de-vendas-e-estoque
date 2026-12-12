from datetime import date, time
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.exceptions import ValidationError
from . import tests_reconciliacao_disponibilidade as fixtures
from .models import Locacao, PagamentoLocacao
from .forms import ItensLocacaoReservaForm
from .views import _initial_itens_edicao
from .valores import calcular_itens


class TotalContratadoTests(TestCase):
    setUp=fixtures.ReconciliacaoDisponibilidadeTests.setUp

    def dados(self,**extras):
        d=dict(tipo_pessoa='avulsa',pessoa_avulsa_nome='Negociação fictícia',pessoa_avulsa_telefone='91999990000',
            endereco_entrega='Teste',data_entrega=date(2026,12,12),horario_entrega=time(12),data_evento=date(2026,12,12),
            horario_evento=time(19),data_prevista_devolucao=date(2026,12,13),faixa_preco=self.faixa,total_contratado=Decimal('250'))
        d.update(extras);return d

    def itens(self):return [dict(tipo='jogo',quantidade=30,preco_diaria='8.33')]

    def test_trinta_jogos_250_exatos_pagamentos_saldo_e_relatorio(self):
        l=Locacao.criar_reserva(self.dados(),self.itens())
        self.assertEqual(l.total,Decimal('250.00'));self.assertEqual(l.itens.get().valor_total,Decimal('250.00'))
        self.assertEqual(l.itens.get().preco_diaria_snapshot,Decimal('8.33'))
        p=l.registrar_pagamento(Decimal('100'),'dinheiro',responsavel='Fictício',criar_movimento_financeiro=False)
        l.refresh_from_db();self.assertEqual(l.saldo_devedor,Decimal('150'))
        p=l.registrar_pagamento(Decimal('150'),'dinheiro',responsavel='Fictício',criar_movimento_financeiro=False)
        l.refresh_from_db();self.assertEqual(l.saldo_devedor,0);self.assertEqual(l.total_pago,250)
        from .consulta import faturamento_locacoes
        self.assertEqual(faturamento_locacoes()['faturamento'],Decimal('250'))
        self.assertEqual(sum(l.pagamentos.values_list('valor',flat=True)),Decimal('250'))

    def test_unitario_tradicional_preservado(self):
        l=Locacao.criar_reserva(self.dados(total_contratado=None),self.itens())
        self.assertEqual(l.total,Decimal('249.90'))

    def test_painel_operacional_reserva_entrega_e_recolhimento(self):
        from datetime import datetime
        from unittest.mock import patch
        from django.utils import timezone
        criar=fixtures.ReconciliacaoDisponibilidadeTests.locacao
        criar(self,65,entrega=date(2026,12,12),devolucao=date(2026,12,13))
        pendente=criar(self,2,status='reservada',entrega=date(2026,12,12),
            devolucao=date(2026,12,13),hora=time(16,50))
        criar(self,8,status='reservada',entrega=date(2026,12,13),devolucao=date(2026,12,14))
        def quadro():
            return Locacao.quadro_disponibilidade(date(2026,12,20),calcular_periodo=False)
        def conferir(alugados,entregar,comprometidos,fisico,livres):
            q=quadro()
            for chave,esperado in [('material_alugado',alugados),('entregar_hoje',entregar),
                    ('comprometido_hoje',comprometidos),('fisico_deposito',fisico),('livre_hoje',livres)]:
                self.assertEqual(q[chave]['jogos'],esperado,chave)
                self.assertEqual(q[chave]['mesas'],esperado,chave)
            self.assertEqual(q['reservas_amanha']['jogos'],8)
            self.assertEqual(q['recolher_hoje']['jogos'],0)
        conferir(65,2,67,10,8)
        with patch('django.utils.timezone.now',return_value=timezone.make_aware(datetime(2026,12,12,18))):
            conferir(65,2,67,10,8)
            pendente.refresh_from_db();self.assertEqual(pendente.status,'reservada')
        pendente.marcar_saiu_para_entrega();pendente.confirmar_entrega()
        conferir(67,0,67,8,8)
        self.assertEqual(quadro()['livre_hoje']['cadeiras'],35)
        pendente.registrar_devolucao({pendente.itens.get().pk:dict(devolvida_boa=2)})
        conferir(65,0,65,10,10)

    def test_telefones_formatados_e_antigos_preservam_armazenamento_e_whatsapp(self):
        from .views import _telefone_whatsapp_locacao
        for telefone, esperado in [('919 8514 0852','5591985140852'),
                ('91 3234 5678','559132345678'),('91985140852','5591985140852'),
                ('(91) 98514-0852','5591985140852'),('+55 91 98514-0852','5591985140852')]:
            locacao=Locacao.criar_reserva(self.dados(pessoa_avulsa_telefone=telefone),
                [dict(tipo='jogo',quantidade=1,preco_diaria=10)])
            locacao.refresh_from_db()
            self.assertEqual(locacao.pessoa_avulsa_telefone,telefone)
            self.assertEqual(_telefone_whatsapp_locacao(locacao),esperado)

    def test_periodo_e_reservas_exibidos_reutilizam_calculo(self):
        criar = fixtures.ReconciliacaoDisponibilidadeTests.locacao
        criar(self, 35, entrega=date(2026,12,12), devolucao=date(2026,12,13))
        reserva = criar(self, 8, status='reservada', entrega=date(2026,12,13),
            devolucao=date(2026,12,14), hora=time(8,30))
        quadro = Locacao.quadro_disponibilidade(date(2026,12,12),
            data_prevista_devolucao=date(2026,12,13), horario_entrega=time(12))
        self.assertEqual(quadro['fisico_deposito']['jogos'],40)
        self.assertEqual(quadro['potencial_data']['jogos'],32)
        self.assertEqual(quadro['recolher_hoje']['jogos'],0)
        self.assertEqual(quadro['reservas_amanha']['jogos'],8)
        self.assertEqual(quadro['reservas_amanha']['data'],'2026-12-13')
        periodo = quadro['disponibilidade_periodo']
        self.assertIn('T12:00', periodo['inicio'])
        self.assertIn('T23:59', periodo['fim'])
        self.assertEqual(periodo['reservas'][0]['id'],reserva.pk)
        self.assertEqual(periodo['reservas'][0]['jogos'],8)
        sem_conflito = Locacao.disponibilidade_periodo(date(2026,12,12),date(2026,12,13),
            horario_entrega=time(12),horario_previsto_devolucao=time(8))
        self.assertEqual(sem_conflito['reservas'],[])
        self.assertEqual(sem_conflito['disponivel_mesas'],40)

    def test_edicao_preserva_total_negociado_e_bloqueia_total_inferior_ao_pago(self):
        l=Locacao.criar_reserva(self.dados(),self.itens())
        self.assertEqual(_initial_itens_edicao(l)['modo_valor'],'total')
        l.atualizar_reserva(self.dados(),self.itens());l.refresh_from_db();self.assertEqual(l.total,250)
        l.registrar_pagamento(Decimal('250'),'dinheiro',responsavel='Fictício',criar_movimento_financeiro=False)
        with self.assertRaises(ValidationError):l.atualizar_reserva(self.dados(total_contratado=200),self.itens())
        l.refresh_from_db();self.assertEqual(l.total,250)

    def test_total_negociado_nao_elimina_protecao_disponibilidade(self):
        Locacao.criar_reserva(self.dados(),self.itens())
        with self.assertRaises(ValidationError):Locacao.criar_reserva(self.dados(),[dict(tipo='jogo',quantidade=50,preco_diaria=8)])
        self.assertEqual(Locacao.objects.count(),1)

    def test_mistos_multiplas_diarias_e_total_em_centavos(self):
        linhas=calcular_itens(self.itens()+[dict(tipo='mesa_avulsa',quantidade=2,preco_diaria=3)],2,'250,00')
        self.assertEqual(sum(i['valor_total'] for i in linhas),Decimal('250'))
        self.assertTrue(all(i['valor_total']==i['valor_total'].quantize(Decimal('.01')) for i in linhas))

    def test_formulario_valida_total_e_mantem_unitario(self):
        for valor in ['250,00','250.00','R$ 250,00']:
            f=ItensLocacaoReservaForm(dict(modo_valor='total',total_contratado=valor,jogos='30'))
            self.assertTrue(f.is_valid(),f.errors);self.assertEqual(f.total_negociado(),Decimal('250'))
        for valor in ['','0','-1','NaN','Infinity','250.001']:
            f=ItensLocacaoReservaForm(dict(modo_valor='total',total_contratado=valor,jogos='30'))
            self.assertFalse(f.is_valid())

    def test_post_autenticado_cria_reserva_com_total_negociado(self):
        user=get_user_model().objects.create_superuser('total-ficticio',password='teste');self.client.force_login(user)
        d=self.dados();d.update(faixa_preco=str(self.faixa.pk),horario_entrega='12:00',horario_evento='19:00',
            jogos='30',preco_jogo_diaria='8.33',modo_valor='total',total_contratado='250,00',sinal_valor='')
        r=self.client.post(reverse('locacoes:nova'),d)
        self.assertEqual(r.status_code,302,(r.context['locacao_form'].errors,r.context['itens_form'].errors) if r.context else r.content[:100])
        self.assertEqual(Locacao.objects.get().total,Decimal('250'))

    def test_quitacao_inicial_recibo_e_movimento_respeitam_250(self):
        from estoque.models import Funcionario
        user=get_user_model().objects.create_superuser('pagamento-total-ficticio',password='teste');self.client.force_login(user)
        operador=Funcionario.objects.create(nome='Operador fictício',ativo=True,pode_operar_caixa=True)
        d=self.dados();d.update(faixa_preco=str(self.faixa.pk),horario_entrega='12:00',horario_evento='19:00',
            jogos='30',preco_jogo_diaria='8.33',modo_valor='total',total_contratado='250,00',
            sinal_valor='250.00',sinal_forma_pagamento='dinheiro',sinal_responsavel=str(operador.pk))
        r=self.client.post(reverse('locacoes:nova'),d)
        self.assertEqual(r.status_code,302,(r.context['locacao_form'].errors,r.context['itens_form'].errors) if r.context else r.content[:100])
        l=Locacao.objects.get();p=l.pagamentos.get()
        self.assertEqual((l.total,l.total_pago,l.saldo_devedor),(Decimal('250'),Decimal('250'),Decimal('0')))
        self.assertEqual(p.valor,Decimal('250'));self.assertEqual(p.movimento_financeiro.valor,Decimal('250'))
        self.assertEqual(p.movimento_financeiro.tipo,'entrada')
        recibo=self.client.get(reverse('locacoes:recibo_pagamento',args=[p.pk]))
        self.assertEqual(recibo.status_code,200)
        self.assertContains(recibo,'250')


from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.conf import settings
from tempfile import TemporaryDirectory
from offline.browser_support import Chrome


class TotalContratadoBrowserTests(StaticLiveServerTestCase):
    setUp=fixtures.ReconciliacaoDisponibilidadeTests.setUp

    def test_total_direto_equivalente_e_retorno_ao_unitario_sem_gravacao_real(self):
        from estoque.models import Funcionario
        Funcionario.objects.create(nome='Operador fictício',ativo=True,pode_operar_caixa=True)
        user=get_user_model().objects.create_superuser('total-navegador-ficticio',password='teste');self.client.force_login(user)
        with TemporaryDirectory(prefix='locacao-total-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe',profile).start()
            try:
                tab=chrome.tab();tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('locacoes:nova')))
                tab.wait("document.readyState==='complete' && !!document.getElementById('id_total_contratado')")
                tab.evaluate("document.getElementById('id_tipo_pessoa').value='avulsa'")
                for numero, esperado in [('91985140852','919 8514 0852'),('9132345678','91 3234 5678'),
                        ('(91) 98514-0852','919 8514 0852'),('+55 91 98514-0852','+55 91 98514-0852')]:
                    tab.evaluate("document.getElementById('id_pessoa_avulsa_telefone').value=''")
                    tab.evaluate("document.getElementById('id_pessoa_avulsa_telefone').focus()")
                    tab.call('Input.insertText',dict(text=numero))
                    self.assertEqual(tab.evaluate("document.getElementById('id_pessoa_avulsa_telefone').value"),esperado)
                tab.evaluate("document.getElementById('id_pessoa_avulsa_telefone').value=''")
                for digito in '91985140852':
                    tab.call('Input.insertText',dict(text=digito))
                self.assertEqual(tab.evaluate("document.getElementById('id_pessoa_avulsa_telefone').value"),'919 8514 0852')
                tab.evaluate("document.getElementById('id_tipo_pessoa').value='cliente'")
                tab.call('Input.insertText',dict(text='9'))
                self.assertEqual(tab.evaluate("document.getElementById('id_pessoa_avulsa_telefone').value"),'919 8514 08529')
                tab.evaluate("""window.digitar=(id,v)=>{const c=document.getElementById(id);c.value=v;c.dispatchEvent(new Event('input',{bubbles:true}));};digitar('id_jogos','30');digitar('id_horario_entrega','12:00');""")
                tab.evaluate("digitar('id_total_contratado','250');document.getElementById('id_total_contratado').focus();document.getElementById('id_total_contratado').blur();")
                tab.wait("document.getElementById('precoEquivalenteLocacao').textContent.includes('8,333333')")
                self.assertEqual(tab.evaluate("document.getElementById('id_total_contratado').value"),'250,00')
                self.assertIn('250,00',tab.evaluate("document.getElementById('pagamentoTotal').textContent"))
                self.assertEqual(tab.evaluate("document.getElementById('id_preco_jogo_diaria').value"),'8.33')
                tab.evaluate("digitar('id_sinal_valor','100');document.getElementById('id_sinal_valor').focus();")
                for destino in ['id_sinal_forma_pagamento','id_sinal_observacao','id_sinal_responsavel',
                                'id_data_vencimento_saldo','salvar-reserva']:
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                    tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                    self.assertEqual(tab.evaluate('document.activeElement.id'),destino)
                tab.wait("document.getElementById('resumoPeriodoConsiderado').textContent.includes('12:00')")
                self.assertIn('23:59',tab.evaluate("document.getElementById('resumoPeriodoConsiderado').textContent"))
                tab.evaluate("digitar('id_sinal_valor','250');document.getElementById('id_sinal_observacao').focus();")
                for destino in ['id_sinal_responsavel','salvar-reserva']:
                    tab.call('Input.dispatchKeyEvent',dict(type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                    tab.call('Input.dispatchKeyEvent',dict(type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13))
                    self.assertEqual(tab.evaluate('document.activeElement.id'),destino)
                tab.evaluate("digitar('id_preco_jogo_diaria','9.00')")
                tab.wait("document.getElementById('id_total_contratado').value==='270,00'")
                self.assertEqual(tab.evaluate("document.getElementById('id_modo_valor').value"),'unitario')
                self.assertEqual(Locacao.objects.count(),0)
            finally:chrome.stop()

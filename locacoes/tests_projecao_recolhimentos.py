from datetime import date, datetime, time
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from . import tests_reconciliacao_disponibilidade as fixtures
from .models import Locacao, ConfiguracaoLocacao, TarefaOperacionalLocacao


class ProjecaoRecolhimentosTests(TestCase):
    locacao = fixtures.ReconciliacaoDisponibilidadeTests.locacao

    def setUp(self):
        fixtures.ReconciliacaoDisponibilidadeTests.setUp(self)
        relogio=patch('django.utils.timezone.now',return_value=timezone.make_aware(datetime(2026,12,13,5,2)))
        relogio.start();self.addCleanup(relogio.stop)

    def cenario(self):
        a=self.locacao(20,entrega=date(2026,12,12),devolucao=date(2026,12,13),retorno=time(10))
        b=self.locacao(47,entrega=date(2026,12,12),devolucao=date(2026,12,13))
        self.locacao(8,status='reservada',entrega=date(2026,12,13),devolucao=date(2026,12,14),hora=time(8,30))
        return a,b

    def dados(self,dia=13,hora=12):
        return dict(tipo_pessoa='avulsa',pessoa_avulsa_nome='Teste isolado',endereco_entrega='Teste',
            data_entrega=date(2026,12,dia),horario_entrega=time(hora),data_evento=date(2026,12,dia),horario_evento=time(19),
            data_prevista_devolucao=date(2026,12,dia+1),faixa_preco=self.faixa)

    def reservar(self,jogos=60,dia=13,hora=12):
        return Locacao.criar_reserva(self.dados(dia,hora),[dict(tipo='jogo',quantidade=jogos,preco_diaria=10)])

    def disponivel(self,hora=12,dia=13):
        return Locacao.disponibilidade_periodo(date(2026,12,dia),date(2026,12,dia+1),horario_entrega=time(hora))

    def test_cenario_real_separa_fisico_imediato_e_projecao_sem_dupla_contagem(self):
        self.cenario()
        q=Locacao.quadro_disponibilidade(date(2026,12,13),data_prevista_devolucao=date(2026,12,14),horario_entrega=time(12))
        self.assertEqual(q['fisico_deposito'],dict(jogos=8,mesas=8,cadeiras=35))
        self.assertEqual(q['livre_hoje'],dict(jogos=0,mesas=0,cadeiras=3))
        self.assertEqual(q['previsto_recolher'],dict(jogos=67,mesas=67,cadeiras=268))
        self.assertEqual((self.disponivel()['disponivel_mesas'],self.disponivel()['disponivel_cadeiras']),(67,271))
        self.assertEqual(self.disponivel(hora=9)['disponivel_mesas'],47)
        self.reservar(67)
        with self.assertRaises(ValidationError):self.reservar(1)

    def test_reserva_futura_edicao_e_cancelamento(self):
        self.cenario();r=self.reservar(67,dia=15)
        r.atualizar_reserva(self.dados(15),[dict(tipo='jogo',quantidade=70,preco_diaria=10)])
        self.assertEqual(self.disponivel(dia=15)['disponivel_mesas'],5)
        r.cancelar('Cancelamento fictício','Teste')
        self.assertEqual(self.disponivel(dia=15)['disponivel_mesas'],75)

    def test_atraso_e_horario_vencido_geram_alerta_sem_bloquear_projecao(self):
        self.cenario()
        with patch('django.utils.timezone.now',return_value=timezone.make_aware(datetime(2026,12,14,5))):
            self.assertEqual(self.disponivel(dia=15)['disponivel_mesas'],75)
            self.assertEqual(len(Locacao.bloqueios_recolhimento()),2)
        with patch('django.utils.timezone.now',return_value=timezone.make_aware(datetime(2026,12,13,11))):
            self.assertEqual(self.disponivel()['disponivel_mesas'],67)

    def test_encerramento_admin_permanece_no_alerta_sem_travar_cadastro(self):
        _,b=self.cenario()
        TarefaOperacionalLocacao.objects.create(locacao=b,tipo='recolhimento',data_agendada=date(2026,12,13),
            status='resolvida_admin',motivo_resolucao='Registro fictício')
        self.assertEqual(self.disponivel()['disponivel_mesas'],67)
        self.assertEqual(len(Locacao.bloqueios_recolhimento()),1)

    def test_devolucao_parcial_avaria_e_transferencia_direta_preservam_fluxo(self):
        a,b=self.cenario();r=self.reservar(60)
        b.registrar_devolucao({b.itens.get().pk:dict(devolvida_boa=10,quebrada=2)})
        q=Locacao.quadro_disponibilidade(date(2026,12,13),calcular_periodo=False)
        self.assertEqual(q['fisico_deposito']['mesas'],18)
        self.assertEqual(self.disponivel()['disponivel_mesas'],5)  # 73 - 8 - 60
        # A equipe pode repassar o material diretamente; não exigir descarga
        # nem confirmação de recolhimento anterior à confirmação de entrega.
        r.marcar_saiu_para_entrega();r.confirmar_entrega()
        a.registrar_devolucao({a.itens.get().pk:dict(devolvida_boa=20)})
        b.registrar_devolucao({b.itens.get().pk:dict(devolvida_boa=35)})
        q=Locacao.quadro_disponibilidade(date(2026,12,13),calcular_periodo=False)
        self.assertEqual(q['fisico_deposito']['mesas'],13)

    def test_reserva_futura_nao_desconta_datas_anteriores_compativeis(self):
        self.reservar(75,dia=15)
        self.assertEqual(self.disponivel(dia=13)['disponivel_mesas'],75)
        anterior=self.reservar(75,dia=13)
        self.assertEqual(anterior.itens.get().quantidade,75)


class ConcorrenciaProjecaoTests(TransactionTestCase):
    setUp=ProjecaoRecolhimentosTests.setUp
    locacao=ProjecaoRecolhimentosTests.locacao
    cenario=ProjecaoRecolhimentosTests.cenario
    dados=ProjecaoRecolhimentosTests.dados
    reservar=ProjecaoRecolhimentosTests.reservar

    def simultaneas(self,operacao):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        barreira=Barrier(2)
        def executar(indice):
            connections.close_all()
            try:
                barreira.wait(timeout=10)
                operacao(indice)
                return True
            except ValidationError:return False
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados=list(pool.map(executar,[0,1]))
        self.assertEqual(sorted(resultados),[False,True])

    def test_reservas_projetadas_concorrentes_preservam_capacidade(self):
        self.cenario();self.simultaneas(lambda _:self.reservar(60))

from datetime import date, time, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import TestCase
from .models import (ConfiguracaoLocacao, FaixaPrecoLocacao, Locacao, ItemLocacao,
    TarefaOperacionalLocacao, MovimentoEstoqueLocacao, ConferenciaRecolhimentoLocacao)


class ReconciliacaoDisponibilidadeTests(TestCase):
    def setUp(self):
        self.relogio = patch('django.utils.timezone.now', return_value=timezone.make_aware(datetime(2026,12,12,10,29)))
        self.relogio.start(); self.addCleanup(self.relogio.stop)
        self.config = ConfiguracaoLocacao.obter()
        ConfiguracaoLocacao.objects.filter(pk=self.config.pk).update(total_mesas=75, total_cadeiras=303)
        self.config.refresh_from_db()
        self.faixa, _ = FaixaPrecoLocacao.objects.get_or_create(codigo='centro_perto', defaults=dict(nome='Teste', preco_jogo_diaria=10))

    def locacao(self, jogos=5, status='entregue', entrega=date(2026, 10, 24), devolucao=date(2026, 10, 25), hora=time(12), retorno=None):
        l = Locacao.objects.create(tipo_pessoa='avulsa', pessoa_avulsa_nome='Cliente fictício',
            endereco_entrega='Teste', data_entrega=entrega, horario_entrega=hora,
            data_evento=entrega, horario_evento=time(19), data_prevista_devolucao=devolucao,
            horario_previsto_devolucao=retorno, faixa_preco=self.faixa,
            faixa_preco_nome_snapshot='Teste', status=status, total=50, total_pago=20, saldo_devedor=30)
        ItemLocacao.objects.create(locacao=l, tipo='jogo', quantidade=jogos, preco_diaria_snapshot=10, diarias=1, valor_total=jogos*10)
        return l

    def test_devolucao_existente_preserva_encerramento_administrativo_financeiro_e_patrimonio(self):
        l = self.locacao()
        t = TarefaOperacionalLocacao.objects.create(locacao=l, tipo='recolhimento',
            data_agendada=l.data_prevista_devolucao, status='resolvida_admin', motivo_resolucao='Recolhimento já realizado')
        antes = list(l.tarefas_operacionais.values())
        l.registrar_devolucao({l.itens.get().pk: {'devolvida_boa': 5}},
            responsavel='Administrador (confirmação atual)', observacao='Confirmação atual; horário histórico não informado.')
        l.refresh_from_db();self.config.refresh_from_db()
        self.assertEqual(l.status, 'devolvida')
        self.assertEqual(l.itens.get().devolvida_boa, 5)
        self.assertEqual(list(l.tarefas_operacionais.values()), antes)
        self.assertEqual((l.total,l.total_pago,l.saldo_devedor),(Decimal('50'),Decimal('20'),Decimal('30')))
        self.assertEqual((self.config.total_mesas,self.config.total_cadeiras),(75,303))
        self.assertFalse(MovimentoEstoqueLocacao.objects.exists())
        self.assertIn('horário histórico não informado',l.eventos.get(tipo='devolucao').descricao)

    def tarefa_admin(self,l):
        return TarefaOperacionalLocacao.objects.create(locacao=l, tipo='recolhimento',
            data_agendada=l.data_prevista_devolucao, status='resolvida_admin', motivo_resolucao='Recolhimento já realizado')

    def quadro(self, inicio=date(2026,12,12), hora=time(12), fim=date(2026,12,13)):
        return Locacao.quadro_disponibilidade(inicio, data_prevista_devolucao=fim, horario_entrega=hora)

    def test_cenario_ariele_sem_criar_reserva_antes_e_depois_da_regularizacao(self):
        antigas=[self.locacao(5),self.locacao(13)]
        for l in antigas:self.tarefa_admin(l)
        self.locacao(20,entrega=date(2026,12,12),devolucao=date(2026,12,13),retorno=time(10))
        self.locacao(15,entrega=date(2026,12,12),devolucao=date(2026,12,13))
        self.locacao(8,status='reservada',entrega=date(2026,12,13),devolucao=date(2026,12,14),hora=time(8,30))
        q=self.quadro()
        self.assertEqual(q['patrimonio_total'],dict(jogos=75,mesas=75,cadeiras=303))
        self.assertEqual(q['material_alugado'],dict(jogos=53,mesas=53,cadeiras=212))
        self.assertEqual(q['fisico_deposito'],dict(jogos=22,mesas=22,cadeiras=91))
        self.assertEqual(q['potencial_data'],dict(jogos=40,mesas=40,cadeiras=163))
        self.assertEqual(q['bloqueado_recolhimento'],dict(jogos=18,mesas=18,cadeiras=72))
        self.assertEqual(q['previsto_recolher']['jogos'],18)
        for l in antigas:l.registrar_devolucao({l.itens.get().pk:dict(devolvida_boa=l.itens.get().quantidade)},observacao='Confirmação atual')
        q=self.quadro()
        self.assertEqual(q['material_alugado'],dict(jogos=35,mesas=35,cadeiras=140))
        self.assertEqual(q['fisico_deposito'],dict(jogos=40,mesas=40,cadeiras=163))
        self.assertEqual(q['potencial_data'],dict(jogos=40,mesas=40,cadeiras=163))
        self.assertEqual(q['bloqueios'],[])
        Locacao.validar_disponibilidade(date(2026,12,12),date(2026,12,13),[dict(tipo='jogo',quantidade=30)],horario_entrega=time(12))
        self.assertEqual(Locacao.objects.count(),5)

    def test_retorno_futuro_horario_e_fim_do_dia_preservados(self):
        l=self.locacao(5,entrega=date(2026,12,11),devolucao=date(2026,12,12),retorno=time(11))
        q=self.quadro()
        self.assertEqual(q['fisico_deposito']['mesas'],70)
        self.assertEqual(q['potencial_data']['mesas'],75)
        self.assertEqual(q['previsto_recolher']['mesas'],5)
        Locacao.objects.filter(pk=l.pk).update(horario_previsto_devolucao=None)
        self.assertEqual(self.quadro()['potencial_data']['mesas'],75)
        self.assertEqual(self.quadro()['previsto_recolher']['mesas'],5)

    def test_atraso_nao_vira_previsao_nem_desaparece(self):
        l=self.locacao(); self.tarefa_admin(l)
        self.assertEqual(self.quadro()['bloqueios'][0]['id'],l.pk)
        self.assertEqual(self.quadro()['previsto_recolher']['mesas'],5)
        with patch('django.utils.timezone.now',return_value=timezone.make_aware(datetime(2027,1,1,10))):
            self.assertEqual(self.quadro(date(2027,1,1),fim=date(2027,1,2))['bloqueios'][0]['id'],l.pk)

    def dados_conferencia(self,mesas=5,cadeiras=20):
        return dict(boa_mesas=mesas,boa_cadeiras=cadeiras,quebrada_mesas=0,quebrada_cadeiras=0,pessoa_local_nome='Administrador fictício',
            pessoa_local_relacao='cliente',responsavel='Operador autenticado',observacao='Confirmação atual')

    def test_conferencia_atual_reutilizada_preserva_tarefa_admin_e_impede_repeticao(self):
        l=self.locacao();t=self.tarefa_admin(l);antes=list(l.tarefas_operacionais.values())
        with self.assertRaises(ValidationError):ConferenciaRecolhimentoLocacao.registrar(t,self.dados_conferencia())
        c=ConferenciaRecolhimentoLocacao.registrar(t,self.dados_conferencia(),regularizacao_administrativa=True)
        l.refresh_from_db();self.assertEqual(l.status,'devolvida')
        self.assertEqual(list(l.tarefas_operacionais.values()),antes)
        self.assertIn('horário histórico',l.eventos.get(tipo='checklist_recolhimento_completo').descricao)
        with self.assertRaises(ValidationError):ConferenciaRecolhimentoLocacao.registrar(t,self.dados_conferencia(),regularizacao_administrativa=True)
        self.assertEqual(l.conferencias_recolhimento.count(),1)
        self.assertFalse(MovimentoEstoqueLocacao.objects.exists())

    def test_conferencia_parcial_libera_so_quantidade_confirmada_e_preserva_alerta(self):
        l=self.locacao();t=self.tarefa_admin(l)
        dados=self.dados_conferencia(2,8);dados.update(justificativa_parcial='Falta conferir',previsao_conclusao=timezone.now()+timedelta(hours=2))
        ConferenciaRecolhimentoLocacao.registrar(t,dados,regularizacao_administrativa=True)
        l.refresh_from_db();self.assertEqual(l.status,'pendente_devolucao')
        self.assertEqual(self.quadro()['bloqueado_recolhimento']['mesas'],3)
        self.assertEqual(self.quadro()['fisico_deposito']['mesas'],72)

    def test_regularizacao_excessiva_rollback(self):
        l=self.locacao();t=self.tarefa_admin(l)
        with self.assertRaises(ValidationError):ConferenciaRecolhimentoLocacao.registrar(t,self.dados_conferencia(6,20),regularizacao_administrativa=True)
        self.assertFalse(l.conferencias_recolhimento.exists())
        self.assertEqual(self.quadro()['bloqueado_recolhimento']['mesas'],5)

    def test_alertas_nova_e_consulta_e_acesso_autorizado_a_regularizacao(self):
        l=self.locacao();t=self.tarefa_admin(l)
        user=get_user_model().objects.create_superuser('admin-ficticio',password='teste');self.client.force_login(user)
        pagina=self.client.get(reverse('locacoes:lista'))
        self.assertContains(pagina,'Recolhimentos a conferir')
        self.assertContains(pagina,reverse('locacoes:registrar_devolucao',args=[l.pk]))
        url=reverse('locacoes:conferencia_recolhimento',args=[t.pk])+'?regularizar=1'
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(l.conferencias_recolhimento.count(),0)
        self.client.logout();self.assertIn(self.client.get(url).status_code,(302,401,403))

    def test_consultas_agrupadas_nao_crescem_por_locacao_bloqueada(self):
        from .views import _avaliar_disponibilidade_dinamica
        l=self.locacao(1);self.tarefa_admin(l)
        def consultar():return _avaliar_disponibilidade_dinamica(date(2026,12,12),date(2026,12,13),jogos=1,horario_entrega=time(12))
        with CaptureQueriesContext(connection) as uma:consultar()
        for _ in range(15):
            l=self.locacao(1);self.tarefa_admin(l)
        with CaptureQueriesContext(connection) as varias:
            resultado=consultar();self.assertEqual(len(resultado['quadro']['bloqueios']),16)
        self.assertEqual(len(uma),len(varias))
        print('Disponibilidade agrupada: uma locação=',len(uma),'consultas; dezesseis=',len(varias))

    def test_post_autenticado_regulariza_no_checklist_atual_e_reenvio_nao_duplica(self):
        from estoque.models import Funcionario
        l=self.locacao();t=self.tarefa_admin(l);antes=list(l.tarefas_operacionais.values())
        user=get_user_model().objects.create_superuser('confirmador-ficticio',password='teste');self.client.force_login(user)
        funcionario=Funcionario.objects.create(nome='Conferente fictício',ativo=True)
        url=reverse('locacoes:conferencia_recolhimento',args=[t.pk])+'?regularizar=1'
        pagina=self.client.get(url)
        dados=dict(self.dados_conferencia(),funcionario=funcionario.pk,interface_simplificada='1',confirmacao_token=pagina.context['confirmacao_token'])
        resposta=self.client.post(url,dados)
        self.assertEqual(resposta.status_code,302,resposta.context['form'].errors if resposta.context else resposta.content[:200])
        l.refresh_from_db();self.assertEqual(l.status,'devolvida')
        self.assertEqual(list(l.tarefas_operacionais.values()),antes)
        conferencia=l.conferencias_recolhimento.get()
        self.assertEqual(conferencia.pessoa_local_nome,'confirmador-ficticio')
        self.assertIn('Data/hora histórica do recolhimento não informada',conferencia.observacao)
        self.client.post(url,dados)
        self.assertEqual(l.conferencias_recolhimento.count(),1)

    def test_parametro_regularizar_nao_concede_permissao_ou_dispensa_csrf(self):
        from django.test import Client
        l=self.locacao();t=self.tarefa_admin(l)
        url=reverse('locacoes:conferencia_recolhimento',args=[t.pk])+'?regularizar=1'
        usuario=get_user_model().objects.create_user('sem-permissao',password='teste');self.client.force_login(usuario)
        self.assertEqual(self.client.post(url,{}).status_code,403)
        admin=get_user_model().objects.create_superuser('csrf-ficticio',password='teste')
        cliente=Client(enforce_csrf_checks=True);cliente.force_login(admin)
        self.assertEqual(cliente.post(url,{}).status_code,403)
        self.assertFalse(l.conferencias_recolhimento.exists())

    def test_saldo_fisico_independe_das_datas_ausentes_ou_invalidas(self):
        from .views import _avaliar_disponibilidade_dinamica
        self.locacao(5)
        for inicio,fim,hora in [(None,None,None),(date(2026,12,12),None,None),
                (date(2026,12,13),date(2026,12,12),None),(date(2026,12,12),date(2026,12,13),'invalido')]:
            r=_avaliar_disponibilidade_dinamica(inicio,fim,horario_entrega=hora)
            self.assertEqual(r['status'],'incompleto')
            self.assertEqual(r['quadro']['fisico_deposito'],dict(jogos=70,mesas=70,cadeiras=283))
            self.assertIsNone(r['quadro']['potencial_data'])

    def test_patrimonio_consulta_e_periodo_padrao_removivel(self):
        self.client.force_login(get_user_model().objects.create_superuser('periodo-teste', password='teste'))
        ConfiguracaoLocacao.objects.filter(pk=self.config.pk).update(total_mesas=63)
        self.assertContains(self.client.get(reverse('locacoes:nova')), 'id="diaPatrimonio">63</b>')
        for dia in (date(2026,11,30), date(2026,12,1), date(2026,12,12), date(2026,12,24)):
            self.locacao(status='reservada', entrega=dia, devolucao=dia+timedelta(days=1))
        url = reverse('locacoes:lista')
        pagina = self.client.get(url).context
        self.assertEqual((pagina['data_inicio'], pagina['data_fim']), ('2026-12-01', '2026-12-12'))
        self.assertEqual([l.data_entrega.day for l in pagina['locacoes']], [12, 1])
        self.assertIn('data_inicio=2026-12-01', pagina['abas'][1]['url'])
        self.assertIn('data_fim=2026-12-12', pagina['abas'][1]['url'])
        personalizada = self.client.get(url, dict(cliente="Teste", financeiro="com_saldo", status="reservada",
            situacao="pendentes", data_inicio="2026-12-24", data_fim="2026-12-24")).context
        limpa = self.client.get(url + personalizada['url_limpar']).context
        self.assertEqual((limpa['data_inicio'], limpa['data_fim'], len(limpa['locacoes'])), ('2026-12-01', '2026-12-12', 2))
        self.assertTrue(limpa['todas_entregas'])
        self.assertFalse(any(limpa[k] for k in ('cliente_filtro', 'status_filtro', 'financeiro_filtro')))
        self.assertFalse(self.client.get(url + pagina['abas'][1]['url']).context['totais_entregas'])

    def test_totais_entregas_incluem_todas_paginas_e_avulsos(self):
        self.client.force_login(get_user_model().objects.create_superuser('totais-teste', password='teste'))
        dia = date(2026,12,24)
        for _ in range(26):
            reserva = self.locacao(2, status='reservada', entrega=dia, devolucao=dia+timedelta(days=1))
        for tipo, qtd in [('mesa_avulsa', 2), ('cadeira_avulsa', 8)]:
            ItemLocacao.objects.create(locacao=reserva, tipo=tipo, quantidade=qtd,
                preco_diaria_snapshot=1, diarias=1, valor_total=qtd)
        self.locacao(3, status='reservada', entrega=dia+timedelta(days=1), devolucao=dia+timedelta(days=2))
        self.locacao(9, status='cancelada', entrega=dia, devolucao=dia+timedelta(days=1))
        url = reverse('locacoes:lista')
        pagina = self.client.get(url, dict(data_inicio='2026-12-24', data_fim='2026-12-25')).context
        totais = [dict(data=dia, locacoes=26, jogos=52, mesas=54, cadeiras=216, disponiveis=21),
                  dict(data=dia+timedelta(days=1), locacoes=1, jogos=3, mesas=3, cadeiras=12, disponiveis=72)]
        self.assertEqual(pagina['totais_entregas'], totais)
        segunda = self.client.get(url + pagina['url_proxima']).context
        self.assertEqual(segunda['totais_entregas'], totais)
        self.assertEqual((segunda['data_inicio'], segunda['data_fim']), ('2026-12-24','2026-12-25'))

    def test_disponibilidade_independe_dos_filtros_e_consultas_nao_crescem_por_dia(self):
        from .consulta import disponibilidade_por_dia
        self.client.force_login(get_user_model().objects.create_superuser('saldo-teste', password='teste'))
        dia = date(2026,12,24)
        reserva = self.locacao(10, status='reservada', entrega=dia, devolucao=dia+timedelta(days=1))
        Locacao.objects.filter(pk=reserva.pk).update(pessoa_avulsa_nome='Selecionado')
        self.locacao(30, status='reservada', entrega=dia, devolucao=dia+timedelta(days=1))
        self.locacao(8, entrega=dia-timedelta(days=1), devolucao=dia+timedelta(days=1))
        pagina = self.client.get(reverse('locacoes:lista'), dict(data_inicio=dia, data_fim=dia,
            status='reservada', cliente='Selecionado', financeiro='com_saldo')).context
        self.assertEqual(pagina['totais_entregas'], [
            dict(data=dia, locacoes=1, jogos=10, mesas=10, cadeiras=40, disponiveis=27)])
        with CaptureQueriesContext(connection) as uma:
            unico = disponibilidade_por_dia([dia])
        with CaptureQueriesContext(connection) as varias:
            saldos = disponibilidade_por_dia([dia+timedelta(days=i) for i in range(10)])
        self.assertEqual(len(uma), len(varias))
        self.assertEqual(saldos[dia], unico[dia])
        self.assertEqual(saldos[dia+timedelta(days=1)]['disponiveis'], 75)

    def test_nova_entrega_saldo_no_html_antes_do_javascript(self):
        self.locacao(20)
        user=get_user_model().objects.create_superuser('abertura-ficticia',password='teste');self.client.force_login(user)
        r=self.client.get(reverse('locacoes:nova'))
        self.assertContains(r,'id="resumoFisicoMesas">55</strong>')
        self.assertContains(r,'id="resumoFisicoCadeiras">223</strong>')
        self.assertEqual(r.context['quadro_inicial']['fisico_deposito']['jogos'],55)

    def test_deposito_realmente_sem_mesas_mostra_zero_e_nao_valor_desconhecido(self):
        self.locacao(75)
        user=get_user_model().objects.create_superuser('deposito-vazio-ficticio',password='teste');self.client.force_login(user)
        r=self.client.get(reverse('locacoes:nova'))
        self.assertContains(r,'id="resumoFisicoMesas">0</strong>')
        self.assertContains(r,'id="resumoFisicoCadeiras">3</strong>')


from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.conf import settings
from tempfile import TemporaryDirectory
from offline.browser_support import Chrome
from django.test import TransactionTestCase
from django.db import close_old_connections
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


class ReservasSimultaneasProtegidasTests(TransactionTestCase):
    setUp=ReconciliacaoDisponibilidadeTests.setUp

    def test_duas_reservas_simultaneas_nao_excedem_patrimonio(self):
        barreira=Barrier(2)
        def reservar():
            close_old_connections()
            try:
                dados=dict(tipo_pessoa='avulsa',pessoa_avulsa_nome='Concorrência fictícia',endereco_entrega='Teste',
                    data_entrega=date(2026,12,12),horario_entrega=time(12),data_evento=date(2026,12,12),
                    horario_evento=time(19),data_prevista_devolucao=date(2026,12,13),faixa_preco=self.faixa)
                barreira.wait(timeout=15)
                try:
                    Locacao.criar_reserva(dados,[dict(tipo='jogo',quantidade=50,preco_diaria='10')])
                    return 'gravada'
                except ValidationError:return 'bloqueada'
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:resultados=list(pool.map(lambda _:reservar(),range(2)))
        self.assertCountEqual(resultados,['gravada','bloqueada'])
        self.assertEqual(Locacao.objects.count(),1)


class DisponibilidadeReconciliadaBrowserTests(StaticLiveServerTestCase):
    setUp=ReconciliacaoDisponibilidadeTests.setUp
    locacao=ReconciliacaoDisponibilidadeTests.locacao
    tarefa_admin=ReconciliacaoDisponibilidadeTests.tarefa_admin

    def test_consulta_dia_independente_e_filtros_com_resposta_atrasada(self):
        dia = date(2026, 12, 24)
        # Os 40 jogos recolhidos às 10h podem sair de novo nesse horário.
        self.locacao(40, entrega=dia-timedelta(days=1), devolucao=dia, retorno=time(10))
        self.locacao(15, status='cancelada', entrega=dia, devolucao=date(2026, 12, 25))
        reservas = [
            self.locacao(q, status='reservada', entrega=dia, devolucao=date(2026, 12, 25), hora=time(h))
            for q, h in [(10, 10), (9, 15), (4, 16), (25, 23)]
        ]
        self.locacao(15, status='reservada', entrega=date(2026, 12, 27), devolucao=date(2026, 12, 28))
        self.client.force_login(get_user_model().objects.create_superuser('consulta-dia-teste', password='teste'))
        with TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            chrome = Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe', perfil).start()
            try:
                tab = chrome.tab()
                tab.call('Network.setCookie', dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value, url=self.live_server_url))
                tab.call('Page.navigate', dict(url=self.live_server_url + reverse('locacoes:nova')))
                tab.wait("document.readyState==='complete' && !!document.getElementById('consultaDia')")
                tab.wait("performance.getEntriesByType('resource').some(r=>r.name.includes(document.querySelector('form[data-resumo-url]').dataset.resumoUrl+'?'))")
                tab.evaluate("""window.dadosAntes = new URLSearchParams(new FormData(document.querySelector('form[data-disponibilidade-url]'))).toString();
                    consultaDia.value='2026-12-24'; consultaDia.dispatchEvent(new Event('input',{bubbles:true}));""")
                tab.wait("diaAlugados.textContent==='48' && diaDisponiveis.textContent==='27'")
                self.assertEqual(tab.evaluate("diaPatrimonio.textContent"), '75')
                self.assertTrue(tab.evaluate("dadosAntes===new URLSearchParams(new FormData(document.querySelector('form[data-disponibilidade-url]'))).toString()"))
                self.assertEqual(tab.evaluate("document.querySelectorAll('.top-nav a').length"), 4)
                for largura in (1366, 390, 320):
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=largura, height=900, deviceScaleFactor=1, mobile=largura<700))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    if largura == 1366:
                        self.assertTrue(tab.evaluate("Math.abs(consultaDia.getBoundingClientRect().top-diaAlugados.getBoundingClientRect().top)<12"))
                tab.call('Page.navigate', dict(url=self.live_server_url + reverse('locacoes:lista') + '?status=reservada'))
                tab.wait("document.readyState==='complete' && !!document.getElementById('filtros-locacoes')")
                tab.evaluate("""window.filtros=document.getElementById('filtros-locacoes');
                    const original=window.fetch;
                    window.fetch=async (url,params)=>{
                      if(!String(url).includes('data_fim=&') && !String(url).endsWith('data_fim=')) return original(url,params);
                      const resposta=await original(url);
                      await new Promise(r=>window.liberarInicio=r);
                      return resposta;
                    };
                    window.preencher=c=>{c.value='2026-12-24'; c.dispatchEvent(new Event('change',{bubbles:true}));};
                    preencher(filtros.elements.data_inicio);""")
                tab.wait("!!window.liberarInicio")
                tab.evaluate("preencher(filtros.elements.data_fim)")
                tab.wait("location.search.includes('data_fim=2026-12-24')")
                tab.evaluate("liberarInicio(); new Promise(r=>setTimeout(r,100))")
                self.assertEqual(tab.evaluate("[filtros.elements.data_inicio.value,filtros.elements.data_fim.value,filtros.elements.status.value]"),
                                 ['2026-12-24', '2026-12-24', 'reservada'])
                self.assertEqual(tab.evaluate("document.querySelector('.filtros-ativos').textContent.split('2026-12-24').length"), 3)
                self.assertCountEqual(tab.evaluate("""Array.from(document.querySelectorAll('#resultado-consulta tbody tr td:first-child a'),a=>a.textContent)"""),
                                      [f'#{r.pk}' for r in reservas])
                self.assertEqual(tab.evaluate("document.querySelector('.totais-entregas').textContent.trim().split(/\\s+/).join(' ')"),
                                 '24/12/2026 — 4 locações 48 jogos 48 mesas 192 cadeiras Disponíveis: 27 jogos')
                for largura in (320, 1366):
                    tab.call('Emulation.setDeviceMetricsOverride', dict(width=largura, height=900, deviceScaleFactor=1, mobile=largura<700))
                    self.assertTrue(tab.evaluate("document.querySelector('.totais-entregas').getBoundingClientRect().right<=innerWidth+1"))
                for seletor in ('#estado-filtros a', '#limpar-filtros-locacoes'):
                    tab.evaluate(f"document.querySelector('{seletor}').click(); true")
                    tab.wait("location.search==='?aba=entregas' && document.getElementById('data-fim-locacoes')?.value==='2026-12-12'")
                    self.assertEqual(tab.evaluate("document.getElementById('data-inicio-locacoes').value"), '2026-12-01')
                    if seletor == '#estado-filtros a':
                        tab.evaluate("""const form=document.getElementById('filtros-locacoes');
                            form.elements.data_inicio.value=form.elements.data_fim.value='2026-12-24';
                            form.elements.data_fim.dispatchEvent(new Event('change',{bubbles:true}));""")
                        tab.wait("location.search.includes('data_fim=2026-12-24')")
            finally:
                chrome.stop()

    def test_abertura_sem_datas_e_alerta_imediato_abaixo_dos_jogos(self):
        self.locacao(20,entrega=date(2026,12,12),devolucao=date(2026,12,13),retorno=time(10))
        self.locacao(8,status='reservada',entrega=date(2026,12,13),devolucao=date(2026,12,14),hora=time(8,30))
        user=get_user_model().objects.create_superuser('aviso-ficticio',password='teste');self.client.force_login(user)
        with TemporaryDirectory(prefix='locacoes-aviso-imediato-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe',profile).start()
            try:
                tab=chrome.tab();tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('locacoes:nova')))
                tab.wait("document.readyState==='complete' && document.getElementById('resumoFisicoMesas')?.textContent==='55'")
                self.assertEqual(tab.evaluate("document.getElementById('resumoPatrimonioMesas').textContent"),'75')
                self.assertEqual(tab.evaluate("document.getElementById('resumoPatrimonioCadeiras').textContent"),'303')
                self.assertEqual(tab.evaluate("document.getElementById('resumoAlugadoMesas').textContent"),'20')
                self.assertEqual(tab.evaluate("document.getElementById('resumoAlugadoCadeiras').textContent"),'80')
                self.assertEqual(tab.evaluate("Array.from(document.querySelectorAll('.disponibilidade-topo-linha > span')).map(e=>e.textContent)"),
                    ['Patrimônio total','Atualmente alugados','Fisicamente no depósito',
                     'A recolher hoje','A entregar hoje','Disponibilidade prevista hoje'])
                for identificador in ['linhaEntregarHoje','linhaRecolherHoje']:
                    self.assertEqual(tab.evaluate("getComputedStyle(document.getElementById('"+identificador+"')).display"),'none')
                self.assertFalse(tab.evaluate("!!document.getElementById('linhaReservasAmanha')"))
                self.assertFalse(tab.evaluate("!!document.getElementById('resumoEstoqueMesas')"))
                self.assertTrue(tab.evaluate("parseFloat(getComputedStyle(document.getElementById('resumoPrevistaHojeMesas')).fontSize)>parseFloat(getComputedStyle(document.getElementById('resumoAlugadoMesas')).fontSize)"))
                for classe,cor in [('patrimonio','rgb(30, 58, 95)'),('alugado','rgb(194, 65, 12)'),('estoque','rgb(22, 101, 52)'),('recolher','rgb(194, 65, 12)'),('entregar','rgb(194, 65, 12)')]:
                    self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.disponibilidade-topo-linha."+classe+" strong')).color"),cor)
                tab.evaluate("""window.campoTeste=(id,v)=>{const c=document.getElementById(id);c.value=v;c.dispatchEvent(new Event('input',{bubbles:true}));};campoTeste('id_data_entrega','');campoTeste('id_data_prevista_devolucao','');""")
                tab.wait("document.getElementById('resumoPrevistaHojeMesas').textContent==='55'")
                self.assertEqual(tab.evaluate("document.getElementById('resumoFisicoMesas').textContent"),'55')
                tab.evaluate("campoTeste('id_data_entrega','2026-12-12');campoTeste('id_data_prevista_devolucao','2026-12-13');campoTeste('id_horario_entrega','12:00');")
                tab.wait("document.getElementById('resumoPeriodoConsiderado').textContent.includes('12:00')")
                self.assertTrue(tab.evaluate("campoTeste('id_jogos','56'); !document.getElementById('avisoQuantidadeJogos').hidden"))
                self.assertIn('55 jogos',tab.evaluate("document.getElementById('avisoQuantidadeJogos').textContent"))
                self.assertTrue(tab.evaluate("document.getElementById('avisoMaterialItens').hidden"))
                self.assertEqual(tab.evaluate("document.querySelectorAll('.disponibilidade-topo-linha').length"),6)
                self.assertFalse(tab.evaluate("document.querySelector('.disponibilidade-topo').contains(document.getElementById('resumoPeriodoConsiderado'))"))
                self.assertTrue(tab.evaluate("document.getElementById('avisoQuantidadeJogos').parentElement===document.getElementById('id_jogos').parentElement"))
                self.assertTrue(tab.evaluate("campoTeste('id_jogos','55'); document.getElementById('avisoQuantidadeJogos').hidden"))
                self.assertTrue(tab.evaluate("campoTeste('id_mesas_avulsas','1'); !document.getElementById('avisoQuantidadeJogos').hidden"))
                for largura in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                self.assertEqual(Locacao.objects.count(),2)
            finally:chrome.stop()

    def test_painel_responsivo_recalcula_sem_gravar_reserva(self):
        antigas=[self.locacao(5),self.locacao(13)]
        for l in antigas:self.tarefa_admin(l)
        self.locacao(20,entrega=date(2026,12,12),devolucao=date(2026,12,13),retorno=time(10))
        self.locacao(15,entrega=date(2026,12,12),devolucao=date(2026,12,13))
        self.locacao(8,status='reservada',entrega=date(2026,12,13),devolucao=date(2026,12,14),hora=time(8,30))
        user=get_user_model().objects.create_superuser('navegador-ficticio',password='teste');self.client.force_login(user)
        with TemporaryDirectory(prefix='locacoes-disponibilidade-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(r'C:\Program Files\Google\Chrome\Application\chrome.exe',profile).start()
            try:
                tab=chrome.tab();tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,
                    value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                tab.call('Page.navigate',dict(url=self.live_server_url+reverse('locacoes:nova')))
                tab.wait("document.readyState==='complete' && !!document.getElementById('id_jogos')")
                tab.evaluate("""window.campoTeste=(id,v)=>{const c=document.getElementById(id);c.value=v;c.dispatchEvent(new Event('input',{bubbles:true}));};campoTeste('id_data_entrega','2026-12-12');campoTeste('id_data_prevista_devolucao','2026-12-13');campoTeste('id_horario_entrega','12:00');campoTeste('id_jogos','30');""")
                tab.wait("document.getElementById('avisoMaterialItens').textContent.includes('10 jogo(s)')")
                self.assertEqual(tab.evaluate("document.getElementById('resumoFisicoMesas').textContent"),'22')
                self.assertFalse(tab.evaluate("!!document.getElementById('bloqueiosMaterial')"))
                for l in antigas:l.registrar_devolucao({l.itens.get().pk:dict(devolvida_boa=l.itens.get().quantidade)})
                tab.evaluate("campoTeste('id_jogos','30')")
                tab.wait("document.getElementById('resumoFisicoMesas').textContent==='40'")
                self.assertEqual(tab.evaluate("document.getElementById('resumoFisicoMesas').textContent"),'40')
                self.assertIn('12/12/2026 às 12:00',tab.evaluate("document.getElementById('resumoPeriodoConsiderado').textContent"))
                self.assertIn('13/12/2026 (recolhimento previsto)',tab.evaluate("document.getElementById('resumoPeriodoConsiderado').textContent"))
                self.assertFalse(tab.evaluate("!!document.getElementById('bloqueiosMaterial')"))
                tab.evaluate("campoTeste('id_data_entrega','2026-12-13');campoTeste('id_horario_entrega','11:00');campoTeste('id_data_prevista_devolucao','2026-12-14');")
                tab.wait("document.getElementById('avisoMaterialItens').textContent.includes('37 jogo(s)')")
                self.assertIn('13/12/2026 às 11:00',tab.evaluate("document.getElementById('resumoPeriodoConsiderado').textContent"))
                for largura in (1366,390):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                self.assertEqual(Locacao.objects.count(),5)
            finally:chrome.stop()

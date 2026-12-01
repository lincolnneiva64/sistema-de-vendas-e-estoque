"""Commercial and financial reconciliation, only on guarded disposable PostgreSQL."""
from datetime import date, timedelta
from decimal import Decimal as D
from urllib.parse import urlsplit
from unittest.mock import patch
from pathlib import Path

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

from .models import Cliente, Venda, ContaReceber, RecebimentoContaReceber
from .services.analise_desempenho import analisar_intervalo_comercial, desempenho_comercial
from .services.localidades_comerciais import analisar_localidades
from .tests_relatorios import PostgreSQLIsoladoTests

HOJE = date(2026, 11, 29)
FILTROS = dict(periodo='personalizado', data_inicial='2026-11-01',
               data_final='2026-11-28', modo='mensal', comparacao='anterior')


class LocalidadesComerciaisTests(PostgreSQLIsoladoTests, TestCase):
    def setUp(self):
        self.c = Cliente.objects.create(nome='Cliente do teste', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.admin = get_user_model().objects.create_user('localidades-admin', is_staff=True, is_superuser=True)
        # Daily coverage is an existing prerequisite for the report's comparison.
        Venda.objects.bulk_create([Venda(data_venda=date(2026, mes, dia), total=0, tipo_pagamento='Pix')
                                  for mes in (10, 11) for dia in range(1, 29)])

    def nota(self, cliente, mes, valor, **kwargs):
        return Venda.objects.create(cliente=cliente, data_venda=date(2026, mes, 2),
                                    total=D(str(valor)), tipo_pagamento=kwargs.pop('tipo_pagamento', 'Pix'), **kwargs)

    def conta(self, cliente, dias=0, saldo=10, **kwargs):
        vencimento = kwargs.pop('data_vencimento', HOJE-timedelta(days=dias))
        return ContaReceber.objects.create(cliente=cliente, data_emissao=date(2026, 1, 1),
            data_vencimento=vencimento, valor_original=kwargs.pop('valor_original', saldo),
            valor_em_aberto=saldo, **kwargs)

    def resultado(self):
        desempenho = desempenho_comercial(date(2026, 11, 1), date(2026, 11, 28), HOJE)
        self.assertTrue(desempenho['comparavel'], desempenho)
        with self.assertNumQueries(3):
            resultado = analisar_localidades(desempenho, hoje=HOJE)
        self.assertTrue(resultado['disponivel'], resultado)
        return resultado

    def clientes(self, r):
        return {c['id']: c for g in r['grupos'] for c in g['clientes']}

    def test_cidades_bairros_e_separacao_operacional(self):
        for cidade, bairro in [('Santa Bárbara do Pará', 'Centro'), ('Mosqueiro', 'Centro'),
                              ('Mosqueiro', 'Murubira'), ('Outra Cidade', 'Furo da Marinha')]:
            Cliente.objects.create(nome='Outro cliente', cidade=cidade, bairro=bairro)
        r = self.resultado()
        self.assertEqual(len(r['grupos']), 5)
        self.assertEqual({(g['cidade'], g['bairro']) for g in r['grupos']},
            {('Santa Bárbara do Pará', 'Centro'), ('Mosqueiro', 'Centro'), ('Mosqueiro', 'Murubira'),
             ('Outra Cidade', 'Furo da Marinha'), ('Mosqueiro', 'Furo da Marinha')})

    def test_variantes_agrupam_somente_em_leitura(self):
        outro = Cliente.objects.create(nome='Outro', cidade='Mosqueiro', bairro='Furo da Marinha')
        Cliente.objects.filter(pk=outro.pk).update(cidade=' MOSQUEIRO ', bairro=' furo  da marinha ')
        antes = list(Cliente.objects.values())
        self.assertEqual(self.resultado()['grupos'][0]['cadastros'], 2)
        self.assertEqual(list(Cliente.objects.values()), antes)

    def test_hierarquia_alfabetica_e_totais_geograficos_sem_duplicidade(self):
        clientes = [self.c]
        for cidade, bairro in [('Santa Bárbara do Pará', 'Centro'), ('Belém', 'Centro'),
                              ('Mosqueiro', 'Murubira'), ('Mosqueiro', 'Carananduba')]:
            clientes.append(Cliente.objects.create(nome=f'{cidade} {bairro}', cidade=cidade, bairro=bairro))
        for n, cliente in enumerate(clientes, 1):
            self.nota(cliente, 10, n * 10); self.nota(cliente, 11, n * 15)
            self.conta(cliente, dias=21 if n % 2 else -1, saldo=n * 3)
        pendente = Cliente.objects.create(nome='Fora do mapa', cidade='Mosqueiro')
        balcao = Cliente.objects.create(pk=1126, nome='Balcão', cidade='Mosqueiro', bairro='Centro')
        for cliente in (pendente, balcao):
            self.nota(cliente, 11, 999); self.conta(cliente, dias=21, saldo=99)
        antes = list(Cliente.objects.values())
        r = self.resultado()
        self.assertEqual([c['nome'] for c in r['cidades']], ['Belém', 'Mosqueiro', 'Santa Bárbara do Pará'])
        mosqueiro = r['cidades'][1]
        self.assertEqual([g['bairro'] for g in mosqueiro['grupos']], ['Carananduba', 'Furo da Marinha', 'Murubira'])
        bairros = [g for c in r['cidades'] for g in c['grupos']]
        self.assertEqual(len(bairros), len({g['chave'] for g in bairros}))
        self.assertEqual(sum(c['atual'] for c in r['cidades']), 225)
        self.assertEqual(sum(c['anterior'] for c in r['cidades']), 150)
        self.assertEqual(sum(c['financeiro']['saldo'] for c in r['cidades']), 45)
        self.assertEqual(sum(c['financeiro']['vencido'] for c in r['cidades']), 27)
        for cidade in r['cidades']:
            self.assertEqual(cidade['diferenca'], cidade['atual'] - cidade['anterior'])
            self.assertEqual(cidade['percentual'], 50)
            self.assertEqual(cidade['financeiro']['saldo'], sum(g['financeiro']['saldo'] for g in cidade['grupos']))
        self.assertEqual(list(Cliente.objects.values()), antes)

    def test_lista_principal_inclui_compra_zero_divida_futura_e_sem_vencimento(self):
        zero = Cliente.objects.create(nome='Comprou valor zero', cidade='Mosqueiro', bairro='Furo da Marinha')
        futura = Cliente.objects.create(nome='Saldo a vencer', cidade='Mosqueiro', bairro='Furo da Marinha')
        sem_data = Cliente.objects.create(nome='Saldo sem data', cidade='Mosqueiro', bairro='Furo da Marinha')
        vencida = Cliente.objects.create(nome='Saldo vencido', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.nota(zero, 10, 0)
        self.conta(futura, dias=-3, saldo=11)
        self.conta(sem_data, data_vencimento=None, saldo=12)
        self.conta(vencida, dias=21, saldo=13)
        # A reliable record outside the compared periods does not imply inactivity.
        Venda.objects.create(cliente=self.c, data_venda=date(2026, 8, 1), total=10, tipo_pagamento='Pix')
        grupo = self.resultado()['grupos'][0]
        self.assertEqual({c['id'] for c in grupo['clientes_principais']}, {zero.pk, futura.pk, sem_data.pk, vencida.pk})
        self.assertEqual([c['id'] for c in grupo['clientes_sem_movimento']], [self.c.pk])
        self.assertEqual(len(grupo['clientes']), 5)
        html = render_to_string('estoque/relatorios/localidades_conteudo.html', {'localidades': self.resultado()})
        self.assertIn('Clientes sem compras nos períodos e sem dívidas (1)', html)
        self.assertIn('Isso não indica inatividade definitiva.', html)
        self.assertEqual(html.count(f'id="localidades-cliente-{self.c.pk}"'), 1)
        self.assertIn('<option value="todos">Todos</option><option value="alertas">Com alertas</option>', html)

    def test_cidade_sem_base_percentual_e_periodo_nao_comparavel(self):
        self.nota(self.c, 11, 99)
        r = self.resultado()
        self.assertIsNone(r['cidades'][0]['percentual'])
        d = {**r['desempenho'], 'comparavel': False}
        resultado = analisar_localidades(d, hoje=HOJE)
        self.assertIsNone(resultado['cidades'][0]['diferenca'])
        self.assertIsNone(resultado['cidades'][0]['percentual'])
        self.assertEqual(resultado['grupos'][0]['clientes_sem_movimento'], [])

    def test_html_cidades_abertas_bairros_e_clientes_sem_movimento_recolhidos(self):
        self.nota(self.c, 10, 10); self.nota(self.c, 11, 20)
        Cliente.objects.create(nome='Sem compras', cidade='Mosqueiro', bairro='Furo da Marinha')
        html = render_to_string('estoque/relatorios/localidades_conteudo.html', {'localidades': self.resultado()})
        self.assertIn('data-localidades-cidade open', html)
        self.assertIn('class="localidades-detalhe" hidden', html)
        self.assertIn('class="localidades-sem-movimento" data-clientes-sem-movimento>', html)
        for texto in ('Faturamento anterior', 'Faturamento atual', 'Saldo em aberto', 'Valor vencido'):
            self.assertIn(texto, html)

    def test_localidade_incompleta_nao_e_inventada(self):
        a = Cliente.objects.create(nome='Sem cidade', bairro='Centro')
        b = Cliente.objects.create(nome='Sem bairro', cidade='Mosqueiro')
        self.nota(a, 11, '12.34'); self.nota(b, 10, '5.67')
        r = self.resultado()
        grupo = next(g for g in r['grupos'] if not g['identificada'])
        self.assertEqual((grupo['anterior'], grupo['atual'], grupo['cadastros']), (D('5.67'), D('12.34'), 2))
        self.assertEqual(next(b for b in r['resumo'] if b['chave']=='sem_localizacao')['atual'], D('12.34'))
        sem_localizacao = next(b for b in r['resumo'] if b['chave']=='sem_localizacao')
        self.assertEqual(sem_localizacao['rotulo'], 'Clientes com localidade pendente')
        self.assertTrue(sem_localizacao['visivel'])
        self.assertFalse(next(b for b in r['resumo'] if b['chave']=='outros_coletivos')['visivel'])
        self.assertFalse(next(b for b in r['resumo'] if b['chave']=='sem_cliente')['visivel'])

    def test_conciliacao_oculta_pendentes_sem_faturamento_mas_mantem_cadastro_e_divida(self):
        pendente = Cliente.objects.create(nome='Cadastro pendente com dívida', cidade='Mosqueiro')
        self.nota(pendente, 11, 0)
        self.conta(pendente, dias=22, saldo=17)
        self.client.force_login(self.admin)
        filtros = {**FILTROS, 'data_inicial': '2026-09-01', 'secao': 'localidades'}
        url = reverse('estoque:relatorios_vendas')
        with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
            resposta = self.client.get(url, filtros)
            self.assertFalse(resposta.context['localidades']['comparavel'])
            self.assertNotContains(resposta, 'data-localidades-origem="sem_localizacao"')
            self.assertContains(resposta, 'Clientes com localidade pendente')
            self.assertContains(resposta, 'Campos ausentes: bairro')
            dados = self.clientes(resposta.context['localidades'])[pendente.pk]
            self.assertEqual((dados['atual'], dados['financeiro']['vencido']), (0, 17))
            self.assertTrue(dados['tem_alerta'])

            self.nota(pendente, 11, '5.80')
            resposta = self.client.get(url, filtros)
            self.assertContains(resposta, 'data-localidades-origem="sem_localizacao"')
            self.assertContains(resposta, 'data-localidade-pendente')

    def test_conciliacao_compara_pendentes_que_so_faturaram_no_periodo_anterior(self):
        pendente = Cliente.objects.create(nome='Cadastro pendente', bairro='Centro')
        template = 'estoque/relatorios/localidades_conteudo.html'
        linha_pendente = 'data-localidades-origem="sem_localizacao"'
        self.assertNotIn(linha_pendente, render_to_string(template, {'localidades': self.resultado()}))

        self.nota(pendente, 10, '5.80')
        resultado = self.resultado()
        origem = next(b for b in resultado['resumo'] if b['chave'] == 'sem_localizacao')
        self.assertEqual((origem['anterior'], origem['atual']), (D('5.80'), 0))
        self.assertIn(linha_pendente, render_to_string(template, {'localidades': resultado}))

    @override_settings(RELATORIOS_CLIENTES_COLETIVOS_CONFIRMADOS=[1127])
    def test_balcao_sem_cliente_e_coletivos_conciliam(self):
        balcao = Cliente.objects.create(pk=1126, nome='Venda de Balcão', cidade='Mosqueiro', bairro='Centro')
        coletivo = Cliente.objects.create(pk=1127, nome='Outro coletivo', cidade='Mosqueiro', bairro='Centro')
        self.nota(self.c, 10, '10.01'); self.nota(self.c, 11, '20.02')
        self.nota(balcao, 10, '30.03'); self.nota(balcao, 11, '40.04')
        self.nota(None, 11, '50.05')
        self.nota(coletivo, 11, '6.78')
        r = self.resultado(); buckets = {b['chave']: b for b in r['resumo']}
        self.assertNotIn(1126, self.clientes(r))
        self.assertNotIn(1127, self.clientes(r))
        self.assertEqual(buckets['outros_coletivos']['atual'], D('6.78'))
        self.assertEqual(buckets['balcao']['atual'], D('40.04'))
        self.assertEqual(buckets['sem_cliente']['atual'], D('50.05'))
        self.assertEqual(sum(b['atual'] for b in r['resumo']), D('116.89'))
        self.assertEqual(r['total_individual_atual'], D('20.02'))

    def test_cancelamento_consumo_e_datas_excluidos(self):
        self.nota(self.c, 11, 10)
        self.nota(self.c, 11, 1000, cancelada=True)
        self.nota(self.c, 11, 2000, tipo_pagamento=' CONSUMO PRÓPRIO ')
        Venda.objects.create(cliente=self.c, total=3000, data_venda=date(2026, 11, 29), tipo_pagamento='Pix')
        self.assertEqual(self.resultado()['total_atual'], 10)

    def test_classificacoes_distinguem_presenca_valor_e_inativos(self):
        casos = [(10, 20, 'aumentaram'), (20, 10, 'reduziram'), (10, None, 'apenas_anterior'),
                 (None, 10, 'apenas_atual'), (None, None, 'sem_compras'), (0, 0, 'iguais')]
        ids = {}
        for a, b, chave in casos:
            c = Cliente.objects.create(nome='Mesmo nome', cidade='Mosqueiro', bairro='Furo da Marinha', ativo=False)
            ids[c.pk] = chave
            if a is not None: self.nota(c, 10, a)
            if b is not None: self.nota(c, 11, b)
        r = self.resultado(); clientes = self.clientes(r)
        for cid, chave in ids.items(): self.assertEqual(clientes[cid]['classificacao_chave'], chave)
        self.assertEqual((r['compradores_anterior'], r['compradores_atual']), (4, 4))
        self.assertEqual(r['grupos'][0]['classificacoes']['sem_compras'], 2)

    def test_zero_anterior_nao_inventa_percentual(self):
        self.nota(self.c, 11, 99)
        r = self.resultado()
        self.assertIsNone(r['grupos'][0]['percentual'])
        self.assertIsNone(r['queda'])
        self.assertEqual(r['alta']['diferenca'], 99)

    def test_destaques_sinal_e_percentual(self):
        outro = Cliente.objects.create(nome='Outro', cidade='Mosqueiro', bairro='Murubira')
        self.nota(self.c, 10, 10); self.nota(self.c, 11, 20)
        self.nota(outro, 10, 50); self.nota(outro, 11, 25)
        r = self.resultado()
        self.assertEqual((r['alta']['diferenca'], r['alta']['percentual']), (10, 100))
        self.assertEqual((r['queda']['diferenca'], r['queda']['percentual']), (-25, -50))
        html = render_to_string('estoque/relatorios/localidades_conteudo.html', {'localidades': r})
        for destaque in (r['alta'], r['queda']):
            self.assertIn(f'data-localidade-destaque aria-controls="{destaque["chave"]}" aria-pressed="false"', html)

    def test_vencimentos_limites_e_status(self):
        for dias in (10, 20, 21, 0, -1): self.conta(self.c, dias=dias)
        self.conta(self.c, dias=100, status='paga')
        self.conta(self.c, dias=100, status='cancelada')
        self.conta(self.c, dias=100, saldo=0)
        f = self.resultado()['financeiro']
        self.assertEqual((f['saldo'], f['vencido'], f['clientes_vencidos'], f['maior_atraso']), (50, 30, 1, 21))
        self.assertEqual((f['contas'], f['alertas_10_20'], f['alertas_mais_20']), (5, 2, 1))

    def test_parciais_nao_duplicam_nem_descontam_recebimentos_novamente(self):
        conta = self.conta(self.c, dias=15, saldo=40, valor_original=100, status='parcial')
        for valor in (20, 40):
            RecebimentoContaReceber.objects.create(conta=conta, data_recebimento=HOJE, valor=valor)
        self.nota(self.c, 11, 10); self.nota(self.c, 11, 20)
        r = self.resultado()
        self.assertEqual((r['financeiro']['saldo'], r['financeiro']['vencido'], r['financeiro']['parciais']), (40, 40, 1))
        self.assertEqual(r['total_atual'], 30)

    def test_sem_vencimento_e_conta_sem_venda(self):
        conta = self.conta(self.c, saldo=17, data_vencimento=None)
        self.assertIsNone(conta.venda_id)
        f = self.resultado()['financeiro']
        self.assertEqual((f['saldo'], f['vencido'], f['sem_vencimento'], f['saldo_sem_vencimento'], f['maior_atraso']), (17, 0, 1, 17, 0))

    def test_acerto_mensal_respeita_vencimento_real_e_nao_escreve(self):
        Cliente.objects.filter(pk=self.c.pk).update(acerto_mensal=True, dia_acerto_mensal=30)
        conta = self.conta(self.c, dias=-1, saldo=50, observacao='pago conforme conversa')
        self.nota(self.c, 10, 100)
        antes = list(ContaReceber.objects.values())
        r = self.resultado(); c = self.clientes(r)[self.c.pk]
        self.assertTrue(c['acerto_mensal']); self.assertEqual(c['dia_acerto_mensal'], 30)
        self.assertEqual((c['financeiro']['saldo'], c['financeiro']['vencido']), (50, 0))
        self.assertEqual(list(ContaReceber.objects.values()), antes)
        self.assertEqual(conta.data_vencimento, date(2026, 11, 30))

    def test_conciliacao_financeira_coletivos_e_sem_cliente(self):
        balcao = Cliente.objects.create(pk=1126, nome='Venda de Balcão')
        self.conta(self.c, dias=12, saldo=11)
        self.conta(balcao, dias=21, saldo=22)
        self.conta(None, saldo=33, data_vencimento=None)
        r = self.resultado()
        self.assertEqual(r['financeiro']['saldo'], 11)
        self.assertEqual(r['financeiro_nao_atribuido']['saldo'], 55)
        self.assertEqual((r['financeiro_geral']['saldo'], r['financeiro_geral']['vencido']), (66, 33))

    def test_consultas_constantes_e_somente_leitura(self):
        Cliente.objects.bulk_create([Cliente(nome='Volume', cidade='Mosqueiro', bairro='Murubira') for _ in range(100)])
        r = self.resultado()
        self.assertEqual(sum(g['cadastros'] for g in r['grupos']), 101)

    def test_total_divergente_preserva_financeiro_e_oculta_vendas(self):
        self.conta(self.c, dias=22)
        d = desempenho_comercial(date(2026, 11, 1), date(2026, 11, 28), HOJE)
        d['atual'] += 1
        with self.assertNumQueries(3):
            dados = analisar_localidades(d, hoje=HOJE)
        self.assertTrue(dados['disponivel'])
        self.assertFalse(dados['comercial_disponivel'])
        self.assertIn('Os totais mudaram', dados['desempenho']['motivo'])
        self.assertIsNone(dados['total_atual'])
        self.assertEqual(dados['financeiro']['maior_atraso'], 22)

    def test_rota_periodos_historicos_preservam_vendas_e_financeiro_atual(self):
        self.nota(self.c, 10, 40)
        self.nota(self.c, 11, 60)
        Venda.objects.create(cliente=self.c, data_venda=HOJE, total=999, tipo_pagamento='Pix')
        self.conta(self.c, dias=22, saldo=17)
        self.client.force_login(self.admin)
        casos = (
            ({'periodo': 'mes_anterior'}, date(2026, 10, 1), date(2026, 10, 31), 40, None),
            ({'periodo': 'mes_atual'}, date(2026, 11, 1), date(2026, 11, 28), 60, 40),
            ({'periodo': 'dias_60'}, date(2026, 10, 1), date(2026, 11, 28), 100, None),
            ({'periodo': 'personalizado', 'data_inicial': '2026-10-02', 'data_final': '2026-11-02'},
             date(2026, 10, 2), date(2026, 11, 2), 100, None),
            ({'periodo': 'personalizado', 'data_inicial': '2026-08-10', 'data_final': '2026-09-02'},
             date(2026, 8, 10), date(2026, 9, 2), None, None),
            ({'periodo': 'hoje'}, HOJE, HOJE - timedelta(days=1), None, None),
        )
        with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
            for parametros, inicio, fim, atual, anterior in casos:
                with self.subTest(parametros=parametros):
                    resposta = self.client.get(reverse('estoque:relatorios_vendas'),
                                               {**parametros, 'secao': 'localidades'})
                    self.assertContains(resposta, 'Situação financeira em 29/11/2026')
                    dados = resposta.context['localidades']
                    self.assertEqual((dados['desempenho']['inicio'], dados['desempenho']['fim']), (inicio, fim))
                    self.assertEqual((dados['total_atual'], dados['total_anterior']), (atual, anterior))
                    self.assertEqual(self.clientes(dados)[self.c.id]['financeiro']['maior_atraso'], 22)
                    self.assertEqual(dados['financeiro']['vencido'], 17)
                    if anterior is None:
                        self.assertIsNone(dados['total_diferenca'])
                        self.assertFalse(self.clientes(dados)[self.c.id]['alerta_comercial'])
                        self.assertNotContains(resposta, 'data-label="Anterior"')
                        self.assertNotContains(resposta, 'value="reduziram"')
                    self.assertContains(resposta, 'data-faixa-10-20')
                    self.assertContains(resposta, 'data-mais-20="1"')

    def test_intervalos_multimensais_com_cobertura_comparam_e_conciliam(self):
        inicio, fim = date(2026, 10, 30), date(2026, 11, 2)
        for dia, valor in ((26, 10), (27, 10), (28, 10), (29, 10), (30, 20), (31, 20)):
            Venda.objects.create(cliente=self.c, data_venda=date(2026, 10, dia), total=valor, tipo_pagamento='Pix')
        self.nota(self.c, 11, 20)
        self.client.force_login(self.admin)
        with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
            resposta = self.client.get(reverse('estoque:relatorios_vendas'),
                {**FILTROS, 'data_inicial': inicio.isoformat(), 'data_final': fim.isoformat(), 'secao': 'localidades'})
        dados = resposta.context['localidades']
        self.assertTrue(dados['comparavel'], dados)
        self.assertEqual(dados['desempenho']['referencia_inicio'], date(2026, 10, 26))
        self.assertEqual((dados['total_anterior'], dados['total_atual'], dados['total_diferenca']), (40, 60, 20))

    def test_html_contem_totais_corretos_classificacoes_e_detalhes(self):
        self.nota(self.c, 11, '12.34')
        pendente = Cliente.objects.create(nome='Cadastro pendente', cidade='Mosqueiro', bairro=None)
        self.nota(pendente, 10, '3.00')
        self.nota(pendente, 11, '4.00')
        html = render_to_string('estoque/relatorios/localidades_conteudo.html', {'localidades': self.resultado()})
        for texto in ['12,34', 'Situação financeira em 29/11/2026', 'Sem base percentual', 'aria-expanded="false"',
                      'Comprou apenas no período atual', 'localidades-positivo', 'Conferência dos saldos']:
            self.assertIn(texto, html)
        self.assertIn('Total dos clientes individuais, incluindo localização não identificada', html)
        self.assertIn('data-label="Compradores: antes → agora">1 → 2</td>', html)
        self.assertIn('Clientes com localidade cadastrada', html)
        self.assertIn('Clientes com localidade pendente', html)
        self.assertIn('Campos ausentes:', html)

    def test_dividas_expandem_so_as_contas_abertas_do_cliente_selecionado(self):
        outra = Cliente.objects.create(nome='Outro cliente')
        venda = self.nota(self.c, 10, '23.00', tipo_pagamento='A prazo')
        parcial = self.conta(self.c, dias=22, saldo=17, valor_original=23, venda=venda,
                             status=ContaReceber.STATUS_PARCIAL)
        sem_vencimento = self.conta(self.c, saldo=9, data_vencimento=None)
        paga = self.conta(self.c, status=ContaReceber.STATUS_PAGA)
        outro_saldo = self.conta(outra)
        html = render_to_string('estoque/relatorios/localidades_conteudo.html', {'localidades': self.resultado()})
        self.assertIn(f'secao=localidades_dividas&amp;cliente_id={self.c.pk}', html)
        self.assertIn(f'data-localidades-cliente-abrir aria-controls="localidades-dividas-{self.c.pk}" aria-expanded="false"', html)
        self.assertEqual(html.count(f'id="localidades-dividas-{self.c.pk}"'), 1)
        self.assertNotIn(f'{reverse("estoque:clientes")}?cliente={self.c.pk}', html)
        self.assertIn(f'href="{reverse("estoque:receber_cliente", args=[self.c.pk])}" data-localidades-receber>Abrir recebimento', html)
        self.assertNotIn(f'Conta #{parcial.pk} ·', html)

        url = reverse('estoque:relatorios_vendas')
        parametros = {'secao': 'localidades_dividas', 'cliente_id': self.c.pk}
        self.assertEqual(self.client.get(url, parametros).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user('sem-acesso-a-dividas'))
        self.assertEqual(self.client.get(url, parametros).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url + '?secao=localidades_dividas', parametros).status_code, 405)
        self.assertEqual(self.client.get(url, {**parametros, 'cliente_id': 1126}).status_code, 400)
        with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
            resposta = self.client.get(url, parametros)
        for texto in (f'Conta #{parcial.pk}', f'Venda #{venda.pk}</a>', f'Conta #{sem_vencimento.pk}',
                      '02/10/2026', '22 dias de atraso', 'Vencimento não informado', 'R$ 6,00', 'R$ 17,00'):
            self.assertContains(resposta, texto)
        self.assertNotContains(resposta, f'Conta #{paga.pk}')
        self.assertNotContains(resposta, f'Conta #{outro_saldo.pk}')

    def test_voltar_do_recebimento_preserva_consulta_e_nao_grava_pagamento(self):
        contas = [self.conta(self.c, dias=22, saldo=17), self.conta(self.c, dias=10, saldo=9)]
        self.client.force_login(self.admin)
        relatorio = reverse('estoque:relatorios_vendas')
        receber = reverse('estoque:receber_cliente', args=[self.c.pk])
        estado = f'#desempenho-localidades?cliente={self.c.pk}&filtro=todos&ordem=nome&dividas=1'
        with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
            for consulta, periodo in (({}, 'mes_atual'), (FILTROS, 'personalizado'),
                                      ({'periodo': 'meses_3', 'modo': 'semanal'}, 'meses_3')):
                with self.subTest(periodo=periodo):
                    origem = self.client.get(relatorio, consulta)
                    filtros = QueryDict(origem.context['filtros_query'], mutable=True)
                    filtros['semanas_comparacao'] = '3'
                    retorno = f'{relatorio}?{filtros.urlencode()}{estado}'
                    recebimento = self.client.get(receber, {'next': retorno})
                    self.assertEqual(recebimento.status_code, 200)
                    self.assertEqual(recebimento.context['retorno_url'], retorno)
                    self.assertContains(recebimento, f'href="{escape(retorno)}" class="rc-btn rc-header-voltar">Voltar</a>')

                    destino = urlsplit(recebimento.context['retorno_url'])
                    resposta = self.client.get(f'{destino.path}?{destino.query}')
                    form = resposta.context['form']
                    self.assertTrue(form.is_valid(), form.errors)
                    self.assertEqual(form.cleaned_data['periodo'], periodo)
                    self.assertEqual(form.cleaned_data['inicio'].isoformat(), filtros['data_inicial'])
                    self.assertEqual(form.cleaned_data['fim'].isoformat(), filtros['data_final'])
                    self.assertEqual(destino.fragment, estado[1:])
                    self.assertEqual(resposta.wsgi_request.GET['semanas_comparacao'], '3')
        for conta, saldo in zip(contas, (17, 9)):
            conta.refresh_from_db()
            self.assertEqual(conta.valor_em_aberto, saldo)
        self.assertFalse(RecebimentoContaReceber.objects.exists())

    def test_rota_parcial_autenticacao_e_somente_get(self):
        url = reverse('estoque:relatorios_vendas')
        self.assertEqual(self.client.get(url, {**FILTROS, 'secao': 'localidades'}).status_code, 302)
        comum = get_user_model().objects.create_user('comum')
        self.client.force_login(comum)
        self.assertEqual(self.client.get(url, {**FILTROS, 'secao': 'localidades'}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url, {'secao': 'localidades'}).status_code, 405)
        with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
            resposta = self.client.get(url, {**FILTROS, 'secao': 'localidades'})
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'data-localidades-conteudo')
        self.assertContains(resposta, 'Situação financeira em 29/11/2026')
        self.assertNotContains(resposta, '<html')

    def test_relatorio_fechado_nao_carrega_agregacao_e_filtros_sao_preservados(self):
        self.client.force_login(self.admin)
        with patch('estoque.services.localidades_comerciais.analisar_localidades') as analisar:
            with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
                resposta = self.client.get(reverse('estoque:relatorios_vendas'), FILTROS)
            analisar.assert_not_called()
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'id="desempenho-localidades"')
        self.assertContains(resposta, 'secao=localidades')
        self.assertContains(resposta, 'data_inicial=2026-11-01')

    def test_filtro_invalido_nao_carrega_dados(self):
        self.client.force_login(self.admin)
        with patch('estoque.services.localidades_comerciais.analisar_localidades') as analisar:
            r = self.client.get(reverse('estoque:relatorios_vendas'), {'periodo': 'invalido', 'secao': 'localidades'})
            analisar.assert_not_called()
        self.assertContains(r, 'Revise os filtros')

    def test_comparacao_ano_anterior_reutiliza_datas_sem_alterar_modo(self):
        Venda.objects.bulk_create([Venda(data_venda=date(2025, 11, dia), total=0, tipo_pagamento='Pix')
                                  for dia in range(1, 29)])
        Venda.objects.create(cliente=self.c, data_venda=date(2025, 11, 2), total=40, tipo_pagamento='Pix')
        self.nota(self.c, 10, 999); self.nota(self.c, 11, 60)
        self.client.force_login(self.admin)
        for modo in ('diario', 'semanal', 'mensal'):
            with patch('estoque.views_relatorios.timezone.localdate', return_value=HOJE):
                resposta = self.client.get(reverse('estoque:relatorios_vendas'),
                    {**FILTROS, 'modo': modo, 'comparacao': 'ano_anterior', 'secao': 'localidades'})
            dados = resposta.context['localidades']
            self.assertTrue(dados['disponivel'], dados)
            self.assertEqual((dados['total_anterior'], dados['total_atual']), (40, 60))
            self.assertEqual(dados['desempenho']['referencia_inicio'], date(2025, 11, 1))

    def test_alertas_comerciais_e_financeiros_independentes(self):
        self.nota(self.c, 10, 100); self.nota(self.c, 11, 70)
        outro = Cliente.objects.create(nome='Sem compra antiga', cidade='Mosqueiro', bairro='Murubira')
        self.conta(outro, dias=21, saldo=20)
        clientes = self.clientes(self.resultado())
        self.assertTrue(clientes[self.c.pk]['alerta_comercial'])
        self.assertEqual(clientes[self.c.pk]['queda'], 30)
        self.assertEqual(clientes[self.c.pk]['financeiro']['vencido'], 0)
        self.assertFalse(clientes[outro.pk]['alerta_comercial'])
        self.assertTrue(clientes[outro.pk]['tem_alerta'])
        self.assertEqual(clientes[outro.pk]['classificacao_chave'], 'sem_compras')

    def test_prioridade_de_alertas_nao_altera_totais(self):
        atraso = Cliente.objects.create(nome='Com atraso', cidade='Mosqueiro', bairro='Furo da Marinha')
        queda = Cliente.objects.create(nome='Com queda', cidade='Mosqueiro', bairro='Furo da Marinha')
        self.conta(atraso, dias=21, saldo=10)
        self.nota(queda, 10, 100)
        self.nota(self.c, 11, 50)
        grupo = self.resultado()['grupos'][0]
        self.assertEqual([c['id'] for c in grupo['clientes']], [atraso.pk, queda.pk, self.c.pk])
        self.assertEqual((grupo['anterior'], grupo['atual']), (100, 50))

    def test_cliente_pode_ter_contas_nas_duas_faixas(self):
        for dias in (10, 20, 21): self.conta(self.c, dias=dias)
        self.nota(self.c, 10, 100)
        c = self.clientes(self.resultado())[self.c.pk]
        self.assertTrue(c['alerta_comercial']); self.assertTrue(c['tem_alerta'])
        self.assertEqual((c['financeiro']['alertas_10_20'], c['financeiro']['alertas_mais_20']), (2, 1))
        html = render_to_string('estoque/relatorios/localidades_conteudo.html', {'localidades': self.resultado()})
        for texto in ['data-clientes-filtro', 'data-clientes-ordem', '10–20 dias: 2 conta(s)',
                      'Acima de 20 dias: 1 conta(s)', 'Comercial', 'Financeiro · vencido',
                      'Maior queda em reais', 'data-localidades-cliente-abrir', c['receber_url'], 'Detalhar dívidas (3)']:
            self.assertIn(texto, html)
        self.assertNotIn('localidades-atalhos', html)
        self.assertNotIn('>Histórico</a>', html)
        self.assertEqual(html.count(c['receber_url']), 1)

    def test_atalhos_historico_por_id_nao_misturam_homonimos(self):
        outro = Cliente.objects.create(nome=self.c.nome)
        minha = self.nota(self.c, 11, 10)
        self.nota(outro, 11, 999)
        c = self.clientes(self.resultado())[self.c.pk]
        self.client.force_login(self.admin)
        resposta = self.client.get(reverse('estoque:consultar_vendas'), {'cliente_id': self.c.pk})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual([v.pk for v in resposta.context['vendas']], [minha.pk])
        self.assertContains(resposta, 'name="cliente_id"')
        self.assertEqual(self.client.get(reverse('estoque:clientes'), {'cliente': self.c.pk, 'origem': 'consulta'}).status_code, 200)
        self.assertEqual(self.client.get(c['receber_url']).status_code, 200)
        for valor in ('x', '-1', '9'*30):
            r = self.client.get(reverse('estoque:consultar_vendas'), {'cliente_id': valor})
            self.assertEqual(list(r.context['vendas']), [])

    def test_historico_sem_vendas_identifica_o_cliente_e_preserva_filtro(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('estoque:consultar_vendas'), {'cliente_id': self.c.pk})
        self.assertEqual(r.context['cliente_historico_nome'], self.c.nome)
        self.assertEqual(list(r.context['vendas']), [])
        self.assertContains(r, f'name="cliente_id" value="{self.c.pk}"')


class IntervaloLocalidadesTests(SimpleTestCase):
    def test_referencia_anual_sem_data_equivalente_preserva_realizado(self):
        inicio, fim = date(2024, 2, 29), date(2024, 3, 1)
        dias = [
            {'data_venda': inicio, 'faturamento': D('12.34'), 'sem_valor': 0},
            {'data_venda': fim, 'faturamento': D('23.45'), 'sem_valor': 0},
        ]
        resultado = analisar_intervalo_comercial(inicio, fim, HOJE, 'ano_anterior', dias)
        self.assertEqual(resultado['atual'], D('35.79'))
        self.assertFalse(resultado['comparavel'])
        self.assertNotIn('diferenca', resultado)
        self.assertIn('mesmas datas', resultado['motivo'])


class LocalidadesJavaScriptTests(SimpleTestCase):
    def avaliar_hierarquia(self, scenario, *, retorno=False):
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        script = (Path(__file__).resolve().parents[1]/'static/estoque/relatorios-localidades.js').read_text(encoding='utf-8')
        # The browser harness runs on about:blank; supply only its report URL.
        script = script.replace('window.location.href', "'http://127.0.0.1:8000/relatorios/vendas/?modo=mensal&comparacao=anterior'")
        setup = r'''
document.body.innerHTML=`<details id="desempenho-localidades" data-localidades-url="http://127.0.0.1:8000/relatorios/vendas/?periodo=personalizado&data_inicial=2026-11-01&data_final=2026-11-28&secao=localidades"><summary>Localidades</summary><div data-localidades-corpo><p data-localidades-status></p><button data-localidades-repetir hidden>Retry</button></div></details>`;
const content=`<div data-localidades-conteudo>
<button data-localidade-destaque aria-controls="bairro-1" aria-pressed="false">Alta</button>
<details id="cidade-1" data-localidades-cidade open><summary>Mosqueiro</summary><table><tbody>
<tr id="bairro-1" data-localidade-resumo tabindex="-1"><th><button data-localidade-abrir aria-controls="clientes-1" aria-expanded="false"><span data-localidade-seta>▸</span>Centro</button></th></tr>
<tr id="clientes-1" class="localidades-detalhe" hidden><td><div data-localidade-clientes>
<select data-clientes-filtro><option value="todos">Todos</option><option value="alertas">Alertas</option><option value="vencidos">Vencidos</option></select>
<select data-clientes-ordem><option value="atencao">Atenção</option><option value="nome">Nome</option></select>
<p data-clientes-contagem></p><p data-clientes-vazio hidden>Vazio</p><table><tbody>
<tr id="localidades-cliente-1" data-cliente-localidade="1" data-nome="Ana" data-alerta="0" data-comercial="sem_compras" data-vencido="0" data-atraso="0"><th><button data-localidades-cliente-abrir aria-controls="dividas-1">Ana</button><details id="dividas-1" data-localidades-dividas-url="http://127.0.0.1:8000/dividas"><summary>Dívidas</summary><div data-localidades-dividas-corpo><p role="status"></p><button data-localidades-dividas-repetir hidden>Retry</button></div><a href="http://127.0.0.1:8000/receber-cliente/1/" data-localidades-receber>Receber</a></details></th></tr>
</tbody></table>
<details data-clientes-sem-movimento><summary>Sem compras e dívidas</summary><table><tbody><tr id="localidades-cliente-2" data-cliente-localidade="2" data-cliente-sem-movimento tabindex="-1"><th>Bia</th></tr></tbody></table></details>
</div></td></tr></tbody></table></details></div>`;
let requests=0, debts=0;
window.fetch=async url=>{const debt=String(url).endsWith('/dividas');if(debt)debts++;else requests++;return {ok:true,redirected:false,text:async()=>debt?'<div data-localidades-dividas-conteudo>Saldo a vencer</div>':content}};
'''
        if retorno:
            setup += "window.location.hash='#desempenho-localidades?cliente=2&filtro=vencidos&ordem=nome&dividas=1&cidade=cidade-1&bairro=bairro-1';"
        else:
            setup += "window.location.hash='';"
        return SuspensionJavaScriptTests().evaluate(setup + script + scenario)

    def test_destaque_expande_cidade_bairro_desmarca_e_preserva_recebimento(self):
        self.assertTrue(self.avaliar_hierarquia(r'''
document.getElementById('desempenho-localidades').open=true;
await new Promise(resolve=>setTimeout(resolve,40));
const city=document.getElementById('cidade-1'),card=document.querySelector('[data-localidade-destaque]');
city.open=false;card.click();
if(!city.open||document.getElementById('clientes-1').hidden||card.getAttribute('aria-pressed')!=='true')throw Error('Highlight did not open city and neighbourhood');
card.click();if(document.querySelector('.localidades-selecionada')||card.getAttribute('aria-pressed')!=='false')throw Error('Second click must deselect');
const block=document.querySelector('[data-localidade-clientes]');
if(document.getElementById('localidades-cliente-1').hidden)throw Error('Non-overdue debtor hidden');
block.querySelector('[data-clientes-ordem]').value='nome';
document.querySelector('[data-localidades-cliente-abrir]').click();
await new Promise(resolve=>setTimeout(resolve,40));
const link=document.querySelector('[data-localidades-receber]');
link.addEventListener('click',event=>event.preventDefault());link.click();
const next=new URL(new URL(link.href).searchParams.get('next'),'http://127.0.0.1:8000');
const state=new URLSearchParams(next.hash.split('?')[1]);
if(next.searchParams.get('data_final')!=='2026-11-28'||next.searchParams.get('comparacao')!=='anterior'||state.get('cidade')!=='cidade-1'||state.get('bairro')!=='bairro-1'||state.get('cliente')!=='1'||state.get('ordem')!=='nome'||state.get('dividas')!=='1')throw Error('Lost receiving context');
if(requests!==1||debts!==1)throw Error('Unexpected queries');
return true;
'''))

    def test_retorno_apos_quitacao_encontra_cliente_na_secao_recolhida(self):
        self.assertTrue(self.avaliar_hierarquia(r'''
await new Promise(resolve=>setTimeout(resolve,60));
const archive=document.querySelector('[data-clientes-sem-movimento]');
if(!document.getElementById('desempenho-localidades').open||!document.getElementById('cidade-1').open||document.getElementById('clientes-1').hidden||!archive.open)throw Error('Return hierarchy not restored');
if(document.activeElement.id!=='localidades-cliente-2')throw Error('Lost customer after payment');
if(document.querySelector('[data-clientes-filtro]').value!=='vencidos'||document.querySelector('[data-clientes-ordem]').value!=='nome')throw Error('Filters not restored');
if(requests!==1||debts!==0)throw Error('Unexpected queries on return');
return true;
''', retorno=True))

    def test_filtros_ordenacoes_e_estados_vazios_sem_consultas_adicionais(self):
        # Execute the real script against DOM nodes in memory: no extra server.
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        script = (Path(__file__).resolve().parents[1]/'static/estoque/relatorios-localidades.js').read_text(encoding='utf-8')
        setup = r'''
document.body.innerHTML=`<details id="desempenho-localidades" data-localidades-url="/read-only"><summary>Localidades</summary><div data-localidades-corpo><p data-localidades-status></p><button data-localidades-repetir hidden>Retry</button></div></details>`;
const row=(nome,comercial,atraso,queda,a10,a20)=>`<tr data-cliente-localidade data-nome="${nome}" data-comercial="${comercial}" data-atraso="${atraso}" data-queda="${queda}" data-vencido="${atraso?1:0}" data-alerta="${atraso||['reduziram','apenas_anterior'].includes(comercial)?1:0}" data-faixa-10-20="${a10}" data-mais-20="${a20}"><td>${nome}</td></tr>`;
const content=`<div data-localidades-conteudo><div data-localidade-clientes><select data-clientes-filtro><option value="alertas">Alertas</option><option value="todos">Todos</option><option value="apenas_anterior">Ausentes</option><option value="reduziram">Menos</option><option value="vencidos">Vencidos</option><option value="10_20">10-20</option><option value="mais_20">20+</option></select><select data-clientes-ordem><option value="atencao">Atencao</option><option value="atraso">Atraso</option><option value="queda">Queda</option><option value="nome">Nome</option></select><p data-clientes-contagem></p><p data-clientes-vazio hidden>Vazio</p><table><tbody>${row('Ana','iguais',0,0,0,0)}${row('Bia','apenas_anterior',0,150.25,0,0)}${row('Caio','reduziram',10,20.5,1,0)}${row('Davi','sem_compras',21,0,1,1)}${row('Eva','iguais',0,0,0,0)}</tbody></table></div></div>`;
let requests=0;
window.fetch=async()=>{requests++;return {ok:true,redirected:false,text:async()=>content}};
'''
        scenario = r'''
const secao=document.getElementById('desempenho-localidades');secao.open=true;
await new Promise(resolve=>setTimeout(resolve,30));
const visible=()=>[...document.querySelectorAll('[data-cliente-localidade]')].filter(e=>!e.hidden).map(e=>e.dataset.nome).join(',');
const change=(selector,value)=>{const e=document.querySelector(selector);e.value=value;e.dispatchEvent(new Event('change',{bubbles:true}))};
if(visible()!=='Davi,Caio,Bia')throw Error('default priorities: '+visible());
change('[data-clientes-filtro]','todos');if(visible().split(',').length!==5)throw Error('all');
change('[data-clientes-ordem]','queda');if(visible()!=='Bia,Caio,Ana,Davi,Eva')throw Error('decline: '+visible());
change('[data-clientes-filtro]','10_20');if(visible()!=='Caio,Davi')throw Error('10-20');
change('[data-clientes-filtro]','mais_20');if(visible()!=='Davi')throw Error('21 days');
change('[data-clientes-filtro]','apenas_anterior');if(visible()!=='Bia')throw Error('absence');
change('[data-clientes-filtro]','reduziram');if(visible()!=='Caio')throw Error('reduction');
change('[data-clientes-filtro]','vencidos');change('[data-clientes-ordem]','atraso');if(visible()!=='Davi,Caio')throw Error('overdue');
change('[data-clientes-filtro]','todos');change('[data-clientes-ordem]','nome');if(visible()!=='Ana,Bia,Caio,Davi,Eva')throw Error('names');
document.querySelector('[data-nome=Davi]').remove();change('[data-clientes-filtro]','mais_20');
if(visible()!=='' || document.querySelector('[data-clientes-vazio]').hidden)throw Error('empty');
if(requests!==1)throw Error('unexpected requests');
return true;
'''
        self.assertTrue(SuspensionJavaScriptTests().evaluate(setup + script + scenario))


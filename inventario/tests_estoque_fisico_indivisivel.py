"""Fictitious products only, on the identity-checked disposable PostgreSQL."""
from decimal import Decimal as D
from django.contrib.auth import get_user_model
from django.db import connection, transaction, DatabaseError
from django.test import TestCase, TransactionTestCase, override_settings
from estoque.models import Produto, EstoqueFisicoIndivisivel, EventoEstoqueFisico, Funcionario
from estoque.services import estoque_fisico as fisico
from estoque.services.estoque_manual import conferir_ou_ajustar_estoque
from estoque.views import _baixar_estoque_produto, _devolver_estoque_produto
from . import services, ajustes
from .models import RodadaContagem, Inventario, ConfirmacaoContagem
from .tests import produto


@override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True, INVENTARIO_AJUSTES_HABILITADOS=True)
class FisicoTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('fisico-teste', '', 'teste')
        Inventario.objects.create(titulo='Reserva fictícia', criterio='manual', criado_por=self.user)
        self.funcionario = Funcionario.objects.create(nome='Contador fictício')

    def novo(self, total, fator=30):
        p = produto(nome='Pacotes fictícios de 1 KG', unidade_compra='FD',
            unidade_venda_2='KG', fator_conversao=fator, quantidade=0)
        fisico.autorizar(p.pk, self.user, 'Embalagem fechada de 1 KG comprovada no teste.')
        fisico.escrever(p.pk, saldo=total, evidencia={'teste': 'referencia_exata'})
        return p

    def assert_saldo(self, p, total):
        p.refresh_from_db()
        c = EstoqueFisicoIndivisivel.objects.get(pk=p.pk)
        self.assertEqual(c.saldo, total)
        self.assertEqual(p.quantidade, fisico.projetar(total, c.fator))
        evento = EventoEstoqueFisico.objects.get(controle=c, versao=c.versao)
        self.assertEqual(evento.depois, total)
        self.assertEqual(evento.base_depois, p.quantidade)

    def test_44_2_27_vendas_individuais_terminam_zero(self):
        for n in [44, 2, 27]:
            p = self.novo(n)
            baixas = D(0)
            for restante in range(n-1, -1, -1):
                r = _baixar_estoque_produto(p.pk, D(1), unidade='KG')
                baixas += r['estoque_movimentado']
                self.assert_saldo(p, restante)
            self.assertEqual(baixas, fisico.projetar(n, 30))
            with self.assertRaises(ValueError), transaction.atomic():
                _baixar_estoque_produto(p.pk, D(1), unidade='KG')

    def test_entradas_vendas_devolucoes_fardos_e_pacotes(self):
        p = self.novo(44)
        fisico.escrever(p.pk, quantidade=1, unidade='FD', evidencia={'fluxo': 'compra'})
        self.assert_saldo(p, 74)
        _baixar_estoque_produto(p.pk, D(1), unidade='FD')
        self.assert_saldo(p, 44)
        _baixar_estoque_produto(p.pk, D(1), unidade='KG')
        self.assert_saldo(p, 43)
        _devolver_estoque_produto(p.pk, D(1), unidade='KG')
        self.assert_saldo(p, 44)
        for _ in range(40):
            fisico.escrever(p.pk, quantidade=1, unidade='KG', evidencia={'fluxo': 'compra'})
            _baixar_estoque_produto(p.pk, D(1), unidade='KG')
        self.assert_saldo(p, 44)

    def contar(self, p, total):
        inv = services.criar_inventario(self.user, 'Conferência fictícia', 'manual', [p.pk])
        r = inv.itens.get().rodadas.get()
        acesso, _ = services.gerar_acesso(self.user, inv.pk, self.funcionario.pk, [r.pk])
        services.salvar_contagem(acesso.pk, r.pk, 0, str(total//30), str(total%30), True)
        return inv, RodadaContagem.objects.select_related('item__produto').get(pk=r.pk)

    def test_conferencia_preserva_contagem_e_movimentos_posteriores(self):
        for total in [44, 2, 27]:
            p = self.novo(total+3)
            inv, r = self.contar(p, total)
            original = ConfirmacaoContagem.objects.values().get(rodada=r)
            _baixar_estoque_produto(p.pk, D(1), unidade='KG')
            fisico.escrever(p.pk, quantidade=1, unidade='FD', evidencia={'fluxo': 'compra'})
            _devolver_estoque_produto(p.pk, D(1), unidade='KG')
            a = ajustes.avaliar(RodadaContagem.objects.select_related('item__produto').get(pk=r.pk))
            self.assertFalse(a['bloqueio'], a['bloqueio'])
            self.assertEqual(a['saldo_fisico'], str(total+30))
            self.assertEqual(a['resultante'], fisico.projetar(total+30, 30))
            token = ajustes.previa_atualizacao(inv.pk, [a])
            registros = ajustes.atualizar(self.user, inv.pk, token, True)
            self.assertEqual(registros[0].depois, a['resultante'])
            self.assert_saldo(p, total+30)
            self.assertEqual(original, ConfirmacaoContagem.objects.values().get(rodada=r))

    def test_ativacao_nao_arredonda_saldo_antigo_e_exige_referencia(self):
        p = produto(unidade_compra='FD', unidade_venda_2='KG', fator_conversao=30, quantidade=D('1.135'))
        fisico.autorizar(p.pk, self.user, 'Pacotes fechados confirmados.')
        p.refresh_from_db()
        self.assertEqual(p.quantidade, D('1.135'))
        with self.assertRaises(ValueError), transaction.atomic():
            _baixar_estoque_produto(p.pk, D(1), unidade='KG')
        inv, r = self.contar(p, 44)
        a = ajustes.avaliar(r)
        self.assertFalse(a['bloqueio'], a['bloqueio'])
        ajustes.atualizar(self.user, inv.pk, ajustes.previa_atualizacao(inv.pk, [a]), True)
        self.assert_saldo(p, 44)

    def test_peso_variavel_permanece_fracionario_e_sem_controle(self):
        p = produto(nome='Peso variável fictício', unidade_compra='KG', vende_fracionado=False,
            unidade_venda_2='', fator_conversao=0, quantidade=10)
        _baixar_estoque_produto(p.pk, D('.275'), unidade='KG')
        p.refresh_from_db()
        self.assertEqual(p.quantidade, D('9.725'))
        self.assertFalse(EstoqueFisicoIndivisivel.objects.filter(pk=p.pk).exists())

    def test_fluxo_completo_venda_e_compra(self):
        from django.utils import timezone
        from estoque.models import Compra, ItemCompra
        from estoque.services.vendas import criar_ou_atualizar_venda
        from estoque.views import _finalizar_compra_com_financeiro
        p = self.novo(2)
        compra = Compra.objects.create(data_compra=timezone.localdate(),
            data_vencimento=timezone.localdate(), tipo_pagamento='A prazo', total=10)
        ItemCompra.objects.create(compra=compra, produto=p, quantidade=1,
            unidade='FD', preco_unitario=10, valor_total=10)
        _finalizar_compra_com_financeiro(compra)
        self.assert_saldo(p, 32)
        _finalizar_compra_com_financeiro(compra)
        self.assert_saldo(p, 32)
        resultado = criar_ou_atualizar_venda(usuario=self.user, dados=dict(
            data_venda=timezone.localdate().isoformat(), tipo_pagamento='À vista',
            operador=self.user.get_username(), total='15.00',
            itens=[dict(produto_id=p.pk, produto_nome=p.nome, quantidade='1',
                        unidade='KG', preco_unitario='15.00')]))
        self.assertEqual(resultado.venda.itens.get().quantidade, 1)
        self.assert_saldo(p, 31)

    def test_correcao_compra_com_operandos_exatos(self):
        p = self.novo(44)
        fisico.corrigir_compra(p.pk, [(D(1),'FD')], [(D(29),'KG')],
            documento=123, usuario=self.user)
        self.assert_saldo(p, 43)
        with self.assertRaises(ValueError), transaction.atomic():
            fisico.corrigir_compra(p.pk, [(D('3.990'),'KG')], [(D(4),'KG')],
                documento=123, usuario=self.user)

    def test_venda_originada_de_pedido_usa_quantidade_fisica(self):
        from django.utils import timezone
        from estoque.models import Pedido
        from estoque.services.vendas import criar_ou_atualizar_venda
        p = self.novo(2)
        pedido = Pedido.objects.create(data_pedido=timezone.localdate(), total=30)
        from estoque.models import ItemPedido
        ItemPedido.objects.create(pedido=pedido, produto=p, quantidade=2, unidade="KG", preco_unitario=15, valor_total=30)
        resultado = criar_ou_atualizar_venda(usuario=self.user, dados=dict(
            pedido_id=pedido.pk, data_venda=timezone.localdate().isoformat(),
            tipo_pagamento='À vista', operador=self.user.get_username(), total='30.00',
            itens=[dict(produto_id=p.pk, produto_nome=p.nome, quantidade='2',
                        unidade='KG', preco_unitario='15.00')]))
        self.assertEqual(resultado.venda.itens.get().quantidade, 2)
        self.assert_saldo(p, 0)

    def test_marco_sem_diferenca_e_reenvio_nao_movimentam_estoque(self):
        from .models import MovimentoObservado
        p = self.novo(27)
        inv, r = self.contar(p, 27)
        a = ajustes.avaliar(r)
        self.assertFalse(a['bloqueio'], a['bloqueio'])
        observados = MovimentoObservado.objects.filter(produto=p).count()
        token = ajustes.previa_atualizacao(inv.pk, [a])
        ajustes.atualizar(self.user, inv.pk, token, True)
        eventos = EventoEstoqueFisico.objects.filter(controle_id=p.pk).count()
        ajustes.atualizar(self.user, inv.pk, token, True)
        self.assertEqual(EventoEstoqueFisico.objects.filter(controle_id=p.pk).count(), eventos)
        self.assertEqual(MovimentoObservado.objects.filter(produto=p).count(), observados)
        self.assert_saldo(p, 27)

    def test_migration_preparada_corresponde_as_protecoes_testadas(self):
        from importlib import import_module
        from estoque.services.estoque_fisico_sql import SQL, REVERSE
        migration = import_module('estoque.migrations.0139_estoque_fisico_indivisivel')
        self.assertEqual(migration.SQL, SQL)
        self.assertEqual(migration.REVERSE, REVERSE)

    def test_historico_distingue_efeito_fisico_exato_de_projecao_decimal(self):
        from fractions import Fraction
        from .models import MovimentoObservado
        from .saldo_documental import movimento
        p = self.novo(44)
        _baixar_estoque_produto(p.pk, D(1), unidade='KG')
        m = MovimentoObservado.objects.filter(produto=p).latest('sequencia')
        linha = dict(fonte='digital', pk=m.pk, quantidade=D(1), unidade='KG')
        fisico.enriquecer_historico([linha], p.pk, {})
        prova = linha['operacao_historica']
        self.assertEqual(prova['exato'], Fraction(-1,30))
        self.assertEqual(prova['operacional'], D('-.034'))
        self.assertEqual(linha['quantidade_fisica_antes'], 44)
        self.assertEqual(linha['quantidade_fisica_depois'], 43)
        self.assertEqual(movimento(linha)[1], 'FD')
        self.assert_saldo(p, 43)

    def test_snapshot_da_edicao_preserva_a_projecao_do_saldo_fisico(self):
        from estoque.views import _snapshot_item_venda_quantidade_atual
        p = self.novo(44)
        original = _baixar_estoque_produto(p.pk, D(1), unidade='KG')
        p.refresh_from_db()
        self.assertEqual(_snapshot_item_venda_quantidade_atual(p, D(1), 'KG'), original)

    def test_desativado_nao_consulta_tabelas_novas_nem_permite_escrita(self):
        with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=False):
            with self.assertNumQueries(0):
                self.assertIsNone(fisico.controle(219))
            with self.assertRaisesMessage(ValueError, 'desabilitado'), transaction.atomic():
                fisico.escrever(219, saldo=44)

    def test_protecao_banco_auditoria_rollback_e_escritas_sem_fluxo(self):
        p = self.novo(2)
        with self.assertRaises(ValueError), transaction.atomic():
            Produto.objects.filter(pk=p.pk).update(quantidade=0)
        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as c:
            c.execute('UPDATE estoque_produto SET quantidade=0 WHERE id=%s', [p.pk])
        with self.assertRaises(DatabaseError), transaction.atomic():
            EventoEstoqueFisico.objects.filter(controle_id=p.pk).update(evidencia={})
        with self.assertRaises(ValueError), transaction.atomic():
            _baixar_estoque_produto(p.pk, D('.5'), unidade='KG')
        self.assert_saldo(p, 2)
        try:
            with transaction.atomic():
                _baixar_estoque_produto(p.pk, D(1), unidade='KG')
                raise RuntimeError('Falha simulada após baixa')
        except RuntimeError:
            pass
        self.assert_saldo(p, 2)

    def test_ajuste_manual_canonico_e_rejeicao_de_aproximacao(self):
        p = self.novo(44)
        conferir_ou_ajustar_estoque(p.pk, 'ajuste', fisico.projetar(2,30),
            motivo='Teste de referência física', usuario=self.user)
        self.assert_saldo(p, 2)
        with self.assertRaises(ValueError), transaction.atomic():
            conferir_ou_ajustar_estoque(p.pk, 'ajuste', D('.034'), motivo='Inválido', usuario=self.user)

    def test_un_discretas_existentes_tambem_acumulam_residuo_sem_ampliar_escopo(self):
        for nome, fator in [('Skol fictícia',12), ('Coca-Cola fictícia',6), ('Óleo fictício',20)]:
            p = produto(nome=nome, unidade_compra='PCT', unidade_venda_2='UN',
                fator_conversao=fator, quantidade=1)
            baixas = fator-1 if fator == 6 else fator
            for _ in range(baixas):
                _baixar_estoque_produto(p.pk, D(1), unidade='UN')
            p.refresh_from_db()
            self.assertEqual(p.quantidade, D(1)-fisico.projetar(1,fator)*baixas)
            if fator == 6:
                with self.assertRaisesMessage(ValueError, 'Estoque insuficiente'), transaction.atomic():
                    _baixar_estoque_produto(p.pk, D(1), unidade='UN')
            self.assertFalse(EstoqueFisicoIndivisivel.objects.filter(pk=p.pk).exists())


@override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True)
class FisicoConcorrenciaTests(TransactionTestCase):
    def test_duas_baixas_concorrentes_nao_perdem_pacotes(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections
        user = get_user_model().objects.create_superuser('concorrencia-fisica', '', 'teste')
        p = produto(unidade_compra='FD', unidade_venda_2='KG', fator_conversao=30, quantidade=0)
        fisico.autorizar(p.pk, user, 'Pacotes de 1 KG comprovados no teste.')
        fisico.escrever(p.pk, saldo=2, evidencia={'teste': 'referencia'})
        barreira = Barrier(2)

        def baixar():
            close_old_connections()
            try:
                barreira.wait(timeout=10)
                return fisico.escrever(p.pk, quantidade=1, unidade='KG', sinal=-1)[1]
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: baixar(), range(2)))
        self.assertCountEqual(resultados, [D('.033'), D(0)])
        self.assertEqual(EstoqueFisicoIndivisivel.objects.get(pk=p.pk).saldo, 0)
        p.refresh_from_db()
        self.assertEqual(p.quantidade, 0)


class MigrationFisicaTests(TransactionTestCase):
    def test_migration_aditiva_executada_somente_no_banco_descartavel(self):
        from django.apps import apps
        from django.db.migrations.state import ProjectState
        from django.db.migrations.executor import MigrationExecutor
        from django.db.migrations.recorder import MigrationRecorder
        from importlib import import_module
        from estoque.services.estoque_fisico_sql import REVERSE
        self.assertFalse(EstoqueFisicoIndivisivel.objects.exists())
        # The runner has already installed equivalent fixture tables. Remove
        # only the two empty fixture tables, then execute the prepared migration.
        with connection.cursor() as cursor:
            cursor.execute(REVERSE)
        with connection.schema_editor() as editor:
            editor.delete_model(EventoEstoqueFisico)
            editor.delete_model(EstoqueFisicoIndivisivel)
        state = ProjectState.from_apps(apps)
        state.remove_model('estoque', 'eventoestoquefisico')
        state.remove_model('estoque', 'estoquefisicoindivisivel')
        migration = import_module('estoque.migrations.0139_estoque_fisico_indivisivel').Migration(
            '0139_estoque_fisico_indivisivel', 'estoque')
        try:
            MigrationExecutor(connection).apply_migration(state, migration)
        finally:
            # This runner bootstraps schema without migration history. Do not
            # leave a lone applied leaf that would falsify another test's graph.
            MigrationRecorder(connection).record_unapplied('estoque', migration.name)
        self.assertFalse(EstoqueFisicoIndivisivel.objects.exists())
        with connection.cursor() as cursor:
            cursor.execute("SELECT numeric_scale FROM information_schema.columns WHERE table_name='estoque_produto' AND column_name='quantidade'")
            self.assertEqual(cursor.fetchone()[0], 3)
            cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgname IN ('estoque_fisico_evento_imutavel','estoque_fisico_saldo_protegido','estoque_fisico_produto_protegido') AND tgenabled='O'")
            self.assertEqual(cursor.fetchone()[0], 3)

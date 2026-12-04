"""Finalization benchmarks and integrity checks on the guarded disposable PostgreSQL."""
import json
import os
import time
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.db import connection, transaction, DatabaseError
from django.test import RequestFactory, TransactionTestCase, override_settings

from estoque import views
from estoque.models import (Compra, ContaPagar, EventoEstoqueFisico, Fornecedor,
                            ItemCompra, MovimentoFinanceiro, Produto)
from estoque.services import decisoes_precos_compra, estoque_fisico
from inventario.models import MovimentoObservado


@override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True)
class FinalizacaoComprasDesempenhoTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        self.assertEqual(connection.settings_dict['USER'], 'inventario_fixture')
        self.user = get_user_model().objects.create_superuser('desempenho-compra', '', 'teste')
        self.fornecedor = Fornecedor.objects.create(nome='Fornecedor isolado')
        views._garantir_contas_financeiras_padrao()

    def preparar(self, tamanho, fisicos=0, prazo=False):
        compra = Compra.objects.create(
            fornecedor=self.fornecedor, status=Compra.STATUS_RASCUNHO,
            fechamento_token=uuid4().hex, data_compra=date(2026, 12, 4),
            tipo_pagamento='aprazo' if prazo else 'avista',
            data_vencimento=date(2027, 1, 4) if prazo else None)
        produtos, itens, custos, precos, escolhas = [], [], [], [], {}
        for n in range(tamanho):
            fisico = n < fisicos
            p = Produto.objects.create(
                nome=('Pacote indivisivel ' if fisico else 'Produto convencional ') + str(n),
                quantidade=0 if fisico else 100, unidade_compra='FD' if fisico else 'UN',
                unidade_venda_1='FD' if fisico else 'UN',
                unidade_venda_2='KG' if fisico else '', vende_fracionado=fisico,
                fator_conversao=30 if fisico else 1, preco_compra=60 if fisico else 5,
                preco_vista=90 if fisico else 9, preco_prazo=100 if fisico else 10,
                preco_compra_fracionado=2 if fisico else 0,
                preco_vista_fracionado=3 if fisico else 0,
                preco_prazo_fracionado=4 if fisico else 0)
            if fisico:
                estoque_fisico.autorizar(p.pk, self.user, 'Pacotes fechados de 1 KG, ensaio isolado.')
                estoque_fisico.escrever(p.pk, saldo=60, evidencia={'teste': 'referencia'})
            item = ItemCompra.objects.create(
                compra=compra, produto=p, quantidade=1 if fisico else 2,
                unidade='FD' if fisico else 'UN', preco_unitario=63 if fisico else 6,
                valor_total=63 if fisico else 12)
            produtos.append(p); itens.append(item); custos.append(str(p.pk))
            precos.append((p.pk, 'preco_vista', '105,00' if fisico else '11,00'))
            escolhas[f'p:{p.pk}'] = 'alterar'
        compra.total = sum((i.valor_total for i in itens), D('0'))
        compra.save(update_fields=['total'])
        previa = decisoes_precos_compra.preparar(compra, self.user)['previa']
        dados = dict(acao_compra='confirmar_financeiro', fornecedor_id=str(self.fornecedor.pk),
                     data_compra=str(compra.data_compra), tipo_pagamento=compra.tipo_pagamento,
                     data_vencimento='2027-01-04' if prazo else '', origem_caixa='0',
                     origem_reserva='0', origem_banco=str(compra.total),
                     previa_decisao_precos=previa, decisao_precos_compra='revisado',
                     decisoes_precos_itens=json.dumps(escolhas))
        dados.update({'produto_id[]': [str(p.pk) for p in produtos],
                      'quantidade[]': [str(i.quantidade) for i in itens],
                      'unidade[]': [i.unidade for i in itens],
                      'preco_unitario[]': [str(i.preco_unitario) for i in itens],
                      'atualizar_custo_produto_ids[]': custos,
                      'atualizar_preco_venda_campos[]': [f'{pid}:{campo}' for pid, campo, _ in precos]})
        for pid, campo, valor in precos:
            dados[f'novo_preco_venda_produto_{pid}_{campo}'] = valor
        return compra, produtos, dados

    def enviar(self, compra, dados):
        req = RequestFactory().post(f'/compras/{compra.pk}/finalizar/', dados,
                                    HTTP_ACCEPT='application/json', HTTP_X_COMPRA_DECISAO='1')
        req.user = self.user; req.session = {}; req._messages = FallbackStorage(req)
        return views.compra_finalizar(req, pk=compra.pk)

    def conferir(self, compra, produtos, fisicos, prazo):
        compra.refresh_from_db()
        self.assertEqual(compra.status, Compra.STATUS_FINALIZADA)
        self.assertTrue(compra.estoque_entrada_realizada)
        self.assertEqual(ContaPagar.objects.filter(compra=compra).count(), int(prazo))
        self.assertEqual(MovimentoFinanceiro.objects.filter(compra=compra).count(), int(not prazo))
        self.assertEqual(MovimentoObservado.objects.filter(origem='compra', referencia=f'Compra #{compra.pk}').count(), len(produtos))
        for n, p in enumerate(produtos):
            p.refresh_from_db()
            self.assertEqual(p.quantidade, D('3') if n < fisicos else D('102'))
            self.assertEqual(p.preco_compra, D('63') if n < fisicos else D('6'))
            self.assertEqual(p.preco_vista, D('105') if n < fisicos else D('11'))
            if n < fisicos:
                self.assertEqual(estoque_fisico.controle(p.pk).saldo, 90)

    def test_matriz_medicao_e_reenvios(self):
        resultados = []
        for nome, tamanho, fisicos, prazo in [
                ('pequena', 1, 0, False), ('dez_itens', 10, 0, False),
                ('grande', 40, 0, False), ('mista', 10, 2, False),
                ('a_prazo', 10, 0, True)]:
            amostras = []
            for _ in range(3):
                compra, produtos, dados = self.preparar(tamanho, fisicos, prazo)
                sql = []
                def medir(execute, comando, params, many, context):
                    inicio = time.perf_counter()
                    try:
                        return execute(comando, params, many, context)
                    finally:
                        sql.append({'sql': comando, 'ms': (time.perf_counter() - inicio) * 1000})
                inicio = time.perf_counter()
                with connection.execute_wrapper(medir):
                    resposta = self.enviar(compra, dados)
                tempo = (time.perf_counter() - inicio) * 1000
                self.assertEqual(resposta.status_code, 200, resposta.content)
                self.assertEqual(json.loads(resposta.content)['redirect'], '/compras/')
                self.conferir(compra, produtos, fisicos, prazo)
                self.enviar(compra, dados)
                self.conferir(compra, produtos, fisicos, prazo)
                amostras.append(dict(ms=tempo, comandos=len(sql), sql_ms=sum(r['ms'] for r in sql), sql=sql))
            resultados.append(dict(caso=nome, itens=tamanho, fisicos=fisicos, amostras=amostras))
        pasta = Path(__file__).resolve().parents[1] / 'artifacts/otimizacao-finalizacao-compras-20261204'
        pasta.mkdir(parents=True, exist_ok=True)
        fase = os.environ.get('COMPRA_DESEMPENHO_FASE', 'validacao')
        self.assertIn(fase, ('antes', 'depois', 'validacao'))
        (pasta / (fase + '.json')).write_text(json.dumps(resultados, indent=2), encoding='utf8')

    def test_falha_financeira_reverte_estoque_precos_e_auditoria(self):
        compra, produtos, dados = self.preparar(4, fisicos=2)
        eventos = EventoEstoqueFisico.objects.count()
        ids_itens = list(compra.itens.values_list('pk', flat=True))
        with patch('estoque.views._registrar_movimentos_compra_a_vista', side_effect=ValueError('Falha simulada.')):
            resposta = self.enviar(compra, dados)
        self.assertEqual(resposta.status_code, 400)
        compra.refresh_from_db()
        self.assertEqual(compra.status, Compra.STATUS_RASCUNHO)
        self.assertFalse(compra.estoque_entrada_realizada)
        self.assertEqual(list(compra.itens.values_list('pk', flat=True)), ids_itens)
        self.assertFalse(compra.itens.exclude(alteracoes_precos={}).exists())
        self.assertEqual(EventoEstoqueFisico.objects.count(), eventos)
        self.assertFalse(MovimentoObservado.objects.filter(origem='compra', referencia=f'Compra #{compra.pk}').exists())
        self.assertFalse(MovimentoFinanceiro.objects.filter(compra=compra).exists())
        for n, p in enumerate(produtos):
            p.refresh_from_db()
            self.assertEqual(p.quantidade, D('2') if n < 2 else D('100'))
            self.assertEqual(p.preco_compra, D('60') if n < 2 else D('5'))
            if n < 2:
                self.assertEqual(estoque_fisico.controle(p.pk).saldo, 60)
        self.assertEqual(self.enviar(compra, dados).status_code, 200)
        self.conferir(compra, produtos, 2, False)

    def test_escritores_nao_auditados_continuam_bloqueados(self):
        _, produtos, _ = self.preparar(1, fisicos=1)
        p = produtos[0]
        with self.assertRaises(ValueError), transaction.atomic():
            Produto.objects.filter(pk=p.pk).update(quantidade=99)
        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('UPDATE estoque_produto SET quantidade=99 WHERE id=%s', [p.pk])
        self.assertEqual(estoque_fisico.controle(p.pk).saldo, 60)

    def test_entrada_em_lote_exige_transacao_e_unidade_correta(self):
        compra, produtos, _ = self.preparar(1, fisicos=1)
        itens = list(compra.itens.all())
        with self.assertRaises(ValueError):
            estoque_fisico.entradas_compra(itens, compra.pk)
        itens[0].unidade = 'UN'
        with self.assertRaises(ValueError), transaction.atomic():
            estoque_fisico.entradas_compra(itens, compra.pk)
        self.assertEqual(estoque_fisico.controle(produtos[0].pk).saldo, 60)

    def test_catalogo_reentrante_preserva_savepoint_e_nao_vaza(self):
        from django.test.utils import CaptureQueriesContext
        from estoque.services.precos_vinculados import bloquear_catalogo
        nome = self.fornecedor.nome
        with bloquear_catalogo():
            try:
                with bloquear_catalogo():
                    Fornecedor.objects.filter(pk=self.fornecedor.pk).update(nome='Reverter')
                    raise ValueError('Falha interna.')
            except ValueError:
                pass
            self.fornecedor.refresh_from_db()
            self.assertEqual(self.fornecedor.nome, nome)
        with CaptureQueriesContext(connection) as consultas:
            with bloquear_catalogo():
                pass
        self.assertTrue(any('estoque_controleprecosvinculados' in q['sql'] and
                            'FOR UPDATE' in q['sql'] for q in consultas))

    def test_peso_variavel_convencional_preserva_fracao(self):
        compra, produtos, dados = self.preparar(1)
        p = produtos[0]
        p.unidade_compra = p.unidade_venda_1 = 'KG'
        p.save(update_fields=['unidade_compra', 'unidade_venda_1'])
        compra.itens.update(unidade='KG', quantidade=D('2.5'), valor_total=15)
        compra.total = D('15'); compra.save(update_fields=['total'])
        dados['unidade[]'] = ['KG']; dados['quantidade[]'] = ['2,5']
        dados['origem_banco'] = '15,00'
        dados['previa_decisao_precos'] = decisoes_precos_compra.preparar(compra, self.user)['previa']
        resposta = self.enviar(compra, dados)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        p.refresh_from_db()
        self.assertEqual(p.quantidade, D('102.5'))
        self.assertIsNone(estoque_fisico.controle(p.pk))

    def test_finalizacao_com_precos_vinculados_preserva_autoria_e_reenvio(self):
        from estoque.models import GrupoProdutoVinculado, MembroGrupoProduto, AlteracaoPrecoVinculado
        from estoque.services.precos_vinculados import diagnosticar_grupo, regularizar_grupo
        compra, produtos, dados = self.preparar(2)
        grupo = GrupoProdutoVinculado.objects.create(nome='Grupo da compra isolada')
        for p in produtos:
            MembroGrupoProduto.objects.create(grupo=grupo, produto=p)
        previa = diagnosticar_grupo(list(grupo.produtos.all()))
        regularizar_grupo(grupo.pk, previa['versao_observada'], confirmar=True, operador=self.user)
        grupo.refresh_from_db()
        assinatura = diagnosticar_grupo(list(grupo.produtos.all()), validar_precos=False)['assinatura_precos']
        pid = produtos[0].pk
        dados['atualizar_preco_venda_campos[]'] = [f'{pid}:preco_vista']
        dados[f'versao_grupo_produto_{pid}'] = str(grupo.versao_precos)
        dados[f'confirmar_precos_produto_{pid}'] = '1'
        dados[f'destinatarios_precos_produto_{pid}'] = [str(p.pk) for p in produtos]
        dados[f'assinatura_precos_produto_{pid}'] = assinatura
        dados['previa_decisao_precos'] = decisoes_precos_compra.preparar(compra, self.user)['previa']
        dados['decisoes_precos_itens'] = json.dumps({f'g:{grupo.pk}': 'alterar'})
        eventos = AlteracaoPrecoVinculado.objects.count()
        resposta = self.enviar(compra, dados)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        self.conferir(compra, produtos, 0, False)
        self.assertEqual(AlteracaoPrecoVinculado.objects.count(), eventos + 1)
        self.enviar(compra, dados)
        self.conferir(compra, produtos, 0, False)
        self.assertEqual(AlteracaoPrecoVinculado.objects.count(), eventos + 1)

    def test_ativacao_fisica_concorrente_aguarda_entrada_bloqueada(self):
        from concurrent.futures import ThreadPoolExecutor, TimeoutError
        from threading import Event
        from django.db import close_old_connections, models
        p = Produto.objects.create(nome='Pacote a ativar no ensaio', quantidade=1,
                                   unidade_compra='FD', unidade_venda_1='FD',
                                   unidade_venda_2='KG', vende_fracionado=True,
                                   fator_conversao=30, preco_compra=60,
                                   preco_vista=90, preco_prazo=100)
        compra = Compra.objects.create(fornecedor=self.fornecedor, data_compra=date(2026,12,4))
        item = ItemCompra.objects.create(compra=compra, produto=p, quantidade=1,
                                         unidade='FD', preco_unitario=60, valor_total=60)
        bloqueado, liberar, ativando = Event(), Event(), Event()
        original = models.QuerySet.update
        def pausar(qs, **valores):
            if qs.model is Produto and 'quantidade' in valores:
                bloqueado.set()
                if not liberar.wait(10):
                    raise RuntimeError('Ensaio de concorrencia sem liberacao.')
            return original(qs, **valores)
        def entrada():
            close_old_connections()
            try:
                with transaction.atomic():
                    estoque_fisico.entradas_compra([item], compra.pk)
            finally:
                connection.close()
        def ativar():
            close_old_connections(); ativando.set()
            try:
                estoque_fisico.autorizar(p.pk, self.user, 'Pacote indivisivel, ensaio concorrente.')
            finally:
                connection.close()
        with patch.object(models.QuerySet, 'update', pausar), ThreadPoolExecutor(max_workers=2) as pool:
            primeira = pool.submit(entrada)
            try:
                self.assertTrue(bloqueado.wait(10))
                segunda = pool.submit(ativar)
                self.assertTrue(ativando.wait(10))
                with self.assertRaises(TimeoutError):
                    segunda.result(timeout=.2)
            finally:
                liberar.set()
            primeira.result(timeout=10); segunda.result(timeout=10)
        p.refresh_from_db()
        self.assertEqual(p.quantidade, D('2'))
        self.assertIsNone(estoque_fisico.controle(p.pk).saldo)

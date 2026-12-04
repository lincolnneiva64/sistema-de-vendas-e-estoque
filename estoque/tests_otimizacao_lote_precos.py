"""Price batching and durable, non-sensitive diagnostics on isolated PostgreSQL."""
import io
import itertools
import logging
from contextlib import contextmanager
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.db import connection
from django.http import JsonResponse
from django.test import TestCase, RequestFactory, override_settings

from .models import (Produto, ItemCompra, Compra, GrupoProdutoVinculado,
                     MembroGrupoProduto, AlteracaoPrecoVinculado)
from .services import diagnostico_finalizacao_compra as diag
from .services.precos_compra import aplicar_precos_compra_em_lote, restaurar_precos_compra
from .services.precos_vinculados import diagnosticar_grupo, regularizar_grupo
from .tests_desempenho_finalizacao_compras import FinalizacaoComprasDesempenhoTests as Fixture
from sistema.desempenho_compras_logging import ArquivoDesempenhoCompra, FormatoDesempenhoCompra


@override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=True)
class LotePrecosTests(TestCase):
    setUp = Fixture.setUp
    preparar = Fixture.preparar
    enviar = Fixture.enviar
    conferir = Fixture.conferir

    def test_snapshot_custo_preco_autoria_e_restauracao_independentes(self):
        compra, produtos, dados = self.preparar(3)
        self.assertEqual(self.enviar(compra, dados).status_code, 200)
        self.conferir(compra, produtos, 0, False)
        for item in compra.itens.select_related('produto'):
            p = item.produto
            self.assertEqual(set(item.alteracoes_precos), {'preco_compra', 'preco_vista', 'preco_venda'})
            for campo, registro in item.alteracoes_precos.items():
                self.assertEqual(p.autoria_precos[campo], registro['alteracao_id'])
                self.assertEqual(D(registro['novo']), getattr(p, campo))
            self.assertEqual(D(item.alteracoes_precos['preco_compra']['anterior']), D('5'))
            self.assertEqual(D(item.alteracoes_precos['preco_vista']['anterior']), D('9'))
            restaurar_precos_compra(item, p)
            p.refresh_from_db()
            self.assertEqual((p.preco_compra, p.preco_vista, p.preco_prazo), (D('5'), D('9'), D('10')))

    def test_comandos_repetidos_do_mesmo_produto_preservam_cadeia(self):
        compra, produtos, _ = self.preparar(1)
        item = compra.itens.get()
        aplicar_precos_compra_em_lote(compra, [
            dict(item=item, atualizacoes={'preco_compra': D('6')}),
            dict(item=item, atualizacoes={'preco_compra': D('7'), 'preco_vista': D('12')})])
        item.refresh_from_db(); produtos[0].refresh_from_db()
        self.assertEqual(D(item.alteracoes_precos['preco_compra']['anterior']), D('5'))
        self.assertEqual(D(item.alteracoes_precos['preco_compra']['novo']), D('7'))
        self.assertEqual(produtos[0].autoria_precos['preco_compra'], item.alteracoes_precos['preco_compra']['alteracao_id'])

    def test_falha_de_escrita_da_auditoria_reverte_precos(self):
        compra, produtos, _ = self.preparar(2)
        comandos = [dict(item=i, atualizacoes={'preco_compra': D('6')}) for i in compra.itens.all()]
        with patch('django.db.models.query.QuerySet.bulk_update', side_effect=RuntimeError('falha auditada')):
            with self.assertRaises(RuntimeError):
                aplicar_precos_compra_em_lote(compra, comandos)
        for p in produtos:
            p.refresh_from_db(); self.assertEqual(p.preco_compra, D('5'))
        self.assertFalse(compra.itens.exclude(alteracoes_precos={}).exists())

    def test_produtos_independentes_e_vinculados_na_mesma_compra(self):
        import json
        from .services import decisoes_precos_compra
        compra, produtos, dados = self.preparar(3)
        grupo = GrupoProdutoVinculado.objects.create(nome='Grupo misto isolado')
        for p in produtos[:2]:
            MembroGrupoProduto.objects.create(grupo=grupo, produto=p)
        previa = diagnosticar_grupo(list(grupo.produtos.all()))
        regularizar_grupo(grupo.pk, previa['versao_observada'], confirmar=True, operador=self.user)
        grupo.refresh_from_db()
        assinatura = diagnosticar_grupo(list(grupo.produtos.all()), validar_precos=False)['assinatura_precos']
        pid = produtos[0].pk
        dados['atualizar_preco_venda_campos[]'] = [f'{pid}:preco_vista', f'{produtos[2].pk}:preco_vista']
        dados[f'versao_grupo_produto_{pid}'] = str(grupo.versao_precos)
        dados[f'confirmar_precos_produto_{pid}'] = '1'
        dados[f'destinatarios_precos_produto_{pid}'] = [str(p.pk) for p in produtos[:2]]
        dados[f'assinatura_precos_produto_{pid}'] = assinatura
        dados['previa_decisao_precos'] = decisoes_precos_compra.preparar(compra, self.user)['previa']
        dados['decisoes_precos_itens'] = json.dumps({f'g:{grupo.pk}': 'alterar', f'p:{produtos[2].pk}': 'alterar'})
        eventos = AlteracaoPrecoVinculado.objects.count()
        self.assertEqual(self.enviar(compra, dados).status_code, 200)
        self.conferir(compra, produtos, 0, False)
        self.assertEqual(AlteracaoPrecoVinculado.objects.count(), eventos + 1)
        self.enviar(compra, dados)
        self.conferir(compra, produtos, 0, False)
        self.assertEqual(AlteracaoPrecoVinculado.objects.count(), eventos + 1)


class DiagnosticoPersistenteTests(TestCase):
    @contextmanager
    def arquivo(self):
        with TemporaryDirectory(prefix='metricas-compra-') as pasta:
            path = Path(pasta) / 'logs' / 'compras.log'
            handler = ArquivoDesempenhoCompra(path, maxBytes=2000, backupCount=2, encoding='utf8', delay=True)
            handler.setFormatter(FormatoDesempenhoCompra('%(asctime)sZ %(message)s'))
            console = io.StringIO()
            with patch.object(diag.logger, 'handlers', [handler, logging.StreamHandler(console)]):
                try:
                    yield path, handler, console
                finally:
                    handler.close()

    def test_persiste_tempos_itens_status_sem_sql_parametros_ou_corpo(self):
        with self.arquivo() as (path, _, console):
            segredo = 'PARAMETRO-SENSIVEL-NAO-REGISTRAR'
            @diag.diagnosticar_finalizacao_http
            def finalizar(request, pk):
                diag.etapa_finalizacao_compra('precos_venda', itens=3)
                with connection.cursor() as c:
                    c.execute('SELECT %s', [segredo])
                return JsonResponse({'conteudo': segredo})
            req = RequestFactory().post('/compra/', {'acao_compra':'confirmar_financeiro', 'observacao':segredo})
            relogio = itertools.count(0, .3)
            with patch.object(diag, 'perf_counter', side_effect=lambda: next(relogio)):
                with self.assertNumQueries(1):
                    self.assertEqual(finalizar(req, pk=123).status_code, 200)
            texto = path.read_text(encoding='utf8')
            self.assertIn('fim compra=123', texto)
            self.assertIn('consultas=1', texto)
            self.assertIn('itens=3 http=200', texto)
            self.assertIn('consulta_lenta', texto)
            self.assertNotIn(segredo, texto)
            self.assertNotIn('SELECT %s', texto)
            self.assertIsNone(diag._atual.get())
            self.assertIn('fim compra=123', console.getvalue())

    def test_falha_do_arquivo_nao_bloqueia_resposta_e_rotacao_limitada(self):
        with self.arquivo() as (path, handler, console):
            @diag.diagnosticar_finalizacao_http
            def finalizar(request, pk):
                return JsonResponse({'ok':True})
            req = RequestFactory().post('/compra/', {'acao_compra':'confirmar_financeiro'})
            with patch.object(handler, '_open', side_effect=OSError('disco indisponivel')):
                with self.assertNumQueries(0):
                    self.assertEqual(finalizar(req, pk=123).status_code, 200)
            self.assertIn('fim compra=123', console.getvalue())
            for _ in range(30): finalizar(req, pk=123)
            self.assertLessEqual(len(list(path.parent.glob('compras.log*'))), 3)
            self.assertIsNone(diag._atual.get())

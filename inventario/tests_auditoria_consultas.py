"""Read-path measurements on synthetic data; not an increased query budget."""
from collections import Counter
import json
import os
from pathlib import Path
import traceback

from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from . import ajustes, views
from .tests_ajustes import AjustesFixture


@override_settings(INVENTARIO_AJUSTES_HABILITADOS=True)
class AuditoriaConsultasTests(AjustesFixture, TestCase):
    def medir(self, acao):
        consultas = []
        def registrar(execute, sql, params, many, context):
            pilha = [f'{Path(f.filename).name}:{f.lineno}:{f.name}'
                for f in traceback.extract_stack() if 'inventario' in Path(f.filename).parts
                and not Path(f.filename).name.startswith('tests_')]
            consultas.append(dict(sql=' '.join(sql.split()), origem=pilha[-1] if pilha else 'Django'))
            return execute(sql, params, many, context)
        with connection.execute_wrapper(registrar):
            resultado = acao()
        self.assertTrue(all(q['sql'].startswith('SELECT') for q in consultas))
        grupos = Counter((q['origem'], q['sql']) for q in consultas)
        return resultado, dict(total=len(consultas), grupos=[dict(origem=o, sql=s, quantidade=n)
            for (o, s), n in grupos.most_common()])

    def test_mede_origens_sem_alterar_limites_ou_servicos(self):
        self.assertEqual(connection.settings_dict['NAME'], 'inventario_confiabilidade')
        self.assertEqual(connection.settings_dict['HOST'], '127.0.0.1')
        outra = self.segunda()
        modal = reverse('inventario:ajustes_modal', args=[self.inv.pk])
        medidas = {}
        for tamanho in (2, 30, 100):
            for _ in range(tamanho - self.inv.itens.count()):
                self.segunda()
            self.client.get(modal)  # Warm session/auth before the measured request.
            resposta, medidas[f'status_{tamanho}'] = self.medir(lambda: self.client.get(modal))
            self.assertEqual(resposta.status_code, 200)
            resposta, medidas[f'detalhe_{tamanho}'] = self.medir(lambda: self.client.get(
                reverse('inventario:detalhe', args=[self.inv.pk])))
            self.assertEqual(resposta.status_code, 200)
            linhas = views.linhas_revisao(self.inv)
            _, medidas[f'projecao_{tamanho}_sem_aplicados'] = self.medir(lambda: ajustes.projetar_resultado(linhas))
        previa = ajustes.previa_atualizacao(self.inv.pk, [self.avaliar(self.rodada), self.avaliar(outra)])
        ajustes.atualizar(self.usuario, self.inv.pk, previa, True)
        linhas = views.linhas_revisao(self.inv)
        _, medidas['projecao_100_com_dois_aplicados'] = self.medir(lambda: ajustes.projetar_resultado(linhas))
        destino = Path('diagnostics/auditoria-suite-consultas')
        destino.mkdir(parents=True, exist_ok=True)
        (destino / 'consultas.json').write_text(json.dumps(medidas, ensure_ascii=False, indent=2), encoding='utf-8')
        rotulo = os.environ.get('INVENTARIO_MEDICAO_ROTULO')
        if rotulo in {'antes', 'depois'}:
            (destino / f'consultas-{rotulo}.json').write_text(json.dumps(medidas, ensure_ascii=False, indent=2), encoding='utf-8')
        print('CONSULTAS_DIAGNOSTICO ' + json.dumps({k: v['total'] for k, v in medidas.items()}))

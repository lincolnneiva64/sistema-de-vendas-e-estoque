"""Medições pareadas locais, exclusivamente no PostgreSQL descartável."""
import json,subprocess,time
from pathlib import Path
from statistics import median
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from .tests_associacoes_comerciais import Base
from .models import Cliente,Produto,PreferenciaComercialCliente as P
from .services import recomendacoes_clientes as motor,preferencias_comerciais as preferencias


@override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class DesempenhoPreferenciasTests(Base,TestCase):
    def test_comparacao_pareada_volume_e_abertura_sem_preferencias(self):
        self.cli=Cliente.objects.create(nome='Benchmark isolado');self.cli.segmentos_comerciais.add(self.bar)
        self.salvar(afinidades={self.beb.pk:'principal'})
        produtos=Produto.objects.bulk_create([Produto(nome=f'Benchmark {n:03}',categoria=self.beb.nome,
            unidade_compra='UN',preco_compra=4,preco_vista=8,preco_prazo=9,quantidade=10) for n in range(500)])
        fonte=subprocess.check_output(['git','show','c5dc662bfb5198dbe45d912924e92b85799306ca:estoque/services/recomendacoes_clientes.py']).decode('utf-8')
        baseline={'__package__':'estoque.services'};exec(compile(fonte,'motor-publicado','exec'),baseline)
        medidas=[]
        for volume in (0,100,500):
            atuais=set(P.objects.values_list('produto_id',flat=True))
            P.objects.bulk_create([P(cliente=self.cli,produto=p,estado='suspenso',expira_em=timezone.now()-timedelta(days=1),origem_decisao='operador',usuario=self.user) for p in produtos[:volume] if p.pk not in atuais])
            for modulo in ('venda','pedido'):
                linha=dict(preferencias=volume,contexto=modulo)
                resultados={};amostras={nome:dict(tempos=[],sql=[]) for nome in ('antes','depois')}
                funcoes={'antes':baseline['oportunidades_produtos_cliente'],'depois':motor.oportunidades_produtos_cliente}
                for fn in funcoes.values():fn(self.cli.pk,contexto=modulo,completo=True)
                for repeticao in range(7):
                    for nome in (('antes','depois') if repeticao%2==0 else ('depois','antes')):
                        inicio=time.perf_counter()
                        with CaptureQueriesContext(connection) as q:r=funcoes[nome](self.cli.pk,contexto=modulo,completo=True)
                        amostras[nome]['tempos'].append((time.perf_counter()-inicio)*1000)
                        amostras[nome]['sql'].append(len(q));resultados[nome]=r
                for nome,a in amostras.items():linha[nome]=dict(mediana_ms=round(median(a['tempos']),3),sql=a['sql'])
                self.assertEqual(resultados['antes']['sugestoes'],resultados['depois']['sugestoes'])
                self.assertEqual(linha['depois']['sql'],linha['antes']['sql'])
                medidas.append(linha)
        with patch.object(preferencias,'fotografia',side_effect=AssertionError('Preferências na abertura')):
            with CaptureQueriesContext(connection) as q:r=self.client.get(reverse('estoque:vendas'))
        self.assertEqual(r.status_code,200)
        out=Path('artifacts/preferencias-comerciais-20261206');out.mkdir(parents=True,exist_ok=True)
        (out/'desempenho-local.json').write_text(json.dumps(dict(metodologia='PostgreSQL descartável local, 500 produtos, suspensões vencidas, sete pares alternados por cenário; sem latência Neon.',medidas=medidas,sql_abertura=len(q)),indent=2),encoding='utf-8')
        print('PREFERENCIAS_DESEMPENHO',json.dumps(medidas))

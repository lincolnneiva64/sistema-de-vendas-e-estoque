"""Medições repetíveis; dados e gravações somente no PostgreSQL descartável."""
import json,os,time,statistics
import subprocess
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.urls import reverse
from .tests_associacoes_comerciais import Base,produto
from .models import Cliente,Venda,ItemVenda
from .services import recomendacoes_clientes as svc


class DesempenhoMotorTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.cliente=Cliente.objects.create(nome='Cliente benchmark')
        self.cliente.segmentos_comerciais.add(self.bar)
        self.salvar(afinidades={self.beb.pk:'principal'})
        self.produtos=[produto('Benchmark %03d'%i) for i in range(80)]
        self.hoje=timezone.localdate()
        for i in range(40):
            v=Venda.objects.create(cliente=self.cliente,data_venda=self.hoje-timedelta(days=i),tipo_pagamento='Pix',total=40)
            ItemVenda.objects.bulk_create([ItemVenda(venda=v,produto=p,quantidade=1,unidade='UN',preco_unitario=8,valor_total=8)
                                          for p in self.produtos[(i%12)*5:(i%12)*5+5]])

    def medir(self,fn):
        fn()  # Aquecer carregamento de módulos/templates, sem cache de dados.
        amostras=[];sql=[]
        for _ in range(3):
            with CaptureQueriesContext(connection) as q:
                start=time.perf_counter();fn();amostras.append(time.perf_counter()-start)
            sql.append(len(q))
        return dict(mediana_ms=round(statistics.median(amostras)*1000,3),sql=sql)

    def test_comparacao_repetivel(self):
        resultado={}
        with patch.object(svc,'recomendar_produtos_cliente',wraps=svc.recomendar_produtos_cliente) as habitual, \
             patch.object(svc,'oportunidades_produtos_cliente',side_effect=AssertionError('Oportunidades na abertura')) as oportunidades:
            resultado['abertura_vendas']=self.medir(lambda:self.client.get(reverse('estoque:vendas')))
            habitual.assert_not_called()
            oportunidades.assert_not_called()
        for flag in (False,True):
            with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=flag):
                resultado['habituais_fisico_'+str(flag)]=self.medir(lambda:svc.recomendar_produtos_cliente(self.cliente.pk,hoje=self.hoje,contexto='venda'))
                if hasattr(svc,'oportunidades_produtos_cliente'):
                    resultado['oportunidades_fisico_'+str(flag)]=self.medir(lambda:svc.oportunidades_produtos_cliente(self.cliente.pk,hoje=self.hoje,contexto='venda'))
        pasta=Path('artifacts/motor-comercial-20261206');pasta.mkdir(parents=True,exist_ok=True)
        rotulo=os.environ.get('MOTOR_BENCH_ROTULO','atual')
        (pasta/(rotulo+'.json')).write_text(json.dumps(resultado,indent=2),encoding='utf8')
        self.assertEqual(len(set(resultado['abertura_vendas']['sql'])),1)
        self.assertEqual(resultado['abertura_vendas']['sql'],[8,8,8])

    def test_comparacao_alternada_mesmo_processo(self):
        from django.template import engines,loader
        from django.template.backends.django import Template
        backend=engines['django']
        caminho='estoque/templates/estoque/vendas_layout_teste.html'
        antigo=subprocess.check_output(['git','show','HEAD:'+caminho]).decode('utf8')
        templates={'antes':Template(backend.engine.from_string(antigo),backend),
                   'depois':Template(backend.engine.from_string(Path(caminho).read_text(encoding='utf8')),backend)}
        fonte=subprocess.check_output(['git','show','HEAD:estoque/services/recomendacoes_clientes.py']).decode('utf8')
        modulo={'__package__':'estoque.services'};exec(compile(fonte,'recomendacoes-publicadas','exec'),modulo)
        get_template=loader.get_template
        dados={etapa:{nome:[] for nome in ('abertura','habituais','habituais_fisico')} for etapa in templates}
        def executar(etapa):
            template=templates[etapa]
            def selecionar(nome,using=None):
                return template if nome=='estoque/vendas_layout_teste.html' else get_template(nome,using)
            with patch('django.template.loader.get_template',side_effect=selecionar):
                with CaptureQueriesContext(connection) as q:
                    start=time.perf_counter();r=self.client.get(reverse('estoque:vendas'));ms=(time.perf_counter()-start)*1000
                self.assertEqual(r.status_code,200);dados[etapa]['abertura'].append((ms,len(q)))
            fn=modulo['recomendar_produtos_cliente'] if etapa=='antes' else svc.recomendar_produtos_cliente
            for flag,nome in ((False,'habituais'),(True,'habituais_fisico')):
                with override_settings(ESTOQUE_FISICO_INDIVISIVEL_HABILITADO=flag),CaptureQueriesContext(connection) as q:
                    start=time.perf_counter();fn(self.cliente.pk,hoje=self.hoje,contexto='venda');ms=(time.perf_counter()-start)*1000
                dados[etapa][nome].append((ms,len(q)))
        for i in range(9):
            for etapa in (('antes','depois') if i%2==0 else ('depois','antes')):executar(etapa)
        resumo={e:{n:dict(mediana_ms=round(statistics.median(v[0] for v in valores[2:]),3),
                         sql=sorted(set(v[1] for v in valores[2:]))) for n,valores in grupos.items()}
                for e,grupos in dados.items()}
        p=Path('artifacts/motor-comercial-20261206');p.mkdir(exist_ok=True)
        (p/'comparacao-alternada.json').write_text(json.dumps(resumo,indent=2),encoding='utf8')
        self.assertEqual(resumo['antes']['abertura']['sql'],resumo['depois']['abertura']['sql'])

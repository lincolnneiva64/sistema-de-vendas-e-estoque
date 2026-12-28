from statistics import median
from time import perf_counter
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from . import tests_servico_vendas as venda, models as m


class Medir(TestCase):
    setUp=venda.ContratoGravarVendaTests.setUp
    postar=venda.ContratoGravarVendaTests.postar

    def test_tempo(self):
        self.usuario.is_superuser=True
        self.usuario.is_staff=True
        self.usuario.save()
        m.Produto.objects.filter(pk=self.produto.pk).update(quantidade=200)
        for pagina in ('/pedidos/criar/','/vendas/','gravar'):
            tempos=[]
            comandos=[]
            for i in range(7):
                with CaptureQueriesContext(connection) as sql:
                    inicio=perf_counter()
                    r=self.postar() if pagina=='gravar' else self.client.get(pagina,secure=True)
                    dt=1000*(perf_counter()-inicio)
                self.assertEqual(r.status_code,200)
                if i:
                    tempos.append(dt)
                    comandos.append(len(sql))
            print('MEDIANA',pagina,round(median(tempos),2),median(comandos))
        if hasattr(m,'Atendimento'):
            self.assertEqual(m.Atendimento.objects.count(),7)

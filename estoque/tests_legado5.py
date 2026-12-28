"""Usa HTML e JS do SHA de referência no cliente de teste. Descarga no piloto."""
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory
from copy import deepcopy
from django.conf import settings
from django.test import override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from offline import tests_descarga_rua as rua

REV='832fc15f382f25d9854b956da44481688fb75b47'


@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class Legado(rua.Common,StaticLiveServerTestCase):
    def open(self,chrome):
        tmp=Path(self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True)))
        def ler(path):
            return subprocess.check_output(['git','--no-optional-locks','-C',os.environ.get('COMERCIAL_GIT_TESTES',str(Path(__file__).resolve().parents[1])),'show',REV+':'+path])
        for nome in ('offline/rua-pedidos.js','offline/rua-descarga.js','offline/online-only.js',
                     'estoque/oportunidades-comerciais.js','estoque/sugestoes-venda.js'):
            f=tmp/nome
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(ler('static/'+nome))
        config=deepcopy(settings.TEMPLATES)
        old={'estoque/'+n:ler('estoque/templates/estoque/'+n).decode('utf8') for n in
             ('pedido_criar.html','vendas_layout_teste.html','includes/pedido_decisao.html')}
        config[0]['APP_DIRS']=False
        config[0]['OPTIONS']['loaders']=[('django.template.loaders.locmem.Loader',old),'django.template.loaders.filesystem.Loader','django.template.loaders.app_directories.Loader']
        self.antigo=override_settings(TEMPLATES=config,STATICFILES_DIRS=[tmp,*settings.STATICFILES_DIRS])
        self.antigo.enable()
        self.addCleanup(self.encerrar)
        return rua.DescargaRuaBrowserTests.open(self,chrome)

    def encerrar(self):
        if self.antigo:
            self.antigo.disable()
            self.antigo=None

    loaded=rua.DescargaRuaBrowserTests.loaded

    def prepare(self,tab):
        self.assertTrue(tab.evaluate("(async()=>typeof (await import('/static/offline/rua-pedidos.js')).visita==='undefined')()"))
        resultado=rua.DescargaRuaBrowserTests.prepare(self,tab)
        self.encerrar()
        return resultado

    def test_transicao(self):
        rua.DescargaRuaBrowserTests.test_resposta_perdida_reabertura_sem_rede_e_reenvio_sem_duplicidade(self)
        self.assertEqual(rua.m.Atendimento.objects.filter(rua=True,pedido__isnull=False).count(),1)

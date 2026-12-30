"""Concorrência e equivalência da carga, sem usar o banco operacional."""
import base64,gzip,hashlib,json,subprocess,time
import os,sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import ModuleType
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from uuid import uuid4
from django.http import JsonResponse
from django.test import LiveServerTestCase,SimpleTestCase,override_settings
from . import rua,rua_recursos
from . import tests_modo_rua as prev

class EquivalenciaTests(SimpleTestCase):
 def test_analise_reutiliza_blocos_sem_perder_urls_e_rejeita_dependencias_externas(self):
  from .rua_recursos import AnalisePaginas
  scan=AnalisePaginas()
  bloco='<script src="/static/a.js">const x="/static/b.css";</script><style>x{color:red}</style>'
  first=scan.analisar(bloco+'<a href="/pedidos/">P</a>')
  self.assertEqual(first,(['/pedidos/'],{'/static/a.js','/static/b.css'}))
  size=len(scan.cache)
  self.assertEqual(scan.analisar(bloco+'<a href="/">P</a>'),(['/'],first[1]))
  self.assertEqual(len(scan.cache),size)
  with self.assertRaises(ValueError):scan.analisar('<script src="https://externo.invalid/x.js"></script>')

 def test_preselecao_de_ancoras_preserva_parser_atributos_entidades_e_comentarios(self):
  html='''<table><tr><td>Sem link</td></tr></table><!-- <a href="/inexistente/"> -->
  <A title="maior > menor" HREF='/pedidos/?a=1&amp;b=2'>Pedido</A>
  <abbr>texto</abbr><a href=/clientes/consulta/>Cliente</a><a href="#local">local</a>'''
  parser=rua_recursos.LinksConsulta();parser.feed(html)
  self.assertEqual(rua_recursos.links_consulta(html),parser.links)
 def test_manifesto_e_links_preservados_com_processamento_pagina_a_pagina(self):
  # Compara com a implementação publicada, não com uma cópia da regra nova.
  original=ModuleType('recursos_publicados')
  exec(subprocess.check_output(['git','show','c5289f7f08137b229f93dc2ea5c6c9dd90bcce14:offline/rua_recursos.py']),original.__dict__)
  def data():
   raw=b'<html><a href="/">Painel</a><a href="/pedidos/">Pedidos</a></html>'
   page=dict(gzip=base64.b64encode(gzip.compress(raw)).decode(),bytes=len(raw),sha256='teste')
   return dict(paginas={'/':page,'/pedidos/':page},permissions=['estoque.view_pedido'])
  before,after=data(),data()
  with override_settings(DEBUG=True):
   esperado=original.recursos(before,lambda:b'shell')
   atual=rua_recursos.recursos(after,lambda:b'shell')
   # Recursos incorporados após c5289f7f, incluindo as listas de 55536249.
   for url in ('/static/offline/rua-conteudo.js','/static/estoque/checklist-quantidades.js',
               '/static/offline/rua-listas.js','/static/offline/rua-comprovantes.js'):
    raw=original.arquivo(url)
    esperado.append(dict(url=url,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
   self.assertEqual(sorted(esperado,key=lambda r:r['url']),sorted(atual,key=lambda r:r['url']))
  self.assertEqual(before['navegacao_integridade'],after['navegacao_integridade'])
  self.assertEqual(after['navegacao_integridade']['destinos_consulta_verificados'],2)
 def test_configuracao_de_producao_reserva_concorrencia_sem_multiplicar_processos(self):
  from sistema import gunicorn_config as config
  self.assertEqual((config.workers,config.worker_class,config.threads,config.timeout),(1,'gthread',2,120))

@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ConcorrenciaTests(prev.Fixtures,LiveServerTestCase):
 def test_admissao_entre_processos_com_lock_transacional_e_liberacao(self):
  from django.db import connection
  cfg=connection.settings_dict
  self.assertEqual(cfg['HOST'],'127.0.0.1');self.assertEqual(cfg['NAME'],'inventario_confiabilidade')
  code='''import sys,os,json,psycopg2
from pathlib import Path
c=psycopg2.connect(**json.loads(sys.argv[1]));c.autocommit=True
with c.cursor() as q:
 q.execute("SELECT current_setting('data_directory')")
 assert Path(q.fetchone()[0]).resolve()==Path(os.environ['INVENTARIO_CONFIABILIDADE_PG_DATA']).resolve()
c.autocommit=False
with c.cursor() as q:
 q.execute('SET TRANSACTION READ ONLY')
 q.execute('SELECT pg_advisory_xact_lock(%s)',[0x4D4F444F525541])
print('LOCKED',flush=True)
sys.stdin.read(1)
c.rollback();c.close()
'''
  p=subprocess.Popen([sys.executable,'-B','-c',code,json.dumps(dict(host=cfg['HOST'],port=cfg['PORT'],dbname=cfg['NAME'],user=cfg['USER']))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
  try:
   self.assertEqual(p.stdout.readline().strip(),'LOCKED')
   with patch('offline.rua._snapshot',return_value=JsonResponse({'ok':True})) as prepare:
    response=self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())})
    self.assertEqual(response.status_code,429);prepare.assert_not_called()
  finally:
   p.communicate('x',timeout=10)
  with patch('offline.rua._snapshot',return_value=JsonResponse({'ok':True})) as prepare:
   self.assertEqual(self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())}).status_code,200)
   prepare.assert_called_once()
 def get(self,path):
  req=Request(self.live_server_url+path,headers={'Cookie':'sessionid='+self.client.cookies['sessionid'].value})
  return urlopen(req,timeout=15)
 def test_segunda_carga_recusada_sem_bloquear_sondagem_e_painel(self):
  entered,release=Event(),Event()
  def preparar(*args):
   entered.set()
   if not release.wait(12):raise RuntimeError('Teste não liberou a preparação')
   return JsonResponse({'ok':True})
  path='/api/modo-rua/carga/?device_id='+str(uuid4())
  with patch('offline.rua._snapshot',side_effect=preparar),ThreadPoolExecutor(max_workers=1) as pool:
   first=pool.submit(self.get,path)
   try:
    self.assertTrue(entered.wait(5))
    start=time.perf_counter()
    self.assertEqual(self.get('/api/offline/health/?conectividade=1').status,200)
    self.assertLess(time.perf_counter()-start,5)
    self.assertEqual(self.get('/').status,200)
    with self.assertRaises(HTTPError) as error:self.get(path)
    self.assertEqual(error.exception.code,429)
    self.assertEqual(error.exception.headers['Retry-After'],'10')
    self.assertIn('preservada',json.loads(error.exception.read())['erro'])
   finally:release.set()
   self.assertEqual(first.result().status,200)
  self.assertFalse(rua._carga_em_preparacao.locked())
 def test_falha_de_preparacao_libera_admissao_sem_confirmar_carga(self):
  with patch('offline.rua._snapshot',side_effect=RuntimeError('Falha isolada')):
   with self.assertRaises(RuntimeError):self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())})
  self.assertFalse(rua._carga_em_preparacao.locked())

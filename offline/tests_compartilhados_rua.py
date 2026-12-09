import base64,gzip,hashlib
from django.test import SimpleTestCase
from .rua_compartilhados import BlocosCompartilhados,LeitorPaginas

class CompartilhadosTests(SimpleTestCase):
 def test_grupos_limitados_preservam_hashes_utf8_e_rejeitam_faixas_corrompidas(self):
  raw=('<script>'+('á中🟢'*30000)+'</script>').encode()
  builder=BlocosCompartilhados(agrupar=True)
  first=builder.empacotar(raw);second=builder.empacotar(b'<h1>Outra tela</h1>'+raw)
  builder.finalizar()
  data={'fragmentos_paginas':builder.fragmentos,'blocos_paginas':builder.blocos}
  self.assertTrue(all(b['bytes']<=builder.LIMITE_GRUPO for b in builder.blocos))
  reader=LeitorPaginas(data)
  self.assertEqual(reader.ler(first),raw)
  self.assertEqual(reader.ler(second),b'<h1>Outra tela</h1>'+raw)
  self.assertLessEqual(reader.bytes,4*1024*1024)
  builder.fragmentos[first['partes'][0]]['inicio']=-1
  with self.assertRaises(ValueError):LeitorPaginas(data).ler(first)

 def test_preserva_utf8_mesmo_quando_corte_atravessa_caractere_multibyte(self):
  original=('á中🟢'*9000).encode()
  builder=BlocosCompartilhados();page=builder.empacotar(original)
  self.assertEqual(LeitorPaginas({'fragmentos_paginas':builder.fragmentos}).ler(page),original)
 def test_reconstroi_todas_as_paginas_byte_a_byte_e_compacta_cada_trecho_uma_vez(self):
  comum=(b'<style>body{color:green}</style>\n'+b'<script>window.exemplo=true;</script>\n')*300
  originals={'/a/':comum+b'<p>Cliente A</p>','/b/':comum+b'<p>Cliente B</p>'}
  builder=BlocosCompartilhados();pages={u:builder.empacotar(raw) for u,raw in originals.items()}
  data={'fragmentos_paginas':builder.fragmentos};leitor=LeitorPaginas(data)
  for url,page in pages.items():
   self.assertEqual(leitor.ler(page),originals[url])
   self.assertEqual(page['sha256'],hashlib.sha256(originals[url]).hexdigest())
  self.assertLess(builder.unicos,builder.total)
  self.assertLessEqual(leitor.bytes,4*1024*1024)
 def test_detecta_corrupcao_fragmento_pagina_e_preserva_formato_anterior(self):
  builder=BlocosCompartilhados();page=builder.empacotar(b'original')
  data={'fragmentos_paginas':builder.fragmentos};key=page['partes'][0]
  data['fragmentos_paginas'][key]['gzip']=base64.b64encode(gzip.compress(b'alterado')).decode()
  with self.assertRaises(ValueError):LeitorPaginas(data).ler(page)
  old={'gzip':base64.b64encode(gzip.compress(b'legado')).decode()}
  self.assertEqual(LeitorPaginas({}).ler(old),b'legado')

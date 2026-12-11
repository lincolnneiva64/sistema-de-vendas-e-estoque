"""Navegação usa a origem atual; compartilhamento mantém a URL pública protegida."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit, parse_qs
from django.test import TestCase, override_settings
from estoque import views
from estoque.tests_pendencias_entrega_500 import PendenciasEntregaFixtures
from sistema.acesso_funcionarios import validar


class Links(HTMLParser):
    def __init__(self,html):
        super().__init__();self.links={};self.hrefs=[];self.feed(html)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='a' and attrs.get('href'):
            self.hrefs.append(attrs['href'])
            if attrs.get('id'):self.links[attrs['id']]=attrs['href']


@override_settings(ALLOWED_HOSTS=['127.0.0.1','testserver','loja.onrender.com'],
    CHECKLIST_BASE_URL='https://publico.onrender.com',SECURE_SSL_REDIRECT=False)
class LinksChecklistTests(PendenciasEntregaFixtures,TestCase):
    def verificar_origem(self,host,secure):
        b,c=self.criar(dias=1);antes=self.retrato()
        r=self.client.get(f'/entregas/{b.rota_id}/',HTTP_HOST=host,secure=secure)
        self.assertEqual(r.status_code,200)
        html=r.content.decode();links=Links(html)
        interno=urlsplit(links.links['checklistShareLink'])
        self.assertEqual(interno.netloc,host)
        self.assertEqual(interno.scheme,'https' if secure else 'http')
        self.assertEqual(interno.path,f'/entregas/{b.rota_id}/checklist/')
        token=parse_qs(interno.query)['acesso_operacional'][0]
        self.assertEqual(validar(token)['scope'],['entrega',b.rota_id])
        publico=json.loads(re.search(r'<script id="checklist-url-data" type="application/json">(.*?)</script>',html,re.S).group(1))
        self.assertEqual(urlsplit(publico).netloc,'publico.onrender.com')
        self.assertEqual(validar(parse_qs(urlsplit(publico).query)['acesso_operacional'][0])['scope'],['entrega',b.rota_id])
        # Inclui abrir/voltar nos detalhes, checklist e nota de origem.
        for path in [interno.path+'?'+interno.query,f'/vendas/{b.venda_id}/']:
            pagina=self.client.get(path,HTTP_HOST=host,secure=secure)
            self.assertEqual(pagina.status_code,200)
            for href in Links(pagina.content.decode()).hrefs+links.hrefs:
                parsed=urlsplit(href)
                if parsed.path.startswith(('/entregas/','/vendas/')):
                    self.assertIn(parsed.netloc,('',host))
        depois=self.retrato()
        # Abrir a nota mantém sua auditoria habitual; nenhuma alteração comercial.
        novos=[e for e in depois[4] if e['id'] not in {a['id'] for a in antes[4]}]
        self.assertEqual([e['tipo_evento'] for e in novos],['nota_visualizada'])
        depois[4]=[e for e in depois[4] if e['id'] not in {n['id'] for n in novos}]
        self.assertEqual(antes,depois)

    def test_local_permanece_local_com_base_publica_do_render(self):
        self.verificar_origem('127.0.0.1:8000',False)

    def test_render_permanece_na_origem_do_render(self):
        self.verificar_origem('loja.onrender.com',True)

    def test_compartilhamento_do_cliente_preserva_base_publica(self):
        b,c=self.criar()
        from django.test import RequestFactory
        request=RequestFactory().get('/',HTTP_HOST='127.0.0.1:8000')
        request.user=self.user;request.session=self.client.session
        url=views.montar_checklist_cliente_url(request,b.rota_id,b.venda_id,b.pk)
        self.assertEqual(urlsplit(url).netloc,'publico.onrender.com')
        self.assertEqual(validar(parse_qs(urlsplit(url).query)['acesso_operacional'][0])['scope'],['entrega_cliente',b.rota_id,'item',b.pk])

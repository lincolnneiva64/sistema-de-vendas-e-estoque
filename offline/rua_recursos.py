"""Manifesto de arquivos existentes usados pelas telas; sem downloads implícitos."""
import base64
import gzip
import hashlib
import re
import json
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,unquote,urljoin
from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage

BASE=('/modo-rua/shell/','/static/offline/core.js','/static/offline/rua-store.js','/static/offline/rua-descarga.js',
      '/static/offline/rua.js','/static/offline/rua.css','/static/offline/rua-dados.js',
      '/static/offline/rua-operacional.js','/static/offline/rua-operacional.css',
      '/static/estoque/oportunidades-comerciais.js','/static/offline/rua-pedidos.js',
      '/static/offline/rua-pedidos-ui.js','/static/offline/rua-recebimentos-core.js',
      '/static/offline/rua-recebimentos.js','/static/offline/rua-recebimentos-dom.js',
      '/static/offline/rua-checklists-core.js','/static/offline/rua-checklists.js','/static/offline/rua-checklists-dom.js')


class LinksConsulta(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            href=dict(attrs).get('href')
            if href:self.links.append(href)


def validar_links(data,textos):
    """Valida os destinos das consultas adaptadas, sem executar GETs ou views.

    Cadastros, relatórios e gravações ainda não adaptados continuam bloqueados;
    não são tratados como consultas offline disponíveis.
    """
    paginas=data.get('paginas',{});perms=set(data.get('permissions',()))
    verificados=set()
    for origem,html in zip(paginas,textos):
        # Scripts/estilos não contêm links navegáveis. Evitar interpretar seu
        # volume repetido em cada nota e checklist durante a validação da carga.
        markup=re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>','',html,flags=re.I|re.S)
        parser=LinksConsulta();parser.feed(markup)
        for href in parser.links:
            u=urlsplit(urljoin('http://modo-rua.local'+origem,href))
            if u.netloc!='modo-rua.local':continue
            path=u.path
            if path=='/estoque':path='/'
            elif path.startswith('/estoque/'):path=path[len('/estoque'):]
            entrega=re.fullmatch(r'/entregas/\d+/(?:checklist/(?:item/\d+/)?)?',path)
            nota=re.fullmatch(r'/vendas/\d+/',path) and 'estoque.view_venda' in perms
            pedido=re.fullmatch(r'/pedidos/\d+/(?:editar/)?',path) and 'estoque.view_pedido' in perms
            locacao=re.fullmatch(r'/locacoes/(?:\d+/|conferencias-(?:entrega/\d+/checklist-entrega|recolhimento/\d+/checklist-recolhimento)/)',path) and 'locacoes.view_locacao' in perms
            principal=path in {'/','/clientes/consulta/','/pedidos/','/pedidos/criar/','/receber-cliente/','/contas-a-receber/','/entregas/'}
            if not (entrega or nota or pedido or locacao or principal):continue
            if path not in paginas:raise ValueError('Destino de consulta ausente da carga: '+path)
            verificados.add(path)
    data['navegacao_integridade']={'destinos_consulta_verificados':len(verificados)}


def arquivo(url):
    path=urlsplit(url).path
    if path.startswith('/static/'):
        name=unquote(path[len('/static/'):])
        if not name or Path(name).is_absolute() or '..' in Path(name).parts or '\\' in name or '\x00' in name:
            raise ValueError('Recurso não permitido: '+path)
        # O manifesto deve conferir os mesmos bytes que o servidor entrega.
        # Em produção isso inclui nomes hashados e CSS pós-processado.
        if settings.DEBUG:
            source=finders.find(name)
            if source:return Path(source).read_bytes()
        try:
            with staticfiles_storage.open(name,'rb') as content:return content.read()
        except (OSError,ValueError):raise ValueError('Recurso ausente: '+path) from None
    elif path.startswith('/offline/assets/'):
        root=(Path(settings.BASE_DIR)/'static/offline').resolve()
        target=(root/Path(path).name).resolve()
    else:raise ValueError('Recurso não permitido: '+path)
    if not target.is_relative_to(root) or not target.is_file():raise ValueError('Recurso ausente: '+path)
    return target.read_bytes()


def recursos(data,shell_content):
    encontrados=set(BASE);paginas=data.get('paginas',{})
    textos=[gzip.decompress(base64.b64decode(p['gzip'])).decode() for p in paginas.values()]
    validar_links(data,textos)
    # Inclui URLs estáticas de carregamentos tardios presentes nos scripts das telas.
    for html in textos:
        encontrados.update(unescape(u) for u in re.findall(r'[\"\']((?:/static/|/offline/assets/)[^\"\'<>\s]+)',html)
                           if re.search(r'\.(?:js|css|json|png|ico|svg|webp|woff2?)(?:\?|$)',u))
        externos=re.findall(r'(?:src|href)=[\"\'](https://[^\"\']+)[\"\']',html)
        for url in externos:
            if re.search(r'\.(?:css|js)(?:\?|$)',url):raise ValueError('Dependência externa não preparada: '+url)
    manifesto=[];visitados=set();pendentes=list(encontrados)
    while pendentes:
        url=pendentes.pop()
        if url in visitados:continue
        visitados.add(url)
        # O piloto antigo continua suspenso; seus módulos não participam da carga.
        if url.startswith('/offline/assets/') and Path(urlsplit(url).path).name not in {'core.js','presentation.js','sales-costs.js','online-only.js'}:continue
        raw=shell_content() if url=='/modo-rua/shell/' else arquivo(url)
        manifesto.append(dict(url=url,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
        path=urlsplit(url).path
        links=[]
        if path.endswith(('.js','.css')):
            texto=raw.decode('utf-8')
            links+=re.findall(r'(?:from\s*|import\s*\(\s*)[\"\']([^\"\']+)[\"\']',texto)
            if path.endswith('.css'):links+=re.findall(r'url\([\"\']?([^\)\"\']+)',texto)
            links+=re.findall(r'[\"\'](/static/[^\"\'\s]+\.(?:js|css)(?:\?[^\"\'\s]*)?)[\"\']',texto)
        if path.endswith('manifest.json'):
            links += [icon['src'] for icon in json.loads(raw).get('icons',[])]
        for link in links:
            if link.startswith(('data:','#','http:','https:')):continue
            resolved=urljoin(url,link)
            if resolved.startswith('/static/') and resolved not in visitados:pendentes.append(resolved)
    manifesto.extend(dict(url=url,bytes=p['bytes'],sha256=p['sha256']) for url,p in sorted(paginas.items()))
    return manifesto

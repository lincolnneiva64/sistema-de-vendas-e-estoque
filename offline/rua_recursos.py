"""Manifesto de arquivos existentes usados pelas telas; sem downloads implícitos."""
import base64
import gzip
import hashlib
import re
import json
from collections import OrderedDict
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs,urlsplit,unquote,urljoin
from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from .rua_compartilhados import LeitorPaginas

BASE=('/modo-rua/shell/','/static/offline/core.js','/static/offline/rua-store.js','/static/offline/rua-descarga.js',
      '/static/offline/rua-conteudo.js',
      '/static/offline/rua-listas.js','/static/offline/rua.js','/static/offline/rua.css','/static/offline/rua-dados.js',
      '/static/offline/rua-comprovantes.js','/static/offline/rua-operacional.js','/static/offline/rua-operacional.css',
      '/static/estoque/oportunidades-comerciais.js','/static/offline/rua-pedidos.js',
      '/static/offline/rua-pedidos-ui.js','/static/offline/rua-recebimentos-core.js',
      '/static/offline/rua-recebimentos.js','/static/offline/rua-recebimentos-dom.js',
      '/static/offline/rua-checklists-core.js','/static/offline/rua-checklists.js','/static/offline/rua-checklists-dom.js',
      '/static/estoque/checklist-quantidades.js')


DESTINOS_PAINEL = {
    'btnReceberClientePainel': '/receber-cliente/',
    'btnConsultarVendasPainel': '/vendas/consultar/',
    'btnEntregasPainel': '/entregas/',
    'btnContasReceberPainel': '/contas-a-receber/',
}


class LinksConsulta(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            atributos=dict(attrs)
            href=atributos.get('href')
            esperado=DESTINOS_PAINEL.get(atributos.get('id'))
            if esperado and href not in (esperado, '/estoque'+esperado):
                raise ValueError('Destino incorreto no Painel Central: '+atributos['id'])
            if href:self.links.append(href)


ANCORAS=re.compile(r'<a\b(?:[^>\'\"]|\"[^\"]*\"|\'[^\']*\')*>',re.I)

def links_consulta(markup,cache=None):
    # Preservar o parser de atributos/entidades, evitando fazê-lo percorrer
    # tabelas, options e outros elementos que não possuem destinos navegáveis.
    markup=re.sub(r'<!--.*?-->','',markup,flags=re.S)
    links=[]
    for match in ANCORAS.finditer(markup):
        tag=match[0]
        if cache is not None and tag in cache:
            cache.move_to_end(tag);links.extend(cache[tag]);continue
        parser=LinksConsulta();parser.feed(tag);links.extend(parser.links)
        if cache is not None:
            cache[tag]=tuple(parser.links)
            if len(cache)>4096:cache.popitem(last=False)
    return links


def validar_links(data,textos,*,origens=None,cache=None):
    """Valida os destinos das consultas adaptadas, sem executar GETs ou views.

    Cadastros, relatórios e gravações ainda não adaptados continuam bloqueados;
    não são tratados como consultas offline disponíveis.
    """
    paginas=data.get('paginas',{})
    pares=((origem,links_consulta(re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>','',html,flags=re.I|re.S)))
           for origem,html in zip(paginas if origens is None else origens,textos))
    return _validar_destinos(data,pares,cache)


def _validar_destinos(data,pares,cache=None):
    paginas=data.get('paginas',{});perms=set(data.get('permissions',()))
    verificados=set()
    cache={} if cache is None else cache
    for origem,enderecos in pares:
        for href in enderecos:
            key=href if href.startswith(('/','http://','https://')) else (origem,href)
            if key in cache:
                if cache[key]:verificados.add(cache[key])
                continue
            u=urlsplit(urljoin('http://modo-rua.local'+origem,href))
            if u.netloc!='modo-rua.local':cache[key]=None;continue
            path=u.path
            if path=='/estoque':path='/'
            elif path.startswith('/estoque/'):path=path[len('/estoque'):]
            entrega=re.fullmatch(r'/entregas/\d+/(?:checklist/(?:item/\d+/)?)?',path)
            nota=re.fullmatch(r'/vendas/\d+/',path) and 'estoque.view_venda' in perms
            pedido=re.fullmatch(r'/pedidos/\d+/(?:editar/)?',path) and 'estoque.view_pedido' in perms
            locacao=False
            if path.startswith('/locacoes/') and 'locacoes.view_locacao' in perms:
                tarefa=re.fullmatch(r'/locacoes/tarefas-operacionais/\d+/conferencia-(?:entrega|recolhimento)/',path)
                # O service worker usa o caminho, sem a seleção por query string.
                if tarefa and 'conferencia' in parse_qs(u.query,keep_blank_values=True):
                    raise ValueError('Comprovante offline exige o endereço da conferência individual.')
                locacao=tarefa or re.fullmatch(r'/locacoes/(?:\d+/|checklist-operacional/|conferencias-(?:entrega/\d+/checklist-entrega|recolhimento/\d+/checklist-recolhimento)/)?',path)
            principal=path in {'/','/clientes/consulta/','/pedidos/','/pedidos/criar/','/receber-cliente/','/contas-a-receber/','/entregas/'} or (
                path=='/vendas/consultar/' and 'estoque.view_venda' in perms)
            compras=path=='/compras/sugestao-fornecedor/' and origem.startswith('/compras/') or re.fullmatch(r'/compras/listas-fornecedor/(?:\d+/ver/)?',path)
            if not (entrega or nota or pedido or locacao or principal or compras):cache[key]=None;continue
            if path not in paginas:raise ValueError('Destino de consulta ausente da carga: '+path)
            cache[key]=path
            verificados.add(path)
    data['navegacao_integridade']={'destinos_consulta_verificados':len(verificados)}
    return verificados


class AnalisePaginas:
    """Analisa scripts/estilos comuns uma vez, sem reter seu HTML na memória."""
    blocos=re.compile(r'<(script|style)\b[^>]*>.*?</\1\s*>',re.I|re.S)
    estaticos=re.compile(r'[\"\']((?:/static/|/offline/assets/)[^\"\'<>\s]+)')
    externos=re.compile(r'(?:src|href)=[\"\'](https://[^\"\']+)[\"\']')

    def __init__(self):self.cache={};self.ancoras=OrderedDict()

    def recursos(self,texto):
        encontrados={unescape(u) for u in self.estaticos.findall(texto)
                     if re.search(r'\.(?:js|css|json|png|ico|svg|webp|woff2?)(?:\?|$)',u)} if '/static/' in texto or '/offline/assets/' in texto else set()
        for url in self.externos.findall(texto) if 'https://' in texto else ():
            if re.search(r'\.(?:css|js)(?:\?|$)',url):raise ValueError('Dependência externa não preparada: '+url)
        return encontrados

    def analisar(self,html):
        encontrados=set()
        def bloco(match):
            texto=match[0];key=hashlib.sha256(texto.encode('utf8')).digest()
            if key not in self.cache:self.cache[key]=self.recursos(texto)
            encontrados.update(self.cache[key])
            return ''
        markup=self.blocos.sub(bloco,html)
        encontrados.update(self.recursos(markup))
        return links_consulta(markup,self.ancoras),encontrados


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


def recursos(data,shell_content,indice=None):
    encontrados=set(BASE);paginas=data.get('paginas',{})
    leitor=LeitorPaginas(data)
    verificados=set();links={};analise=AnalisePaginas()
    # Inclui URLs estáticas de carregamentos tardios presentes nos scripts das telas.
    for origem,pagina in paginas.items():
        # Não manter todos os HTMLs descompactados ao mesmo tempo no worker.
        if pagina.get('reuso'):
            enderecos,estaticos=indice.entries[origem][3:]
        else:
            html=leitor.ler(pagina).decode()
            enderecos,estaticos=analise.analisar(html)
            if indice and origem in indice.entries:
                indice.entries[origem].extend([pagina['sha256'],pagina['bytes'],enderecos,sorted(estaticos)])
        verificados.update(_validar_destinos(data,((origem,enderecos),),links))
        encontrados.update(estaticos)
    data['navegacao_integridade']={'destinos_consulta_verificados':len(verificados)}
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

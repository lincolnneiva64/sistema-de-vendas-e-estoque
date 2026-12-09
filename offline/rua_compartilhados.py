"""Empacotamento sem perdas: uma cópia por trecho, sem alterar o HTML original."""
import base64
import gzip
import hashlib
import re
import zlib
from collections import OrderedDict
BLOCOS=re.compile(rb'<(script|style)\b[^>]*>.*?</\1\s*>',re.I|re.S)

class BlocosCompartilhados:
    LIMITE_GRUPO=256*1024

    def __init__(self,agrupar=False):
        self.fragmentos=[];self.indices={};self.ocorrencias=0;self.total=0;self.unicos=0
        self.agrupar=agrupar;self.blocos=[];self.pendente=bytearray()

    def finalizar(self):
        if self.pendente:
            raw=bytes(self.pendente)
            self.blocos.append(dict(gzip=base64.b64encode(gzip.compress(raw,compresslevel=4,mtime=0)).decode(),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
            self.pendente.clear()
    def empacotar(self,raw):
        partes=[]
        def guardar(content):
            if self.agrupar and len(content)>self.LIMITE_GRUPO:
                for start in range(0,len(content),self.LIMITE_GRUPO):guardar(content[start:start+self.LIMITE_GRUPO])
                return
            key=hashlib.sha256(content).hexdigest()
            if key not in self.indices:
                self.indices[key]=len(self.fragmentos)
                if self.agrupar:
                    if len(self.pendente)+len(content)>self.LIMITE_GRUPO:self.finalizar()
                    self.fragmentos.append(dict(bloco=len(self.blocos),inicio=len(self.pendente),bytes=len(content),sha256=key))
                    self.pendente.extend(content)
                else:
                    self.fragmentos.append(dict(gzip=base64.b64encode(gzip.compress(content,compresslevel=6,mtime=0)).decode(),bytes=len(content),sha256=key))
                self.unicos+=len(content)
            partes.append(self.indices[key]);self.ocorrencias+=1;self.total+=len(content)
        def texto(content):
            buffer=[];tamanho=0
            for line in content.splitlines(keepends=True):
                if tamanho+len(line)>8192 and buffer:
                    guardar(b''.join(buffer));buffer=[];tamanho=0
                if len(line)>8192:
                    for start in range(0,len(line),8192):guardar(line[start:start+8192])
                    continue
                buffer.append(line);tamanho+=len(line)
                if tamanho>=2048 and zlib.adler32(line)%8==0:
                    guardar(b''.join(buffer));buffer=[];tamanho=0
            if buffer:guardar(b''.join(buffer))
        pos=0
        for match in BLOCOS.finditer(raw):
            texto(raw[pos:match.start()]);guardar(match[0]);pos=match.end()
        texto(raw[pos:])
        return dict(partes=partes,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
    def estatisticas(self):
        return dict(blocos=len(self.fragmentos),ocorrencias=self.ocorrencias,bytes_repetidos=self.total-self.unicos)

class LeitorPaginas:
    """Cache limitado à fotografia desta carga; nunca atravessa requisições."""
    def __init__(self,data):
        self.fragmentos=data.get('fragmentos_paginas',{});self.blocos=data.get('blocos_paginas',[])
        self.cache=OrderedDict();self.bytes=0;self.verificados=set()

    def guardar_cache(self,key,raw):
        self.cache[key]=raw;self.bytes+=len(raw)
        while self.bytes>4*1024*1024 and len(self.cache)>1:
            _,old=self.cache.popitem(last=False);self.bytes-=len(old)

    def bloco(self,key):
        if type(key) is not int or key<0:raise ValueError('Referência de bloco inválida.')
        cache_key=('bloco',key)
        if cache_key in self.cache:
            self.cache.move_to_end(cache_key);return self.cache[cache_key]
        meta=self.blocos[key];raw=gzip.decompress(base64.b64decode(meta['gzip']))
        if len(raw)!=meta['bytes'] or hashlib.sha256(raw).hexdigest()!=meta['sha256']:raise ValueError('Bloco inconsistente.')
        self.guardar_cache(cache_key,raw)
        return raw
    def ler(self,page):
        if 'partes' not in page:return gzip.decompress(base64.b64decode(page['gzip']))
        def fragmento(key):
            if key in self.cache:
                self.cache.move_to_end(key);return self.cache[key]
            if isinstance(self.fragmentos,list) and (type(key) is not int or key<0):raise ValueError('Referência de fragmento inválida.')
            part=self.fragmentos[key]
            if 'bloco' in part:
                bloco=self.bloco(part['bloco']);inicio=part['inicio'];size=part['bytes']
                if type(inicio) is not int or type(size) is not int or inicio<0 or size<0 or inicio+size>len(bloco):raise ValueError('Faixa de fragmento inválida.')
                raw=memoryview(bloco)[inicio:inicio+size]
                assinatura=(key,part['bloco'],inicio,size,part['sha256'])
                if assinatura not in self.verificados:
                    if hashlib.sha256(raw).hexdigest()!=part['sha256']:raise ValueError('Fragmento inconsistente.')
                    self.verificados.add(assinatura)
                # join() mantém as partes até concluir a página. Não deixar uma
                # pequena fatia reter um bloco inteiro já expulso do cache LRU.
                return bytes(raw)
            raw=gzip.decompress(base64.b64decode(part['gzip']))
            if len(raw)!=part['bytes'] or hashlib.sha256(raw).hexdigest()!=part.get('sha256',key):raise ValueError('Fragmento inconsistente.')
            self.guardar_cache(key,raw)
            return raw
        raw=b''.join(fragmento(key) for key in page['partes'])
        if len(raw)!=page['bytes'] or hashlib.sha256(raw).hexdigest()!=page['sha256']:raise ValueError('Página inconsistente.')
        return raw

"""Empacotamento sem perdas: uma cópia por trecho, sem alterar o HTML original."""
import base64
import gzip
import hashlib
import re
import zlib
from collections import OrderedDict
BLOCOS=re.compile(rb'<(script|style)\b[^>]*>.*?</\1\s*>',re.I|re.S)

class BlocosCompartilhados:
    def __init__(self):
        self.fragmentos=[];self.indices={};self.ocorrencias=0;self.total=0;self.unicos=0
    def empacotar(self,raw):
        partes=[]
        def guardar(content):
            key=hashlib.sha256(content).hexdigest()
            if key not in self.indices:
                self.indices[key]=len(self.fragmentos)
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
    def __init__(self,data):self.fragmentos=data.get('fragmentos_paginas',{});self.cache=OrderedDict();self.bytes=0
    def ler(self,page):
        if 'partes' not in page:return gzip.decompress(base64.b64decode(page['gzip']))
        def fragmento(key):
            if key in self.cache:
                self.cache.move_to_end(key);return self.cache[key]
            if isinstance(self.fragmentos,list) and (type(key) is not int or key<0):raise ValueError('Referência de fragmento inválida.')
            part=self.fragmentos[key];raw=gzip.decompress(base64.b64decode(part['gzip']))
            if len(raw)!=part['bytes'] or hashlib.sha256(raw).hexdigest()!=part.get('sha256',key):raise ValueError('Fragmento inconsistente.')
            self.cache[key]=raw;self.bytes+=len(raw)
            while self.bytes>4*1024*1024 and len(self.cache)>1:
                _,old=self.cache.popitem(last=False);self.bytes-=len(old)
            return raw
        raw=b''.join(fragmento(key) for key in page['partes'])
        if len(raw)!=page['bytes'] or hashlib.sha256(raw).hexdigest()!=page['sha256']:raise ValueError('Página inconsistente.')
        return raw

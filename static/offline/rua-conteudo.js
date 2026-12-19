/* Mesmo HTML, inclusive scripts e estilos, recomposto antes de validar e usar. */
(function(root){
 const leitores=new WeakMap();
 async function inflate(page){
  const compressed=Uint8Array.from(atob(page.gzip),c=>c.charCodeAt(0));
  return new Uint8Array(await new Response(new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
 }
 async function sha(raw){return [...new Uint8Array(await crypto.subtle.digest('SHA-256',raw))].map(n=>n.toString(16).padStart(2,'0')).join('');}
 async function pagina(data,page){
  if(!page.partes)return inflate(page);
  let leitor=leitores.get(data);
  if(!leitor){leitor={cache:new Map(),bytes:0,verificados:new Set()};leitores.set(data,leitor);}
  async function grupo(key){
   if(!Number.isInteger(key)||key<0)throw Error('Referência de bloco inválida.');
   const cacheKey='bloco:'+key;
   let block=leitor.cache.get(cacheKey);
   if(block){leitor.cache.delete(cacheKey);leitor.cache.set(cacheKey,block);return block;}
   const meta=data.blocos_paginas?.[key];if(!meta)throw Error('Bloco ausente da carga.');
   block=await inflate(meta);
   if(block.byteLength!==meta.bytes||await sha(block)!==meta.sha256)throw Error('Bloco inválido na carga.');
   armazenar(cacheKey,block);return block;
  }
  function armazenar(key,part){
   leitor.cache.set(key,part);leitor.bytes+=part.byteLength;
   while(leitor.bytes>4*1024*1024&&leitor.cache.size>1){const first=leitor.cache.keys().next().value;leitor.bytes-=leitor.cache.get(first).byteLength;leitor.cache.delete(first);}
  }
  const raw=new Uint8Array(page.bytes);let offset=0;
  for(const key of page.partes){
   if(Array.isArray(data.fragmentos_paginas)&&(!Number.isInteger(key)||key<0))throw Error('Referência de fragmento inválida.');
   const descriptor=data.fragmentos_paginas?.[key];
   let part=leitor.cache.get(key);
   if(descriptor&&Object.hasOwn(descriptor,'bloco')){
    const block=await grupo(descriptor.bloco),begin=descriptor.inicio,size=descriptor.bytes;
    if(!Number.isInteger(begin)||!Number.isInteger(size)||begin<0||size<0||begin+size>block.byteLength)throw Error('Faixa de fragmento inválida.');
    part=block.subarray(begin,begin+size);
    const signature=JSON.stringify([key,descriptor.bloco,begin,size,descriptor.sha256]);
    if(!leitor.verificados.has(signature)){
     if(await sha(part)!==descriptor.sha256)throw Error('Fragmento inválido na carga.');
     leitor.verificados.add(signature);
    }
   }else{
   if(!part){
    if(Array.isArray(data.fragmentos_paginas)&&(!Number.isInteger(key)||key<0))throw Error('Referência de fragmento inválida.');
    const meta=data.fragmentos_paginas?.[key];if(!meta)throw Error('Fragmento ausente da carga.');
    part=await inflate(meta);
    if(part.byteLength!==meta.bytes||await sha(part)!==(meta.sha256||key))throw Error('Fragmento inválido na carga.');
    armazenar(key,part);
   }else{leitor.cache.delete(key);leitor.cache.set(key,part);}
   }
   if(offset+part.byteLength>raw.byteLength)throw Error('Página inválida na carga.');
   raw.set(part,offset);offset+=part.byteLength;
  }
  if(offset!==raw.byteLength)throw Error('Página incompleta na carga.');
  return raw;
 }
 // Importa somente os fragmentos referenciados. Nunca encadear snapshots.
 async function incorporar(data,base){
  const groups=new Map(),mapped=new Map();
  for(const [url,page] of Object.entries(data.paginas)){
   if(!page.reuso)continue;
   const old=base.paginas[url];
   if(!old||old.sha256!==page.sha256||old.bytes!==page.bytes)throw Error('Página anterior incompatível.');
   page.partes=old.partes.map(key=>{
    if(mapped.has(key))return mapped.get(key);
    const f=base.fragmentos_paginas[key];
    if(!groups.has(f.bloco))groups.set(f.bloco,[]);
    const next={...f};
    groups.get(f.bloco).push(next);
    const id=data.fragmentos_paginas.push(next)-1;
    mapped.set(key,id);
    return id;
   });
   delete page.reuso;
  }
  for(const [id,parts] of groups){
   const old=base.blocos_paginas[id],size=parts.reduce((sum,p)=>sum+p.bytes,0);
   const index=data.blocos_paginas.length;
   for(const p of parts)p.bloco=index;
   if(size===old.bytes){data.blocos_paginas.push(old);continue;}
   // Um bloco parcial não pode carregar dados removidos na nova geração.
   const raw=await inflate(old);
   if(raw.length!==old.bytes||await sha(raw)!==old.sha256)throw Error('Bloco anterior inválido.');
   const kept=new Uint8Array(size);
   let offset=0;
   for(const p of parts){
    kept.set(raw.subarray(p.inicio,p.inicio+p.bytes),offset);
    p.inicio=offset;offset+=p.bytes;
   }
   const stream=new Blob([kept]).stream().pipeThrough(new CompressionStream('gzip'));
   const packed=new Uint8Array(await new Response(stream).arrayBuffer());
   let binary='';
   for(let i=0;i<packed.length;i+=8192)binary+=String.fromCharCode(...packed.subarray(i,i+8192));
   data.blocos_paginas.push({bytes:size,sha256:await sha(kept),gzip:btoa(binary)});
  }
 }
 root.RuaConteudo={pagina,incorporar,blocos:true};
})(globalThis);

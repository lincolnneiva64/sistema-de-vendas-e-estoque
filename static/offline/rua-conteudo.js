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
  if(!leitor){leitor={cache:new Map(),bytes:0};leitores.set(data,leitor);}
  const raw=new Uint8Array(page.bytes);let offset=0;
  for(const key of page.partes){
   let part=leitor.cache.get(key);
   if(!part){
    if(Array.isArray(data.fragmentos_paginas)&&(!Number.isInteger(key)||key<0))throw Error('Referência de fragmento inválida.');
    const meta=data.fragmentos_paginas?.[key];if(!meta)throw Error('Fragmento ausente da carga.');
    part=await inflate(meta);
    if(part.byteLength!==meta.bytes||await sha(part)!==(meta.sha256||key))throw Error('Fragmento inválido na carga.');
    leitor.cache.set(key,part);leitor.bytes+=part.byteLength;
    while(leitor.bytes>4*1024*1024&&leitor.cache.size>1){const first=leitor.cache.keys().next().value;leitor.bytes-=leitor.cache.get(first).byteLength;leitor.cache.delete(first);}
   }else{leitor.cache.delete(key);leitor.cache.set(key,part);}
   if(offset+part.byteLength>raw.byteLength)throw Error('Página inválida na carga.');
   raw.set(part,offset);offset+=part.byteLength;
  }
  if(offset!==raw.byteLength)throw Error('Página incompleta na carga.');
  return raw;
 }
 root.RuaConteudo={pagina};
})(globalThis);

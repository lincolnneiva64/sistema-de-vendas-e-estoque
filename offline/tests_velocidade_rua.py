"""Paridade e limites das otimizações; gravações apenas em fixtures isoladas."""
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from uuid import uuid4
from django.test import TransactionTestCase,override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from estoque.services import recomendacoes_clientes as motor
from .tests_modo_rua import Fixtures
from .rua_comercial import PreparacaoComercial
from . import tests_modo_rua as prev
from .browser_support import Chrome

@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class ReusoFotografiaTests(Fixtures,TransactionTestCase):
    def test_negociacao_preserva_clientes_anteriores_e_oferece_blocos_ao_novo(self):
        old=self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4())}).json()
        new=self.client.get('/api/modo-rua/carga/',{'device_id':str(uuid4()),'paginas':'blocos1'}).json()
        self.assertNotIn('blocos_paginas',old)
        self.assertTrue(all('gzip' in f for f in old['fragmentos_paginas']))
        self.assertTrue(new['blocos_paginas'])
        self.assertTrue(all('bloco' in f for f in new['fragmentos_paginas']))
        self.assertEqual(set(old['paginas']),set(new['paginas']))

    def test_opcoes_independentes_por_condicao_contexto_e_nova_carga(self):
        produtos={p.pk:p for p in (self.p1,self.p2,self.p3)}
        prep=PreparacaoComercial([self.cliente.pk],produtos,self.hoje)
        a=prep.apresentacao(self.p2)
        original=motor._apresentacoes_oportunidade
        with patch.object(motor,'_apresentacoes_oportunidade',wraps=original) as calcular:
            for condicao in ('vista','prazo'):
                for contexto in ('pedido','venda'):
                    expected=original(self.p2,a,condicao,contexto,prep.perfis)
                    with self.assertNumQueries(0):
                        first=prep.opcoes(self.p2,a,condicao,contexto)
                        second=prep.opcoes(self.p2,a,condicao,contexto)
                    self.assertEqual(first,expected);self.assertEqual(second,expected)
                    if first:
                        first[0]['quantidade']='999'
                        self.assertEqual(prep.opcoes(self.p2,a,condicao,contexto),expected)
            self.assertEqual(calcular.call_count,4)
            other=PreparacaoComercial([self.cliente.pk],produtos,self.hoje)
            other.opcoes(self.p2,a,'vista','pedido')
            self.assertEqual(calcular.call_count,5)


@skipUnless(Path(prev.CHROME).is_file(),'Chrome indisponível')
@override_settings(OFFLINE_SUSPENDED=True,PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class VelocidadeBrowserTests(Fixtures,StaticLiveServerTestCase):
    open=prev.ModoRuaBrowserTests.open
    loaded=prev.ModoRuaBrowserTests.loaded
    navegar=prev.ModoRuaIntegracaoBrowserTests.navegar

    def test_reuso_integridade_e_primeira_abertura_offline_sem_cache_individual(self):
        with TemporaryDirectory(prefix='rua-velocidade-') as profile:
            chrome=Chrome(prev.CHROME,profile).start()
            try:
                tab=self.open(chrome);self.loaded(tab)
                result=tab.evaluate('''(async()=>{
                    const s=await import('/static/offline/rua-store.js'),repo=await s.repository(),a=await repo.get('metadata',s.ACTIVE);
                    const cache=await caches.open(a.cache_name),css='/static/offline/rua.css';
                    await cache.put(css,new Response('corrompido'));
                    await (await import('/static/offline/rua-descarga.js')).unload(()=>{},a.actor_id);
                    const saved=window.fetch,requests=[];window.fetch=(u,o)=>{if(String(u).startsWith('/static/'))requests.push(String(u));return saved(u,o)};
                    let r;try{r=await s.load(repo,document.body.dataset.ruaActor,()=>{})}finally{window.fetch=saved}
                    const active=await repo.get('metadata',s.ACTIVE),next=await caches.open(active.cache_name);
                    const checklist=Object.keys(r.data.paginas).find(p=>/^\\/entregas\\/\\d+\\/checklist\\/$/.test(p));
                    const bad=structuredClone(r.data),p=bad.paginas[checklist],f=bad.fragmentos_paginas[p.partes[0]];
                    bad.blocos_paginas[f.bloco].sha256='0'.repeat(64);let rejected=false;
                    try{await RuaConteudo.pagina(bad,p)}catch{rejected=true}
                    return {requests,checklist,cached:!!await next.match(checklist),home:!!await next.match('/'),
                        pedido:!!await next.match('/pedidos/criar/'),rejected,operations:(await repo.all('operations')).length};
                })()''')
                self.assertEqual(result['requests'],['/static/offline/rua.css'])
                self.assertFalse(result['cached']);self.assertTrue(result['home']);self.assertTrue(result['pedido'])
                self.assertTrue(result['rejected']);self.assertEqual(result['operations'],0)
                worker=chrome.worker(self.live_server_url+'/service-worker.js')
                for target in (tab,worker):
                    target.call('Network.enable');target.call('Network.emulateNetworkConditions',{'offline':True,'latency':0,'downloadThroughput':0,'uploadThroughput':0})
                for path in (result['checklist'],'/pedidos/','/contas-a-receber/cliente/%s/receber/'%self.cliente.pk):
                    self.navegar(tab,path)
                tab.call('Page.reload')
                tab.wait('document.readyState==="complete" && !!window.ModoRua?.ativo')
            finally:chrome.stop()

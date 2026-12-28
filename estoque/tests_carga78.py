import json
import gc
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Event,Thread
from time import perf_counter
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client,TransactionTestCase
from django.utils import timezone
from django.test.utils import CaptureQueriesContext
from .fixtures_testes_comerciais import acao
import ctypes

def rss():
    counters=(ctypes.c_size_t*12)()
    if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(counters),ctypes.sizeof(counters)):
        return round(counters[2]/1048576)



from .tests_saldos_pedido import Cenario,sp,m


class Carga78(Cenario,TransactionTestCase):
    def test_volume(self):
        prod=self.item('Carga',1,1000).produto
        cs=m.Cliente.objects.bulk_create([m.Cliente(nome='Carga '+str(k),vende_a_prazo=True) for k in range(100)])
        ct=sp.ContentType.objects.get_for_model(m.Pedido)
        agora=timezone.now()
        for bloco in range(10):
            idx=range(200)
            ps=m.Pedido.objects.bulk_create([m.Pedido(cliente=cs[j%100],data_pedido=sp.hoje(),status=m.Pedido.STATUS_PARCIAL if j%2 else m.Pedido.STATUS_CONVERTIDO_EM_VENDA,total=40 if j%2 else 0) for j in idx])
            linhas=m.ItemPedido.objects.bulk_create([m.ItemPedido(pedido=p,produto=prod,quantidade=4 if j%2 else 0,unidade='UN',preco_unitario=10,valor_total=40 if j%2 else 0) for j,p in enumerate(ps)])
            qs=[q for j in idx for q in (4,2 if j%2 else 6)]
            vs=m.Venda.objects.bulk_create([m.Venda(cliente_id=ps[k//2].cliente_id,data_venda=sp.hoje(),total=10*q,operador='Deposito',tipo_pagamento='Pix') for k,q in enumerate(qs)])
            itens=m.ItemVenda.objects.bulk_create([m.ItemVenda(venda=v,produto=prod,quantidade=q,preco_unitario=10,valor_total=10*q,unidade='UN',custo_total_snapshot=q,custo_unitario_snapshot=1,custo_unidade_snapshot='UN',custo_origem_snapshot='preco_compra_atual') for v,q in zip(vs,qs)])
            visitas,acoes,logs=[],[],[]
            for j,p in enumerate(ps):
                l=linhas[j].pk
                o='Sugestões'
                ev=acao('Aceitou',origem=o,produto=prod.pk,unidade='UN',preco='11',qtd='10' if j%2 else '5')
                dt=agora-timedelta(days=(j+bloco)%90)
                a=m.Atendimento(id=uuid4(),cliente_id=p.cliente_id,usuario=self.u,responsavel='Vendedor '+str(j%5),inicio=dt,fim=dt,canal='Presencial',resultado='Pedido',pedido=p,
                    linhas=[dict(id=l,produto=prod.pk,quantidade='10',unidade='UN',preco='10',aceite=ev['id'],versao=2)])
                visitas.append(a)
                for seq,e in enumerate([acao('Consulta',origem=o,base=[]),acao('Lista',origem=o,elegiveis=[prod.pk],jaIncluidos=[]),ev]):
                    acoes.append(m.AcaoComercial(id=e['id'],atendimento=a,sequencia=seq,dados=e,produto_id=e.get('produto')))
                for quantidades in [(4,),(4,3 if j%2 else 6)]+([(4,2)] if j%2 else []):
                    vinculos=[dict(item=itens[j*2+k].pk,linha=l,venda=vs[j*2+k].pk,original=str(q),quantidade=str(q),unidade='UN') for k,q in enumerate(quantidades)]
                    evento=dict(acao='Faturamento',usuario='Deposito',venda=vinculos[-1]['venda'],referencia={str(l):'10'},antes=[{'id':l}],pendente=[10-sum(quantidades)],vinculos=vinculos)
                    logs.append(sp.LogEntry(user=self.u,content_type=ct,object_id=str(p.pk),object_repr='Pedido',action_flag=sp.CHANGE,change_message=sp.PREFIXO+json.dumps(evento)))
            m.Atendimento.objects.bulk_create(visitas)
            m.AcaoComercial.objects.bulk_create(acoes)
            sp.LogEntry.objects.bulk_create(logs)
        url='/relatorios/atendimentos/'
        outro=Client()
        outro.force_login(get_user_model().objects.create_superuser('Segundo'))
        def rel(c,params,sinal=None):
            def iniciar(execute,sql,args,many,context):
                if sinal and 'estoque_atendimento' in sql:sinal.set()
                return execute(sql,args,many,context)
            from django.test.signals import template_rendered
            from threading import get_ident
            tid=get_ident()
            capturado={}
            def capturar(sender,template,context,**kw):
                if get_ident()==tid and template.name=='estoque/relatorios/piloto.html':
                    capturado['g']=context['geral']
            template_rendered.connect(capturar)
            try:
                with connection.execute_wrapper(iniciar),CaptureQueriesContext(connection) as sql:
                    t=perf_counter()
                    resp=c.get(url,dict(cliente='Carga',**params))
                    ms=round((perf_counter()-t)*1000)
                self.assertEqual(resp.status_code,200)
                g=capturado['g']
                self.assertEqual((g['faturado'],g['faturado_ferramentas'],g['aceitacao']),(160000,110000,'100,00%'))
                if params:self.assertEqual((g['pendente'],g['notas'],g['margem']),(40000,4000,144000))
                return ms,len(sql),len(resp.content)
            finally:
                template_rendered.disconnect(capturar)
                if sinal:connection.close()
        dados=dict(cliente_id=self.c.pk,data_venda=str(sp.hoje()),data_vencimento=str(sp.hoje()+timedelta(days=10)),operador='Teste',tipo_pagamento='A prazo',itens=[dict(produto_id=prod.pk,produto_nome=prod.nome,quantidade='1',preco_unitario='10',unidade='UN')])
        def gravar():
            t=perf_counter()
            resp=self.client.post('/vendas/gravar/',json.dumps(dados),content_type='application/json')
            self.assertEqual(resp.status_code,200)
            return round(1000*(perf_counter()-t))
        for modo in ('resumo','detalhe','dois','venda'):
            for rep in range(3):
                gc.collect()
                fim=Event()
                amostras=[rss()]
                def amostrar():
                    while not fim.wait(.01):amostras.append(rss())
                monitor=Thread(target=amostrar)
                monitor.start()
                try:
                    if modo in ('resumo','detalhe'):
                        res=rel(self.client,{} if modo=='resumo' else dict(detalhe='indicadores',periodo='meses'))
                    else:
                        sinal=Event()
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            futuro=pool.submit(rel,outro,dict(detalhe='indicadores',periodo='semanas'),sinal)
                            self.assertTrue(sinal.wait(10))
                            if modo=='dois':par=rel(self.client,{})
                            else:
                                par=gravar()
                                self.assertFalse(futuro.done())
                            res=(par,futuro.result())
                finally:
                    fim.set()
                    monitor.join()
                print('CARGA78',modo,rep,res,amostras[0],max(amostras),rss(),flush=True)

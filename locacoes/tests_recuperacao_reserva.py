import os
import tempfile
import json
from datetime import date
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection, connections, transaction
from django.db.migrations.loader import MigrationLoader
from django.test import Client, TransactionTestCase
from django.urls import reverse

from offline.browser_support import Chrome
from . import tests_gravacao_segura as base, views
from .apoio_testes_reserva import pacote
from .models import Locacao, OperacaoReserva


class Cenario:
    dados_nova_locacao = base.GravacaoSeguraTests.dados_nova_locacao
    conferir = base.GravacaoSeguraTests.conferir

    def setUp(self):
        base.GravacaoSeguraTests.setUp(self)
        self.url = reverse('locacoes:nova')
        self.dados = self.dados_nova_locacao(
            data_entrega=date(2026,12,31), jogos='3', preco_jogo_diaria='10.00',
            pessoa_avulsa_nome='Cliente simulada', endereco_entrega='Fazendinha, Quero-Quero',
            sinal_responsavel=str(self.operador.pk), sinal_forma_pagamento='pix', sinal_valor='5.00')

    def unica(self):
        l = Locacao.objects.get()
        self.assertEqual(l.total, 30)
        self.assertEqual(l.itens.get().quantidade, 3)
        self.conferir(l, 1, '5')
        return l


class Recuperacao(Cenario, TransactionTestCase):
    def post(self, dados, acao='gravar'):
        return self.client.post(self.url, dados, HTTP_X_RESERVA=acao)

    def test_antiga_consulta_confirma_e_revalida(self):
        d = pacote(self.client, self.url, self.dados, 86400)
        self.assertEqual(self.post(d).status_code,409)
        r = self.post(d,'consultar').json()
        self.assertEqual(r['estado'],'incerta')
        self.assertFalse(Locacao.objects.exists())
        d['autorizacao'] = r['autorizacao']
        self.assertEqual(self.post(d).json()['estado'],'confirmada')
        self.assertEqual(self.post(d,'encerrar').json()['estado'],'confirmada')
        self.unica()

    def test_indisponivel_na_retomada(self):
        d = pacote(self.client,self.url,self.dados,100)
        d['autorizacao'] = self.post(d,'consultar').json()['autorizacao']
        self.post(pacote(self.client,self.url,dict(self.dados,jogos='9')))
        self.assertEqual(self.post(d).json()['estado'],'recusada')
        self.assertEqual(Locacao.objects.count(),1)

    def test_encerramento_tardio_e_identidade(self):
        d = pacote(self.client,self.url,self.dados)
        self.assertEqual(self.post(d,'encerrar').json()['estado'],'encerrada')
        self.assertEqual(self.post(d).json()['estado'],'encerrada')
        self.assertEqual(self.post(dict(d,dispositivo=str(uuid4()))).status_code,409)
        self.assertEqual(self.post(dict(d,comando='{}')).status_code,400)
        self.assertFalse(Locacao.objects.exists())

    def test_conta_sessao_e_csrf(self):
        d = pacote(self.client,self.url,self.dados)
        chave = self.post(d,'chave').json()['chave']
        self.client.logout()
        self.assertNotEqual(self.post(d,'chave').status_code,200)
        self.client.force_login(get_user_model().objects.create_superuser('outra'))
        self.assertEqual(self.post(d,'chave').status_code,403)
        self.client.force_login(self.operador_teste)
        self.assertEqual(self.post(d,'chave').json()['chave'],chave)
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.operador_teste)
        self.assertEqual(c.post(self.url,d,HTTP_X_RESERVA='chave').status_code,403)

    def test_edicao_repetida_e_conflito(self):
        self.post(pacote(self.client,self.url,self.dados))
        l = self.unica()
        self.url = reverse('locacoes:editar',args=[l.pk])
        d = pacote(self.client,self.url,dict(self.dados,observacao='Revisada',sinal_valor=''))
        outro = pacote(self.client,self.url,self.dados)
        r = self.post(d).json()
        self.assertEqual(r['estado'],'confirmada',r)
        self.assertEqual(self.post(d).json(),r)
        self.assertEqual(self.post(outro).json()['estado'],'recusada')
        self.unica()

    def test_concorrencia(self):
        d = pacote(self.client,self.url,self.dados)
        inicio = Barrier(2)
        def executar(_):
            try:
                c = Client()
                c.force_login(self.operador_teste)
                inicio.wait(10)
                return c.post(self.url,d,HTTP_X_RESERVA='gravar').json()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            a,b = pool.map(executar,range(2))
        self.assertEqual(a,b)
        self.assertEqual(a['estado'],'confirmada')
        self.unica()


class MigrationReserva(TransactionTestCase):
    """Somente na bateria específica descartável. O gate não executa migrations."""

    def test_migration_aditiva(self):
        self.assertTrue(os.environ.get('INVENTARIO_CONFIABILIDADE_PG_DATA'))
        self.assertEqual(connection.settings_dict['NAME'],'inventario_confiabilidade')
        loader = MigrationLoader(None)
        migration = loader.get_migration('locacoes','0020_operacao_reserva')
        state = loader.project_state(migration.dependencies)
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('CREATE SCHEMA teste_reserva')
            cursor.execute('SET LOCAL search_path TO teste_reserva')
            with connection.schema_editor() as editor:
                migration.apply(state,editor)
            self.assertEqual(connection.introspection.table_names(),[OperacaoReserva._meta.db_table])
            self.assertFalse(OperacaoReserva.objects.exists())
            transaction.set_rollback(True)


class Incidente(Cenario, StaticLiveServerTestCase):
    def setUp(self):
        super().setUp()
        perfil = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(perfil.cleanup)
        self.chrome = Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',perfil.name).start()
        self.addCleanup(lambda: self.chrome.stop())

    def abrir(self, pendente=False):
        t = self.chrome.tab()
        t.call('Network.enable')
        t.call('Network.setBlockedURLs',dict(urls=['https://*']))
        t.call('Network.setCookie',dict(name='sessionid',value=self.client.cookies['sessionid'].value,url=self.live_server_url))
        t.call('Page.navigate',dict(url=self.live_server_url+self.url))
        t.wait("!!document.getElementById('salvar-reserva')")
        t.evaluate("""window.el = id => document.getElementById(id);
            window.f=el('salvar-reserva').form; window.botao=el('salvar-reserva');
            window.estado=el('estado-reserva'); true""")
        if not pendente:
            t.wait("!f.inert && f.dataset.resumo !== 'pendente'")
        return t

    def preencher(self,t):
        t.evaluate("""for(const [k,v] of Object.entries("""+json.dumps(self.dados)+""")){
          const c=f.elements.namedItem(k); if(!c) continue;
          c.value=v; c.dispatchEvent(new Event('input',{bubbles:true}));
          c.dispatchEvent(new Event('change',{bubbles:true}));
        } true""")
        t.wait("f.dataset.resumo==='ok' && !botao.disabled")
        t.wait("""(async()=>{const db=await new Promise(ok=>{const r=indexedDB.open('locacoes-reservas-v1');
          r.onsuccess=()=>ok(r.result)});const a=await new Promise(ok=>{
          const r=db.transaction('dados').objectStore('dados').getAll();r.onsuccess=()=>ok(r.result)});
          return a.length===1 && Object.keys(a[0]).sort().join()==='cifra,iv,revisao' && a[0].cifra.byteLength>100;})()""")

    def confirmar(self,t):
        try:
            t.wait("estado.classList.contains('confirmada')",5)
        except AssertionError:
            self.fail(t.evaluate("estado.textContent + el('erros-reserva').textContent"))
        self.unica()

    def test_rascunho_antes_do_clique_troca_de_conta_e_reinicio(self):
        t = self.abrir()
        self.preencher(t)
        t.wait("f.endereco_entrega.value.includes('Fazendinha')")
        t.call('Page.navigate',dict(url='about:blank'))
        self.chrome.stop()
        self.chrome = Chrome(self.chrome.executable,self.chrome.profile).start()
        self.client.force_login(get_user_model().objects.create_superuser('outro_atendimento'))
        outra = self.abrir()
        self.assertEqual(outra.evaluate("f.endereco_entrega.value"),'')
        # force_login invalida a sessão anterior. Não deixe uma resposta tardia
        # dessa aba excluir o cookie recém-instalado pelo cliente de teste.
        outra.call('Page.navigate', dict(url='about:blank'))
        outra.wait("location.href === 'about:blank'")
        self.client.force_login(self.operador_teste)
        t = self.abrir()
        for k in ('endereco_entrega','pessoa_avulsa_nome','jogos','sinal_forma_pagamento','sinal_responsavel'):
            self.assertEqual(t.evaluate(f"f.elements.namedItem('{k}').value"),self.dados[k])
        self.assertEqual(t.evaluate("f.normalizarSinal()"),'5.00')
        self.assertFalse(Locacao.objects.exists())
        t.evaluate("botao.click()")
        self.confirmar(t)

    def test_edicao_interrompida(self):
        self.client.post(self.url,pacote(self.client,self.url,self.dados),HTTP_X_RESERVA='gravar')
        l = self.unica()
        self.url = reverse('locacoes:editar',args=[l.pk])
        t = self.abrir()
        self.assertTrue(t.evaluate("botao.disabled"))
        t.evaluate("""f.observacao.value='Novo detalhe';
          f.observacao.dispatchEvent(new Event('input',{bubbles:true}));
          const orig=window.fetch; window.fetch=async(u,o)=>{
          const r=await orig(u,o);
          if(o?.headers?.['X-Reserva']==='gravar'){await r.json();throw TypeError('perda')}
          return r}; botao.click()""")
        t.wait("!el('verificar-reserva').hidden")
        t.call('Page.navigate',dict(url='about:blank'))
        self.confirmar(self.abrir(True))
        l.refresh_from_db()
        self.assertIn('novo detalhe',l.observacao.lower())

    def test_cancelar_rascunho_sem_gravar(self):
        t = self.abrir()
        self.assertTrue(t.evaluate("!el('descartar-reserva')"))
        self.preencher(t)
        t.evaluate("""window.pergunta=''; window.confirm=texto=>{pergunta=texto;return false};
            el('cancelar-reserva').click()""")
        self.assertEqual(t.evaluate("pergunta"), 'Deseja cancelar e descartar os dados preenchidos?')
        self.assertEqual(t.evaluate("f.pessoa_avulsa_nome.value"), self.dados['pessoa_avulsa_nome'])
        t.call('Page.navigate',dict(url='about:blank'))
        t = self.abrir()
        self.assertEqual(t.evaluate("f.endereco_entrega.value"), self.dados['endereco_entrega'])
        t.evaluate("window.confirm=()=>true; el('cancelar-reserva').click()")
        t.wait("location.pathname===" + json.dumps(reverse('locacoes:lista')))
        t = self.abrir()
        self.assertEqual(t.evaluate("f.pessoa_avulsa_nome.value"), '')
        self.assertFalse(OperacaoReserva.objects.exists())
        self.assertFalse(Locacao.objects.exists())

    def test_cancelar_edicao_preserva_reserva_e_sinal(self):
        self.client.post(self.url,pacote(self.client,self.url,self.dados),HTTP_X_RESERVA='gravar')
        l = self.unica()
        self.url = reverse('locacoes:editar',args=[l.pk])
        t = self.abrir()
        t.evaluate("""f.observacao.value='Alteração pendente';
            f.observacao.dispatchEvent(new Event('input',{bubbles:true}));
            window.confirm=()=>true; el('cancelar-reserva').click()""")
        t.wait("location.pathname===" + json.dumps(reverse('locacoes:lista')))
        self.assertEqual(self.unica().observacao,l.observacao)
        self.assertEqual(OperacaoReserva.objects.count(),1)
        t = self.abrir()
        self.assertTrue(t.evaluate("botao.disabled && !f.observacao.value"))
        t.evaluate("window.confirm=()=>false; el('cancelar-reserva').click()")
        t.wait("location.pathname===" + json.dumps(reverse('locacoes:lista')))

    def test_retorno_aba_comparado_com_vendas(self):
        t = self.abrir()
        t.evaluate("""f.pessoa_avulsa_nome.focus();
          window.voltas=[]; const original=fetch;
          window.fetch=async(...args)=>{
            if(args[1]?.headers?.['X-Reserva']) await new Promise(ok=>setTimeout(ok,900));
            return original(...args);
          };
          document.addEventListener('visibilitychange',()=>{
            if(!document.hidden) requestAnimationFrame(()=>voltas.push([
              getComputedStyle(f).visibility,getComputedStyle(el('atalho-despesa-global')).visibility,
              document.activeElement.id]));
          })""")
        vendas = self.chrome.tab()
        t.wait('document.hidden')
        vendas.call('Page.navigate',dict(url=self.live_server_url+'/vendas/'))
        vendas.wait("location.pathname==='/vendas/' && document.readyState==='complete'")
        vendas.evaluate("""window.voltas=[];
          document.addEventListener('visibilitychange',()=>{
            if(!document.hidden) requestAnimationFrame(()=>voltas.push(
              getComputedStyle(document.querySelector('form')||document.body).visibility));
          })""")
        t.call('Page.bringToFront')
        t.wait('voltas.length>0')
        self.assertEqual(t.evaluate('voltas[0]'),['visible','visible','id_pessoa_avulsa_nome'])
        vendas.call('Page.bringToFront')
        vendas.wait('voltas.length>0')
        self.assertEqual(vendas.evaluate('voltas[0]'),'visible')

    def test_retorno_aba_imediato_e_sessao_expirada(self):
        t = self.abrir()
        self.preencher(t)
        t.evaluate("""f.pessoa_avulsa_nome.focus();
          window.voltas=[];window.acoes=[];const original=fetch;
          window.fetch=async(...args)=>{
            const acao=args[1]?.headers?.['X-Reserva'];
            if(acao) acoes.push(acao);
            if(acao==='identidade' && acoes.length===1)
              await new Promise(ok=>window.liberar=ok);
            return original(...args)
          };
          document.addEventListener('visibilitychange',()=>{
            if(!document.hidden) requestAnimationFrame(()=>voltas.push([
              getComputedStyle(f).visibility,document.activeElement.id,f.pessoa_avulsa_nome.value]));
          })""")
        outra = self.chrome.tab()
        t.wait('document.hidden')
        t.call('Page.bringToFront')
        t.wait("voltas.length===1 && !!window.liberar")
        self.assertEqual(t.evaluate("voltas[0]"),['visible','id_pessoa_avulsa_nome',self.dados['pessoa_avulsa_nome']])
        self.assertEqual(t.evaluate("acoes"),['identidade'])
        t.evaluate("liberar()")
        outra.call('Page.bringToFront')
        t.wait('document.hidden')
        self.client.logout()
        t.call('Page.bringToFront')
        t.wait("getComputedStyle(f).visibility==='hidden' && estado.textContent.includes('Sessão')")
        self.conferir_limpeza(t)
        self.assertEqual(t.evaluate("location.pathname"),self.url)
        t.call('Page.navigate',dict(url=self.live_server_url+self.url))
        t.wait("location.pathname==='/entrar/'")
        self.client.force_login(self.operador_teste)
        t = self.abrir()
        self.assertEqual(t.evaluate('f.pessoa_avulsa_nome.value'),self.dados['pessoa_avulsa_nome'])
        self.assertFalse(Locacao.objects.exists())

    def test_troca_de_csrf_bloqueia_antes_do_primeiro_quadro(self):
        t = self.abrir()
        t.evaluate("""window.quadros=[];document.addEventListener('visibilitychange',()=>{
          if (!document.hidden) requestAnimationFrame(()=>quadros.push(getComputedStyle(f).visibility))
        })""")
        self.chrome.tab()
        t.wait('document.hidden')
        t.call('Network.setCookie',dict(name='csrftoken',value='x'*32,url=self.live_server_url))
        t.call('Page.bringToFront')
        t.wait('quadros.length===1')
        self.assertEqual(t.evaluate("quadros[0]"), 'hidden')
        self.assertTrue(t.evaluate("f.inert && estado.textContent.includes('Sessão')"))

    def test_antes(self):
        t=self.abrir()
        self.preencher(t)
        t.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
        t.evaluate("botao.click()")
        t.wait("!el('verificar-reserva').hidden")
        self.assertFalse(Locacao.objects.exists())
        t.call('Page.navigate',dict(url='about:blank'))
        t=self.abrir(True)
        t.wait("!el('repetir-reserva').hidden")
        t.evaluate("window.confirm=()=>true; el('cancelar-reserva').click()")
        self.assertTrue(t.evaluate("f.inert && !el('repetir-reserva').hidden"))
        self.assertEqual(t.evaluate("f.endereco_entrega.value"),self.dados['endereco_entrega'])
        self.assertFalse(Locacao.objects.exists())
        t.evaluate("el('repetir-reserva').click()")
        self.confirmar(t)

    def test_durante(self):
        t=self.abrir()
        self.preencher(t)
        entrou,liberar=Event(),Event()
        original=views._salvar_reserva
        def pausa(*args):
            resultado=original(*args)
            entrou.set()
            liberar.wait(12)
            return resultado
        with patch('locacoes.views._salvar_reserva',pausa):
            try:
                t.evaluate("botao.click();botao.click()")
                self.assertTrue(entrou.wait(6))
                self.assertTrue(t.evaluate("botao.disabled && botao.textContent==='Salvando...'"))
                self.assertFalse(Locacao.objects.exists())
                t.call('Network.emulateNetworkConditions',dict(offline=True,latency=0,downloadThroughput=0,uploadThroughput=0))
                t.call('Page.navigate',dict(url='about:blank'))
                t.wait("location.href === 'about:blank'")
            finally:
                liberar.set()
        self.confirmar(self.abrir(True))

    def test_confirmacao_tardia_apos_bloqueio(self):
        t = self.abrir()
        self.preencher(t)
        t.evaluate("""const original=fetch; window.fetch=async(u,o)=>{
          const r=await original(u,o);
          if(o?.headers?.['X-Reserva']==='gravar'){
            const dados=await r.json();
            await new Promise(ok=>window.soltar=ok);
            window.tardia=true;
            return Response.json(dados);
          }
          return r;
        }; botao.click()""")
        t.wait("!!window.soltar")
        self.unica()
        revisao = self.versao(t)
        self.assertTrue(revisao)
        self.client.logout()
        t.evaluate("window.dispatchEvent(new Event('online'))")
        t.wait("estado.textContent.includes('Sessão')")
        t.evaluate("soltar()")
        t.wait("window.tardia===true")
        self.conferir_limpeza(t)
        self.assertFalse(t.evaluate("estado.classList.contains('confirmada')"))
        self.assertEqual(self.versao(t), revisao)
        self.client.force_login(self.operador_teste)
        self.confirmar(self.abrir(True))

    def test_depois(self):
        t=self.abrir()
        self.preencher(t)
        t.evaluate("""const orig=window.fetch; window.fetch=async(u,o)=>{
          const r=await orig(u,o);
          if(o?.headers?.['X-Reserva']==='gravar'){await r.json();throw TypeError('resposta perdida')}
          return r}; botao.click()""")
        t.wait("!el('verificar-reserva').hidden")
        self.unica()
        t.evaluate("el('verificar-reserva').click()")
        self.confirmar(t)

    def test_foco_e_dados_desktop_mobile(self):
        self.dados.update(endereco_entrega='', observacao='Não perder esta observação', sinal_forma_pagamento='dinheiro')
        tab = self.abrir()
        self.preencher(tab)
        for largura in (1280, 390):
            tab.call("Emulation.setDeviceMetricsOverride", {"width": largura, "height": 900, "deviceScaleFactor": 1, "mobile": largura < 600})
            tab.wait("f.dataset.resumo==='ok' && !botao.disabled")
            tab.evaluate("""f.data_evento.value=f.data_entrega.value;f.noValidate=true;f.horario_entrega.value='';botao.click()""")
            try:
                tab.wait('document.activeElement.id === "id_horario_entrega" && !f.inert')
            except AssertionError:
                self.fail(tab.evaluate("[innerWidth,document.activeElement.id,estado.textContent,el('erros-reserva').textContent]"))
            self.assertTrue(tab.evaluate("f.horario_entrega.getAttribute('aria-invalid')==='true'"))
            self.assertFalse(Locacao.objects.exists())
            self.assertTrue(tab.evaluate('(()=>{const r=document.activeElement.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight})()'))
            self.assertEqual(tab.evaluate('document.getElementById("id_observacao").value'), "Não perder esta observação")
            self.assertEqual(tab.evaluate('document.getElementById("id_endereco_entrega").value'), "")
            self.assertEqual(tab.evaluate("f.normalizarSinal()"), "5.00")
            self.assertEqual(tab.evaluate('document.getElementById("id_sinal_forma_pagamento").value'), "dinheiro")
            tab.evaluate('document.getElementById("id_jogos").focus();document.querySelector("#erros-reserva a").click();true')
            self.assertEqual(tab.evaluate('document.activeElement.id'), "id_horario_entrega")
            self.assertTrue(tab.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            # A validação nativa também deve exibir o aviso e indicar o campo.
            tab.evaluate('document.getElementById("id_data_evento").value="";document.getElementById("id_data_evento").reportValidity();true')
            self.assertTrue(tab.evaluate('Array.from(document.querySelectorAll("#erros-reserva a")).some(a => a.hash === "#id_data_evento")'))

    def conferir_limpeza(self, t):
        self.assertTrue(t.evaluate("""f.inert && getComputedStyle(f).visibility==='hidden' &&
          Array.from(f.querySelectorAll('input, textarea, select')).every(c =>
            !c.value && !c.defaultValue && !c.getAttribute('value') && !c.textContent) &&
          !document.getElementById('quadroDisponibilidadeInicial') &&
          !document.querySelector('#bloqueiosMaterialLista li')"""))

    def test_indisponibilidade_temporaria_preserva_campos(self):
        t = self.abrir()
        self.preencher(t)
        t.evaluate("""const real=fetch; window.falhas=0;
          window.fetch=async (url,op)=>{
            if(op?.headers?.['X-Reserva']==='identidade'){
              if(++falhas===1) throw TypeError('offline');
              return new Response('temporariamente indisponível',{status:503});
            }
            return real(url,op);
          }""")
        outra = self.chrome.tab()
        for i in (1, 2):
            outra.call('Page.bringToFront')
            t.wait('document.hidden')
            t.call('Page.bringToFront')
            t.wait(f'falhas==={i}')
            self.assertTrue(t.evaluate("!f.inert && getComputedStyle(f).visibility==='visible'"))
            self.assertEqual(t.evaluate('f.endereco_entrega.value'), self.dados['endereco_entrega'])
        t.evaluate('window.fetch=real;botao.click()')
        self.confirmar(t)

    def test_resposta_cliente_atrasada_nao_repoe_dados_da_edicao(self):
        self.client.post(self.url,pacote(self.client,self.url,self.dados),HTTP_X_RESERVA='gravar')
        l = self.unica()
        self.url = reverse('locacoes:editar',args=[l.pk])
        t = self.abrir()
        self.assertTrue(t.evaluate("!!f.pessoa_avulsa_nome.defaultValue"))
        t.evaluate("""const real=fetch; window.fetch=async (url,op)=>{
          if (String(url).includes('/cliente/')) {
            await new Promise(ok=>window.continuar=ok);
            return {ok:true,status:200,json:async()=>{
              window.recebida=true;return {telefone:'99999',endereco:'Endereço atrasado'};
            }};
          }
          return real(url,op);
        };
        f.tipo_pessoa.value='cliente';
        f.cliente.add(new Option('Cliente anterior','123',true,true));
        f.cliente.dispatchEvent(new Event('change',{bubbles:true}))""")
        t.wait("!!window.continuar")
        self.client.logout()
        t.evaluate("window.dispatchEvent(new Event('online'))")
        t.wait("estado.textContent.includes('Sessão')")
        t.evaluate("continuar()")
        t.wait("window.recebida===true")
        self.conferir_limpeza(t)
        self.unica()

    def versao(self,t):
        return t.evaluate("""(async()=>{const db=await new Promise(ok=>{const q=indexedDB.open('locacoes-reservas-v1');q.onsuccess=()=>ok(q.result)});
            const a=await new Promise(ok=>{const q=db.transaction('dados').objectStore('dados').getAll();q.onsuccess=()=>ok(q.result)});
            db.close();return a.map(e=>e.revisao)})()""")

    def test_mesma_conta_gravacao_disputada(self):
        a=self.abrir()
        self.preencher(a)
        b=self.abrir()
        self.assertEqual(b.evaluate('f.endereco_entrega.value'),self.dados['endereco_entrega'])
        old=self.versao(b)
        b.evaluate("""f.observacao.value='revisao mais recente'; f.observacao.dispatchEvent(new Event('input',{bubbles:true}))""")
        import time
        deadline=time.monotonic()+5
        while self.versao(b)==old and time.monotonic()<deadline: time.sleep(.03)
        novo=self.versao(b)
        self.assertNotEqual(novo,old)
        a.call('Page.bringToFront')
        a.evaluate("window.confirm=()=>true; el('cancelar-reserva').click()")
        a.wait("estado.textContent.includes('outras abas') && !f.inert")
        self.assertEqual(self.versao(a),novo)
        # As duas abas tentam enviar a mesma reserva a partir de revisões distintas.
        barreira=Barrier(2)
        def enviar(tab):
            barreira.wait(5)
            return tab.evaluate("botao.click();true")
        with ThreadPoolExecutor(2) as ex:
            self.assertEqual(list(ex.map(enviar,[a,b])),[True,True])
        a.wait("estado.textContent.includes('outras abas') && !f.inert")
        self.confirmar(b)
        self.assertEqual(self.unica().observacao,'revisao mais recente')
        self.assertEqual(OperacaoReserva.objects.count(),1)
        self.assertEqual(self.versao(a),[])

    def login(self, user):
        t=self.chrome.tab()
        t.call('Network.enable')
        t.call('Network.setBlockedURLs',dict(urls=['https://*']))
        t.call('Page.navigate',dict(url=self.live_server_url+'/entrar/?next='+self.url))
        t.wait("!!document.querySelector('input[name=password]')")
        t.evaluate("""const frm=document.querySelector('input[name=password]').form;
           frm.elements.username.value="""+json.dumps(user.username)+""";
           frm.elements.password.value='senha-isolada';frm.requestSubmit();true""")
        t.wait("location.pathname==='/locacoes/nova/' && document.querySelector('#salvar-reserva')?.form.inert===false")
        t.evaluate("""window.f=document.getElementById('salvar-reserva').form;true""")
        t.wait("f.dataset.resumo==='ok'")
        return t

    def test_troca_real_duas_contas_abas_vivas(self):
        self.operador_teste.set_password('senha-isolada')
        self.operador_teste.save()
        outro=get_user_model().objects.create_superuser('segundo-operador',password='senha-isolada')
        a=self.login(self.operador_teste)
        a.evaluate("""window.el=id=>document.getElementById(id);window.botao=el('salvar-reserva');
            window.quadros=[];document.addEventListener('visibilitychange',()=>{
              if(!document.hidden) requestAnimationFrame(()=>quadros.push([getComputedStyle(f).visibility,f.inert]))});true""")
        self.preencher(a)
        ambito=a.evaluate("JSON.parse(el('protecao-reserva').textContent).ambito")
        b=self.login(outro)
        self.assertTrue(a.evaluate('document.hidden'))
        self.assertEqual(b.evaluate('[f.pessoa_avulsa_nome.value,f.pessoa_avulsa_telefone.value,f.endereco_entrega.value]'),['','',''])
        self.assertEqual(b.evaluate("""(async()=>{let resp=await fetch(location.pathname,{method:'POST',
          headers:{'X-Reserva':'chave','X-CSRFToken':f.elements.csrfmiddlewaretoken.value},
          body:new URLSearchParams({ambito:"""+json.dumps(ambito)+"""})});return [resp.status,!!(await resp.json()).chave]})()"""),[403,False])
        b.evaluate("""f.pessoa_avulsa_nome.value='Segunda conta';f.pessoa_avulsa_nome.dispatchEvent(new Event('input',{bubbles:true}));true""")
        b.wait("""(async()=>{const db=await new Promise(ok=>{const q=indexedDB.open('locacoes-reservas-v1');q.onsuccess=()=>ok(q.result)});
           const n=await new Promise(ok=>{const q=db.transaction('dados').objectStore('dados').count();q.onsuccess=()=>ok(q.result)});db.close();return n===2})()""")
        a.call('Page.bringToFront')
        a.wait('quadros.length>0')
        self.assertEqual(a.evaluate('quadros[0]'),['hidden',True])
        self.conferir_limpeza(a)
        a.evaluate("botao.click();true")
        c=self.login(self.operador_teste)
        self.assertEqual(c.evaluate("f.pessoa_avulsa_nome.value"), self.dados['pessoa_avulsa_nome'])
        self.assertEqual(c.evaluate("f.endereco_entrega.value"), self.dados['endereco_entrega'])
        d=self.login(outro)
        self.assertEqual(d.evaluate("f.pessoa_avulsa_nome.value"),'Segunda conta')
        self.assertFalse(Locacao.objects.exists())
        self.assertFalse(OperacaoReserva.objects.exists())

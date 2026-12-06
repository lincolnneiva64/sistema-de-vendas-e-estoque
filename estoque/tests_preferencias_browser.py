"""Interações no Django completo; servidor/banco exclusivamente de automação."""
import base64,json
from pathlib import Path
from uuid import uuid4
from django.test import override_settings
from django.urls import reverse
from django.contrib.auth import get_user_model
from . import tests_motor_comercial_browser as suporte
from .models import PreferenciaComercialCliente as P,EventoPreferenciaComercial as E,Produto


@override_settings(PREFERENCIAS_COMERCIAIS_HABILITADAS=True)
class PreferenciasBrowserTests(suporte.MotorComercialBrowserTests):
    def abrir_modulo(self,tab,contexto,largura):
        if contexto=='venda':self.abrir(tab,largura);self.abrir_oportunidades(tab)
        else:
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=950,deviceScaleFactor=1,mobile=largura<700))
            tab.call('Page.navigate',dict(url=self.live_server_url+reverse('estoque:pedido_criar')+'?cliente_id=31'))
            tab.wait("document.querySelector('#sugestoes-cliente-tbody input')!==null")
            tab.evaluate("document.getElementById('operador').value='"+str(self.operador.pk)+"';document.getElementById('btn-oportunidades-cliente').click()")
            tab.wait("document.querySelector('#oportunidadesComerciais [data-suspender]')!==null")

    def test_preferencias_persistencia_expiracao_interface_sem_layout_ou_consultas_automaticas(self):
        pasta=Path('artifacts/preferencias-comerciais-20261206');pasta.mkdir(parents=True,exist_ok=True)
        for contexto in ('venda','pedido'):
            for largura in (1366,390,320):
                tab=self.navegador();self.abrir_modulo(tab,contexto,largura)
                self.assertTrue(tab.evaluate("[...document.querySelectorAll('#oportunidadesComerciais article')].every(c=>c.querySelector('[data-suspender]')&&c.querySelector('[data-nao-oferecer]')&&c.querySelector('[data-incluir]')&&c.querySelector('[data-dispensar]'))"))
                self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
                pk=int(tab.evaluate("document.querySelector('#oportunidadesComerciais article').dataset.produtoId"))
                antes=E.objects.count()
                # Remover e zero continuam sem registrar recusa.
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-dispensar]').click()")
                self.assertEqual(E.objects.count(),antes)
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-suspender]').click()")
                alvo=int(tab.evaluate("document.querySelector('.oc-pref-produtos input').dataset.prefProduto"))
                self.assertFalse(tab.evaluate("document.querySelector('[aria-label=\"Motivo da preferência\"], [aria-label=\"Origem da decisão\"]')!==null"))
                tab.evaluate("document.querySelector('[data-prazo]').value='30';document.querySelector('[data-confirmar-preferencia]').click()")
                tab.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
                pref=P.objects.get(cliente_id=31,produto_id=alvo)
                self.assertEqual(pref.estado,'suspenso');self.assertEqual(pref.motivo,'');self.assertEqual(pref.origem_decisao,'operador')
                self.assertEqual(E.objects.latest('pk').origem_decisao,'operador')
                self.assertIsNotNone(E.objects.latest('pk').operador_id)
                self.assertFalse(tab.evaluate("document.querySelector('#oportunidadesComerciais article[data-produto-id=\""+str(alvo)+"\"]')!==null"))
                tab.evaluate("document.querySelector('[data-preferencias]').click()")
                tab.wait("document.querySelector('[data-reativar=\""+str(alvo)+"\"]')!==null")
                tab.evaluate("document.querySelector('[data-reativar=\""+str(alvo)+"\"]').click();document.querySelector('[data-confirmar-preferencia]').click()")
                tab.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
                self.assertEqual(P.objects.get(pk=pref.pk).estado,'liberado')
                # Estado compartilhado; inclui lista completa e apresentação compacta.
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-nao-oferecer]').click();document.querySelector('[data-confirmar-preferencia]').click()")
                tab.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
                self.assertTrue(P.objects.filter(cliente_id=31,estado='nao_oferecer').exists())
                (pasta/f'painel-{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                tab.evaluate("document.querySelector('#oportunidadesComerciais [data-fechar]').click()")

    def test_salvando_erro_reenvio_e_familia_com_selecao_explicita(self):
        outro=Produto.objects.get(pk=133)  # Já faz parte do fixture, como compra recente.
        tab=self.navegador();self.abrir_modulo(tab,'venda',390)
        tab.evaluate("[...document.querySelectorAll('.oc-categoria')].forEach(e=>e.open=true)")
        tab.evaluate("document.querySelector('#oportunidadesComerciais article[data-produto-id=\"132\"] [data-suspender]').click()")
        tab.evaluate("[...document.querySelectorAll('.oc-preferencias button')].find(b=>b.textContent.startsWith('Selecionar produtos da família')).click()")
        tab.wait("document.querySelectorAll('.oc-pref-produtos input').length===2")
        Path('artifacts/preferencias-comerciais-20261206/familia-confirmacao-390.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
        tab.evaluate("document.querySelector('.oc-pref-produtos button').click()")
        # Atrasa a resposta do POST: spinner e bloqueio devem durar até sua liberação.
        tab.evaluate("(()=>{const f=fetch;window.fetchPrefsOriginal=f;window.fetch=(u,o)=>o?.method==='POST'?new Promise(resolve=>{window.liberarPreferencia=()=>f(u,o).then(resolve)}):f(u,o)})();document.querySelector('[data-confirmar-preferencia]').click()")
        tab.wait("typeof liberarPreferencia==='function'")
        self.assertTrue(tab.evaluate("document.querySelector('[data-confirmar-preferencia]').disabled"))
        self.assertIn('Salvando',tab.evaluate("document.querySelector('[data-confirmar-preferencia]').textContent"))
        self.assertEqual(E.objects.count(),0)
        tab.evaluate("window.liberarPreferencia();window.fetch=window.fetchPrefsOriginal")
        tab.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(P.objects.filter(cliente_id=31,estado='suspenso').count(),2)
        self.assertEqual(E.objects.values('solicitacao').distinct().count(),1)
        tab.evaluate("document.querySelector('[data-nao-oferecer]').click();window.fetchPrefsOriginal=fetch;window.fetch=(u,o)=>o?.method==='POST'?Promise.reject(new Error('Falha de conexão simulada')):fetchPrefsOriginal(u,o);document.querySelector('[data-confirmar-preferencia]').click()")
        tab.wait("document.querySelector('.oc-preferencias .oc-aviso').textContent.includes('Falha')")
        self.assertFalse(tab.evaluate("document.querySelector('[data-confirmar-preferencia]').disabled"))
        self.assertTrue(tab.evaluate("document.querySelector('.oc-pref-produtos input').checked"))
        self.assertFalse(tab.evaluate("document.querySelector('.oc-pref-form select')!==null"))
        self.assertEqual(E.objects.count(),2)
        tab.evaluate("window.fetch=fetchPrefsOriginal;document.querySelector('[data-confirmar-preferencia]').click()")
        tab.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(E.objects.count(),3)

    def test_resposta_perdida_reenvio_e_troca_de_cliente_nao_contaminam_painel(self):
        tab=self.navegador();self.abrir_modulo(tab,'venda',1366)
        tab.evaluate("document.querySelector('[data-suspender]').click();window.fetchOriginal=fetch;window.fetch=(u,o)=>o?.method==='POST'?fetchOriginal(u,o).then(()=>{throw new Error('Confirmação perdida')}):fetchOriginal(u,o);document.querySelector('[data-confirmar-preferencia]').click()")
        tab.wait("document.querySelector('.oc-preferencias .oc-aviso').textContent.includes('perdida')")
        self.assertEqual(E.objects.count(),1)
        tab.evaluate("window.fetch=fetchOriginal;document.querySelector('[data-confirmar-preferencia]').click()")
        tab.wait("document.querySelector('.oc-status').classList.contains('oc-sucesso')")
        self.assertEqual(E.objects.count(),1);self.assertEqual(P.objects.get().versao,1)
        tab.evaluate("document.querySelector('[data-nao-oferecer]').click();window.fetchOriginal=fetch;window.fetch=(u,o)=>o?.method==='POST'?fetchOriginal(u,o).then(r=>new Promise(resolve=>{window.entregarResposta=()=>resolve(r)})):fetchOriginal(u,o);document.querySelector('[data-confirmar-preferencia]').click()")
        tab.wait("typeof entregarResposta==='function'")
        self.assertEqual(E.objects.count(),2)
        tab.evaluate("document.getElementById('clienteId').value='"+str(self.cliente2.pk)+"';document.getElementById('clienteId').dispatchEvent(new Event('change'));entregarResposta()")
        tab.wait("document.querySelector('.oc-status').textContent.includes('Cliente alterado')")
        self.assertTrue(tab.evaluate("document.querySelector('.oc-preferencias').hidden"))
        self.assertTrue(tab.evaluate("document.querySelector('[data-preferencias]').hidden"))
        self.assertFalse(P.objects.filter(cliente=self.cliente2).exists())

    def test_formulario_simplificado_precos_completos_e_sem_consultas_no_desktop_celular(self):
        pasta=Path('artifacts/preferencias-visual-20261206');pasta.mkdir(parents=True,exist_ok=True)
        self.novo('Marmitex Isopor B Apetite Bm102 1/100Un',pk=544,categoria=self.desc.nome,
                  unidade_compra='CT',unidade_venda_1='CT',unidade_venda_2='UN',vende_fracionado=True,
                  fator_conversao=100,quantidade=6,preco_vista=75,preco_prazo=80,
                  preco_vista_fracionado='0.80',preco_prazo_fracionado='0.90')
        for contexto in ('venda','pedido'):
            for largura in (1366,390,320):
                tab=self.navegador();self.abrir_modulo(tab,contexto,largura)
                recurso="performance.getEntriesByType('resource').filter(r=>r.name.includes('oportunidades=1')||r.name.includes('preferencias-comerciais')).length"
                req=tab.evaluate(recurso)
                tab.evaluate("document.querySelectorAll('#oportunidadesComerciais .oc-categoria').forEach(c=>c.open=true);window.cardTeste=document.querySelector('#oportunidadesComerciais article[data-produto-id=\"544\"]');cardTeste.querySelector('.oc-detalhes').open=true;cardTeste.scrollIntoView({block:'end'})")
                texto=tab.evaluate("cardTeste.querySelector('.oc-detalhes').textContent")
                for esperado in ['Preços e apresentação','1 CT = 100 UN','À vista: R$ 75,00 / CT','A prazo: R$ 80,00 / CT','Equivalente R$ 0,75 / UN','Avulso R$ 0,80 / UN','Equivalente R$ 0,80 / UN','Avulso R$ 0,90 / UN']:
                    self.assertIn(esperado,texto)
                for ausente in ['evidências','Ampliação do mix','Recuperação','histórico comercial disponível']:
                    self.assertNotIn(ausente,texto)
                self.assertTrue(tab.evaluate("parseFloat(getComputedStyle(cardTeste.querySelector('.oc-detalhes summary')).fontSize)>=parseFloat(getComputedStyle(cardTeste.querySelector('[data-suspender]')).fontSize)"))
                self.assertTrue(tab.evaluate("[...cardTeste.querySelectorAll('.oc-detalhes p')].every(p=>parseFloat(getComputedStyle(p).fontSize)>=15)"))
                self.assertEqual(tab.evaluate("cardTeste.querySelectorAll('.oc-detalhe-preco strong').length"),2)
                self.assertEqual(tab.evaluate(recurso),req)
                (pasta/f'precos-{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                for acao in ('suspender','nao-oferecer'):
                    tab.evaluate(f"cardTeste.querySelector('[data-{acao}]').click()")
                    self.assertEqual(tab.evaluate("document.querySelector('.oc-pref-produto').textContent"),'Marmitex Isopor B Apetite Bm102 1/100Un')
                    self.assertTrue(tab.evaluate("document.querySelector('.oc-pref-cliente').textContent.startsWith('Cliente: ')") )
                    self.assertFalse(tab.evaluate("document.querySelector('.oc-pref-form input[type=text]')!==null"))
                    if acao=='suspender':self.assertEqual(tab.evaluate("[...document.querySelector('[data-prazo]').options].map(o=>o.value)"),['15','30','60','90'])
                    else:self.assertFalse(tab.evaluate("document.querySelector('.oc-pref-form select')!==null"))
                    self.assertTrue(tab.evaluate("(()=>{const a=document.querySelector('.oc-pref-acoes-form').children;return Math.abs(a[0].getBoundingClientRect().top-a[1].getBoundingClientRect().top)<2})()"))
                    self.assertTrue(tab.evaluate("(()=>{const b=document.querySelector('.oc-pref-familia'),p=b.parentElement;return b.getBoundingClientRect().width>=p.clientWidth-26})()"))
                    self.assertTrue(tab.evaluate("document.querySelector('.oc-pref-produtos').hidden"))
                    self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
                    self.assertEqual(tab.evaluate(recurso),req)
                    (pasta/f'{acao}-{contexto}-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',dict(format='png'))['data']))
                    tab.evaluate("[...document.querySelectorAll('.oc-pref-acoes-form button')].find(b=>b.textContent==='Cancelar').click()")
                self.assertEqual(E.objects.count(),0)

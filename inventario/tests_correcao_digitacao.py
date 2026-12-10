"""Correção de digitação: dados fictícios, sem tocar no estoque operacional."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from decimal import Decimal

from offline.browser_support import Chrome
from . import services, contagem_admin
from .models import RodadaContagem, ConfirmacaoContagem, MovimentoObservado, AplicacaoAjuste
from estoque.models import Produto, MovimentacaoEstoqueManual, MovimentoFinanceiro
from .tests import produto


class CorrecaoDigitacaoTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_superuser('correcao-ficticia',password='teste')
        self.produto=produto(nome='Bala Icekiss Eucal 500G — fictício',unidade_compra='PCT',
            unidade_venda_1='PCT',unidade_venda_2='',vende_fracionado=False,fator_conversao=0,quantidade=1)
        self.inv=services.criar_inventario(self.user,criterio='manual',selecionados=[self.produto.pk])
        self.rodada=RodadaContagem.objects.get(item__inventario=self.inv)
        contagem_admin.confirmar(self.user,self.inv.pk,self.rodada.pk,
            contagem_admin.autorizacao(self.user,self.inv,self.rodada),'34',None)
        self.rodada.refresh_from_db();self.inv.refresh_from_db()
        self.client.force_login(self.user)
        self.url=reverse('inventario:detalhe',args=[self.inv.pk])

    def test_http_34_para_1_recalcula_divergencia_preserva_ok_historico_e_estoque(self):
        anterior=ConfirmacaoContagem.objects.values().get(rodada=self.rodada)
        referencia=(self.rodada.ok_em,self.rodada.esperado,self.rodada.sequencia_ok)
        estoque=list(Produto.objects.values())
        movimentos=list(MovimentoObservado.objects.values())
        url=reverse('inventario:editar_contagem_admin',args=[self.inv.pk,self.rodada.pk])
        post=dict(autorizacao=contagem_admin.autorizacao(self.user,self.inv,self.rodada),
            embalagens='1',confirmacao='sim',tipo='corrigir')
        response=self.client.post(url,post,HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()['destino'],self.url+'#titulo-resumo')
        self.rodada.refresh_from_db()
        self.assertEqual(self.rodada.contado_base,1)
        self.assertEqual((self.rodada.ok_em,self.rodada.esperado,self.rodada.sequencia_ok),referencia)
        self.assertEqual(RodadaContagem.objects.filter(item__inventario=self.inv).count(),1)
        self.assertEqual(ConfirmacaoContagem.objects.values().get(pk=anterior['id']),anterior)
        self.assertEqual(ConfirmacaoContagem.objects.count(),2)
        self.assertEqual(list(Produto.objects.values()),estoque)
        self.assertEqual(list(MovimentoObservado.objects.values()),movimentos)
        self.assertFalse(AplicacaoAjuste.objects.exists())
        self.assertFalse(MovimentacaoEstoqueManual.objects.exists())
        self.assertFalse(MovimentoFinanceiro.objects.exists())
        retorno=self.client.get(response.json()['destino'])
        self.assertContains(retorno,'Contagem anterior corrigida.')
        linha=retorno.context['linhas'][0]
        self.assertEqual(linha['comparacao_atual']['diferenca'],Decimal('0'))
        repetida=self.client.post(url,post,HTTP_ACCEPT='application/json')
        self.assertEqual(repetida.status_code,200)
        self.assertEqual(ConfirmacaoContagem.objects.count(),2)

    def test_nova_contagem_so_quando_explicitamente_solicitada(self):
        antes=self.rodada.ok_em
        response=self.client.post(reverse('inventario:editar_contagem_admin',args=[self.inv.pk,self.rodada.pk]),
            dict(autorizacao=contagem_admin.autorizacao(self.user,self.inv,self.rodada),embalagens='1',confirmacao='sim',tipo='nova'),HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(RodadaContagem.objects.filter(item__inventario=self.inv).count(),2)
        self.rodada.refresh_from_db();self.assertEqual(self.rodada.ok_em,antes)
        self.produto.refresh_from_db();self.assertEqual(self.produto.quantidade,1)

    def test_navegador_pct_sem_conversao_total_e_envio_da_correcao(self):
        chrome_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not Path(chrome_path).is_file():self.skipTest('Chrome indisponível')
        html=self.client.get(self.url).content.decode()
        html=re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S)
        css=(Path(settings.BASE_DIR)/'static/inventario/revisao.css').read_text(encoding='utf-8')
        html=html.replace('</head>','<style>'+css+'</style></head>')
        script=(Path(settings.BASE_DIR)/'static/inventario/contagem_admin.js').read_text(encoding='utf-8')
        with TemporaryDirectory(prefix='correcao-pct-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(chrome_path,profile).start()
            try:
                tab=chrome.tab();tab.call('Network.enable');tab.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
                frame=tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                tab.evaluate(script)
                tab.evaluate("document.querySelector('[data-abrir-edicao-admin]').click();window.formAdmin=document.querySelector('[data-edicao-admin]');")
                self.assertTrue(tab.evaluate('formAdmin.querySelector("button[type=submit]").disabled'))
                for largura,altura in [(1280,900),(390,844),(320,640)]:
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':largura,'height':altura,'deviceScaleFactor':1,'mobile':largura<500})
                    self.assertTrue(tab.evaluate('formAdmin.closest("dialog").scrollHeight<=formAdmin.closest("dialog").clientHeight+1'))
                    self.assertTrue(tab.evaluate('formAdmin.closest("dialog").getBoundingClientRect().width<=innerWidth'))
                tab.evaluate('formAdmin.closest("dialog").close();')
                tab.evaluate('''window.envios=[];window.fetch=async(url,opts)=>{envios.push(Object.fromEntries(opts.body));return {ok:false,headers:new Headers({'content-type':'application/json'}),json:async()=>({erro:'Falha fictícia: preservar valores'})};};
                    window.formAdmin=document.querySelector('[data-edicao-admin]');document.querySelector('[data-abrir-edicao-admin]').click();
                    formAdmin.elements.embalagens.value='1';formAdmin.elements.embalagens.dispatchEvent(new Event('input',{bubbles:true}));formAdmin.requestSubmit();''')
                diagnostico=tab.evaluate("({total:formAdmin.querySelector('[data-total-admin]').textContent,envios:envios,campos:[...formAdmin.elements].map(e=>({name:e.name,value:e.value,valido:e.validity?.valid,mensagem:e.validationMessage}))})")
                self.assertEqual(diagnostico['total'],'1 PCT',diagnostico)
                self.assertEqual(len(diagnostico['envios']),1,diagnostico)
                self.assertEqual(diagnostico['envios'][0]['embalagens'],'1')
                self.assertEqual(diagnostico['envios'][0]['tipo'],'corrigir')
                tab.wait("formAdmin.querySelector('[data-mensagem-admin]').textContent.includes('Falha fictícia')")
                self.assertEqual(tab.evaluate("formAdmin.querySelectorAll('[type=radio]').length"),0)
                self.assertIsNone(tab.evaluate('formAdmin.elements.avulsos||null'))
                tab.evaluate("formAdmin.querySelector('.nova-contagem-admin').open=true;formAdmin.querySelector('[data-nova-contagem]').click();")
                self.assertEqual(tab.evaluate('formAdmin.elements.tipo.value'),'nova')
                self.assertEqual(tab.evaluate('envios.length'),1)
                tab.evaluate("formAdmin.querySelector('[data-voltar-correcao]').click();")
                self.assertEqual(tab.evaluate('formAdmin.elements.tipo.value'),'corrigir')
                self.assertEqual(tab.evaluate('formAdmin.elements.embalagens.value'),'1')
                # A relação física preserva a intenção explícita, sem salvar a contagem automaticamente.
                relacao=(Path(settings.BASE_DIR)/'static/inventario/avulsos_fisicos.js').read_text(encoding='utf-8')
                tab.evaluate('formAdmin.closest("dialog").close();')
                tab.evaluate("(()=>{const sessionStorage={getItem:()=>JSON.stringify({embalagens:'4',avulsos:'0',tipo:'nova'}),removeItem(){}};"+relacao+"})()")
                self.assertEqual(tab.evaluate('formAdmin.elements.tipo.value'),'nova')
                self.assertEqual(tab.evaluate('formAdmin.elements.embalagens.value'),'4')
                self.assertEqual(tab.evaluate('envios.length'),1)
                tab.evaluate('formAdmin.closest("dialog").close();document.querySelector("[data-abrir-edicao-admin]").click();')
                self.assertEqual(tab.evaluate('formAdmin.elements.tipo.value'),'corrigir')
            finally:chrome.stop()

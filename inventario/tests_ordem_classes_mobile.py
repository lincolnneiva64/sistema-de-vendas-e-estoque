"""Ordenação visual da contagem, em banco descartável e navegador sem rede."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase,Client
from django.urls import reverse

from estoque.models import Funcionario,Produto,MovimentacaoEstoqueManual
from offline.browser_support import Chrome
from . import services
from .models import RodadaContagem,ConfirmacaoContagem,EventoInventario,MovimentoObservado
from .tests import produto


class OrdemClassesMobileTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_superuser('classe-ficticia',password='teste')
        dados=[('Zulu','Bebidas'),('Água','Bebidas'),('Banana','Alimentos'),('Açúcar','Alimentos'),('Sem Categoria',None)]
        self.produtos=[produto(nome=nome,categoria=classe,unidade_compra='UN',unidade_venda_1='UN',
            vende_fracionado=False,unidade_venda_2='',fator_conversao=0) for nome,classe in dados]
        self.inv=services.criar_inventario(self.user,criterio='manual',selecionados=[p.pk for p in self.produtos])
        self.rodadas={r.item.cadastro['nome']:r for r in RodadaContagem.objects.filter(item__inventario=self.inv).select_related('item')}
        funcionario=Funcionario.objects.create(nome='Contador fictício')
        self.acesso,self.token=services.gerar_acesso(self.user,self.inv.pk,funcionario.pk,[r.pk for r in self.rodadas.values()])
        services.salvar_contagem(self.acesso.pk,self.rodadas['Zulu'].pk,0,'4',None,True)
        services.salvar_contagem(self.acesso.pk,self.rodadas['Banana'].pk,0,'2',None,False)
        self.mobile=Client();self.mobile.post(reverse('inventario:convite',args=[self.token]))
        self.url=reverse('inventario:mobile')

    def estado(self):
        return {m.__name__:list(m.objects.order_by('pk').values()) for m in
            (Produto,RodadaContagem,ConfirmacaoContagem,EventoInventario,MovimentoObservado,MovimentacaoEstoqueManual)}

    def test_metadados_congelados_sem_classe_e_ordem_alfabetica_existente(self):
        antes=self.estado()
        # Alteração descritiva posterior não muda a classe congelada na conferência.
        Produto.objects.filter(pk=self.produtos[1].pk).update(categoria='Outra categoria')
        antes=self.estado()
        response=self.mobile.get(self.url,HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code,200)
        produtos=response.json()['produtos']
        self.assertEqual([p['nome'] for p in produtos],['Açúcar','Água','Banana','Sem Categoria','Zulu'])
        self.assertEqual(next(p['classe'] for p in produtos if p['nome']=='Água'),'Bebidas')
        self.assertEqual(next(p['classe'] for p in produtos if p['nome']=='Sem Categoria'),'')
        self.assertEqual(self.estado(),antes)
        self.assertNotIn('esperado',produtos[0]);self.assertNotIn('estoque',produtos[0])
        html=self.mobile.get(self.url).content.decode()
        self.assertIn('value="classe" checked',html)
        self.assertLess(html.index('id="progresso-contagem"'),html.index('id="ordem-produtos"'))

    def navegador(self,unica=False):
        caminho=r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not Path(caminho).is_file():self.skipTest('Chrome indisponível')
        if unica:
            for item in self.inv.itens.all():
                item.cadastro['categoria']='Bebidas';item.save(update_fields=['cadastro'])
        html=self.mobile.get(self.url).content.decode()
        antes=self.estado()
        html=re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S)
        css=(Path(settings.BASE_DIR)/'static/inventario/contagem.css').read_text(encoding='utf-8')
        html=html.replace('</head>','<style>'+css+'</style></head>')
        js=(Path(settings.BASE_DIR)/'static/inventario/contagem.js').read_text(encoding='utf-8')
        with TemporaryDirectory(prefix='ordem-classes-mobile-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome(caminho,profile).start()
            try:
                tab=chrome.tab();tab.call('Network.enable');tab.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
                frame=tab.call('Page.getFrameTree')['frameTree']['frame']['id']
                tab.call('Page.setDocumentContent',{'frameId':frame,'html':html})
                tab.evaluate('window.chamadasOrdem=0;window.fetch=async()=>{chamadasOrdem++;throw new Error("Sem rede no teste de ordenação");};')
                tab.evaluate(js)
                nomes=lambda:tab.evaluate('[...document.querySelectorAll("#produtos-pendentes > article > h2")].map(n=>n.textContent)')
                titulos=lambda:tab.evaluate('[...document.querySelectorAll("#produtos-pendentes > [data-cabecalho-classe]")].map(n=>n.textContent)')
                if unica:
                    self.assertEqual(titulos(),['Bebidas · 4 produtos'])
                    self.assertEqual(nomes(),['Açúcar','Água','Banana','Sem Categoria'])
                else:
                    self.assertEqual(titulos(),['Alimentos · 2 produtos','Bebidas · 1 produto','Sem classe · 1 produto'])
                    self.assertEqual(nomes(),['Açúcar','Banana','Água','Sem Categoria'])
                for width in [390,320]:
                    tab.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':844,'deviceScaleFactor':1,'mobile':True})
                    self.assertTrue(tab.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                pk=self.rodadas['Açúcar'].pk
                tab.evaluate('window.formRascunho=document.querySelector("form[data-produto-id=\\"'+str(pk)+'\\"]");formRascunho.elements.embalagens.value="7";formRascunho.elements.embalagens.dispatchEvent(new Event("input",{bubbles:true}));formRascunho.closest("article").querySelector("textarea").value="Observação ainda não enviada";')
                tab.evaluate('''window.nosContagem=[...document.querySelectorAll('article.card')];
                    window.estadoOrdem=()=>[...document.querySelectorAll('article.card')].sort((a,b)=>a.id.localeCompare(b.id)).map(c=>({id:c.id,
                        campos:[...c.querySelectorAll('input,textarea,select,button')].map(n=>({valor:n.value,marcado:n.checked,readonly:n.readOnly,disabled:n.disabled})),
                        horario:c.querySelector('[data-horario-ultimo-ok]').textContent,mensagem:c.querySelector('form.contagem .mensagem').textContent}));
                    window.antesOrdem=estadoOrdem();
                    window.escolherOrdem=valor=>{const radio=document.querySelector('#ordem-produtos [value="'+valor+'"]');radio.checked=true;radio.dispatchEvent(new Event('change',{bubbles:true}));};''')
                for _ in range(6):
                    tab.evaluate('escolherOrdem("alfabetica")')
                    self.assertEqual(nomes(),['Açúcar','Água','Banana','Sem Categoria'])
                    self.assertEqual(titulos(),[])
                    tab.evaluate('escolherOrdem("classe")')
                self.assertTrue(tab.evaluate('JSON.stringify(antesOrdem)===JSON.stringify(estadoOrdem())'))
                self.assertTrue(tab.evaluate('nosContagem.every(n=>document.getElementById(n.id)===n)'))
                self.assertEqual(tab.evaluate('chamadasOrdem'),0)
                self.assertEqual(self.estado(),antes)
                self.assertEqual(tab.evaluate('document.querySelectorAll("article.card").length'),5)
                # Resposta real do endpoint no banco de teste: agrupar continua funcionando após o OK.
                resposta=self.mobile.post(reverse('inventario:contar',args=[pk]),
                    dict(versao=0,embalagens='7',acao='ok'),HTTP_ACCEPT='application/json')
                self.assertEqual(resposta.status_code,200,resposta.content)
                tab.evaluate('window.respostaOK='+json.dumps(resposta.json())+';window.fetch=()=>new Promise(resolve=>{window.entregarResposta=()=>resolve({ok:true,headers:new Headers({"content-type":"application/json"}),json:async()=>respostaOK});});formRascunho.querySelector("[value=ok]").click();')
                tab.wait('typeof entregarResposta==="function"')
                tab.evaluate('escolherOrdem("alfabetica");escolherOrdem("classe");entregarResposta();')
                tab.wait('document.querySelector("#lista-produtos-conferidos").contains(formRascunho)')
                self.assertEqual(tab.evaluate('formRascunho.closest("article").querySelector("textarea").value'),'Observação ainda não enviada')
                self.assertEqual(tab.evaluate('document.querySelector("[data-total-conferidos]").textContent'),'2')
                if unica:self.assertEqual(titulos(),['Bebidas · 3 produtos'])
                else:self.assertEqual(titulos(),['Alimentos · 1 produto','Bebidas · 1 produto','Sem classe · 1 produto'])
                tab.evaluate('escolherOrdem("alfabetica");escolherOrdem("classe");')
                self.assertEqual(tab.evaluate('document.querySelectorAll("article.card").length'),5)
            finally:chrome.stop()

    def test_varias_classes_sem_classe_preserva_formularios_e_agrupamento_apos_ok(self):self.navegador()
    def test_uma_classe_preserva_formularios_e_agrupamento_apos_ok(self):self.navegador(unica=True)

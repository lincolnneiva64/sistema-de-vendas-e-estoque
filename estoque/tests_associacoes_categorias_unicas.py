"""Configuração única por categoria; gravações só no PostgreSQL descartável."""
import json
import base64
from pathlib import Path
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from .tests_associacoes_comerciais import Base, produto
from . import tests_associacoes_salvamento_browser as browser
from .models import Categoria, Produto, AssociacaoCategoriaSegmento as A, ExcecaoProdutoSegmento as E
from .services import associacoes_comerciais as svc


class CategoriasUnicasTests(Base,TestCase):
    def setUp(self):
        super().setUp()
        self.var=Categoria.objects.create(nome='Variedades')
        self.gelo=produto('Gelo Escama',pk=1063,categoria=self.var.nome)
        self.inativo=produto('Gelo Em Cubo Pc',pk=1065,categoria=self.var.nome,ativo=False)
        self.excluido=produto('Excluido',categoria=self.var.nome,excluido=True)
        self.salvar(afinidades={self.var.pk:'individual',self.desc.pk:'complementar'})
        # Simula inclusões históricas preservadas de produtos hoje indisponíveis.
        E.objects.bulk_create([E(segmento=self.bar,produto=p,acao='incluir')
                              for p in (self.gelo,self.inativo,self.excluido,self.p2)])

    def test_indisponiveis_fora_de_todos_os_fragmentos_sem_remover_registros(self):
        antes=svc.estado(self.bar.pk)
        for modo in ('catalogo','associados','especificos','desvinculados','excecoes','buscar_especificos'):
            r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':modo,'fragmento':1,'q':'Gelo'})
            self.assertEqual(r.status_code,200)
            self.assertEqual({l['produto'].pk for l in r.context['linhas']},
                             set() if modo=='desvinculados' else {self.gelo.pk})
            self.assertNotContains(r,'Gelo Em Cubo Pc')
        r=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'especificos','fragmento':1})
        self.assertNotContains(r,'Excluido')
        self.assertEqual(svc.estado(self.bar.pk),antes)
        self.assertFalse(Produto.objects.get(pk=1065).ativo)

    def test_uma_localizacao_por_produto_e_contagens_somente_elegiveis(self):
        r=self.client.get(self.url,{'segmento':self.bar.pk})
        self.assertNotContains(r,'data-chave="especificos"')
        self.assertNotContains(r,'data-chave="desvinculados"')
        self.assertEqual(r.context['total_efetivo'],3)
        vistos=[]
        for g in r.context['grupos_categorias']:
            filtros=[{'familia':f['chave']} for f in g['familias']] or [{}]
            self.assertContains(r,'data-chave="cat-%s"'%g['categoria'].pk,count=1)
            for filtro in filtros:
                frag=self.client.get(self.url,{'segmento':self.bar.pk,'mostrar':'catalogo','fragmento':1,
                                               'categoria':g['categoria'].pk,**filtro})
                vistos += [l['produto'].pk for l in frag.context['linhas']]
        self.assertEqual(len(vistos),len(set(vistos)))
        self.assertEqual(set(vistos),{self.p1.pk,self.p2.pk,self.p3.pk,self.gelo.pk})
        grupos={g['categoria'].pk:g for g in r.context['grupos_categorias']}
        self.assertEqual((grupos[self.var.pk]['vinculados'],grupos[self.var.pk]['total']),(1,1))

    def test_quatro_afinidades_editaveis_sem_converter_as_demais(self):
        for afinidade in ('principal','complementar','individual','sem'):
            r=self.client.post(self.url,{'segmento':self.bar.pk,'operacao':'categorias',
                'versao':svc.versao(svc.estado(self.bar.pk)),'cat_'+str(self.beb.pk):afinidade},follow=True)
            self.assertEqual(r.status_code,200)
            self.assertEqual(A.objects.get(segmento=self.bar,categoria=self.var).afinidade,'individual')
            grupos={g['categoria'].pk:g for g in r.context['grupos_categorias']}
            self.assertEqual(grupos[self.beb.pk]['afinidade'],afinidade)

    def test_checkbox_na_categoria_preserva_excecoes_e_salva_zero(self):
        for marcados in ([self.gelo.pk],[],[self.gelo.pk]):
            r=self.client.post(self.url,{'segmento':self.bar.pk,'operacao':'vinculos',
                'versao':svc.versao(svc.estado(self.bar.pk)),
                'vinculos':json.dumps({str(self.gelo.pk):self.gelo.pk in marcados})},HTTP_X_ASSOCIACOES_VINCULOS='1')
            self.assertEqual(r.status_code,200)
            self.assertEqual(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.gelo.pk).exists(),bool(marcados))
            self.assertEqual(E.objects.filter(produto_id__in=[1065,self.excluido.pk],acao='incluir').count(),2)

    def test_consultas_nao_crescem_com_catalogo_e_get_nao_altera_configuracao(self):
        antes=svc.estado(self.bar.pk)
        self.client.get(self.url,{'segmento':self.bar.pk})
        counts=[]
        for tamanho in (0,60):
            for i in range(tamanho):produto('Lote %03d'%i,categoria=self.var.nome)
            with CaptureQueriesContext(connection) as queries:
                r=self.client.get(self.url,{'segmento':self.bar.pk})
            self.assertEqual(r.status_code,200);counts.append(len(queries))
        self.assertEqual(counts[0],counts[1])
        self.assertEqual(svc.estado(self.bar.pk),antes)


class CategoriasUnicasBrowserTests(browser.SalvamentoCentralBrowserTests):
    """Reexecuta também a matriz central, falhas, pesquisas e salvamentos anteriores."""
    def setUp(self):
        super().setUp()
        self.var=Categoria.objects.create(nome='Variedades')
        self.tempero=Categoria.objects.create(nome='Tempero E Condimentos')
        self.gelo=produto('Gelo Escama',pk=1063,categoria=self.var.nome)
        self.inativo=produto('Gelo Em Cubo Pc',pk=1065,categoria=self.var.nome,ativo=False)
        self.aji=produto('Aji-No-Moto',categoria=self.tempero.nome)
        self.salvar(afinidades={self.var.pk:'individual'})
        E.objects.bulk_create([E(segmento=self.bar,produto=p,acao='incluir') for p in (self.gelo,self.inativo,self.aji)])

    def abrir_categoria(self,tab,cat):
        g='document.querySelector(\'[data-chave="cat-'+str(cat.pk)+'"]\')'
        tab.wait("document.readyState==='complete'&&!!document.getElementById('gruposComerciais')&&!!"+g,timeout=30)
        tab.evaluate('(()=>{let d='+g+';while(d){if(d.tagName==="DETAILS")d.open=true;d=d.parentElement;}})()')
        tab.wait(g+".querySelector('.vinculo-produto')!==null",timeout=30)
        return g

    def test_local_unico_gelos_afinidades_e_cancelar_desktop_celular(self):
        tab=self.navegador()
        for largura in (1366,390,320):
            tab.call('Emulation.setDeviceMetricsOverride',dict(width=largura,height=900,deviceScaleFactor=1,mobile=largura<700))
            var=self.abrir_categoria(tab,self.var);tempero=self.abrir_categoria(tab,self.tempero)
            self.assertEqual(tab.evaluate("document.querySelectorAll('[data-chave^=especificos],[data-chave=desvinculados]').length"),0)
            self.assertEqual(tab.evaluate("document.querySelectorAll('.vinculo-produto[value=\"1065\"]').length"),0)
            self.assertEqual(tab.evaluate("document.querySelectorAll('.vinculo-produto[value=\""+str(self.aji.pk)+"\"]').length"),1)
            self.assertTrue(tab.evaluate(var+".querySelector('.vinculo-produto').checked"))
            self.assertFalse(tab.evaluate(var+".querySelector('.vinculo-produto').disabled"))
            self.assertEqual(tab.evaluate("document.querySelector('[data-contagem-categorias=individual]').textContent"),'1')
            self.assertEqual(tab.evaluate("getComputedStyle("+var+".querySelector(':scope>summary')).backgroundColor"),'rgb(180, 83, 9)')
            tab.evaluate(var+".querySelector('.vinculo-produto').click()")
            self.assertIn('1 alterações pendentes',tab.evaluate(var+".querySelector('.grupo-selecionados').textContent"))
            tab.evaluate(var+".querySelector('[data-cancelar-vinculos]').click()")
            self.assertTrue(tab.evaluate(var+".querySelector('.vinculo-produto').checked"))
            self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
            pasta=Path('artifacts/associacoes-unificadas-20261206');pasta.mkdir(parents=True,exist_ok=True)
            (pasta/f'categorias-{largura}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
        tab.evaluate("editarCategorias.click()")
        self.assertEqual(tab.evaluate("document.querySelector('[name=cat_"+str(self.var.pk)+"]').options.length"),4)

    def test_pendencia_legada_pesquisa_paginas_salvar_e_recarregar(self):
        for i in range(28):produto('Tempero %02d'%i,categoria=self.tempero.nome)
        tab=self.navegador();g=self.abrir_categoria(tab,self.tempero)
        tab.evaluate("(()=>{const m={versao:document.getElementById('gruposComerciais').dataset.versao,itens:{}};m.itens['"+str(self.aji.pk)+"']={salvo:true,herda:false,excecao:'incluir',categoria:'"+str(self.tempero.pk)+"',familia:'',grupo:'especificos-vinculados',escolha:false};sessionStorage.setItem("+json.dumps(self.key+'-vinculos')+",JSON.stringify(m));})()")
        self.recarregar(tab);g=self.abrir_categoria(tab,self.tempero)
        self.assertFalse(tab.evaluate(g+".querySelector('.vinculo-produto[value=\""+str(self.aji.pk)+"\"]').checked"))
        tab.evaluate(g+".querySelector('.paginacao-grupo a').click()")
        tab.wait(g+".dataset.loading==='0'&&"+g+".querySelectorAll('.vinculo-produto').length===4",timeout=30)
        ultimo=int(tab.evaluate(g+".querySelector('.vinculo-produto').value"))
        tab.evaluate(g+".querySelector('.vinculo-produto').click()")
        tab.evaluate(g+".querySelector('.busca-grupo [name=q]').value='Aji';"+g+".querySelector('.busca-grupo').requestSubmit()")
        tab.wait(g+".dataset.loading==='0'&&"+g+".querySelectorAll('.vinculo-produto').length===1",timeout=30)
        self.assertIn('2 alterações pendentes',tab.evaluate(g+".querySelector('.grupo-selecionados').textContent"))
        self.salvar_no_navegador(tab,g);self.recarregar(tab);g=self.abrir_categoria(tab,self.tempero)
        tab.wait(g+".querySelector('.grupo-selecionados').textContent.includes('0 alterações pendentes')",timeout=30)
        self.assertTrue(tab.evaluate(g+".querySelector('[data-salvar-vinculos]').disabled"))
        self.assertFalse(svc.produtos_efetivos([self.bar.pk]).filter(pk=self.aji.pk).exists())
        self.assertTrue(svc.produtos_efetivos([self.bar.pk]).filter(pk=ultimo).exists())

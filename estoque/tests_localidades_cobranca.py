"""Billing UI reuses Vendas and never edits a receivable during consultation."""
import io
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
from django.test import TestCase, SimpleTestCase
from django.urls import reverse
from estoque import views
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from estoque import tests_localidades_comerciais as localidades_tests
HOJE = localidades_tests.HOJE


class LocalidadesCobrancaTests(PostgreSQLIsoladoTests, TestCase):
    setUp = localidades_tests.LocalidadesComerciaisTests.setUp
    nota = localidades_tests.LocalidadesComerciaisTests.nota
    conta = localidades_tests.LocalidadesComerciaisTests.conta

    def test_atraso_por_conta_parcial_futura_sem_data_e_origem(self):
        venda = self.nota(self.c, 10, 100, tipo_pagamento='A prazo')
        parcial = self.conta(self.c, dias=21, saldo=51, valor_original=100, status='parcial', venda=venda)
        self.conta(self.c, dias=10, saldo=12)
        self.conta(self.c, dias=-5, saldo=13)
        sem_data = self.conta(self.c, data_vencimento=None, saldo=14)
        self.client.force_login(self.admin)
        before = list(views.ContaReceber.objects.values())
        with patch('django.utils.timezone.localdate', return_value=HOJE):
            response = self.client.get(reverse('estoque:relatorios_vendas'), {'secao':'localidades_dividas','cliente_id':self.c.pk})
        self.assertContains(response, '21 dias de atraso')
        self.assertContains(response, '10 dias de atraso')
        self.assertContains(response, '<dd>Em dia</dd>', count=1)
        self.assertContains(response, 'Vencimento não informado', count=1)
        self.assertContains(response, 'R$ 49,00')
        self.assertContains(response, f'Conta #{parcial.pk} · <a href="{reverse("estoque:venda_detalhe",args=[venda.pk])}" data-localidades-origem>Venda #{venda.pk}</a>')
        self.assertContains(response, f'Conta #{sem_data.pk}')
        self.assertEqual(list(views.ContaReceber.objects.values()), before)
        self.assertFalse(views.RecebimentoContaReceber.objects.exists())

    def test_cobranca_reutiliza_resumo_atual_incluindo_pagamento_parcial_e_imagem(self):
        self.c.whatsapp='(91) 98888-7777'; self.c.save(update_fields=['whatsapp'])
        venda=self.nota(self.c,10,100,tipo_pagamento='A prazo')
        conta=self.conta(self.c,data_vencimento=None,saldo=51,valor_original=100,status='parcial',venda=venda)
        self.client.force_login(self.admin)
        url=reverse('estoque:relatorios_vendas')
        before=list(views.ContaReceber.objects.values())
        with patch('django.utils.timezone.localdate',return_value=HOJE):
            response=self.client.get(url,{'secao':'localidades_cobranca','cliente_id':self.c.pk})
            self.assertEqual(response.status_code,200)
            expected=views._resumo_cliente_venda(self.c)
            self.assertEqual(response.json(),expected)
            preview=response.json()['whatsapp_cobranca']['contas']
            self.assertEqual((preview[0]['status'],preview[0]['valor'],preview[0]['vencida']),('Vencimento não informado','R$ 51,00',False))
            original_text=ImageDraw.ImageDraw.text
            with patch.object(ImageDraw.ImageDraw,'text',autospec=True,side_effect=original_text) as text:
                png=self.client.get(reverse('estoque:cliente_cobranca_imagem',args=[self.c.pk]))
            self.assertEqual(png.status_code,200)
            image=Image.open(io.BytesIO(png.content));self.assertEqual(image.width,1080)
            written=[str(call.args[2]) for call in text.call_args_list]
            self.assertIn('Vencimento não informado',written)
            self.assertNotIn('Em dia',written)
            # Reopening consults the new balance rather than reusing browser data.
            views.ContaReceber.objects.filter(pk=conta.pk).update(valor_em_aberto=40)
            fresh=self.client.get(url,{'secao':'localidades_cobranca','cliente_id':self.c.pk}).json()
            self.assertEqual(fresh['whatsapp_cobranca']['contas'][0]['valor'],'R$ 40,00')
            views.ContaReceber.objects.filter(pk=conta.pk).update(valor_em_aberto=51)
        self.assertEqual(list(views.ContaReceber.objects.values()),before)
        self.assertFalse(views.RecebimentoContaReceber.objects.exists())

    def test_cobranca_sem_divida_e_permissoes_somente_consulta(self):
        url=reverse('estoque:relatorios_vendas');params={'secao':'localidades_cobranca','cliente_id':self.c.pk}
        self.assertEqual(self.client.get(url,params).status_code,302)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url,params).status_code,405)
        self.assertEqual(self.client.get(url,{**params,'cliente_id':1126}).status_code,400)
        self.assertEqual(self.client.get(url,{**params,'cliente_id':'x'}).status_code,400)
        data=self.client.get(url,params).json()
        self.assertEqual(data['whatsapp_cobranca']['contas'],[])
        self.assertEqual(data['financeiro']['contas_abertas_qtd'],0)

    def test_origem_reutiliza_nota_com_retorno_seguro_sem_mudar_conta(self):
        venda=self.nota(self.c,10,51,tipo_pagamento='A prazo')
        conta=self.conta(self.c,data_vencimento=None,saldo=51,venda=venda)
        self.client.force_login(self.admin)
        state=f'#desempenho-localidades?cliente={self.c.pk}&filtro=todos&ordem=nome&dividas=1&cidade=localidades-cidade-1&bairro=localidade-1&rolagem=2345'
        target=reverse('estoque:relatorios_vendas')+'?data_inicial=2026-11-01&data_final=2026-11-28'+state
        before=list(views.ContaReceber.objects.values())
        response=self.client.get(reverse('estoque:venda_detalhe',args=[venda.pk]),{'next':target})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context['retorno_url'],target)
        self.assertContains(response,'Voltar ao relatório')
        self.assertTrue(views.EventoVenda.objects.filter(venda=venda,tipo_evento='nota_visualizada').exists())
        self.assertEqual(list(views.ContaReceber.objects.values()),before)
        conta.refresh_from_db();self.assertIsNone(conta.data_vencimento)


class CobrancaCompartilhadaJavaScriptTests(SimpleTestCase):
    def test_mesma_previa_nao_envia_nem_abre_whatsapp_sem_clique(self):
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        root=Path(__file__).resolve().parents[1]
        markup=(root/'estoque/templates/estoque/includes/cobranca_cliente.html').read_text(encoding='utf-8')
        markup=markup[markup.index('<div id="cobrancaPreviewOverlay"'):markup.index('<script src=')]
        script=(root/'static/estoque/cobranca-cliente.js').read_text(encoding='utf-8')
        import json
        setup='document.body.innerHTML='+json.dumps('<button id="origin">Cobrar</button>'+markup)+';'
        setup += "document.getElementById('cobrancaPreviewOverlay').dataset.clientesUrl='http://127.0.0.1:8000/estoque/clientes/';"
        scenario=r'''
let opened=[];window.open=(...args)=>opened.push(args);
document.getElementById('origin').focus();
window.CobrancaCliente.abrir({nome:'Cliente realce',financeiro:{contas_abertas_qtd:1,contas_abertas_total:'51.00'},whatsapp_cobranca:{url:'https://web.whatsapp.com/send?phone=5591999999999',visual_url:'/imagem/',contas:[{titulo:'Venda #543',valor:'R$ 51,00',vencimento:'',status:'Vencimento não informado'}]}});
await new Promise(resolve=>setTimeout(resolve,30));
if(opened.length!==0)throw Error('Automatic send/open');
if(!document.getElementById('cobrancaPreviewContas').textContent.includes('Vencimento não informado'))throw Error('Unknown maturity mislabeled');
document.getElementById('btnAbrirCobrancaVisual').click();
if(opened.length!==1||opened[0][0]!=='/imagem/')throw Error('Wrong image action');
document.getElementById('btnAbrirWhatsappCobranca').click();
if(opened.length!==2||!opened[1][0].startsWith('https://web.whatsapp.com/'))throw Error('Wrong manual WhatsApp action');
if(document.activeElement.id!=='origin'||document.getElementById('cobrancaPreviewOverlay').getAttribute('aria-hidden')!=='true')throw Error('Focus not returned');
return true;
'''
        self.assertTrue(SuspensionJavaScriptTests().evaluate(setup+script+scenario))

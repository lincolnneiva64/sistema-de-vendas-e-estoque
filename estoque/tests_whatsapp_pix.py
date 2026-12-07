"""Composição e navegação simulada: nunca envia WhatsApp a clientes reais."""
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from django.test import SimpleTestCase,TestCase,override_settings
from django.urls import reverse
from django.utils import timezone
from .tests_relatorios import PostgreSQLIsoladoTests
from . import tests_localidades_comerciais as fixtures
from .services.pagamento_pix import dados_pix,chave_pix_visual
from . import views
from .models import Venda,ContaReceber,EventoVenda


class TextoPixTests(SimpleTestCase):
    def test_chave_isolada_e_configuracao_exata(self):
        self.assertEqual(dados_pix(),{'chave':'91984111011','titular':'Lincoln A Neiva','banco':'Nubank'})
        self.assertEqual(dados_pix()['chave'].splitlines(),['91984111011'])
        self.assertEqual(chave_pix_visual(dados_pix()['chave']),'919 8411 1011')
        self.assertEqual(dados_pix()['chave'],'91984111011')

    @override_settings(PAGAMENTO_PIX={'chave':'(91) 98411-1011','titular':'Outro favorecido','banco':'Outro banco'})
    def test_configuracao_reutilizavel_sem_consultas_ou_integracao(self):
        self.assertEqual(dados_pix()['chave'],'91984111011')
        self.assertEqual(dados_pix()['titular'],'Outro favorecido')
        self.assertEqual(dados_pix()['banco'],'Outro banco')


class MensagensPixTests(PostgreSQLIsoladoTests,TestCase):
    setUp=fixtures.LocalidadesComerciaisTests.setUp
    nota=fixtures.LocalidadesComerciaisTests.nota
    conta=fixtures.LocalidadesComerciaisTests.conta

    def conferir(self,texto):
        self.assertNotIn('Facilite seu pagamento via Pix',texto)
        self.assertNotIn('91984111011',texto)
        self.assertNotIn('Favorecido:',texto)

    def test_notas_reenvios_atualizacoes_e_destinatario_manual_preservam_dados(self):
        self.client.force_login(self.admin)
        self.c.whatsapp='91988887777';self.c.save()
        sale=self.nota(self.c,11,50)
        antes=list(Venda.objects.values()),list(ContaReceber.objects.values())
        url=reverse('estoque:preparar_whatsapp_venda',args=[sale.pk])
        for _ in range(2):
            response=self.client.get(url);self.assertEqual(response.status_code,200)
            self.assertNotIn('text',parse_qs(urlsplit(response.context['whatsapp_url']).query,keep_blank_values=True))
            self.assertNotContains(response,'Segue nota em imagem.')
            self.assertNotContains(response,'mensagemClienteWhatsapp')
            self.assertContains(response,'data-chave="91984111011"')
            self.assertContains(response,'value="919 8411 1011"')
            self.assertContains(response,reverse('estoque:venda_whatsapp_imagem',args=[sale.pk]))
        self.assertEqual((list(Venda.objects.values()),list(ContaReceber.objects.values())),antes)
        # Atualização pressupõe nota já enviada, como no fluxo operacional.
        self.assertEqual(self.client.post(reverse('estoque:confirmar_whatsapp',args=[sale.pk])).status_code,200)
        antes=list(Venda.objects.values()),list(ContaReceber.objects.values())
        EventoVenda.objects.create(venda=sale,tipo_evento='cabecalho_nota_alterado',descricao='Vencimento alterado.')
        response=self.client.get(url)
        self.assertNotIn('text',parse_qs(urlsplit(response.context['whatsapp_url']).query,keep_blank_values=True))
        self.assertIsNotNone(response.context['whatsapp_atualizacao'])
        self.c.whatsapp='';self.c.whatsapp_normalizado='';self.c.save()
        response=self.client.get(url)
        self.assertEqual(response.context['whatsapp_url'],'')
        self.assertNotContains(response,'Segue nota em imagem.')
        self.assertEqual((list(Venda.objects.values()),list(ContaReceber.objects.values())),antes)

    def test_cobrancas_vendas_central_e_locacoes_com_um_unico_bloco(self):
        self.c.whatsapp='91988887777';self.c.save()
        conta=self.conta(self.c,dias=4,saldo=Decimal('25.50'))
        antes=list(ContaReceber.objects.values())
        simples=views._montar_whatsapp_cobranca_cliente(self.c,[],[])
        self.conferir(simples['mensagem'])
        self.conferir(parse_qs(urlsplit(simples['url']).query)['text'][0])
        central=views._montar_mensagem_cobranca_central(self.c,[conta],timezone.localdate())
        self.conferir(central);self.assertIn('R$ 25,50',central)
        with patch.object(views,'_locacao_materiais_resumo',return_value='Mesas'):
            texto=views._montar_mensagem_cobranca_locacao(SimpleNamespace(id=1,nome_contratante='Cliente isolado',
                saldo_devedor=Decimal('10'),data_vencimento_saldo=timezone.localdate(),data_entrega=timezone.localdate()),timezone.localdate())
        self.conferir(texto);self.assertIn('nao de venda de mercadorias',texto)
        self.assertEqual(list(ContaReceber.objects.values()),antes)

    def test_rodape_imagens_preserva_todos_os_pixels_anteriores_e_nao_grava(self):
        from PIL import Image,ImageChops
        sale=self.nota(self.c,11,50)
        def nota():return Image.open(views._gerar_nota_whatsapp_imagem(sale)).copy()
        financeiro=dict(contas_abertas_total='0',contas_vencidas_total='0',contas_abertas_qtd=0,contas_vencidas_qtd=0)
        def cobranca():return Image.open(views._gerar_cobranca_cliente_imagem(self.c,financeiro,dict(contas=[]))).copy()
        antes=list(Venda.objects.values()),list(ContaReceber.objects.values())
        out=Path('artifacts/pix-whatsapp-20261207');out.mkdir(parents=True,exist_ok=True)
        for nome,gerar in [('nota',nota),('cobranca',cobranca)]:
            with patch.object(views,'acrescentar_rodape_pix',side_effect=lambda img,*a:img):original=gerar()
            atual=gerar();self.assertGreater(atual.height,original.height)
            from .services import imagem_pagamento_pix as rodape
            with patch.object(rodape,'chave_pix_visual',side_effect=lambda chave:chave):sem_espacos=gerar()
            diferenca=ImageChops.difference(atual,sem_espacos).getbbox()
            self.assertIsNotNone(diferenca,'A máscara deve alterar os pixels do PNG, não só o HTML.')
            self.assertGreaterEqual(diferenca[1],original.height+193)
            self.assertLessEqual(diferenca[3],original.height+261)
            self.assertIsNone(ImageChops.difference(original,atual.crop((0,0,original.width,original.height))).getbbox())
            self.assertEqual(atual.getpixel((31,original.height+80)),(34,197,94))
            self.assertEqual(atual.getpixel((50,original.height+100)),(220,252,231))
            atual.save(out/(nome+'-rodape.png'))
        self.assertEqual((list(Venda.objects.values()),list(ContaReceber.objects.values())),antes)

    def test_imagens_http_sem_cache_e_layout_versionado(self):
        self.client.force_login(self.admin);sale=self.nota(self.c,11,50)
        for nome,pk in [('estoque:venda_whatsapp_imagem',sale.pk),('estoque:cliente_cobranca_imagem',self.c.pk)]:
            resposta=self.client.get(reverse(nome,args=[pk]))
            self.assertEqual(resposta.status_code,200)
            self.assertEqual(resposta['Content-Type'],'image/png')
            for diretriz in ('no-store','no-cache','private'):self.assertIn(diretriz,resposta['Cache-Control'])
        pagina=self.client.get(reverse('estoque:preparar_whatsapp_venda',args=[sale.pk]))
        self.assertContains(pagina,'pix_layout=verde-1')


class ChaveSeparadaJavascriptTests(SimpleTestCase):
    def test_somente_digitos_popup_falha_copia_manual_e_teclado_sem_requisicoes(self):
        from django.template.loader import render_to_string
        from offline.tests_suspension_js import SuspensionJavaScriptTests
        html=render_to_string('estoque/includes/envio_chave_pix.html',{'destino_pix':'https://web.whatsapp.com/send?phone=5591988887777&text=Nota'})
        script=Path('static/estoque/whatsapp-chave-pix.js').read_text(encoding='utf-8')
        setup='document.body.innerHTML='+json.dumps(html)+';'+r'''
let copiado='',urls=[],falha=false,bloqueado=false,teclas=0;
Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText(texto){copiado=texto;return falha?Promise.reject(Error('negado')):Promise.resolve();}}});
window.open=()=>bloqueado?null:{location:{set href(url){urls.push(url)}}};
window.fetch=()=>{throw Error('Consulta desnecessaria')};
document.addEventListener('keydown',()=>teclas++);
'''
        scenario=r'''
const root=document.querySelector('[data-envio-chave-pix]');WhatsappChavePix.vincular(root);
const botao=root.querySelector('button'),status=root.querySelector('[data-chave-pix-status]');
if(!root.querySelector('input').hidden)throw Error('Campo manual deve iniciar recolhido');
if(root.querySelector('input').value!=='919 8411 1011')throw Error('Formato visual incorreto');
const transferencia=new DataTransfer();root.querySelector('input').dispatchEvent(new ClipboardEvent('copy',{clipboardData:transferencia,cancelable:true,bubbles:true}));
if(transferencia.getData('text/plain')!=='91984111011')throw Error('Copia manual deve conter somente digitos');
botao.click();await new Promise(r=>setTimeout(r,0));
if(copiado!=='91984111011'||new URL(urls[0]).searchParams.get('text')!=='91984111011')throw Error('Chave incorreta');
if(!status.textContent.startsWith('Chave copiada.'))throw Error('Confirmacao incorreta');
falha=true;bloqueado=true;botao.click();await new Promise(r=>setTimeout(r,0));
if(status.textContent.startsWith('Chave copiada.')||!status.textContent.includes('manualmente'))throw Error('Falha nao explicada');
const link=root.querySelector('[data-chave-pix-manual]');
if(root.querySelector('input').hidden||link.hidden||new URL(link.href).searchParams.get('text')!=='91984111011')throw Error('Alternativa ausente');
const input=root.querySelector('input'),e=new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true});input.dispatchEvent(e);
if(teclas!==0||!e.defaultPrevented||botao.disabled)throw Error('Teclado ou nova tentativa incorretos');
WhatsappChavePix.preparar(root,'');falha=false;botao.click();await new Promise(r=>setTimeout(r,0));
if(urls.length!==1||copiado!=='91984111011')throw Error('Conversa antiga reutilizada');return true;
'''
        self.assertTrue(SuspensionJavaScriptTests().evaluate(setup+script+scenario))

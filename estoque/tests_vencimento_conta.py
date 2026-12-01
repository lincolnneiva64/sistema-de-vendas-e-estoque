"""All mutations here require the identity-guarded disposable PostgreSQL runner."""
from datetime import date, timedelta
from unittest.mock import patch
from urllib.parse import urlencode

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import TestCase, TransactionTestCase, Client
from django.urls import reverse

from estoque import tests_localidades_comerciais as localidades_tests
from estoque.models import ContaReceber, Cliente, EventoVenda, Venda, RecebimentoContaReceber
from estoque.services import vencimento_conta
from estoque.services.resumo_dividas_cliente import resumir_dividas_cliente
from estoque.tests_relatorios import PostgreSQLIsoladoTests


class VencimentoContaTests(PostgreSQLIsoladoTests, TestCase):
    setUp = localidades_tests.LocalidadesComerciaisTests.setUp
    nota = localidades_tests.LocalidadesComerciaisTests.nota
    conta = localidades_tests.LocalidadesComerciaisTests.conta

    def test_sugestoes_compra_prazos_mensal_e_datas_confirmadas(self):
        conta,venda=self.preparar_cenario()
        before=list(ContaReceber.objects.values())
        casos=[(date(2026,9,27),0,False,None,date(2026,10,4)),
               (date(2026,12,28),0,False,None,date(2027,1,4)),
               (date(2028,2,25),0,False,None,date(2028,3,3)),
               (date(2026,12,28),14,False,None,date(2027,1,11)),
               (date(2026,12,31),14,True,5,date(2027,1,5)),
               (date(2027,1,31),14,True,31,date(2027,2,28)),
               (date(2028,1,31),14,True,31,date(2028,2,29))]
        for compra,prazo,mensal,dia,esperada in casos:
            with self.subTest(compra=compra,prazo=prazo,mensal=mensal):
                Venda.objects.filter(pk=venda.pk).update(data_venda=compra)
                Cliente.objects.filter(pk=self.c.pk).update(prazo_padrao_dias=prazo,acerto_mensal=mensal,dia_acerto_mensal=dia)
                page=self.client.get(self.url)
                self.assertEqual(page.context['form']['data_vencimento'].value(),esperada)
                self.assertContains(page,compra.strftime('%d/%m/%Y'))
                self.assertContains(page,'só será gravada ao salvar')
        self.assertEqual(list(ContaReceber.objects.values()),before)
        self.assertFalse(EventoVenda.objects.filter(tipo_evento=vencimento_conta.EVENTO).exists())
        Venda.objects.filter(pk=venda.pk).update(data_vencimento=date(2026,12,12))
        self.assertEqual(self.client.get(self.url).context['form']['data_vencimento'].value(),date(2026,12,12))
        ContaReceber.objects.filter(pk=conta.pk).update(data_vencimento=date(2026,12,10))
        self.assertEqual(self.client.get(self.url).context['form']['data_vencimento'].value(),date(2026,12,10))

    def test_sem_compra_confiavel_nao_inventa_data_e_json_reutiliza_gravacao_segura(self):
        conta,_=self.preparar_cenario(vinculada=False)
        self.assertIsNone(self.client.get(self.url).context['form']['data_vencimento'].value())
        token=vencimento_conta.preparar(conta,self.admin)
        response=self.client.post(self.url,{'confirmacao':token,'data_vencimento':'2026-12-05','saldo':'999'},headers={'Accept':'application/json'})
        self.assertEqual(response.json(),{'ok':True,'alterada':True})
        conta.refresh_from_db();self.assertEqual(conta.valor_em_aberto,51)
        self.assertEqual(LogEntry.objects.filter(object_id=str(conta.pk)).count(),1)
        response=self.client.post(self.url,{'confirmacao':token,'data_vencimento':'31/02/2026'},headers={'Accept':'application/json'})
        self.assertContains(response,'31/02/2026')
        self.assertEqual(LogEntry.objects.filter(object_id=str(conta.pk)).count(),1)

    def preparar_cenario(self, *, vinculada=True):
        venda = self.nota(self.c, 10, 100, tipo_pagamento='A prazo') if vinculada else None
        conta = self.conta(self.c, saldo=51, valor_original=100, status='parcial', data_vencimento=None, venda=venda)
        self.conta(self.c, saldo=17, data_vencimento=None)
        self.conta(self.c, saldo=25, dias=21)
        outro = Cliente.objects.create(nome='Outro cliente protegido', cidade='Mosqueiro', bairro='Centro')
        self.conta(outro, saldo=23, data_vencimento=None)
        RecebimentoContaReceber.objects.create(conta=conta, data_recebimento=localidades_tests.HOJE, valor=49)
        conta.refresh_from_db()
        self.client.force_login(self.admin)
        self.retorno = reverse('estoque:relatorios_vendas') + '?' + urlencode(localidades_tests.FILTROS) + f'#desempenho-localidades?cliente={self.c.pk}&filtro=todos&ordem=nome&cidade=localidades-cidade-1&bairro=localidade-1&dividas=1&rolagem=2345&rolagem_dividas=120'
        self.url = reverse('estoque:conta_corrigir_vencimento', args=[conta.pk])+'?'+urlencode({'cliente_id':self.c.pk,'next':self.retorno})
        return conta, venda

    def test_data_unica_preserva_cada_campo_outra_conta_venda_e_recebimentos(self):
        conta,venda=self.preparar_cenario()
        before=list(ContaReceber.objects.order_by('pk').values())
        sales=list(Venda.objects.order_by('pk').values())
        receipts=list(RecebimentoContaReceber.objects.values())
        clients=list(Cliente.objects.order_by('pk').values())
        response=self.client.get(self.url)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,f'Conta #{conta.pk} · Venda #{venda.pk}')
        self.assertNotContains(response,'name="valor_em_aberto"')
        token=response.context['form']['confirmacao'].value()
        result=self.client.post(self.url,{'confirmacao':token,'data_vencimento':'2026-11-10','valor_em_aberto':'999','status':'paga','cliente_id':999,'venda_id':999})
        self.assertEqual(result.status_code,302)
        self.assertEqual(result['Location'],self.retorno)
        after=list(ContaReceber.objects.order_by('pk').values())
        for row in before:
            expected=dict(row)
            if row['id']==conta.pk:expected['data_vencimento']=date(2026,11,10)
            self.assertEqual(next(r for r in after if r['id']==row['id']),expected)
        self.assertEqual(list(Venda.objects.order_by('pk').values()),sales)
        self.assertEqual(list(RecebimentoContaReceber.objects.values()),receipts)
        self.assertEqual(list(Cliente.objects.order_by('pk').values()),clients)
        event=EventoVenda.objects.get(venda=venda,tipo_evento=vencimento_conta.EVENTO)
        self.assertEqual(event.usuario,self.admin.get_username())
        for text in (f'conta #{conta.pk}','Não informado','10/11/2026'):
            self.assertIn(text,event.descricao)
        self.assertFalse(LogEntry.objects.exists())

    def test_reenvio_e_mesma_data_nao_duplicam_auditoria(self):
        conta,venda=self.preparar_cenario()
        token=vencimento_conta.preparar(conta,self.admin)
        args=dict(conta_id=conta.pk,cliente_id=self.c.pk,usuario=self.admin,confirmacao=token,novo_vencimento=date(2026,12,5))
        self.assertTrue(vencimento_conta.corrigir(**args)[1])
        self.assertFalse(vencimento_conta.corrigir(**args)[1])
        self.assertEqual(EventoVenda.objects.filter(tipo_evento=vencimento_conta.EVENTO).count(),1)
        conta.refresh_from_db()
        args['confirmacao']=vencimento_conta.preparar(conta,self.admin)
        self.assertFalse(vencimento_conta.corrigir(**args)[1])
        self.assertEqual(EventoVenda.objects.filter(tipo_evento=vencimento_conta.EVENTO).count(),1)

    def test_conta_sem_venda_usa_log_existente_com_valores_antigo_novo_e_usuario(self):
        conta,_=self.preparar_cenario(vinculada=False)
        token=vencimento_conta.preparar(conta,self.admin)
        args=dict(conta_id=conta.pk,cliente_id=self.c.pk,usuario=self.admin,confirmacao=token,novo_vencimento=date(2026,12,5))
        vencimento_conta.corrigir(**args)
        self.assertFalse(vencimento_conta.corrigir(**args)[1])
        log=LogEntry.objects.get(object_id=str(conta.pk))
        self.assertEqual(log.user_id,self.admin.pk)
        self.assertIn('Não informado → 05/12/2026',log.change_message)
        self.assertFalse(EventoVenda.objects.exists())

    def test_falha_de_auditoria_desfaz_data_e_nao_modifica_mais_nada(self):
        conta,_=self.preparar_cenario()
        before=list(ContaReceber.objects.values())
        with patch('estoque.views._registrar_evento_venda',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                vencimento_conta.corrigir(conta_id=conta.pk,cliente_id=self.c.pk,usuario=self.admin,
                    confirmacao=vencimento_conta.preparar(conta,self.admin),novo_vencimento=date(2026,12,5))
        self.assertEqual(list(ContaReceber.objects.values()),before)
        self.assertFalse(EventoVenda.objects.filter(tipo_evento=vencimento_conta.EVENTO).exists())

    def test_formulario_obsoleto_por_pagamento_ou_edicao_nao_sobrescreve(self):
        conta,_=self.preparar_cenario()
        token=vencimento_conta.preparar(conta,self.admin)
        # A legacy writer may not update atualizado_em: the signed balance still detects it.
        ContaReceber.objects.filter(pk=conta.pk).update(valor_em_aberto=40)
        before=list(ContaReceber.objects.values())
        response=self.client.post(self.url,{'confirmacao':token,'data_vencimento':'2026-12-05'})
        self.assertEqual(response.status_code,409)
        self.assertContains(response,'A conta foi alterada',status_code=409)
        self.assertEqual(list(ContaReceber.objects.values()),before)
        conta.refresh_from_db();token=vencimento_conta.preparar(conta,self.admin)
        ContaReceber.objects.filter(pk=conta.pk).update(data_vencimento=date(2026,11,2))
        response=self.client.post(self.url,{'confirmacao':token,'data_vencimento':'2026-12-05'})
        self.assertEqual(response.status_code,409)
        conta.refresh_from_db();self.assertEqual(conta.data_vencimento,date(2026,11,2))
        self.assertFalse(EventoVenda.objects.filter(tipo_evento=vencimento_conta.EVENTO).exists())

    def test_assinatura_id_usuario_expiracao_e_data_invalidos_nao_gravam(self):
        conta,_=self.preparar_cenario()
        token=vencimento_conta.preparar(conta,self.admin)
        before=list(ContaReceber.objects.values())
        for data in ('','2026-02-30','data inválida'):
            response=self.client.post(self.url,{'confirmacao':token,'data_vencimento':data})
            self.assertEqual(response.status_code,200)
            self.assertIn('data_vencimento',response.context['form'].errors)
        response=self.client.post(self.url,{'confirmacao':token+'alterado','data_vencimento':'2026-12-05'})
        self.assertEqual(response.status_code,409)
        from time import time
        with patch('django.core.signing.time.time',return_value=time()-7200):
            expired=vencimento_conta.preparar(conta,self.admin)
        response=self.client.post(self.url,{'confirmacao':expired,'data_vencimento':'2026-12-05'})
        self.assertEqual(response.status_code,409)
        outra=ContaReceber.objects.exclude(pk=conta.pk).filter(cliente=self.c).first()
        wrong=reverse('estoque:conta_corrigir_vencimento',args=[outra.pk])+'?'+urlencode({'cliente_id':self.c.pk})
        self.assertEqual(self.client.post(wrong,{'confirmacao':token,'data_vencimento':'2026-12-05'}).status_code,409)
        self.assertEqual(self.client.get(reverse('estoque:conta_corrigir_vencimento',args=[conta.pk])+'?cliente_id=99999').status_code,404)
        second_admin=get_user_model().objects.create_user('outro-admin-vencimento',is_staff=True,is_superuser=True)
        with self.assertRaises(ValidationError):
            vencimento_conta.corrigir(conta_id=conta.pk,cliente_id=self.c.pk,usuario=second_admin,
                confirmacao=token,novo_vencimento=date(2026,12,5))
        self.assertEqual(list(ContaReceber.objects.values()),before)

    def test_permissoes_csrf_get_cancelar_e_retorno_externo(self):
        conta,_=self.preparar_cenario()
        before=list(ContaReceber.objects.values())
        self.client.logout();self.assertEqual(self.client.get(self.url).status_code,302)
        ordinary=get_user_model().objects.create_user('sem-permissao-de-vencimento')
        self.client.force_login(ordinary);self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.client.post(self.url,{'data_vencimento':'2026-12-05'}).status_code,403)
        self.client.force_login(self.admin)
        page=self.client.get(self.url);self.assertContains(page,'Cancelar e voltar')
        self.assertEqual(page.context['retorno_url'],self.retorno)
        secure=Client(enforce_csrf_checks=True);secure.force_login(self.admin)
        self.assertEqual(secure.post(self.url,{'data_vencimento':'2026-12-05'}).status_code,403)
        external=reverse('estoque:conta_corrigir_vencimento',args=[conta.pk])+'?'+urlencode({'cliente_id':self.c.pk,'next':'https://example.invalid/'})
        self.assertNotIn('example.invalid',self.client.get(external).context['retorno_url'])
        with self.assertRaises(PermissionDenied):
            vencimento_conta.preparar(conta,ordinary)
        self.assertEqual(list(ContaReceber.objects.values()),before)
        self.assertFalse(EventoVenda.objects.filter(tipo_evento=vencimento_conta.EVENTO).exists())

    def test_quitada_cancelada_coletivo_e_sem_saldo_nao_podem_ser_corrigidos(self):
        conta,_=self.preparar_cenario()
        for fields in ({'status':'paga'},{'status':'cancelada'},{'valor_em_aberto':0}):
            original=ContaReceber.objects.filter(pk=conta.pk).values().get()
            ContaReceber.objects.filter(pk=conta.pk).update(**fields)
            self.assertEqual(self.client.get(self.url).status_code,400)
            ContaReceber.objects.filter(pk=conta.pk).update(**{k:original[k] for k in fields})
        balcao=Cliente.objects.create(pk=1126,nome='Cadastro coletivo')
        ContaReceber.objects.filter(pk=conta.pk).update(cliente=balcao)
        conta.refresh_from_db()
        with self.assertRaises(ValidationError):vencimento_conta.validar_conta(conta)

    def test_consulta_retorna_nova_data_e_atraso_individual_sem_recalculo_mensal(self):
        conta,_=self.preparar_cenario()
        Cliente.objects.filter(pk=self.c.pk).update(acerto_mensal=True,dia_acerto_mensal=30)
        token=vencimento_conta.preparar(conta,self.admin)
        nova=localidades_tests.HOJE-timedelta(days=17)
        vencimento_conta.corrigir(conta_id=conta.pk,cliente_id=self.c.pk,usuario=self.admin,confirmacao=token,novo_vencimento=nova)
        with patch('django.utils.timezone.localdate',return_value=localidades_tests.HOJE):
            response=self.client.get(reverse('estoque:relatorios_vendas'),{'secao':'localidades_dividas','cliente_id':self.c.pk})
            self.assertContains(response,'17 dias de atraso')
            self.assertContains(response,nova.strftime('%d/%m/%Y'))
        conta.refresh_from_db();self.assertEqual(conta.data_vencimento,nova)


class VencimentoConcorrenciaTests(PostgreSQLIsoladoTests, TransactionTestCase):
    def test_dois_envios_simultaneos_alteram_uma_data_e_criam_um_evento(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections, close_old_connections
        user=get_user_model().objects.create_user('concorrencia-vencimento',is_staff=True,is_superuser=True)
        customer=Cliente.objects.create(nome='Conta da concorrência',cidade='Mosqueiro',bairro='Centro')
        sale=Venda.objects.create(cliente=customer,total=51,data_venda=date(2026,11,1),tipo_pagamento='A prazo')
        account=ContaReceber.objects.create(cliente=customer,venda=sale,data_emissao=date(2026,11,1),data_vencimento=None,
            valor_original=100,valor_em_aberto=51,status='parcial')
        token=vencimento_conta.preparar(account,user);barrier=Barrier(2)
        def send():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return vencimento_conta.corrigir(conta_id=account.pk,cliente_id=customer.pk,usuario=user,
                    confirmacao=token,novo_vencimento=date(2026,11,10))[1]
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(send) for _ in range(2)]
            results=[future.result(timeout=20) for future in futures]
        self.assertEqual(sorted(results),[False,True])
        self.assertEqual(EventoVenda.objects.filter(venda=sale,tipo_evento=vencimento_conta.EVENTO).count(),1)
        account.refresh_from_db()
        self.assertEqual((account.data_vencimento,account.valor_original,account.valor_em_aberto,account.status),
                         (date(2026,11,10),100,51,'parcial'))


from django.contrib.staticfiles.testing import StaticLiveServerTestCase


class VencimentoBrowserTests(PostgreSQLIsoladoTests, StaticLiveServerTestCase):
    host = '127.0.0.1'
    setUp = localidades_tests.LocalidadesComerciaisTests.setUp
    nota = localidades_tests.LocalidadesComerciaisTests.nota
    conta = localidades_tests.LocalidadesComerciaisTests.conta

    def test_corrigir_cancelar_e_retornar_desktop_mobile(self):
        import base64
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.conf import settings
        from offline.browser_support import Chrome
        sale=self.nota(self.c,11,51)
        account=self.conta(self.c,saldo=51,venda=sale,data_vencimento=None)
        self.client.force_login(self.admin)
        before=ContaReceber.objects.filter(pk=account.pk).values().get()
        output=Path(settings.BASE_DIR)/'artifacts/vencimento-refino-20261130'
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='vencimento-browser-',ignore_cleanup_errors=True) as profile:
            chrome=Chrome('C:/Program Files/Google/Chrome/Application/chrome.exe',profile).start()
            try:
                tab=chrome.tab();tab.socket.settimeout(45)
                tab.call('Network.enable')
                tab.call('Page.addScriptToEvaluateOnNewDocument',{'source':"window.dateCalls=[];const f=window.fetch.bind(window);window.fetch=(url,opts)=>{dateCalls.push({url:String(url),method:opts?.method||'GET'});if(window.failDateRefresh&&String(url).includes('secao=localidades&')||window.failDateRefresh&&String(url).endsWith('secao=localidades')){window.failDateRefresh=false;return Promise.reject(Error('isolated connection failure'))};return f(url,opts)};"})
                tab.call('Network.setCookie',dict(name=settings.SESSION_COOKIE_NAME,value=self.client.cookies[settings.SESSION_COOKIE_NAME].value,url=self.live_server_url))
                url=self.live_server_url+reverse('estoque:relatorios_vendas')+'?'+urlencode(localidades_tests.FILTROS)
                for width in (1366,390,320):
                    tab.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=1000,deviceScaleFactor=1,mobile=width<760))
                    tab.call('Page.navigate',{'url':'about:blank'});tab.wait("location.href==='about:blank'")
                    tab.call('Page.navigate',{'url':url});tab.wait("document.readyState==='complete'&&!!document.getElementById('desempenho-localidades')")
                    tab.evaluate("document.getElementById('desempenho-localidades').open=true")
                    tab.wait("!!document.querySelector('[data-localidades-cidade]')")
                    tab.evaluate("document.querySelector('[data-localidade-abrir]').click();document.querySelector('[data-clientes-ordem]').value='nome';document.querySelector('[data-clientes-ordem]').dispatchEvent(new Event('change',{bubbles:true}));document.querySelector('[data-localidades-dividas-url]').open=true")
                    tab.wait("!!document.querySelector('[data-localidades-vencimento]')")
                    tab.evaluate("document.querySelector('[data-localidades-vencimento]').scrollIntoView({block:'center'})")
                    scroll=tab.evaluate('scrollY')
                    tab.evaluate("document.querySelector('[data-localidades-vencimento]').click()")
                    tab.wait("document.readyState==='complete'&&!!document.getElementById('id_data_vencimento')")
                    self.assertEqual(tab.evaluate("document.getElementById('id_data_vencimento').value"),'2026-11-09')
                    self.assertIn('02/11/2026',tab.evaluate("document.querySelector('.relatorio-vencimento').textContent"))
                    self.assertTrue(tab.evaluate("document.querySelector('.relatorio-vencimento').scrollWidth<=document.querySelector('.relatorio-vencimento').clientWidth"))
                    (output/f'editor-isolado-{width}.png').write_bytes(base64.b64decode(tab.call('Page.captureScreenshot',{'format':'png'})['data']))
                    tab.evaluate('dateCalls=[]')
                    if width==320:
                        tab.evaluate("failDateRefresh=true;document.getElementById('id_data_vencimento').value='2026-11-10';document.querySelector('.relatorio-vencimento button[type=submit]').click()")
                        tab.wait("!!document.querySelector('.localidades-vencimento-dialog [data-vencimento-atualizar]')")
                        self.assertIn('Vencimento salvo',tab.evaluate("document.querySelector('.localidades-vencimento-dialog [role=status]').textContent"))
                        self.assertEqual(EventoVenda.objects.filter(venda=sale,tipo_evento=vencimento_conta.EVENTO).count(),1)
                        tab.evaluate("document.querySelector('[data-vencimento-atualizar]').click()")
                    elif width==390:tab.call('Page.navigateToHistoryEntry',{'entryId':tab.call('Page.getNavigationHistory')['entries'][-2]['id']})
                    else:tab.evaluate("document.querySelector('[data-vencimento-cancelar]').click()")
                    tab.wait("!document.querySelector('.localidades-vencimento-dialog')&&!!document.querySelector('[data-localidades-vencimento]')",timeout=30)
                    self.assertTrue(tab.evaluate("document.querySelector('[data-localidades-cidade]').open&&!document.querySelector('.localidades-detalhe').hidden&&document.querySelector('[data-clientes-ordem]').value==='nome'&&document.querySelector('[data-localidades-dividas-url]').open"))
                    tab.wait('Math.abs(scrollY-'+str(scroll)+')<=2')
                    if width==320:
                        self.assertIn('10/11/2026',tab.evaluate("document.querySelector('[data-localidades-dividas-conteudo]').textContent"))
                        self.assertIn('51,00',tab.evaluate("[...document.querySelectorAll('.localidades-cidade-valores>span')].find(e=>e.textContent.includes('Valor vencido')).textContent"))
                        self.assertEqual(tab.evaluate("dateCalls.filter(x=>x.method==='POST').length"),1)
                    else:
                        self.assertEqual(tab.evaluate('dateCalls'),[])
                        account.refresh_from_db();self.assertIsNone(account.data_vencimento)
                after=ContaReceber.objects.filter(pk=account.pk).values().get()
                self.assertEqual(after.pop('data_vencimento'),date(2026,11,10));before.pop('data_vencimento')
                self.assertEqual(after,before)
            finally:chrome.stop()

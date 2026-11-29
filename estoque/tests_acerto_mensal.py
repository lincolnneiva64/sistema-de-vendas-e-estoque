"""Acordo opcional; gravação financeira existente e PostgreSQL descartável."""
import importlib
import json
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection, IntegrityError, models, transaction
from django.db.migrations.state import ModelState, ProjectState
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from estoque.forms import ClienteForm
from estoque.models import Cliente, ContaReceber, MovimentoFinanceiro, Produto, Venda
from estoque.services.vendas import criar_ou_atualizar_venda
from estoque.tests_relatorios import PostgreSQLIsoladoTests
from offline import tests_suspension_js as browser_tests


class AcertoMensalTests(PostgreSQLIsoladoTests, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('acerto-fixture', '', 'fixture-only')
        self.cliente = Cliente.objects.create(nome='Cliente mensal fictício', acerto_mensal=True, dia_acerto_mensal=5)
        self.produto = Produto.objects.create(nome='Produto mensal fictício', quantidade=100,
            preco_compra=5, preco_vista=10, preco_prazo=10, unidade_venda_1='UN')

    def payload(self, vencimento='2026-12-05', **kwargs):
        return dict(cliente_id=self.cliente.pk, data_venda='2026-11-02',
            data_vencimento=vencimento, tipo_pagamento='A prazo', operador='Fixture',
            itens=[dict(produto_id=self.produto.pk, produto_nome=self.produto.nome,
                        quantidade='1', unidade='UN', preco_unitario='10')], **kwargs)

    def test_cadastro_padrao_opcional_e_validacao_condicional(self):
        f = ClienteForm({'nome': 'Cliente normal', 'status_credito': 'liberado'})
        self.assertTrue(f.is_valid(), f.errors)
        c = f.save()
        self.assertFalse(c.acerto_mensal)
        self.assertIsNone(c.dia_acerto_mensal)
        self.assertEqual(c.frequencia_compra, '')
        for dia in ('', '0', '32', '1.5', '-1'):
            f = ClienteForm({'nome': 'Cliente', 'status_credito': 'liberado',
                'acerto_mensal': 'on', 'dia_acerto_mensal': dia})
            self.assertFalse(f.is_valid(), dia)
            self.assertIn('dia_acerto_mensal', f.errors)
        for dia in (1, 5, 30, 31):
            f = ClienteForm({'nome': 'Cliente', 'status_credito': 'liberado',
                'acerto_mensal': 'on', 'dia_acerto_mensal': dia})
            self.assertTrue(f.is_valid(), f.errors)

    def test_edicao_sem_frequencia_preserva_valor_existente(self):
        self.cliente.frequencia_compra = 'semanal'
        self.cliente.save(update_fields=['frequencia_compra'])
        form = ClienteForm({'nome': self.cliente.nome, 'status_credito': 'liberado',
            'acerto_mensal': 'on', 'dia_acerto_mensal': '30',
            'frequencia_compra': 'anual'}, instance=self.cliente)
        self.assertNotIn('frequencia_compra', form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.frequencia_compra, 'semanal')
        self.assertEqual(self.cliente.dia_acerto_mensal, 30)

    def test_banco_recusa_acordo_sem_dia_e_dia_fora_da_faixa(self):
        for dia in (None, 0, 32):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Cliente.objects.filter(pk=self.cliente.pk).update(acerto_mensal=True, dia_acerto_mensal=dia)

    def test_conta_copia_exatamente_data_confirmada_inclusive_manual(self):
        for vencimento in ('2026-12-05', '2026-12-30', '2026-12-31', '2027-02-28', '2028-02-29', '2026-12-12'):
            with self.subTest(vencimento=vencimento):
                venda = criar_ou_atualizar_venda(usuario=self.user, dados=self.payload(vencimento)).venda
                conta = ContaReceber.objects.get(venda=venda)
                self.assertEqual(venda.data_vencimento, date.fromisoformat(vencimento))
                self.assertEqual(conta.data_vencimento, venda.data_vencimento)
                self.assertEqual(conta.valor_em_aberto, 10)

    def test_alterar_acordo_e_frequencia_nao_altera_financeiro_existente(self):
        venda = criar_ou_atualizar_venda(usuario=self.user, dados=self.payload('2026-11-09')).venda
        anterior = list(ContaReceber.objects.values())
        f = ClienteForm({'nome': self.cliente.nome, 'status_credito': 'liberado',
            'acerto_mensal': 'on', 'dia_acerto_mensal': 31, 'frequencia_compra': 'anual',
            'ativo': 'on'}, instance=self.cliente)
        self.assertTrue(f.is_valid(), f.errors)
        f.save()
        self.assertEqual(list(ContaReceber.objects.values()), anterior)
        dados = self.payload('2026-11-09', venda_id=venda.pk)
        criar_ou_atualizar_venda(usuario=self.user, dados=dados)
        venda.refresh_from_db()
        self.assertEqual(venda.data_vencimento, date(2026, 11, 9))
        self.assertEqual(ContaReceber.objects.get(venda=venda).data_vencimento, date(2026, 11, 9))
        self.assertFalse(MovimentoFinanceiro.objects.exists())

    def test_sem_acordo_e_vista_mantem_gravacao_atual(self):
        self.cliente.acerto_mensal = False
        self.cliente.dia_acerto_mensal = None
        self.cliente.save()
        venda = criar_ou_atualizar_venda(usuario=self.user, dados=self.payload('2026-11-09')).venda
        self.assertEqual(ContaReceber.objects.get(venda=venda).data_vencimento, date(2026, 11, 9))
        dados = self.payload('')
        dados['tipo_pagamento'] = 'À vista'
        venda = criar_ou_atualizar_venda(usuario=self.user, dados=dados).venda
        self.assertFalse(ContaReceber.objects.filter(venda=venda).exists())

    def test_autocomplete_entrega_acordo_do_cliente_sem_herdar_balcao(self):
        self.client.force_login(self.user)
        Cliente.objects.create(pk=1126, nome='Balcão fictício', acerto_mensal=True, dia_acerto_mensal=31)
        comum = Cliente.objects.create(nome='Comum fictício', prazo_padrao_dias=7)
        for c in (self.cliente, comum):
            response = self.client.get('/clientes/autocomplete/', {'cliente_id': c.pk})
            self.assertEqual(response.status_code, 200)
            data = response.json()['clientes'][0]
            self.assertEqual(data['acerto_mensal'], c.acerto_mensal)
            self.assertEqual(data['dia_acerto_mensal'], c.dia_acerto_mensal)
        response = self.client.get('/clientes/autocomplete/', {'q': 'fictício', 'contexto': 'venda_rapida'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all('acerto_mensal' in c for c in response.json()['clientes']))


class MigrationAcertoMensalTests(PostgreSQLIsoladoTests, TransactionTestCase):
    def test_migration_aplica_defaults_e_reverte_em_tabela_ficticia(self):
        state = ProjectState()
        state.add_model(ModelState('estoque', 'Cliente', [
            ('id', models.AutoField(primary_key=True)), ('nome', models.CharField(max_length=140)),
        ], options={'db_table': 'fixture_migration_cliente_mensal'}))
        old = state.apps.get_model('estoque', 'Cliente')
        migration = importlib.import_module('estoque.migrations.0138_cliente_condicoes_habituais').Migration('0138', 'estoque')
        with connection.schema_editor() as editor:
            editor.create_model(old)
        try:
            old.objects.create(nome='Cadastro anterior fictício')
            with connection.schema_editor() as editor:
                after = migration.apply(state.clone(), editor)
            new = after.apps.get_model('estoque', 'Cliente')
            c = new.objects.get()
            self.assertFalse(c.acerto_mensal)
            self.assertIsNone(c.dia_acerto_mensal)
            self.assertEqual(c.frequencia_compra, '')
            new.objects.filter(pk=c.pk).update(acerto_mensal=True, dia_acerto_mensal=31)
            with connection.schema_editor() as editor:
                migration.unapply(state.clone(), editor)
            self.assertEqual(old.objects.get().nome, c.nome)
        finally:
            with connection.schema_editor() as editor:
                editor.delete_model(old)


class AcertoMensalJavaScriptTests(SimpleTestCase):
    def test_projecao_rascunho_preserva_origem_manual_e_aceita_rascunho_antigo(self):
        source = (Path(__file__).parents[1] / 'static/offline/sales-drafts.js').read_text(encoding='utf-8')
        helpers = source[source.index('const uuid ='):source.index('export function draftKey')]
        project = source[source.index('export function projectAssembly'):source.index('export async function draftScope')].replace('export ', '')
        scenario = """
const antiga={cliente:{id:'31',nome:'Cliente',prazo:7},operador:'Teste',tipo_venda:'A prazo',
 data_venda:'2026-11-02',data_vencimento:'2026-11-09',itens:[]};
const a=projectAssembly(antiga);
if(!a.vencimento_manual || a.cliente.acerto_mensal || a.cliente.dia_acerto_mensal!==null)throw Error('Rascunho antigo alterado');
const mensal={...antiga,cliente:{...antiga.cliente,acerto_mensal:true,dia_acerto_mensal:31},vencimento_manual:false};
const b=projectAssembly(projectAssembly(mensal));
if(b.vencimento_manual || !b.cliente.acerto_mensal || b.cliente.dia_acerto_mensal!==31)throw Error('Acordo perdido');
mensal.vencimento_manual=true;
if(!projectAssembly(mensal).vencimento_manual)throw Error('Escolha manual perdida');
return true;
"""
        self.assertTrue(browser_tests.SuspensionJavaScriptTests().evaluate(helpers + project + scenario))

    def test_calendario_preservacao_manual_troca_data_cliente_e_edicao(self):
        template = (Path(__file__).parent / 'templates/estoque/vendas_layout_teste.html').read_text(encoding='utf-8')
        def extract(name):
            start = template.index('function ' + name + '(')
            opening = template.index('{', start)
            depth, end = 1, opening + 1
            while depth:
                depth += (template[end] == '{') - (template[end] == '}')
                end += 1
            return template[start:end]
        functions = '\n'.join(extract(n) for n in ('obterDataVendaLocal', 'calcularVencimentoCliente',
            'atualizarVencimentoMensalCliente', 'atualizarVencimentoAutomaticoMobile', 'atualizarPrazoEVencimentoCliente'))
        setup = """
const dataVenda={value:''},vencimentoVenda={value:''},clienteResumoPrazo={textContent:''};
const tipoVenda={value:'A prazo',dispatchEvent(){atualizarVencimentoMensalCliente()}};
let clienteSelecionado={id:31,acerto_mensal:true,dia_acerto_mensal:5,prazo:7},vendaEdicaoVenda=null;
let vencimentoEscolhidoManualmente=false,vencimentoMensalSugerido=null,vencimentoAutomaticoMobile=null;
const clientesConsumoProprioVenda=new Set();
const usarVencimentoAutomaticoMobile=()=>false,garantirTipoVendaEdicaoConsumoProprio=()=>false;
const dataParaInputDate=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const expect=v=>{if(vencimentoVenda.value!==v)throw Error(vencimentoVenda.value+' != '+v)};
"""
        scenarios = """
for(const [data,dia,esperado] of [
 ['2026-11-02',5,'2026-12-05'],['2026-11-29',5,'2026-12-05'],
 ['2026-11-28',30,'2026-12-30'],['2026-11-30',31,'2026-12-31'],
 ['2027-01-31',31,'2027-02-28'],['2028-01-31',31,'2028-02-29'],
 ['2028-01-15',30,'2028-02-29'],['2026-12-31',5,'2027-01-05']]){
 dataVenda.value=data;clienteSelecionado.dia_acerto_mensal=dia;atualizarVencimentoMensalCliente();expect(esperado);
}
dataVenda.value='2026-11-02';clienteSelecionado.dia_acerto_mensal=5;atualizarPrazoEVencimentoCliente(true);expect('2026-12-05');
dataVenda.value='2026-12-02';atualizarPrazoEVencimentoCliente();expect('2027-01-05');
clienteSelecionado={id:32,acerto_mensal:true,dia_acerto_mensal:30};atualizarPrazoEVencimentoCliente(true);expect('2027-01-30');
vencimentoEscolhidoManualmente=true;vencimentoVenda.value='2027-01-12';
dataVenda.value='2027-01-01';atualizarPrazoEVencimentoCliente();expect('2027-01-12');
clienteSelecionado={id:33,acerto_mensal:true,dia_acerto_mensal:31};atualizarPrazoEVencimentoCliente(true);expect('2027-01-12');
vencimentoVenda.value='';atualizarPrazoEVencimentoCliente();expect('');
vencimentoEscolhidoManualmente=false;vencimentoVenda.value='2026-09-10';vendaEdicaoVenda={id:123};atualizarPrazoEVencimentoCliente(true);expect('2026-09-10');
vendaEdicaoVenda=null;tipoVenda.value='À vista';atualizarVencimentoMensalCliente();expect('2026-09-10');
tipoVenda.value='A prazo';clienteSelecionado={id:34,prazo:7};atualizarPrazoEVencimentoCliente(true);expect('2027-01-08');
dataVenda.value='2027-01-02';atualizarPrazoEVencimentoCliente({target:dataVenda});expect('2027-01-09');
vencimentoEscolhidoManualmente=true;vencimentoVenda.value='2027-01-12';dataVenda.value='2027-01-03';atualizarPrazoEVencimentoCliente({target:dataVenda});expect('2027-01-12');
vencimentoEscolhidoManualmente=false;
clienteSelecionado={id:35,prazo:0};atualizarPrazoEVencimentoCliente(true);expect('');
return true;
"""
        self.assertTrue(browser_tests.SuspensionJavaScriptTests().evaluate(setup + functions + scenarios))

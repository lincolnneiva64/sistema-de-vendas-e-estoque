"""Configuração administrativa online. Não participa da carga nem da autenticação."""
from datetime import timedelta
from functools import wraps

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_http_methods

from estoque.models import Cliente, Funcionario
from .models import ClienteVendedor, ConfiguracaoVendedor, HistoricoVendedor
from .rua_incremental import BELEM

DIAS = list(enumerate(('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom')))
GRUPOS = {
    'Clientes': {'clientes': 'Consultar clientes', 'cadastrar': 'Cadastrar clientes',
                 'alterar': 'Alterar clientes', 'atendimento': 'Registrar atendimentos'},
    'Catálogo': {'produtos': 'Consultar produtos', 'precos': 'Consultar preços',
                 'disponibilidade': 'Consultar disponibilidade'},
    'Apoio comercial': {'sugestoes': 'Sugestões', 'oportunidades': 'Oportunidades',
                        'destaques': 'Produtos em destaque'},
    'Operações': {'pedidos': 'Registrar pedidos', 'vendas': 'Registrar vendas online',
                  'debitos': 'Consultar débitos', 'recebimentos': 'Registrar recebimentos'},
}
ROTULOS = {k: v for grupo in GRUPOS.values() for k, v in grupo.items()}
# Somente o seletor de abrangência pode conceder esta permissão.
TODOS_CLIENTES = 'todos_clientes'
PERMISSOES_INICIAIS = ['clientes', 'atendimento', 'produtos', 'precos', 'disponibilidade',
               'sugestoes', 'oportunidades', 'destaques',
               'pedidos', 'vendas', 'debitos', 'recebimentos']


def nova_configuracao():
    agora = timezone.localtime(timezone=BELEM).replace(second=0, microsecond=0)
    return ConfiguracaoVendedor(
        inicio=agora.date(), fim=agora.date(), dias=[agora.weekday()],
        entrada=agora.time(), saida=(agora + timedelta(hours=3)).time(),
        permissoes=PERMISSOES_INICIAIS.copy(),
    )


def administrativo(view):
    @wraps(view)
    @never_cache
    @login_required
    @csrf_protect
    def verificar(request, *args, **kwargs):
        u = request.user
        if not (u.is_active and u.is_staff and u.is_superuser):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return verificar


def instalado():
    tabelas = [m._meta.db_table for m in (ConfiguracaoVendedor, ClienteVendedor, HistoricoVendedor)]
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT to_regclass(%s), to_regclass(%s), to_regclass(%s)', tabelas)
            return all(cursor.fetchone())
    return set(tabelas).issubset(connection.introspection.table_names())


def id_valido(valor):
    return valor.isascii() and valor.isdecimal() and 0 < len(valor) <= 18 and int(valor) > 0


class Plano(forms.Form):
    revisao = forms.IntegerField(min_value=0)
    ativo = forms.BooleanField(required=False)
    inicio = forms.DateField(required=False)
    fim = forms.DateField(required=False)
    dias = forms.TypedMultipleChoiceField(choices=DIAS, coerce=int, required=False)
    entrada = forms.TimeField(required=False, input_formats=['%H:%M'])
    saida = forms.TimeField(required=False, input_formats=['%H:%M'])
    abrangencia = forms.ChoiceField(choices=[('selecionados','Clientes selecionados'), ('todos','Todos os clientes')])
    permissoes = forms.MultipleChoiceField(choices=list(ROTULOS.items()), required=False)

    def clean(self):
        d = super().clean()
        if self.errors:
            return d
        if {'conta', 'conta_id', 'nova_conta', 'aparelho', 'dispositivo'} & self.data.keys():
            raise ValidationError('Esta ficha mudou. Reabra a página antes de salvar.')
        if d['ativo'] and not all(d[k] for k in ('inicio','fim','dias','entrada','saida')):
            raise ValidationError('Informe a validade, os dias e os horários.')
        if d['inicio'] and d['fim'] and d['fim'] < d['inicio']:
            raise ValidationError('O fim da validade deve ser igual ou posterior ao início.')
        if d['entrada'] and d['saida'] and d['entrada'] >= d['saida']:
            # No turno único, as datas e o dia da semana indicam o início do turno.
            turno_unico = (d['inicio'] and d['inicio'] == d['fim']
                           and d['dias'] == [d['inicio'].weekday()])
            if not turno_unico or d['entrada'] == d['saida']:
                raise ValidationError('O horário final deve ser posterior ao inicial.')
        if len(self.data.getlist('abrangencia')) != 1:
            raise ValidationError('Escolha uma única opção de clientes autorizados.')
        ids = self.data.getlist('clientes')
        if d['abrangencia'] == 'todos':
            d['permissoes'].append(TODOS_CLIENTES)
            ids = []
        if not all(map(id_valido, ids)):
            raise ValidationError('Cliente inválido.')
        d['clientes'] = sorted({int(i) for i in ids})
        for k in ('dias', 'permissoes'):
            d[k] = sorted(set(d[k]))
        return d


@transaction.atomic
def salvar(pk, admin, dados):
    funcionario = get_object_or_404(Funcionario.objects.select_for_update(), pk=pk)
    plano = ConfiguracaoVendedor.objects.filter(funcionario=funcionario).first()
    if dados['revisao'] != (plano.revisao if plano else 0):
        raise ValidationError('Outra aba já salvou alterações. Reabra a ficha antes de continuar.')
    if dados['ativo'] and not funcionario.ativo:
        raise ValidationError('O cadastro do funcionário está inativo.')
    carteira = ClienteVendedor.objects.filter(configuracao=plano) if plano else None
    anteriores = set(carteira.values_list('cliente_id', flat=True)) if plano else set()
    # Em "todos", não substituir os vínculos pela lista oculta do navegador.
    todos = dados['abrangencia'] == 'todos'
    ids = sorted(anteriores) if todos else dados['clientes']
    if not todos and ids and Cliente.objects.filter(pk__in=ids, ativo=True).count() != len(ids):
        raise ValidationError('A carteira contém cliente inativo ou inexistente.')
    anterior = plano.revisao if plano else 0
    if not plano:
        plano = ConfiguracaoVendedor(funcionario=funcionario)
    campos = ('ativo','inicio','fim','dias','entrada','saida','permissoes')
    for nome in campos:
        setattr(plano, nome, dados[nome])
    registro = {k: v.isoformat() if hasattr(v, 'isoformat') else v for k, v in dados.items() if k in campos}
    # Os vínculos técnicos são somente leitura, inclusive na cópia para o histórico.
    registro.update(aparelho=plano.aparelho, dispositivo=str(plano.dispositivo or ''),
                    clientes=ids, conta=plano.conta_id,
                    login=plano.conta.username if plano.conta_id else '')
    if anterior:
        ultimo = HistoricoVendedor.objects.get(configuracao=plano, revisao=anterior).dados
        if registro == ultimo:
            return anterior
    plano.revisao = anterior + 1
    plano.save(update_fields=(*campos, "revisao") if plano.pk else None)
    novos = set(ids)
    if anteriores - novos:
        carteira.filter(cliente_id__in=anteriores - novos).delete()
    ClienteVendedor.objects.bulk_create([ClienteVendedor(configuracao=plano, cliente_id=i)
                                        for i in novos - anteriores])
    HistoricoVendedor.objects.create(configuracao=plano, administrador=admin,
                                     revisao=plano.revisao, dados=registro)
    return plano.revisao


@administrativo
@require_GET
def clientes(request):
    termo = request.GET.get('q','').strip()[:100]
    if len(termo) < 2:
        return JsonResponse({'clientes': []})
    filtro = Q(nome__icontains=termo) | Q(bairro__icontains=termo) | Q(cidade__icontains=termo)
    if id_valido(termo):
        filtro |= Q(pk=int(termo))
    lista = Cliente.objects.filter(filtro, ativo=True).order_by('nome','pk').values('id','nome','bairro','cidade')[:20]
    return JsonResponse({'clientes': list(lista)})


@administrativo
@require_http_methods(['GET','POST'])
def gerenciar(request):
    pronto = instalado()
    post = request.method == 'POST'
    pk = (request.POST if post else request.GET).get('funcionario','')
    if (pk or post) and not id_valido(pk):
        return JsonResponse({'erro':'Selecione um funcionário.'}, status=400)
    if post:
        if not pronto:
            return JsonResponse({'erro':'Prévia. Gravação indisponível antes da atualização do banco.'}, status=409)
        form = Plano(request.POST)
        if not form.is_valid():
            return JsonResponse({'erro':' '.join(e for erros in form.errors.values() for e in erros)}, status=400)
        try:
            revisao = salvar(pk, request.user, form.cleaned_data)
        except ValidationError as exc:
            return JsonResponse({'erro':' '.join(exc.messages)}, status=409)
        except IntegrityError:
            return JsonResponse({'erro':'Não foi possível salvar. Confira a ficha antes de tentar novamente.'}, status=409)
        return JsonResponse({'revisao':revisao, 'funcionario':int(pk)})
    equipe = list(Funcionario.objects.order_by('-ativo','nome','pk').values('id','nome','ativo'))
    pessoa = next((f for f in equipe if str(f['id']) == pk), None)
    if pk and not pessoa:
        return JsonResponse({'erro':'Funcionário não encontrado.'}, status=404)
    plano = None
    carteira, historico = [], []
    if pronto and pessoa:
        plano = ConfiguracaoVendedor.objects.filter(funcionario_id=pk).first()
    if plano:
        carteira = Cliente.objects.filter(clientevendedor__configuracao=plano).order_by('nome').values(
            'id','nome','bairro','cidade','ativo')
        historico = list(HistoricoVendedor.objects.filter(configuracao=plano).order_by('-revisao').values(
            'revisao','instante','administrador__username','dados')[:20])
        for h in historico:
            permissoes = h['dados']['permissoes']
            h['todos'] = TODOS_CLIENTES in permissoes
            h['rotulos'] = [ROTULOS.get(k,k) for k in permissoes if k != TODOS_CLIENTES]
    if pessoa and plano is None:
        plano = nova_configuracao()
    return render(request, 'offline/permissoes.html', {
        'pronto':pronto, 'equipe':equipe, 'pessoa':pessoa, 'plano':plano,
        'grupos':GRUPOS, 'dias':DIAS,
        'selecionados':plano.dias if plano else [],
        'todos':bool(plano and TODOS_CLIENTES in plano.permissoes),
        'marcados':[k for k in plano.permissoes if k != TODOS_CLIENTES] if plano else [],
        'carteira':carteira, 'historico':historico,
    })

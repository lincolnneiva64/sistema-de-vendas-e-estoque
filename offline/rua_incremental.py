"""Índice privado autenticado. Nenhuma página ou chave do cliente é autoridade."""
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.db.models import Model
from django.utils import timezone, translation

SALT = 'offline.rua.indice.v2'
BELEM = ZoneInfo('America/Belem')
MAX_INDEX = 1_500_000


def commercial_day(instant=None):
    return timezone.localdate(instant, timezone=BELEM).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, default=str, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def scope(request):
    from .views import environment_id
    user = request.user
    db = settings.DATABASES['default']
    # Instalação de empresa única. Não confiar em empresa informada pelo aparelho.
    company = getattr(request, 'empresa_id', None) or getattr(user, 'empresa_id', None)
    installation = [db.get('HOST'), str(db.get('NAME')), company,
                    getattr(settings, 'MODO_RUA_EMPRESA_ID', None)]
    return digest([installation, environment_id(request), request.build_absolute_uri('/'),
                   user.pk, user.get_username(), user.is_superuser, user.is_staff,
                   sorted(user.get_all_permissions()),
                   translation.get_language(), timezone.get_current_timezone_name()])


def build():
    # Inclui templates base, includes e adaptadores da instalação local.
    root = Path(settings.BASE_DIR)
    h = hashlib.sha256()
    for pattern in ('templates/**/*.html', '*/templates/**/*.html', 'offline/rua*.py',
                    'static/offline/rua*.js', 'static/offline/service-worker.js'):
        for path in sorted(root.glob(pattern)):
            h.update(path.relative_to(root).as_posix().encode())
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def fields(value):
    if isinstance(value, Model):
        return [value._meta.label, *[value.__dict__[f.attname] for f in value._meta.concrete_fields]]
    if isinstance(value, dict):
        return {k: fields(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [fields(v) for v in value]
    return value


class Index:
    def __init__(self, request, device):
        self.scope = scope(request)
        self.day = commercial_day()
        self.key = digest([self.scope, str(device), build()])
        self.previous = {}
        self.entries = {}
        self.reused = 0
        self.catalog = None
        token = request.body
        if token and len(token) <= MAX_INDEX:
            try:
                key, entries = signing.loads(token.decode('ascii'), salt=SALT)
            except (signing.BadSignature, UnicodeError, ValueError):
                return
            if key == self.key:
                self.previous = entries

    def lookup(self, url, template, ctx, common):
        if template == 'estoque/venda_detalhe.html':
            sale = ctx['venda']
            extra = [sale.cliente, [i.produto.nome if i.produto else None for i in ctx['itens']]]
        elif template == 'estoque/pedido_detalhe.html':
            extra = [ctx['pedido'].cliente, [i.produto for i in ctx['itens_exibidos']]]
        elif template == 'estoque/pedido_criar.html' and ctx.get('pedido_modo_edicao'):
            if self.catalog is None:
                self.catalog = digest(fields([common['clientes'], common['produtos'],
                                              common['operadores_pedido']]))
            extra = self.catalog
        elif template in ('estoque/vendas_consulta.html', 'estoque/pedidos_lista.html',
                          'estoque/contas_receber.html'):
            rows = ctx.get('vendas', ctx.get('pedidos', ctx.get('contas')))
            extra = [row.cliente for row in rows]
        elif template == 'estoque/receber_cliente.html' and ctx['cliente']:
            # O resumo global completo aparece apenas na tela sem cliente.
            ctx = dict(ctx, resumo_receber=ctx['resumo_receber']['clientes_devendo'])
            extra = [common['operadores_pedido'], [list(l.itens.all()) for l in ctx['locacoes_abertas']],
                     [[c.venda, c.data_compra_venda] for c in ctx['contas']]]
        else:
            return
        # Lista fechada. A criação de pedido usa datas padrão e não entra aqui.
        historical = template in ('estoque/venda_detalhe.html', 'estoque/pedido_detalhe.html',
                                  'estoque/pedido_criar.html')
        version = digest([None if historical else self.day, template, url, fields(ctx), fields(extra)])
        old = self.previous.get(url)
        if old and old[0] == version:
            self.entries[url] = old
            self.reused += 1
            return dict(reuso=True, sha256=old[1], bytes=old[2])
        self.entries[url] = [version]

    def finish(self, data):
        token = signing.dumps([self.key, self.entries], salt=SALT, compress=True)
        data['incremental'] = dict(escopo=self.scope, dia=self.day, reutilizadas=self.reused,
                                   indice=token if len(token) <= MAX_INDEX else '')

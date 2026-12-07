"""Agrupamento visual por IDs conferidos no catálogo auditado em 04/12/2026.

Não classifica produtos novos pelo nome nem modifica categorias/vínculos.
O catálogo ainda não dispõe de cadastro administrativo de famílias.
"""
from django.db.models import Case, When, Value, CharField

CATEGORIA = 'Descartáveis'
FAMILIAS = {
    'sacolas': ('Sacolas', [494,495,132,537,133,134,135,140,137,138,139,531]),
    'sacos': ('Sacos para acondicionamento', [241,482,483,238,239,539,240,487,535,502,505,492,207,493,541,518,501]),
    'polpas': ('Sacos para polpas, açaí e chopinho', [543,549,538,540,489,506]),
    'papel': ('Sacos de papel', [551,547,555,548,559]),
    'rolos': ('Sacos em rolo', [491,504]),
    'lixo': ('Sacos para lixo', [553,554,552]),
    'lanches': ('Sacos para lanche', [490]),
    'farinha': ('Sacos para farinha', [508]),
    'redinhas': ('Redinhas', [479,480]),
    'bandejas': ('Bandejas', [521,546,527]),
    'copos': ('Copos descartáveis', [467,468,519,242,466]),
    'pratos': ('Pratos e talheres', [465,475,476,515,477,478]),
    'potes': ('Potes e tampas', [513,520,532,525,528,512]),
    'filmes': ('Filmes e papel-alumínio', [1130,471,474,550]),
    'protecao': ('Luvas, máscaras e toucas', [472,524,523]),
    'lencos': ('Lenços, guardanapos e papéis absorventes', [557,558,517,511,868]),
    'refeicoes': ('Embalagens para refeições e confeitaria', [560,545,473,544]),
    'apoio': ('Materiais de apoio', [526,442,514,509,510,883]),
}


# Uma só fonte para agrupamentos. O comportamento de revisão não depende
# do nome Descartáveis; novas famílias podem reutilizar este registro.
POR_CATEGORIA = {CATEGORIA:FAMILIAS}


def por_categoria(nome):
    return POR_CATEGORIA.get(nome,{})


def expressao(prefixo=''):
    return Case(*[When(**{prefixo+'categoria':nome,prefixo+'pk__in':ids},then=Value(chave))
                  for nome,grupos in POR_CATEGORIA.items()
                  for chave,(_,ids) in grupos.items()],default=Value('revisar'),output_field=CharField())


def filtrar(queryset, chave, categoria=None):
    categoria=categoria or CATEGORIA
    grupos=por_categoria(categoria)
    if chave in grupos:
        return queryset.filter(categoria=categoria,pk__in=grupos[chave][1])
    if chave=='revisar':
        ids=[pk for _,produtos in grupos.values() for pk in produtos]
        return queryset.filter(categoria=categoria).exclude(pk__in=ids) if grupos else queryset.none()
    return queryset.none()

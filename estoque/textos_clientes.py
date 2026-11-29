"""Presentation and validation of customer text; never updates existing records."""
import re
import unicodedata

from django.core.exceptions import ValidationError

from .utils import normalize_category_key, normalize_product_name

CAMPOS_TEXTUAIS = (
    'nome', 'apelido_nome_conhecido', 'nome_contato_whatsapp',
    'cidade', 'bairro', 'logradouro', 'complemento', 'referencia',
)
LOCALIDADES_CANONICAS = {
    'cidade': ['Santa Bárbara do Pará', 'Mosqueiro'],
    'bairro': ['Centro', 'Caiçaua', 'Furo da Marinha'],
}
PARTICULAS = frozenset({'da', 'das', 'de', 'do', 'dos', 'e'})
SIGLAS = frozenset({'BR', 'PA', 'KM', 'LTDA', 'ME', 'EPP', 'SA'})
PALAVRA = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
PONTUACAO_LOCALIDADE = frozenset(" -–‑'’.,()/ºª&")
ROMANO = re.compile(r'(?=.)M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})')


def _acentos(valor):
    return sum(bool(unicodedata.combining(c)) for c in unicodedata.normalize('NFD', valor))


def validar_localidade(valor, campo):
    for char in valor or '':
        if not (unicodedata.category(char)[0] in 'LMN' or char in PONTUACAO_LOCALIDADE):
            rotulo = 'Cidade' if campo == 'cidade' else 'Bairro'
            raise ValidationError(
                f'{rotulo} contém um caractere não permitido. Remova barras verticais (|), '
                'símbolos de marcação ou caracteres invisíveis.', code='localidade_invalida',
            )


def capitalizar_texto(valor):
    texto = unicodedata.normalize('NFC', normalize_product_name(valor))
    primeira = True

    def palavra(match):
        nonlocal primeira
        token = match.group()
        inicio = primeira
        primeira = False
        if not inicio and token.lower() in PARTICULAS:
            return token.lower()
        if token.upper() in SIGLAS or (token.isupper() and ROMANO.fullmatch(token)):
            return token.upper()
        if "'" in token or '’' in token:
            partes = re.split("(['’])", token)
            return ''.join(
                p if i % 2 else ('d' if i == 0 and p.lower() == 'd' and not inicio
                                  else p[:1].upper() + p[1:].lower())
                for i, p in enumerate(partes)
            )
        # Preserve deliberately mixed spelling, such as McDonald or iPhone.
        if not token.isupper() and not token.islower():
            return token
        return token[:1].upper() + token[1:].lower()

    return PALAVRA.sub(palavra, texto)


def catalogo_localidades(pares):
    cidades = {normalize_category_key(v): v for v in LOCALIDADES_CANONICAS['cidade']}
    bairros = {normalize_category_key(v): v for v in LOCALIDADES_CANONICAS['bairro']}
    por_cidade = {}
    fixas = {campo: {normalize_category_key(v) for v in nomes}
             for campo, nomes in LOCALIDADES_CANONICAS.items()}

    def adicionar(nomes, chave, valor, campo):
        candidato = capitalizar_texto(valor)
        if chave not in nomes or (chave not in fixas[campo]
                                  and _acentos(candidato) > _acentos(nomes[chave])):
            nomes[chave] = candidato

    for cidade, bairro in sorted(pares, key=lambda p: (p[0] or '', p[1] or '')):
        try:
            validar_localidade(cidade, 'cidade')
            validar_localidade(bairro, 'bairro')
        except ValidationError:
            continue
        if not cidade:
            continue
        chave = normalize_category_key(cidade)
        adicionar(cidades, chave, cidade, 'cidade')
        if bairro:
            b = normalize_category_key(bairro)
            adicionar(bairros, b, bairro, 'bairro')
            # Do not suggest the known, still-unconfirmed Centro/Mosqueiro pairing.
            if b != 'centro' or chave == normalize_category_key('Santa Bárbara do Pará'):
                por_cidade.setdefault(chave, {})[b] = bairros[b]
    por_cidade = {cidade: {b: bairros[b] for b in nomes} for cidade, nomes in por_cidade.items()}
    return {'cidade': cidades, 'bairro': bairros, 'bairros_por_cidade': por_cidade}


def localidades_existentes(using='default'):
    from .models import Cliente
    return catalogo_localidades(Cliente.objects.using(using).order_by()
                               .values_list('cidade', 'bairro').distinct())


def padronizar_texto(campo, valor, catalogo=None):
    if campo not in CAMPOS_TEXTUAIS or not isinstance(valor, str):
        return valor
    if campo in ('cidade', 'bairro'):
        # Validate before stripping: a hidden/control character must not vanish silently.
        validar_localidade(valor, campo)
        nomes = (catalogo or catalogo_localidades([]))[campo]
        chave = normalize_category_key(valor)
        candidato = capitalizar_texto(valor)
        conhecido = nomes.get(chave)
        fixas = {normalize_category_key(v) for v in LOCALIDADES_CANONICAS[campo]}
        # An unreviewed, unaccented old spelling must not strip an explicit accent.
        if conhecido and (chave in fixas or _acentos(conhecido) >= _acentos(candidato)):
            return conhecido
        return candidato
    return capitalizar_texto(valor)


def configuracao_frontend(catalogo):
    return {'campos': CAMPOS_TEXTUAIS, 'particulas': sorted(PARTICULAS),
            'siglas': sorted(SIGLAS), 'localidades': catalogo,
            'canonicas': LOCALIDADES_CANONICAS}

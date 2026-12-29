"""Dimensão de orientação. Não participa do cálculo das vendas."""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from .efetividade import FERRAMENTAS


def projetar_adesao(a, origem):
    if a.resultado not in ('Pedido', 'Venda') or not a.fim:
        return None
    eventos = [x.dados for x in a.eventos_relatorio]
    marco = next((e for e in eventos if e['tipo'] == 'Adesão'), None)
    if not marco:
        return ('', Counter(legado=1))
    estado = marco['estado']
    aviso = estado == 'exibido'
    ferramentas = [r for r in a.ferramentas if not origem or r['nome'] == origem]
    abriu = any(r['aberturas'] for r in ferramentas)
    n = Counter(habilitado=int(marco['ativo']), desabilitado=int(not marco['ativo']),
                avisos=int(aviso))
    if ((not abriu and estado == 'falha') or
        (abriu and all(r['estado']=='Indisponível' for r in ferramentas if r['aberturas']))):
        n['falha'] = 1
        return marco['vendedor'], n
    n['consultou_apos' if aviso else 'iniciativa'] = int(abriu)
    n['sem_consulta'] = int(not abriu)
    if not abriu:
        if aviso:
            direto = any(e['tipo'] == 'Finalizar direto' for e in eventos)
            n['direto' if direto else 'fechado'] += 1
        else:
            n[estado] += 1
    else:
        vistos = set()
        feitos = set()
        inicio = eventos.index(marco)+1 if aviso else 0
        for e in eventos[inicio:]:
            if e['tipo'] == 'Lista':
                vistos.update((e['origem'], pk) for pk in e['elegiveis'])
            if (e['tipo'] in ('Aceitou','Recusou','Retirado','Desistiu')
                    and e.get('presumida') and e.get('origem') in FERRAMENTAS
                    and (not origem or origem == e['origem'])
                    and (e['origem'],e['produto']) in vistos):
                feitos.add(e['produto'])
        if feitos:
            n['apos' if aviso else 'espontanea'] += 1
        elif not any(r['elegiveis'] for r in ferramentas):
            n['vazio'] += 1
        else:
            n['consulta_apos' if aviso else 'consulta_espontanea'] += 1
        n['com_produtos'] = int(bool(feitos))
        n['so_consulta'] = int(not feitos)
        if feitos:
            aceitos = {pk for pk,e in a.ofertas.items() if pk in feitos and e['tipo']=='Aceitou'
                       and e.get('presumida') and (e['origem'],pk) in vistos}
            linhas = [l for l in a.detalhes if l['produto'] in aceitos and
                      l['origem'] in FERRAMENTAS and l['associada'] > 0]
            resultado = dict(trabalhados=len(feitos), aceitos=len(aceitos),
                     recusas=sum(pk in feitos and e['tipo']=='Recusou' and e.get('presumida') is True
                                 for pk,e in a.ofertas.items()),
                     faturados=len({l['produto'] for l in linhas}),
                     receita=sum((l['associada'] for l in linhas), Decimal(0)))
            n.update({'geral_'+k:v for k,v in resultado.items()})
            if aviso:
                n.update(resultado)
    n['elegiveis'] = int(aviso or any(r['elegiveis'] or r['trabalhados'] for r in ferramentas))
    return marco['vendedor'], n


def consolidar_adesao(registros, operador, mensal):
    total = Counter()
    periodos = defaultdict(Counter)
    equipe = defaultdict(Counter)
    nomes = set()
    for a in registros:
        if not a.adesao:
            continue
        nome, c = a.adesao
        if nome:
            nomes.add(nome)
        if operador and operador.casefold() != nome.casefold():
            continue
        total.update(c)
        if nome:
            equipe[nome].update(c)
            dia = a.hora.date()
            chave = dia.replace(day=1) if mensal else dia-timedelta(days=dia.weekday())
            periodos[chave].update(c)
    from .efetividade import percentual
    base = total['habilitado'] + total['desabilitado']
    avaliados = base - total['falha']
    def taxa(n, d):
        return percentual(n, d) if d else '—'
    linhas = [(texto, total[k], taxa(total[k], base if k=='avisos' else avaliados)) for k,texto in (
        ('elegiveis','Havia produtos para oferecer'),
        ('iniciativa','Consultou por iniciativa própria'),
        ('avisos','Recebeu o lembrete'),
        ('consultou_apos','Consultou após o lembrete'),
        ('sem_consulta','Finalizou sem consultar'),
        ('so_consulta','Consultou sem trabalhar produtos'),
        ('com_produtos','Consultou e trabalhou produtos'))]
    def resultado(prefixo):
        t, a, f = (total[prefixo+k] for k in ('trabalhados','aceitos','faturados'))
        return (t, a, total[prefixo+'recusas'], f, total[prefixo+'receita'], taxa(a,t), taxa(f,t))
    rotulos = ('Produtos trabalhados','Produtos aceitos','Recusas presumidas','Produtos faturados',
               'Valor faturado associado','Taxa de aceitação','Conversão em faturamento')
    return dict(total=total, base=base, avaliados=avaliados, linhas=linhas, nomes=sorted(nomes), operador=operador,
                resultado=list(zip(rotulos,resultado('geral_'),resultado(''))),
                periodos=sorted(periodos.items()), equipe=sorted(equipe.items()))

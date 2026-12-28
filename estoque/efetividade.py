"""Projeções de leitura por visita. Nunca alteram uma nota ou saldo."""
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_HALF_UP

FERRAMENTAS=('Sugestões','Oportunidades','Destaques')
ESP='Espontâneo'
REVER='A conferir'


def dinheiro(valor):
    return D(valor).quantize(D('.01'),rounding=ROUND_HALF_UP)


def percentual(n,d):
    return f'{dinheiro(D(n)*100/D(d)):.2f}%'.replace('.',',') if d else 'SEM BASE'


def media(n,d):
    return str(dinheiro(D(n)/d)).replace('.',',') if d else 'Sem dados'


def valida(a):
    return bool(a.fim and a.resultado in ('Pedido','Venda','Sem compra'))


def disponivel(r):
    return r['estado'] not in ('Sem registro','Indisponível','Sem elegíveis') and r.get('carregados')!=0


def consolidar(visitas):
    totais=Counter()
    clientes=set()
    uso=Counter()
    validas=[]
    for a in visitas:
        if not valida(a):
            # Uma nota válida continua compondo a receita mesmo se a visita exigir revisão.
            if a.valores['notas']:
                totais.update({k:v for k,v in a.valores.items() if k in ('faturado','itens','com_custo','margem','notas','incompletos')
                              or isinstance(k,tuple) and k[0]=='faturado' and k[1] in (*FERRAMENTAS,ESP,REVER)})
                totais['incompletos']+=1
            continue
        validas.append(a)
        totais.update(a.valores)
        clientes.add(a.cliente_id)
        aptas=[r for r in a.ferramentas if disponivel(r)]
        totais['aptas']+=bool(aptas)
        totais['usaram']+=any(r['aberturas'] for r in aptas)
        for r in aptas:
            uso[r['nome'],'visitas']+=1
            uso[r['nome'],'abriu']+=int(bool(r['aberturas']))
    totais['clientes']=len(clientes)
    totais['visitas']=len(validas)
    totais['media']=media(totais['trabalhados'],totais['aptas'])
    totais['media_uso']=media(totais['trabalhados'],totais['usaram'])
    totais['efetivacao']=percentual(totais['vendidos'],totais['aceitos'])
    totais['cobertura_classes']=percentual(totais['feitos_classe'],totais['base_classe'])
    totais['compras']=sum(a.valores['faturado']>0 for a in visitas)
    totais['sem_compra']=sum(a.resultado=='Sem compra' for a in validas)
    totais['pedidos']=sum(bool(a.pedido_id) for a in validas)
    totais['ticket']=dinheiro(totais['faturado']/totais['notas']) if totais['notas'] else None
    totais['uso']=[percentual(uso[o,'abriu'],uso[o,'visitas']) for o in FERRAMENTAS]
    totais['aceitacao']=percentual(totais['aceitos'],totais['trabalhados'])
    totais['conversao']=percentual(totais['vendidos'],totais['trabalhados'])
    totais['cobertura']=percentual(totais['cobertos'],totais['elegiveis'])
    for campo in ('pedido','faturado'):
        soma=sum(totais[campo,o] for o in FERRAMENTAS)
        totais[campo+'_ferramentas']=soma
        totais[campo+'_espontaneo']=totais[campo,ESP]
        totais[campo+'_participacao']=percentual(soma,totais[campo])
        totais[campo+'_acrescimo']=percentual(totais[campo,'associado_base'],totais[campo,'base'])
    totais['sobre_espontaneo']=percentual(totais['faturado_ferramentas'],totais['faturado_espontaneo'])
    totais['associado']=totais['faturado','associado_base']
    totais['base_pedido']=totais['pedido','base']
    totais['base_faturado']=totais['faturado','base']
    totais['origens']=[(o,totais['pedido',o],percentual(totais['pedido',o],totais['pedido']),
                         totais['faturado',o],percentual(totais['faturado',o],totais['faturado']))
                        for o in (ESP,*FERRAMENTAS,REVER)]
    totais['por_ferramenta']=[]
    for o in FERRAMENTAS:
        rows=[r for a in validas for r in a.ferramentas if r['nome']==o and r['aberturas']]
        c=Counter()
        for r in rows:
            c.update({k:v for k,v in r.items() if type(v) is int})
        c['nome']=o
        c['base_uso']=uso[o,'visitas']
        c['utilizadas']=uso[o,'abriu']
        c['faturado']=totais['faturado',o]
        c['participacao']=percentual(c['faturado'],totais['faturado'])
        c['em_curso']=sum(bool(r['aberturas']) for a in visitas if not a.fim for r in a.ferramentas if r['nome']==o)
        c['com_lista']=sum(bool(r.get('elegiveis')) for r in rows)
        c['media']=media(c['trabalhados'],c['base_uso'])
        c['media_uso']=media(c['trabalhados'],c['utilizadas'])
        c['efetivacao']=percentual(c['vendidos'],c['aceitos'])
        c['cobertura_classes']=percentual(c['feitos_classe'],c['base_classe'])
        c['utilizacao']=percentual(uso[o,'abriu'],uso[o,'visitas'])
        c['cobertura']=percentual(c['cobertos'],c['elegiveis'])
        c['aceitacao']=percentual(c['aceitos'],c['trabalhados'])
        c['conversao']=percentual(c['vendidos'],c['trabalhados'])
        totais['por_ferramenta'].append(c)
    return totais


def agrupar(visitas,chave):
    grupos=defaultdict(list)
    for a in visitas:
        grupos[chave(a)].append(a)
    return [(k,consolidar(v)) for k,v in sorted(grupos.items())]


def financeiro(a, eventos, saldos, ofertas, produtos, corresponde, filtro):
    c=a.valores
    a.detalhes=[]
    a.parcelas=[]
    convertidos=set()
    a.parciais=set()
    a.documentos=defaultdict(list)
    origem_filtro=filtro.get('origem')
    def selecionado(o):
        return not origem_filtro or o==origem_filtro
    def registrar(campo,valor,origem,parte):
        for nome,montante in ((origem,parte),(ESP,valor-parte)):
            if selecionado(nome) and montante:
                c[campo]+=montante
                c[campo,nome]+=montante
                if nome in FERRAMENTAS and a.base and a.base>0 and not origem_filtro:
                    c[campo,'associado_base']+=montante
    linhas={l['id']:l for l in a.linhas}
    por_id={l['id']:l for l in saldos}
    vinculos={}
    for evento in eventos:
        if evento['acao']=='Faturamento':
            vinculos={v['item']:v for v in evento.get('vinculos',[])}
    docs=a.notas if a.pedido_id else ([a.venda] if a.venda_id else [])
    por_linha=defaultdict(list)
    for doc in docs:
        if doc.cancelada:
            c['canceladas']+=1
            continue
        if doc.tipo_pagamento==doc.TIPO_PAGAMENTO_CONSUMO_PROPRIO:
            continue
        itens=doc.linhas_relatorio
        if doc.cliente_id!=a.cliente_id:
            c['incompletos']+=1
            continue
        if sum(i.valor_total for i in itens)!=doc.total:
            # Sem rateio documentado, só o total da nota está comprovado.
            if not any(filtro.get(k) for k in ('produto','classe','origem')):
                registrar('faturado',doc.total,REVER,doc.total)
                c['notas']+=1
                c['itens']+=len(itens) or 1
            c['incompletos']+=1
            continue
        contou=False
        for i in itens:
            if not corresponde(produtos.get(i.produto_id)):
                continue
            if not contou:
                c['notas']+=1
                contou=True
            if a.pedido_id:
                v=vinculos.get(i.pk)
                valido=(v and v['venda']==doc.pk and v['unidade']==i.unidade and D(v['original'])==i.quantidade)
                pk=v['linha'] if valido else None
                qtd=D(v['quantidade']) if valido else i.quantidade
            else:
                pk=i.pk
                qtd=i.quantidade
            if pk not in linhas or linhas[pk]['produto']!=i.produto_id or (a.venda_id and linhas[pk]['unidade']!=i.unidade):
                registrar('faturado',i.valor_total,REVER,i.valor_total)
                if not origem_filtro:
                    c['itens']+=1
                    if i.custo_validado is not None:
                        c['margem']+=i.valor_total-i.custo_validado
                        c['com_custo']+=1
                    if not filtro.get('painel'):
                        prod=produtos[i.produto_id]
                        a.detalhes.append(dict(avulsa=True,produto=prod.pk,nome=prod.nome,classe=prod.categoria,
                            origem=REVER,valor=i.valor_total,associada=D(0),quantidade=i.quantidade,
                            unidade=i.unidade,preco=i.preco_unitario,nota=doc.pk))
                c['incompletos']+=1
                continue
            por_linha[pk].append((i,qtd))
            a.documentos[pk].append((doc.pk,qtd,i.valor_total,i.preco_unitario,i.unidade))
    for pk,l in linhas.items():
        p=produtos.get(l['produto'])
        if not corresponde(p):
            continue
        ev=ofertas.get(p.pk,{})
        original=D(l['quantidade'])
        preco=D(l['preco'])
        origem=ESP
        aceita=aceita_inicial=D(0)
        if ev.get('tipo')=='Aceitou':
            if ev.get('id')==l.get('aceite') and ev.get('qtd') and ev['origem'] in FERRAMENTAS:
                aceita_inicial=D(ev['qtd'])
                aceita=min(original,aceita_inicial)
                origem=ev['origem']
            else:
                origem=REVER
        elif not l.get('versao') and not ev:
            origem=REVER
        saldo=por_id.get(pk)
        documentos=por_linha[pk]
        faturado=sum((q for _,q in documentos),D(0))
        valor=sum((i.valor_total for i,_ in documentos),D(0))
        if saldo:
            if saldo['revisao'] or saldo['faturada']!=faturado:
                origem=REVER
            if a.pedido.status!='cancelado':
                pedido=dinheiro(original*preco)
                valor_oferta=dinheiro(aceita*preco)
                registrar('pedido',pedido,origem,pedido if origem==REVER else valor_oferta)
                if selecionado(origem):
                    if not saldo['revisao']:
                        c['pendente']+=dinheiro(saldo['pendente']*preco)
                    else:
                        c['incompletos']+=1
        if faturado and origem in FERRAMENTAS and aceita<original and (
                faturado!=original or len({dinheiro(i.valor_total/q) for i,q in documentos if q})>1):
            origem=REVER
        if valor and origem==REVER:
            c['incompletos']+=1
        associada=D(0)
        if origem in FERRAMENTAS and faturado:
            # O aceite limita as unidades. O valor vem da nota vigente, inclusive após edição.
            q=min(aceita,faturado)
            associada=valor if q==faturado else dinheiro(valor*q/faturado)
            if q:
                convertidos.add(p.pk)
                if q<aceita_inicial:
                    a.parciais.add(p.pk)
            a.parcelas.append((p.pk,faturado-q,q,l['unidade'],associada))
        registrar('faturado',valor,origem,valor if origem==REVER else associada)
        if selecionado(origem):
            for i,_ in documentos:
                if i.custo_validado is not None and not origem_filtro:
                    c['margem']+=i.valor_total-i.custo_validado
                    c['com_custo']+=1
                c['itens']+=1
            if filtro.get('painel'):
                continue
            inicial=a.iniciais.get(p.pk)
            desconto=max(D(0),dinheiro(faturado*preco)-valor)
            a.detalhes.append(dict(documentos=a.documentos[pk],original=original,
                                   inicial=inicial,oferta=ev.get('preco') if ev.get('id')==l.get('aceite') else None,ajuste_preco=desconto,adicional=max(D(0),original-aceita) if aceita else None,
                                   atendida=min(faturado,aceita) if origem in FERRAMENTAS else None,
                                   parcial=p.pk in a.parciais,pendencia=saldo and saldo['pendente'],
                                   produto=p.pk,classe=p.categoria,preco=preco,nome=p.nome,origem=origem,quantidade=faturado,unidade=l['unidade'],
                                   valor=valor,associada=associada,aceita=aceita_inicial))
    return convertidos


def calcular(a,eventos,saldos,produtos,corresponde,filtro):
    c=a.valores=Counter()
    aberturas=Counter()
    classes=defaultdict(set)
    listas=defaultdict(set)
    caminhos=defaultdict(dict)
    a.grupos=defaultdict(Counter)
    ofertas={}
    a.base=None
    a.iniciais={}
    a.ferramentas=[]
    primeira=True
    a.tem_dados=any(l.get('versao')==2 for l in a.linhas)
    for ac in a.eventos_relatorio:
        e=ac.dados
        nome=e.get('origem')
        tipo=e['tipo']
        a.tem_dados |= e.get('versao')==2
        if tipo=='Retomada':
            c['retomadas']+=1
        if tipo=='Consulta':
            aberturas[nome]+=1
            if primeira:
                primeira=False
                if 'base' in e and all(i.get('qtd') and i.get('preco') for i in e['base']):
                    a.iniciais={i['produto']:i for i in e['base']}
                    a.base=sum((dinheiro(D(i['qtd'])*D(i['preco'])) for i in e['base']
                                if corresponde(produtos.get(i['produto']))),D(0))
                    c['aberturas_com_base']=1
        elif tipo=='Lista':
            for grupo,ids in e.get('grupos',{}).items():
                caminhos[nome].update(dict.fromkeys(ids,grupo))
            listas[nome].update(pk for pk in e['elegiveis'] if corresponde(produtos.get(pk)))
        elif tipo=='Classe':
            classes[nome].add(e.get('classe',''))
        elif ac.produto_id and nome and tipo!='Selecionei':
            if tipo in ('Desfazer','Espontâneo'):
                ofertas.pop(ac.produto_id,None)
            else:
                ofertas[ac.produto_id]=e
    vendidos=financeiro(a,eventos,saldos,ofertas,produtos,corresponde,filtro)
    # Vendas anteriores podem ter um aceite válido sem evento de abertura.
    c['vinculados']=sum(not filtro.get('origem') or ofertas[pk]['origem']==filtro['origem'] for pk in vendidos)
    if a.base is not None and not filtro.get('origem'):
        if a.pedido_id and a.pedido.status!='cancelado':
            c['pedido','base']=a.base
        if c['faturado'] and a.base>0 and not c['incompletos']:
            c['base']=a.base
            c['bases']=1
            c['faturado','base']=a.base
        else:
            c['faturado','associado_base']=D(0)
        if c['incompletos']:
            c['pedido','base']=c['pedido','associado_base']=D(0)
    espontaneos={l['produto'] for l in a.linhas if l['produto'] not in ofertas}
    unicos=set()
    consultados=set()
    trabalhados=set()
    montantes=Counter()
    for linha in a.detalhes:
        montantes[linha['produto']]+=linha['associada']
    a.recusas=[]
    a.ofertas={}
    for nome in FERRAMENTAS:
        if filtro.get('origem') and filtro['origem']!=nome:
            continue
        feitas={pk:e for pk,e in ofertas.items() if e['origem']==nome and corresponde(produtos.get(pk))}
        if not aberturas[nome]:
            feitas={}
        a.ofertas.update(feitas)
        tratadas={pk for pk,e in feitas.items() if e['tipo'] in ('Aceitou','Recusou','Retirado','Desistiu')}
        desistencias=sum(ev['tipo']=='Desistiu' or (ev['tipo']=='Aceitou' and a.motivo=='Cliente desistiu após aceitar') for ev in feitas.values())
        n=sum(e['tipo'] in ('Aceitou','Desistiu') for e in feitas.values())
        recusas=[pk for pk,e in feitas.items() if e['tipo']=='Recusou']
        a.recusas.extend(produtos[pk].nome for pk in recusas)
        # Outra ferramenta já resolveu o produto. Não penalizar nem duplicar.
        elegiveis={pk for pk in listas.get(nome,set())-espontaneos if pk not in ofertas or ofertas[pk]['origem']==nome}
        carregados=len(elegiveis) if nome in listas else None
        if not aberturas[nome]:
            elegiveis=set()
        unicos.update(elegiveis)
        trabalhados.update(tratadas)
        selecionados=set()
        grupos=set()
        antigos=0
        for pk in elegiveis:
            grupo=caminhos[nome].get(pk)
            if not grupo:
                antigos+=1
                continue
            grupos.add(grupo)
            aberta=any(grupo==cl or grupo.startswith(cl+' › ') for cl in classes[nome] if cl)
            if aberta:
                selecionados.add(pk)
            linha=a.grupos[nome,grupo]
            linha['disponiveis']+=1
            linha['consultada']=int(aberta)
            linha['trabalhados']+=pk in tratadas
            linha['aceitos']+=feitas.get(pk,{}).get('tipo') in ('Aceitou','Desistiu')
            linha['receita']+=montantes[pk]
        consultados.update(selecionados)
        cobertos=len(tratadas&elegiveis)
        if not a.tem_dados and not aberturas[nome]:
            estado='Sem registro'
        elif not aberturas[nome]:
            estado='Não aberta'
        elif nome not in listas:
            estado='Indisponível'
        elif not elegiveis:
            estado='Sem elegíveis'
        elif not cobertos:
            estado='Sem tratamento'
        elif cobertos<len(elegiveis):
            estado='Parcial'
        else:
            estado='Completa'
        r=dict(nome=nome,estado=estado,carregados=carregados,
               antigos=antigos,grupos=len(grupos),consultas=len(classes[nome]) if aberturas[nome] else 0,
               base_classe=len(selecionados),feitos_classe=len(selecionados&tratadas),
               desistencias=desistencias,parciais=len(a.parciais&tratadas),
               integrais=len((vendidos-a.parciais)&tratadas),aberturas=aberturas[nome],classes=sorted(classes[nome]),
               elegiveis=len(elegiveis) if nome in listas else None,
               trabalhados=len(tratadas),cobertos=cobertos,aceitos=n,recusas=len(recusas),
               retirados=len(tratadas)-n-len(recusas),vendidos=len(vendidos&tratadas),
               restantes=len(elegiveis)-cobertos if nome in listas else None,
               cobertura=percentual(cobertos,len(elegiveis)),aceitacao=percentual(n,len(tratadas)))
        if filtro.get('visita'):
            r['lista']=[produtos[pk].nome for pk in sorted(elegiveis-tratadas) if pk in produtos]
        a.ferramentas.append(r)
        c.update({k:v for k,v in r.items() if type(v) is int})
    # Uma mesma referência em listas sobrepostas conta uma vez por visita.
    c['elegiveis']=len(unicos)
    c['cobertos']=len(unicos&trabalhados)
    c['trabalhados']=len(trabalhados)
    c['restantes']=len(unicos-trabalhados)
    c['base_classe']=len(consultados)
    c['feitos_classe']=len(consultados&trabalhados)
    return ofertas

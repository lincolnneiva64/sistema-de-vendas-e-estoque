# Total contratado editável — validação local

O campo Total contratado na reserva existente aceita o valor negociado exato.
Editar esse campo mantém o total como referência; editar um preço unitário
retoma o cálculo tradicional. Quantidades e datas continuam sujeitas às mesmas
validações de disponibilidade e bloqueios transacionais.

O cálculo monetário compartilhado é usado no resumo, criação e edição. Reutiliza
`ItemLocacao.valor_total`, `ajuste_manual` e `Locacao.total`, sem migration.
30 jogos por uma diária e R$ 250,00 persistem como item/contrato de R$ 250,00.
O snapshot unitário permanece em centavos (R$ 8,33), com indicação de equivalente
aproximado no formulário/documentos; ele não recompõe nem arredonda o total.
O navegador mostra o equivalente com até seis casas (R$ 8,333333 neste caso).

Havendo várias categorias, o valor negociado é distribuído entre os itens em
centavos, proporcionalmente aos valores originais, com o resíduo no último
item. A soma é sempre exatamente o total informado. Pagamentos, saldo, recibos,
movimentos e faturamento continuam usando os totais persistidos existentes.
Não altera tabelas de preços, patrimônio ou registros comerciais anteriores.

Validação: **47/47 testes aprovados**, 14,679 segundos, em PostgreSQL descartável.
Inclui nove cenários novos: total de R$ 250,00, pagamentos parciais, quitação
inicial com recibo/movimento de R$ 250,00, relatório, edição e proteção contra
total inferior ao pago, disponibilidade, valores inválidos, categorias/diárias,
formato brasileiro e navegador com retorno ao cálculo unitário. Os outros
38 testes preservam painel, regularizações, aviso imediato e concorrência.

Nenhuma locação real foi gravada. Sem commit, push, deploy ou migration.

Refinamentos locais posteriores: o total digitado recebe duas casas decimais
ao sair do campo, sem arredondar entradas inválidas; Enter percorre pagamento,
forma, observação, responsável, vencimento visível e Salvar. O responsável
continua obrigatório apenas com pagamento inicial. O painel mostra os horários
efetivos de início/fim (fim do dia quando não informado) e as reservas que
interceptam o período, aproveitando a consulta existente, sem consultas adicionais
ou alteração do cálculo por pico simultâneo.

Validação final dos refinamentos: **48/48 testes**, 15,254 segundos em PostgreSQL
descartável. Navegador verificou formatação 250 → 250,00, Enter com pagamento
parcial e integral, reservas de 8 jogos em 13/12 às 08:30, alteração de período e
layout móvel. Cenário sintético: 75 jogos, 35 alugados, 40 no depósito e 32 no
período que intercepta a reserva de 8 jogos; encerrando antes dela, 40 disponíveis.

Telefone avulso: máscara somente durante a entrada do operador no formulário,
com 11 dígitos em três/quatro/quatro e 10 dígitos em dois/quatro/quatro.
Colagem aceita também pontuação doméstica; formatos internacionais e ramais
permanecem intactos. Não formata registros ao abrir nem telefones carregados de
clientes cadastrados. Nenhuma alteração no armazenamento ou no normalizador de
WhatsApp. Validação dirigida: 11 testes aprovados em 4,223 segundos, com digitação
e colagem reais no navegador e persistência/WhatsApp em PostgreSQL descartável.

Simplificação aprovada posteriormente: painel superior em seis linhas (patrimônio,
alugados, depósito, entregas hoje, recolhimentos hoje e reservas com entrega amanhã,
com data). Hoje/amanhã seguem o calendário operacional, não as datas digitadas.
Recolhimentos mostram somente material ainda pendente com devolução prevista hoje.
Reservas de hoje e amanhã compartilham a mesma consulta agrupada já existente;
não há consultas adicionais nem mudanças nas regras de disponibilidade.
Período e validação ficam sob Jogos; alerta imediato e mensagem geral são
mutuamente exclusivos. Retirados do topo detalhes das reservas e do período,
assim como o card redundante de disponibilidade. Preservados alertas de
recolhimentos bloqueados. Validação: **49/49 testes**, 14,811 segundos, incluindo
seis linhas, cores, ausência de avisos duplicados e telas de 320/390/1366 pixels.
Nenhum registro operacional alterado.

Refinamento final do painel: oito linhas na ordem solicitada — patrimônio,
alugados, entregas hoje, comprometido hoje, físico, recolhimentos hoje, livre hoje
(verde) e reservas amanhã com dia/mês (azul). Comprometido soma material na rua
e reservas com entrega hoje; livre desconta apenas essas reservas do físico.
Não antecipa recolhimentos nem desconta reservas de amanhã. Todos os cálculos
são por mesas/cadeiras; jogos usam a conversão existente. Nenhuma consulta nova.
Teste isolado de transição: 65 alugados + 2 reservados = 67 comprometidos,
10 físicos e 8 livres; após saída/entrega, 67 alugados, 0 pendentes, 8 físicos
e 8 livres; recolhendo os 2, passam a 10 livres. Passagem de horário não muda
status. A validação de todo o período continua abaixo de Jogos, independente
do painel operacional. Validação final: **50/50 testes**, 15,450 segundos,
incluindo navegador desktop/mobile, pagamentos, disponibilidade e concorrência.

Último ajuste exclusivamente visual: removida a linha física do depósito;
entregas de hoje, recolhimentos e reservas de amanhã ficam ocultos quando tanto
mesas quanto cadeiras são zero, inclusive na renderização inicial e nas
atualizações. Recolhimentos continuam imediatamente antes do saldo livre.
“Disponíveis para alugar hoje” recebe fundo verde suave e tipografia maior.
Rótulos em caixa normal e colunas proporcionais reduzem quebras. Cálculos e
serviços sem alterações. **50/50 testes aprovados**, 15,318 segundos em banco
descartável, incluindo ocultação efetiva via CSS e responsividade.

## Consolidação autorizada para publicação

Base GitHub conferida: `5a7a81daacfb1a662fa18719b77b8b3e82a3ce1f`.
Pacote: dez fontes/testes de Locações, este documento e manifesto revisado.
Auditoria obrigatória da pasta principal: **106/106 testes**, 76,963 segundos,
dependências e verificações Django aprovadas. `makemigrations locacoes --check
--dry-run` em configuração isolada confirmou ausência de mudanças de schema.
Nenhuma migration criada ou aplicada; nenhum registro operacional alterado.
O gate completo e os testes específicos devem aprovar o mesmo commit na pasta
fixa antes do push. Confirmação do SHA Live no Render ficará com o usuário,
mantendo os gatilhos já confirmados na sessão. Configurações, patrimônio,
pagamentos e melhorias publicadas anteriormente permanecem preservados.

# Gestão de pendências no card — implementação local

O card de Entregas do Dia apresenta entregas concluídas e pendentes, cliente,
nota e motivo. Sem motivo informado, usa “Entrega sem confirmação no
checklist”. Mostra três notas e permite expandir as demais. A conclusão
posterior é identificada separadamente da conclusão na rota original.

As ações usam o POST da consulta existente, suas permissões administrativas
e CSRF. Confirmar exige declaração explícita e data efetiva, sem datas futuras.
Reprogramar exige data diferente, a partir de hoje, e um dos quatro motivos;
“Outro motivo” exige descrição. Manter pendente registra a decisão e preserva
as marcações. Uma observação anterior não é apagada quando a decisão é manter.

A confirmação usa `salvar_fase`, compartilhado com os checklists existentes.
A reprogramação usa `EntregaRotaItem.is_pendencia/origem_pendencia` e somente
os itens ainda não entregues. Preserva o checklist anterior; o checklist da
reentrega representa a nova tentativa, sem copiar conferências antigas.
Não cria outra venda nem movimenta estoque ou financeiro.

Reentregas da mesma rota original e nova data podem compartilhar uma rota
futura enquanto ela não tiver uso. Conferências/carregamentos existentes
impedem esse acréscimo; rotas distintas e sem conflito continuam permitidas.
O bloqueio do planejamento e dos registros operacionais protege concorrência.
UUID único, recibo transacional e versão do estado consultado protegem duplo
clique, reenvio, resposta perdida e alterações concorrentes.

O card é atualizado após a resposta confirmada, conservando os campos da
montagem de outra rota. Em erro, preserva campos e identifica que a operação
não foi realizada; em falha de comunicação, informa que a resposta não foi
confirmada e permite repetir o mesmo envio sem duplicação.

## Histórico e Modo Rua

Eventos existentes de venda registram data original, programação anterior,
nova data, motivo, observação e responsável. A confirmação registra a data
efetiva informada. O histórico distingue a data informada pelo dispositivo
offline do instante de confirmação registrado pelo servidor. Armazenamento
e apresentação seguem o fuso já configurado no sistema.

Concluir a reentrega atualiza a situação exibida de seus ancestrais mediante
os itens efetivamente entregues. Não marca artificialmente os checklists
anteriores. Cadeias de reprogramação mantêm somente a tentativa vigente na
fila operacional; a programação anterior não aceita novas conferências.
As consultas e o histórico continuam preservando o vínculo completo.

A reprogramação é feita com conexão. Na rua, a confirmação usa o checklist
offline já existente e a situação original é recalculada após a descarga.
As próximas cargas incluem a nova data e o checklist vigente. As anteriores
permanecem intactas; operações contra uma programação já reprogramada
recebem conflito e conservam sua fila para revisão. Documentos destinados
ao cliente não recebem o histórico interno do card.

## Verificações e limites

Testes em PostgreSQL e SQLite descartáveis, incluindo confirmações,
reprogramações sucessivas, agrupamento sem uso, preservação de carregamentos,
motivos, datas, permissões, CSRF, estado desatualizado, idempotência e
concorrência com UUID igual ou distinto. Verificados o preparo completo de
páginas/recursos/links do Modo Rua e a conclusão após descarga. Chrome sem
rede validou 1366, 390 e 320 pixels, erro, nova tentativa, duplo envio e
preservação da montagem de rota em andamento.

No cenário descartável com 16 entregas, o resumo usa duas consultas agrupadas,
sem consultas por linha. O preparo de entregas do Modo Rua conserva seis
consultas, reutilizando seus mapas. São medições de testes isolados, sem
afirmação de ganho de tempo operacional. Cadeias de reentrega online são
carregadas em lotes por nível.

Nenhuma entrega real foi confirmada ou pendência antiga regularizada nos
testes. Encerramentos administrativos anteriores não viram confirmação
física. Não há novos campos nem migration para esta melhoria; migrations
anteriores permanecem sem execução. Sem commit, push ou deploy.

## Rodapé do checklist: revisão pontual

O aviso de suspensão vinha do componente compartilhado do piloto offline
antigo, controlado por `OFFLINE_SUSPENDED`, independente do Modo Rua. No
checklist de entregas, a cópia preparada do Modo Rua não recebe esse aviso.
A página online só apresenta a orientação de conexão se a sondagem de saúde
já existente indicar indisponibilidade do servidor. Outros checklists
conservam sua condição anterior; a flag de suspensão não foi alterada.

O histórico sincronizado e a identificação de origem ficam dentro do bloco
de entrega de cada cliente. Campos do Modo Rua mantêm os mesmos nomes,
fases e valores, com título de 0,88 rem. Os alvos vazios do piloto suspenso
deixam de aparecer. Se o piloto antigo for habilitado, sua observação também
fica no cliente, com botão próprio para evitar formulário aninhado e sem
tornar a observação obrigatória para a conferência. Repositórios, filas,
identidades, comandos, confirmações e descarga não foram alterados.

Doze testes direcionados aprovados: seis de histórico, quatro de apresentação
e navegador, e dois de integração de preparo/JavaScript do Modo Rua. Chrome
verificou desktop e larguras de 390/320 pixels, textos e valores preservados,
aviso condicional, ausência de formulários aninhados e gravação de observação
sem submeter a conferência. Bancos descartáveis; nenhuma observação real
modificada. Atualização visual presente nas próximas cargas preparadas, sem
alterar cargas e pendências já existentes.

## Fila operacional e correção no editor atual — 11/12/2026

Base local: `b8b4a51a96d907543cbb6a9e98673076cca312c0`. Implementação autorizada
somente no sistema local, sem commit, push, deploy ou migrations.

### Confiabilidade e classificação

O reconhecimento administrativo conserva a identidade e a versão originais.
Acrescenta uma identidade compatível com a representação decimal de duas casas
somente quando todos os valores são exatamente representáveis nessa precisão.
Assim, `2.00` equivale a `2.000`, mas `2.001` não equivale a `2.00`. Nenhum evento
anterior é regravado. Mudanças de produto, unidade, quantidade física, marcações,
criação, origem e identificadores continuam delimitando ocorrências distintas.
Reversões seguem usando o evento original. A aprovação de manifestos conserva
a comparação estrita de versão; compatibilidade de leitura não afrouxa a gravação.

Vendas e blocos cancelados saem da fila operacional. A consulta administrativa
explícita continua podendo inspecioná-los, preservando os comandos e a auditoria.
Encerramento administrativo não vira entrega física, inclusive quando realizado
na tentativa mais recente de uma cadeia de reprogramações.

### Operação

A lista existente agrupa produtos por cliente/nota, apresenta data da venda,
rotas, quantidades, valores, idade desde a programação e motivo. Reutiliza o
serviço de gestão para confirmar entrega, reprogramar, verificar depois e
encerrar administrativamente. Encerrar exige justificativa e preserva os fatos
comerciais/físicos, sob os bloqueios e o recibo de repetição existentes.

Corrigir abre `/vendas/?editar=ID`, com contexto assinado da ocorrência e destaque
do produto. O serviço atual de vendas revalida esse contexto sob bloqueios.
Remoção e evento específico de resolução pertencem à mesma transação; falha no
evento reverte estoque, financeiro e remoção. Mudança de quantidade/produto/unidade
registra correção e mantém a conferência restante pendente. Alterar só preço ou
cabeçalho não confirma entrega. O editor continua recusando casos quitados não
permitidos e remoção do último item. A entrada legada redireciona somente por GET;
seu POST antigo foi desativado, sem executar a remoção antiga.

O aviso de Vendas respeita o acesso administrativo atual à resolução. É consultado
após a abertura principal, sem cache, e renovado na reabertura/retorno à aba.
Conta notas que exigem atenção e distingue reentregas com data vigente. Uma data
de reentrega vencida volta a exigir atenção. Verificar depois mantém o aviso.
A seleção SQL elimina entregas completas e sem uso antes de carregar checklists;
Entregas do Dia reutiliza a lista entre contador e sugestões.

Salvar um checklist com faltas apresenta revisão no próprio cliente, resumo dos
produtos desmarcados e motivo opcional. Reutiliza o campo de observação do Modo Rua,
sem duas observações concorrentes. O servidor registra usuário autenticado,
produtos marcados/desmarcados, motivo e origem no evento de conferência. O estado
salvo no dispositivo continua distinto do confirmado na descarga; filas antigas
não são apagadas ou adotadas automaticamente. A melhoria entra nas novas cargas.

### Evidências e limites

Em leitura real protegida por PostgreSQL READ ONLY, a fila resultante contém
somente a venda #1526, checklist #2976, com 2 PCT. Os 35 eventos administrativos
anteriores permanecem existentes. Nenhuma entrega real foi confirmada e nenhum
registro comercial foi alterado nessa conferência.

Comparação em SQLite descartável em memória, sem migrations: 1.000 entregas
completas e uma pendente, cinco execuções aquecidas por versão. Mediana da lista
publicada: 201,11 ms; local: 8,12 ms; seis comandos SQL nas duas. São medidas locais
da consulta, não de gravação, abertura HTTP completa ou latência do Neon.

Testes usam SQLite/PostgreSQL descartáveis e Chrome com perfis temporários.
Cobrem assinaturas decimais, mudanças reais, cancelamento, reversão, agrupamento,
motivo/autoria, correção transacional, rollback, permissões, notas quitadas,
reenvios, concorrência, reprogramações, Modo Rua e descarga. A interface foi
verificada em 1366, 390 e 320 pixels. O editor foi exercitado pelo teclado e
pelos botões reais, com retorno à lista após a confirmação nos dois transportes.
Não foi executada validação de gravação contra o banco operacional nem em celular
físico. Não há campos, tabelas ou migrations novos.

## Auditoria e retirada dos editores substituídos — 11/12/2026

Escopo limitado à edição de vendas e à resolução de pendências de entrega.
Foram examinados referências Python/URLs, templates/includes, JavaScript,
preparo do Modo Rua, serviços de estoque/financeiro e testes relacionados.
Sem executar testes ou alterações comerciais no banco operacional, nem alterar
esquema ou registros históricos.

### Removido da execução e da interface

| Componente | Retirada |
| --- | --- |
| `venda_editar_revisao` | Revisão intermediária com botões de cabeçalho, adicionar, quantidade e remover; implementação substituída por redirecionamento |
| `venda_editar_cabecalho` | Formulário e escritor antigos de cabeçalho/pagamento |
| `venda_adicionar_produto_item` | Formulário, pesquisa e escritor antigo para adicionar produto |
| `venda_editar_quantidade_item` | Tela intermediária com prévia/confirmar, formulário de quantidade/unidade e seu JavaScript |
| `venda_revisar_remocao_item` | Revisão e escritor antigos de remoção de item |
| `pendencias_entrega.html` | Ramificação antiga de abertas, painel “Tratar pendência”, botão “Remover da nota”, CSS exclusivo e JavaScript `pend-tratar-toggle`; arquivo agora serve somente o histórico |

Sete templates foram excluídos após conferir a inexistência de referências
operacionais remanescentes: `venda_editar_revisao.html`,
`venda_editar_cabecalho.html`, `venda_adicionar_produto_item.html`,
`venda_editar_quantidade_item.html`, `venda_revisar_remocao_item.html`,
`revisar_remocao_pendencia_da_nota.html` e `vendas.html`. Este último era uma
segunda implementação de Vendas sem consumidor; a tela efetiva continua sendo
`vendas_layout_teste.html`. Os scripts inline exclusivos desses arquivos foram
retirados com as respectivas telas, sem remover scripts compartilhados.

Cinco auxiliares sem consumidores após a retirada dos escritores foram removidos:
`calcular_total_itens_venda`, `recalcular_total_venda`,
`_anular_venda_sem_itens_por_remocao_pendencia`,
`resolver_entregas_sem_pendencias_ativas` e `_bloquear_edicao_venda_quitada`.
As regras de gravação, bloqueio de vendas quitadas, estoque físico indivisível e
financeiro do serviço atual de Vendas não foram retiradas.

### Mantido por dependência comprovada

| Componente | Dependência e decisão |
| --- | --- |
| Seis nomes de URL e funções de entrada antigas | Compatibilidade de favoritos/links e referências existentes; GET/HEAD dos cinco editores redirecionam para `/vendas/?editar=ID`; POST não executa operação nem é reenviado. A antiga entrada por checklist também é somente redirecionamento por GET |
| Contexto do item na entrada antiga | Item deve pertencer à venda; fica destacado no editor atual. Se houver pendência operacional daquele item, conserva checklist exato e contexto assinado; retorno externo é rejeitado |
| `venda_ajuste_item_quitado` e seu template | Ajuste específico de venda quitada ainda não substituído pela edição comum; auditoria própria e proteção financeira |
| `venda_ajuste_item_quitado_credito` e seu template | Geração/resolução de crédito e proteção contra duplicidade; não é formulário comum de edição da nota |
| `venda_desfazer_remocao_item`, template e modal/JS em `venda_detalhe.html` | Reversão de remoção, estoque, crédito já usado e snapshots; necessária inclusive para remoções feitas pelo editor atual |
| `venda_detalhe.html`, eventos e interpretação do histórico | Consulta da nota, ajustes, remoções, comunicação/WhatsApp e eventos antigos; preservados integralmente |
| `quantidade_venda.unidades` | Importação operacional em `offline/rua_descarga.py`; o módulo não pode ser excluído inteiro |
| `quantidade_venda.previa/confirmar` | Sem entrada HTTP de edição após esta limpeza; mantidos por sua matriz de testes de conversão, reenvio, concorrência e rastreabilidade |
| Bloqueios em `static/offline/rua-operacional.js` | Protegem também links de cargas/páginas antigas; não retirar a proteção por conter o endereço antigo de cabeçalho |
| Política em `sistema/acesso.py` | Mantida para que compatibilidade de URL não amplie permissões |

Não restam controles nos templates operacionais que ofereçam os cinco editores
antigos ou a remoção antiga de pendência. Encerramento administrativo, confirmação
física, reprogramação e correção documental continuam sendo operações distintas.

### Eliminação posterior recomendada

1. Migrar as expectativas históricas de interface/POST em `estoque/tests.py`
   e as referências de apresentação em `tests_separacao_operacional.py` e
   `tests_horarios_grupo_a_lote1.py` para as telas atuais. A suíte monolítica não é
   apresentada como aprovada nesta etapa; suas expectativas antigas foram
   identificadas, sem reformular os módulos de separação/compras.
2. Após essa migração, revisar a retirada apenas de `quantidade_venda.previa`
   e `confirmar`, conservando `unidades` e a cobertura das garantias equivalentes
   no serviço atual. Não excluir o módulo por inteiro.
3. Aposentar as seis URLs de compatibilidade somente após verificar uso de links
   externos/favoritos e cargas antigas. Até lá, não oferecem editor alternativo.
4. Não eliminar fluxos de ajuste quitado/crédito/reversão: uma eventual integração
   visual futura precisa primeiro cobrir suas regras financeiras e snapshots.

Validação dirigida: 83 testes aprovados em PostgreSQL descartável, incluindo
GET sem gravação, rejeição dos POST antigos, item de outra venda, retorno seguro,
histórico resolvido, regularizações/reversões, conversões, financeiro, estoque,
concorrência e abertura do editor atual em Chrome móvel. Nenhuma migration foi
executada. Foram preservadas as alterações locais anteriores.

Complemento da validação: mais seis testes de preparo/conclusão do Modo Rua e
navegador do fluxo atual passaram. Os 18 cenários específicos de ajuste quitado,
crédito e reversão também passaram, após fornecer sessão administrativa fictícia
no harness (as fixtures antigas presumiam acesso sem login). A autenticação do
sistema não foi alterada. Total: 107 cenários direcionados distintos aprovados;
clusters descartáveis encerrados. A suíte completa do repositório não foi rodada.

## Auditoria do ciclo de reentrega — 11/12/2026

Escopo desta revisão: retirada do link redundante por produto na página de
resolução e investigação de leitura do ciclo existente. Nenhuma regra funcional
foi alterada. O botão “Corrigir nota de venda” conserva o endereço do editor
atual com `editar`, `pendencia` e retorno à fila. O contexto identifica um
checklist/item para destaque; o editor carrega a nota inteira e o serviço
revalida todas as pendências dessa venda ao registrar a correção. Havendo vários
produtos, o destaque inicial é somente o primeiro, uma limitação de apresentação
que já existia no botão. Abrir ou abandonar o editor não resolve a pendência.

### Referência real, sem gravações

Consulta da nota #1526 em transação PostgreSQL `READ ONLY`: Padaria Marzipã,
venda de 27/11/2026, não cancelada; bairro Pau Darco, cidade Santa Bárbara do Pará.
Bloco #747, rota #210 de 27/11/2026, nome “Genipauba”. Checklist #2976, item
#5695, Coca Cola Lta 12/350Ml, 2 PCT, R$ 96,00, carregado=False e entregue=False.
Os outros quatro produtos estão marcados como entregues. Os indicadores gerais
conferido_cliente/entrega_concluida estão verdadeiros, mas não substituem a
evidência por produto: a linha faltante permanece aberta. Não há bloco de
reentrega nem eventos de gestão/reentrega/conferência nova para essa nota.
Idade da programação na data da auditoria: 14 dias. Nenhuma entrega presumida.

### Dois caminhos existentes

1. No botão “Programar nova entrega”, o clique apenas abre os campos. Salvar
   exige data diferente da rota atual, a partir de hoje, motivo e observação
   quando “Outro motivo”. `gestao_pendencias_entrega.executar` procura uma rota
   aberta da data escolhida que já contenha reentregas da MESMA rota de origem
   e ainda não tenha uso operacional. Reutiliza essa rota ou cria outra com a
   primeira linha da observação original. Não busca a próxima rota por bairro,
   cidade ou nome, nem acrescenta automaticamente a uma rota normal já montada.
2. Na montagem de rota de Entregas do Dia, as sugestões são filtradas no
   navegador pelo texto digitado em “Rota / localidade”, contra bairro, cidade,
   cliente, produto e referência da venda/rota. Sem texto não aparecem. A
   inclusão exige “Incluir na rota” e a gravação do planejamento. O nome
   descritivo da rota antiga não faz parte da chave pesquisável: “Genipauba”
   não é sinônimo automático de “Pau Darco” para a nota #1526.

Ambos criam bloco `is_pendencia=True`, vinculado à tentativa anterior por
`origem_pendencia`, na mesma venda. Criam checklist somente para os itens
faltantes/selecionados, inicialmente desmarcados. Quantidade e unidade vêm do
ItemVenda existente. Não há quantidade parcialmente entregue dentro de uma
linha: cada produto é marcado inteiro ou permanece inteiro pendente.

### Entrega, nova falha e Modo Rua

Checklist e listas mostram selo “Pendência”; o checklist informa a venda antiga
e seus produtos/quantidades. Todos os itens previstos precisam estar entregues
com conferência salva para conclusão. A fila passa a considerar a tentativa
vigente; as anteriores mantêm marcações e histórico, podendo aparecer como
concluídas posteriormente. Uma nova falha conserva os itens desmarcados na
última tentativa e permite nova reprogramação; não cria outra venda.

A reprogramação exige conexão. A carga do Modo Rua deve ser preparada/atualizada
depois dela, para incluir o checklist novo. Sem rede, o checklist salva em
IndexedDB com UUID, versão e dependências; o servidor só reconhece a entrega
após descarga confirmada. A descarga usa `salvar_fase`, registra responsável e
evidência da nova tentativa e recalcula o acompanhamento anterior. Carga antiga
contra programação já delegada ou composição divergente recebe conflito; a
fila local permanece para revisão, sem sobrepor o estado do depósito.

### Lacunas e recomendações, sem implementação funcional

- Prioridade alta: o aviso de Vendas considera programada qualquer reentrega
  com data hoje/futura, mesmo após checklist salvo com nova falta. Nesse caso,
  a pendência continua na fila, mas só volta ao contador de atenção quando a
  data vence. Recomenda-se voltar a exigir atenção imediatamente após a falha
  registrada, inclusive quando confirmada pela descarga.
- Prioridade alta: tentativas já programadas continuam no conjunto de sugestões
  e passam na seleção válida para outra rota. Isso permite encadear uma nova
  tentativa antes de tentar a atual. A origem fica bloqueada para nova
  conferência, mas ainda pode haver confusão operacional com carga já preparada.
  Recomenda-se separar “aguardando decisão” de “programada” na montagem e tornar
  uma troca de programação explícita, preservando as proteções de conflito.
- Prioridade média: unificar a expectativa sobre “programar” e “incluir na rota”.
  Hoje o primeiro já cria rota; não deixa apenas um compromisso a ser sugerido
  na próxima rota normal. Mostrar claramente o destino escolhido e permitir
  aproveitar rota compatível sem uso exige avaliação antes de implementação.
- Prioridade média: relacionar localidades ao nome operacional da rota, sem
  depender exclusivamente de correspondência textual e sem presumir equivalência
  geográfica. Para #1526, pesquisar cliente/Pau Darco encontra; Genipauba pode
  não encontrar.
- Prioridade menor: destacar todos os produtos pendentes no editor quando houver
  vários e usar “Reentrega da nota #...” como identificação mais explícita.

### Proteções verificadas no código

UUID/recibo e hash do conteúdo, versão do estado, locks de venda/itens/blocos/
checklists e lock de planejamento protegem reenvios e concorrência. O checklist
da programação anterior rejeita gravação após reprogramação. A descarga compara
estado da carga e composição e rejeita conflitos. A unicidade bloco/item evita
duplicar linhas dentro do mesmo checklist. Reprogramar/carregar/conferir entrega
não chama serviços de movimentação de estoque, recebimento ou nova cobrança;
mantém a venda e o financeiro originais. Isso protege os registros do sistema,
sem constituir garantia de que uma mercadoria não será fisicamente entregue
duas vezes fora do processo.

Validação desta auditoria: 23 testes aprovados em PostgreSQL descartável,
incluindo dois cenários temporários na mesma verificação que reproduziram a
seleção de tentativa já programada e o aviso ainda suprimido após nova falha
na data atual. A aprovação desses cenários comprova o comportamento observado,
não sua adequação operacional. Incluídos concorrência, reenvio, preservação de
estoque/financeiro, cadeia de reprogramações, carga/descarga e navegador do editor
atual com retorno à fila. Cluster encerrado. A remoção do link preservou
integralmente o JavaScript da página e o arquivo do aviso compacto de Vendas.
Servidor original recarregado e saúde HTTP 200 em 127.0.0.1:8000.

## Aperfeiçoamento autorizado do ciclo — 11/12/2026

Esta seção substitui as lacunas de funcionamento listadas na auditoria acima.
Reutiliza os eventos `gestao_pendencia_entrega`, os checklists e os vínculos
`is_pendencia/origem_pendencia`. Não acrescenta campos, tabelas ou migrations.

- **Próxima rota correspondente:** registra a escolha no histórico do bloco,
  sem data obrigatória, sem criar rota ou novo checklist. A fila identifica
  “Aguardando inclusão na rota”. Ao montar uma rota, o operador pesquisa e
  seleciona as reentregas no mecanismo já existente. Só a confirmação do
  planejamento cria o novo bloco/checklist com os produtos faltantes.
- **Data específica:** preserva a criação/vinculação da tentativa datada pelo
  serviço existente. Não altera a nota nem cria nova cobrança ou saída de estoque.
- **Nova falha:** uma reentrega com conferência de entrega salva e produtos
  desmarcados exige decisão imediatamente, mesmo em data hoje/futura. No Modo
  Rua, a projeção do servidor muda após a descarga confirmada. Uma nova decisão
  pela próxima rota retira a nota do aviso, mantendo-a na lista de programadas.
- **Sugestões:** tentativas vinculadas não são sugeridas novamente, mesmo depois
  de vencidas ou frustradas; é necessária nova decisão de programação. O serviço
  de planejamento revalida essa condição sob os bloqueios existentes, rejeitando
  também seleção antiga e concorrente. A troca de uma tentativa ainda não
  executada exige confirmação explícita no próprio formulário de programação.
- **Pesquisa:** inclui identificação e primeira linha do nome/observação da
  rota original de toda a cadeia, além dos dados do cliente. Não infere equivalência
  geográfica. As reentregas aguardando inclusão recebem identificação no conjunto
  filtrado da montagem; o operador mantém a decisão de incluí-las.
- **Checklist:** usa “Reentrega pendente · Nota #...” e conserva apenas as linhas
  selecionadas faltantes, sem fracionar quantidades dentro de um produto.
- **Editor atual:** destaca todos os IDs pendentes da nota e lista seus produtos.
  O contexto assinado também inclui as versões das demais ocorrências, revalidadas
  na mesma transação da correção. Tokens anteriores continuam compatíveis.

A programação para a próxima rota não pode ser confirmada por um checklist da
tentativa antiga, online ou em descarga: o serviço compartilhado recusa a operação.
As cargas novas excluem os blocos aguardando rota e passam a incluir a tentativa
vigente após vinculação. Recibos antigos mantêm seu hash quando não possuem os
novos campos de programação. Histórico anterior não é regravado.

O layout e o código do aviso compacto no cabeçalho de Vendas foram preservados;
somente a lista de IDs do destaque de edição e o texto desse contexto mudaram
na tela de Vendas. A consulta do aviso continua adiada. A projeção de escolhas
faz uma consulta agrupada para as notas candidatas, sem consulta por produto;
a identificação de ancestrais usa lotes por nível da cadeia. Na preparação do
Modo Rua e dos cards, a mesma projeção reutiliza os eventos já carregados.

Validação local: bateria principal com 86 verificações aprovadas, mais nove
verificações adicionais de descarga frustrada, conflito de carga antiga, quatro
cenários originais de checklist offline, navegador com dois produtos, consultas
agrupadas e versão do segundo produto. Um teste adicional repetiu o ciclo de
inclusão idempotente. A condição de espera do teste novo foi corrigida para
observar as linhas efetivamente carregadas no editor: o editor online não depende
da inicialização do adaptador local de rascunhos.

No PostgreSQL descartável, a listagem com uma e dezesseis notas fez sete consultas
em ambos os casos (19,30 ms e 15,08 ms, respectivamente, uma amostra por volume).
Isso verifica ausência de consultas por nota nesse cenário; não é comparação
antes/depois, ganho comprovado ou medição do Neon. Os testes existentes de cards
e preparação de entregas do Modo Rua mantiveram duas e seis consultas,
respectivamente. O utilitário de parada do primeiro cluster excedeu seu prazo;
a conferência posterior confirmou ausência de `postmaster.pid` e `pg_ctl status`
informou que não havia servidor em execução. Os demais clusters foram encerrados
normalmente. Nenhum teste usou dados comerciais reais, incluindo a nota #1526.
Sem migration, commit, push ou deploy.

## Entrega parcial por quantidade — implementação local de 11/12/2026

O checklist existente ganhou um controle discreto `+/−` somente na conferência
de entrega ao cliente. O carregamento continua independente, com sua marcação
original. O controle permite menos/mais e digitação, inicia na quantidade prevista
e conserva a última escolha enquanto o operador edita. A linha parcial mostra
entregue/original e faltante em amarelo. Marcar o check significa quantidade
integral; essa escolha prevalece sobre um valor parcial antigo do controle.
Quantidade negativa, acima da nota, não finita ou com mais de três casas é
rejeitada. Frações usam as regras de unidade e conversão já utilizadas nas vendas,
incluindo KG/MIL, embalagens e conversão cadastrada. Não há troca automática da
unidade da nota no checklist.

### Persistência e resolução

Não foi necessária migration: o evento existente de conferência recebe o mapa
das quantidades original, entregue e faltante, com produto, unidade, bloco e
responsável autenticado. O checklist mantém a marcação booleana integral.
Eventos antigos sem quantidade permanecem sem informação quantitativa; uma
leitura não presume zero nem entrega física. Nenhum evento antigo é regravado.

A entrega parcial cria uma obrigação de correção documental. Não entra nas
sugestões de reentrega e não aceita “Já foi entregue” ou programação pelo card.
A quantidade restante poderá ser solicitada em novo pedido. A nota não é alterada
ao salvar o checklist. O editor atual recebe todos os produtos pendentes, mostra
as quantidades entregues e a retirar, e usa o serviço transacional de vendas.
Para encerrar automaticamente uma parcial, o produto e a unidade são mantidos e
a quantidade passa à efetivamente entregue. Essa correção gera evento documental
na mesma transação; falha de gravação reverte alteração e evento juntos. Não
marca artificialmente o checklist anterior como entrega integral da quantidade
original. O histórico de resolvidas distingue essa correção do encerramento
administrativo excepcional.

Em notas mistas, corrige-se primeiro a parcial; os produtos totalmente não
entregues continuam abertos e podem ser corrigidos ou reprogramados pelo fluxo
existente. O checklist novo não inclui a linha parcial já corrigida. Verificar
depois mantém a pendência; encerramento administrativo exige justificativa.
Confirmar entrega integral pelo card usa confirmação simples e data padrão do
dia, com autoria e horário registrados pelo servidor. Reentrega mantém motivo
obrigatório e observação complementar opcional, inclusive “Outro motivo”.

### Checklist do cliente e Modo Rua

O documento do cliente relaciona os produtos parcialmente entregues uma vez e
explica a correção da nota e a possibilidade de novo pedido. Produtos totalmente
não entregues não recebem promessa de abatimento. Sem parciais, o rodapé
explicativo fica oculto. Depois da correção, o documento informa que a nota já
foi corrigida. Nenhum WhatsApp ou Pix é enviado automaticamente.

A carga do Modo Rua inclui o novo recurso estático e as quantidades conferidas.
O armazenamento local persiste original, entregue e faltante; reabrir a página
sem rede restaura a escolha. A descarga usa o mesmo serviço do checklist e o
recibo idempotente existente, com versão/composição, dependências, usuário e
origem Modo Rua. Cargas antigas continuam aceitas no formato anterior; é
necessário preparar nova carga para obter os novos controles. Nenhuma carga
anterior é sobrescrita automaticamente.

O salvamento online do bloco aguarda a resposta efetiva do servidor, bloqueia
envios simultâneos e conserva marcações/quantidades em falha de comunicação ou
validação. Referências do produto, unidade, quantidade e instante do checklist
impedem uma tela antiga de sobrescrever uma conferência mais nova. Os itens são
relidos sob os bloqueios de venda, itens, bloco e checklist, na ordem existente.

### Limitação financeira identificada antes de mudar regras

`_contexto_venda_quitada` considera também qualquer recebimento ativo parcial.
O editor atual bloqueia a alteração comum de nota a prazo nessa condição. O
ajuste especializado de venda quitada registra o item inteiro e pode gerar
crédito, mas preserva a nota, os recebimentos e o estoque; não implementa a
redução parcial de quantidade solicitada. Sua única resolução financeira
implementada nesse fluxo é crédito do cliente, não devolução financeira.

| Cenário de nota a prazo | Resultado preservado nesta etapa |
| --- | --- |
| Sem pagamento | Correção pelo editor atual, devolução da diferença ao estoque e sincronização da conta a receber existentes |
| Parcialmente paga | Bloqueio preservado; pagamentos e pendência permanecem |
| Integralmente paga | Bloqueio preservado; sem geração automática de crédito |
| Pago acima do novo total | Bloqueio preservado; nenhum pagamento é apagado ou convertido automaticamente |

Crédito já possui saldo e utilização no recebimento de contas do cliente. A
edição à vista possui ajuste financeiro próprio, com origem da diferença e
validações de saldo; esse mecanismo também não foi alterado. Não foi criado um
fluxo financeiro paralelo. A adaptação da redução parcial de notas a prazo com
recebimentos depende de avaliação do usuário antes de modificar essas regras,
conforme a restrição expressa no pedido. Logo, a entrega parcial e sua pendência
podem ser registradas nesses casos, mas a correção financeira completa ainda
não está implementada para eles. Não apresentar a funcionalidade como concluída
integralmente para notas com recebimentos.

### Revisão do legado, desempenho e segurança

Não foram reintroduzidos editores antigos ou seus templates. Permanecem as URLs
de compatibilidade que redirecionam GET ao editor atual e recusam o POST antigo,
além das dependências financeiras de crédito, ajuste quitado e reversão descritas
na auditoria anterior. Não foram excluídos componentes compartilhados, tabelas,
campos ou migrations. `quantidade_venda.previa/confirmar` continuam com a cobertura
de compatibilidade existente, sem nova entrada de interface.

A projeção de quantidades e a programação compartilham a mesma leitura agrupada
de eventos das notas candidatas. A primeira verificação identificou uma leitura
repetida, que foi eliminada. Na verificação final de uma/dezesseis notas, a fila
manteve sete consultas em ambos os volumes, como na etapa anterior. Amostras
finais: 21,28/15,57 ms; anteriores: 19,30/15,08 ms, com a mesma fixture e método
em clusters locais descartáveis. São amostras isoladas, sem ganho de tempo
comprovado e sem representar latência do Neon. Os cards e o preparo de entregas
do Modo Rua reutilizam os eventos carregados. Dados de produtos já carregados
também são reutilizados, sem consulta por linha para calcular os passos.

### Validação final

- Gate habitual: 106/106 aprovados em PostgreSQL descartável (89,464 s), sem
  migrations e com cluster encerrado. Não é aprovação de publicação.
- Onze testes novos de quantidades/correção aprovados: integral, zero, parcial,
  peso, fração de embalagem, limites, legado desconhecido, conflitos, rollback,
  pagamentos e nota mista. O teste de pagamentos abrange recebimento parcial,
  total e valor acima do total corrigido, comprovando o bloqueio preservado.
- Navegador online em 1366/390/320 px: controle, destaque, confirmação, erro de
  comunicação com dados preservados, nova tentativa e rodapé. Capturas locais em
  `artifacts/entrega-parcial-20261211/`.
- Navegador sem rede: quantidade parcial persistente, reabertura, carga imutável
  e descarga idempotente; reconferidos os quatro cenários originais de checklist
  do Modo Rua. Dois cenários cujo log foi interrompido pela queda de conexão
  foram repetidos e aprovados após a retomada.
- Regressão dirigida de gestão, editor e regularizações: cinquenta verificações,
  com quarenta e oito aprovadas inicialmente. As duas falhas localizaram uma
  cópia da lista compartilhada que omitia um item virtual no preparo offline;
  corrigida a referência da lista, os cenários afetados passaram. Nenhuma
  proteção ou asserção comercial foi removida para contornar as falhas.
- Nove verificações do legado aposentado passaram: redirecionamento, POST
  recusado, permissões, CSRF, histórico, dependências e editor atual.

Os testes de navegador foram ajustados para respeitar a confirmação de reabertura
e a limpeza da query string já existentes na tela. Não foi necessário mudar esses
comportamentos do sistema. Nenhum teste executou operações comerciais reais.

Nenhum teste altera a nota real #1526 ou outros registros comerciais reais.
Layout aprovado das pendências e aviso compacto de Vendas foram preservados.
Sem migration, commit, push ou publicação no Render.

## Links internos do checklist — correção local de 11/12/2026

Identificada reutilização da URL pública de compartilhamento no link clicável
dos detalhes da entrega. Com `CHECKLIST_BASE_URL` apontando para o Render, esse
clique saía da instalação local. O acesso de referência relatado foi a venda
#1715/rota #222; nenhum registro real foi consultado, alterado ou recriado.

`montar_checklist_url(..., interno=True)` mantém o path protegido e usa a origem
da requisição validada pelo Django, incluindo protocolo e porta. O link clicável
nos detalhes usa essa URL. O comportamento padrão do helper continua sendo o
compartilhamento público já existente. Copiar, QR Code e WhatsApp continuam
utilizando a URL pública serializada da página; o WhatsApp não lê mais o href
do link de navegação. O botão de cópia foi identificado como compartilhamento.

Revisados os links de abrir checklist na nota e em Entregas do Dia, abrir nota e
voltar no checklist: usam URLs relativas e permanecem na origem atual. A consulta
do cliente mantém o endereço público apenas nos mecanismos de compartilhamento.
No Modo Rua, o template de detalhes mantém o fallback para os paths relativos
da carga, sem forçar o endereço público.

Mantidos `proteger_path`, escopo, assinatura, prazo e permissões de acesso
operacional. Não foram alterados hosts permitidos, configuração do proxy,
`CHECKLIST_BASE_URL`, autenticação, estoque, financeiro, quantidades ou rotas.
As verificações usam notas/rotas fictícias em PostgreSQL descartável; simulam
127.0.0.1:8000 e HTTPS de Render com domínio público distinto para comprovar que
o endereço configurado não substitui a origem da navegação interna. A auditoria
habitual de visualização da nota é preservada e conferida nos testes.


## Preparacao consolidada autorizada em 11/12/2026

O usuario autorizou commit e push do pacote aprovado na branch habitual
`preparacao/publicacao-marco-zero`, preservando as configuracoes de deploy
anteriormente confirmadas (Auto-Deploy On Commit, build `bash build.sh`,
Gunicorn habitual e pre-deploy vazio). A confirmacao do mesmo SHA Live no Render
permanece a cargo do usuario; push nao equivale a confirmacao de Live.

A base conferida nas duas pastas e no GitHub e
`b8b4a51a96d907543cbb6a9e98673076cca312c0`. A selecao inclui somente as
melhorias aprovadas, sua documentacao e os testes. Backups, bancos, credenciais,
logs e documentos locais de outras tarefas permanecem fora da publicacao.

Foi autorizado registrar no gate as sete retiradas revisadas de templates,
com hash da base publicada e justificativa. Dependencias literais ativas,
reaparecimento, exclusoes nao revisadas e candidato sem commit continuam
bloqueados. Treze testes especificos verificam essa barreira; os nove testes
anteriores e a composicao habitual do gate de 106 testes foram preservados.

Nenhuma migration nova ou alteracao de modelos compoe este pacote. O plano do
banco operacional foi consultado em transacao exclusivamente de leitura e
retornou vazio. Nenhuma regularizacao ou operacao comercial real foi executada.
O teste historico de compatibilidade de migrations foi executado separadamente,
com migrations reais apenas em um cluster novo, descartavel e protegido.

Permanece a limitacao financeira documentada: a correcao parcial de notas a
prazo com recebimentos continua bloqueada pelas protecoes existentes. Nao ha
conversao automatica de pagamentos em credito nem alteracao dessa regra.

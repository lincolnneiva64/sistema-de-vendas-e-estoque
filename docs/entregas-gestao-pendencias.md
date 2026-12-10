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

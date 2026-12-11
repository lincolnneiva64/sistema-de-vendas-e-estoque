# Revisão de preços pela consulta de compras

Implementação local sobre `ba3487eaf5b8d0d4748ece8f03eea5524ca4e2ba`.
O aviso âmbar, com ícone e quantidade de produtos pendentes, aparece na tabela
desktop e no card mobile. O botão abre o modal já existente sobre a própria
consulta. Não navega, não modifica a URL e preserva os filtros e campos.

O endpoint existente aceita `compra_id` opcional; valores inválidos são recusados
sem retornar a fila geral. Sem esse parâmetro, mantém a fila do módulo Vendas.
O mesmo endpoint de gravação conserva permissões, CSRF, assinaturas, versões,
consentimento seletivo, validação dos preços e bloqueio de custo desatualizado.
Nenhuma regra de estoque, financeiro ou finalização de compra foi modificada.

Cada resposta de gravação confirmada informa a quantidade restante da compra.
O aviso e o botão só desaparecem quando ela chega a zero. Uma revisão de grupo
pode concluir vários produtos comprados, sem concluir a revisão de outra compra.
“Manter preços atuais” permanece uma decisão explícita, sujeita às validações.
Custos substituídos por alterações posteriores são destacados, com reajuste
bloqueado pelo mesmo critério já verificado no backend. Preços atuais válidos
podem ser conscientemente mantidos mediante uma prévia atual.

Falha ou resposta perdida conserva o aviso e o marcador de resultado incerto;
não reenvia a decisão automaticamente. O usuário consulta o estado no servidor.
Marcadores de outras compras ficam intactos durante a revisão filtrada.

O contador da listagem usa agregação na consulta existente, sem consultar cada
compra. A resposta da gravação reúne os contadores em uma agregação. Os testes
isolados mediram sete consultas SQL tanto com duas quanto com vinte compras;
isso não representa medição de latência operacional do Neon.

Validação consolidada: 44 testes direcionados em PostgreSQL descartável, incluindo Chrome
nas larguras 1366, 390 e 320 px, escopo por compra, fila geral, grupos, custos
posteriores, permissões, CSRF, assinaturas, concorrência, rollback, erro,
resposta perdida, manutenção de preço e retorno com filtros preservados.
Um teste antigo passou a consultar o fragmento existente dos painéis de Vendas,
que já eram carregados separadamente na versão publicada.

Na investigação inicial, as compras reais 343 e 344 foram verificadas somente
em transação READ ONLY: estavam finalizadas e com três revisões pendentes cada.
Nenhum teste concluiu revisões reais ou alterou estoque e financeiro.
Não há novas migrations ou alterações nas configurações do servidor nesta entrega.

Refinamento posterior: a revisão aceita confirmar preços iguais aos atuais,
desde que os campos estejam marcados para atualização. Enter e Salvar e próximo
concluem a revisão; Manter preços atuais permanece disponível. A prévia assinada,
as verificações de custos, versões e valores continuam obrigatórias. Confirmar
valores iguais não propaga mudanças nem altera a versão dos preços vinculados.
Os fornecedores usam 18 px, negrito e azul-escuro no desktop e no celular.
Os testes adicionais usam exclusivamente produtos e banco descartáveis.

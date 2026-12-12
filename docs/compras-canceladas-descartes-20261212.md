# Compras canceladas e rascunhos descartados

Correção local sobre e9a248c. Sem commit, push, deploy ou migration operacional.

## Diagnóstico em leitura

Compra #349: cancelada em 12/12/2026 às 04h56 (Fortaleza), com motivo de
descarte pela lista #210; sem entrada de estoque, contas a pagar ou movimentos
financeiros vinculados. A lista #210 permanece enviada. Compra #350 finalizada,
ligada à lista #189, total R$ 2.329,35 e duas contas abertas de R$ 816,64 e
R$ 1.512,71. Nenhuma delas foi alterada durante a investigação ou os testes.

A consulta normal não excluía canceladas. O editor reutilizava a mensagem de
compra finalizada ao recusar uma cancelada. O descarte ignorava canceladas na
busca, mas o detalhe, a geração e a anotação desktop continuavam considerando
a mesma compra como vínculo operacional: isso causava as mensagens contraditórias.

## Correções

- Consulta normal exclui tanto o indicador `cancelada` quanto o status cancelado.
  O botão Histórico de canceladas reutiliza a mesma consulta, com filtros e
  modo explicitamente histórico. Itens, valores e documentos permanecem acessíveis.
- Detalhes e histórico retiram os controles de edição/exclusão das canceladas.
  GET e POST de edição, correções antigas, pré-revisão, finalização e exclusão
  também possuem proteção no servidor. Não há exclusão física de canceladas.
- A identificação diferencia descarte registrado de rascunho, cancelamento
  com evidência de finalização e cancelamento legado sem evidência suficiente
  para atribuir uma das duas origens. Ausência de entrada não prova descarte.
- Listas consideram somente compras ativas como vínculo operacional. A origem
  histórica continua consultável, inclusive por marcadores legados. A pesquisa
  não confunde prefixos de números nem sobrepõe um vínculo direto por texto.
- Geração e descarte serializam pela lista. Só um rascunho sem efeitos de
  estoque/financeiro pode ser descartado. Ao gerar uma nova tentativa, o vínculo
  único existente passa da descartada para a nova compra na mesma transação;
  a antiga conserva ID, itens, motivo, data e marcador da lista na observação.
  Isso mantém a edição e o plano financeiro atuais, sem nova estrutura ou migration.
  Não se executou essa transferência na compra real #349.
- Se a cancelada vinculada tiver evidência de estoque ou registros financeiros,
  não se reutiliza seu vínculo: uma nova compra deve partir de outra lista.
- Canceladas são excluídas da revisão posterior de preços e da seleção operacional
  de contas a pagar/baixas individuais e agrupadas. A finalização e criação de
  contas recusam canceladas antes de qualquer efeito. Histórico financeiro não
  é apagado; as regras existentes para pagamentos e correções permanecem.
- A fila de rascunhos já filtrava canceladas; os critérios existentes de custos
  posteriores também já excluíam canceladas. Não houve ajuste de estoque,
  preços, boletos ou saldos reais para contornar estados históricos.

## Validação e limites

Testes usam PostgreSQL novo e descartável, com verificação da identidade do
cluster e bloqueio de conexões fora dele. A consulta real utilizou transação
READ ONLY. Nenhuma nova migration é necessária: somente propriedades calculadas,
filtros, proteções, templates e testes foram alterados.

As exclusões e contadores permanecem nas consultas existentes; não há consulta
por compra acrescentada à listagem. As buscas financeiras usam subconsulta SQL,
sem uma ida adicional ao banco por conta. A geração passa a bloquear a lista e
verificar efeitos anteriores; esse custo adicional protege a integridade e a
duplicidade. Não foi realizada medição de latência operacional no Neon.

O teste antigo que exigia que uma cancelada bloqueasse a lista foi atualizado
para a nova regra: origem histórica preservada e lista liberada operacionalmente.
Os demais testes antigos não foram alterados para esconder falhas.

Resultados finais:

- Gate habitual: 106/106 aprovados, em 86,835 s, cluster encerrado.
- Compras/financeiro/origem/navegação: 60/61 aprovados, em 40,883 s.
  Todos os 12 testes novos de canceladas passaram. A falha restante,
  `test_cancelled_shortcut_and_tab_survive_edit_return`, também foi reproduzida
  na cópia temporária de e9a248c: espera um atalho de listas que não está no HTML
  publicado. Não se alterou essa interface fora do escopo.
- Nas verificações adicionais do incidente #349, dois testes de navegador
  selecionam o primeiro `dialog` (o de sincronização offline), e um teste de
  validação exige Fanta Uva quando a validação do grupo apresenta Fanta Laranja.
  As mesmas falhas foram reproduzidas no commit publicado, em bancos descartáveis;
  não foram corrigidas nesta tarefa. Os testes de conciliação de boletos passaram.
- Navegação da consulta existente verificada no Chrome em 1366, 390 e 320 px.
  A nova consulta histórica e os bloqueios foram verificados pelo cliente Django;
  não se executou uma operação real para validar os botões.
- `git diff --check` passou. Servidor original reiniciado (usava `--noreload`)
  e conectividade local confirmada com HTTP 200 em 127.0.0.1:8000.

Evidências temporárias finais: cluster específico
`inventario-disposable-pg-d3j12lm1` e gate
`inventario-confiabilidade-pg-ett9ucue`, sob a pasta temporária do usuário.
As cópias de e9a248c e seus clusters foram usados apenas como baseline de testes;
nenhum arquivo do ambiente principal foi substituído pela versão antiga.

# Locações: disponibilidade e regularização — 12/12/2026

Base publicada e preservada: `523005dd6b9d0e3f999bf79647011176ef60238c`.
Implementação exclusivamente local, sem commit, push ou deploy.

## Regularização real expressamente autorizada

O administrador confirmou integralmente disponíveis os materiais de #95
(5 mesas/20 cadeiras) e #134 (13 mesas/52 cadeiras). Foram regularizadas
somente essas duas locações, às 11h43 de 12/12/2026, pelo método existente
`Locacao.registrar_devolucao`, em transação única.

Os itens receberam as quantidades boas confirmadas e as locações passaram a
`devolvida`. Cada operação gerou o evento atual de devolução, com autorização,
quantidades e indicação de que o horário histórico não foi informado. As
tarefas e os eventos administrativos anteriores ficaram integralmente intactos.

Antes/depois foram conferidos pagamentos, total, saldo, situação financeira,
movimentos financeiros e patrimoniais e configuração. Nenhum deles foi alterado.
Snapshot privado anterior em `artifacts/locacoes-regularizacao-autorizada-20261212/`.
Esse diretório não deve integrar publicação.

Conferência posterior em transação READ ONLY: patrimônio 75 mesas/303 cadeiras;
depósito calculado 40 mesas/163 cadeiras; para entrega 12/12 às 12h e devolução
13/12 sem horário, disponíveis **32 mesas e 131 cadeiras**. Validar 30 jogos
retornou disponível. Nenhuma locação de Ariele foi gravada.

## Correção definitiva

- O painel separa material fisicamente no depósito, disponibilidade durante o
  período contratado, retornos futuros até a entrega e bloqueios não regularizados.
- O mesmo cálculo existente de pico de ocupação por intervalo alimenta o painel
  e a validação. Não soma retornos vencidos para criar disponibilidade aparente.
- Sem horário de devolução, continua valendo o fim do dia. Reservas posteriores,
  horários, avulsos e bloqueio de concorrência continuam considerados.
- Recolhimentos atrasados ou encerrados administrativamente com material ainda
  pendente aparecem na consulta e no formulário de reserva, com vínculo à
  conferência existente. O alerta não depende da antiguidade do registro.
- A regularização usa o checklist atual, autenticado e com as mesmas permissões,
  CSRF, baseline de histórico, validações e transação. Não autoriza links externos
  antigos a tratar tarefas encerradas. Quantidades parciais liberam somente o
  saldo conferido, mantendo o restante visível.
- O encerramento administrativo original não é reaberto nem substituído. A
  conferência posterior registra a confirmação atual no depósito, sem atribuir
  ao cliente presença ou transporte fictício e sem presumir horário histórico.
- O formulário continua recalculando ao modificar datas, horários e quantidades,
  rejeitando respostas atrasadas. Sem tabelas, campos ou migrations novos.

## Validação e limites

34 testes específicos aprovados em PostgreSQL descartável, incluindo 13 novos:
cenário Ariele, parcial, excesso/rollback, horário de retorno e fim do dia,
preservação administrativa/financeira/patrimonial, permissão e CSRF, confirmação
autenticada/reenvio, duas reservas simultâneas e Chrome em 1366/390 pixels.
O navegador alterou datas, horário e quantidade sem gravar a reserva.

A consulta usa oito comandos SQL tanto com uma quanto com dezesseis locações
bloqueadas, sem consultas por locação. Trata-se de medição isolada, não de um
ganho de tempo comprovado em produção.

Uma seleção ampliada inicial não foi integralmente aprovada: testes antigos de
gravação/pagamentos e resolução administrativa recebem 401/403 por suas fixtures
de autenticação/permissão. As mesmas falhas foram reproduzidas na pasta fixa,
no SHA publicado, em duas seleções (19 testes e dois testes de bloqueio). As
permissões não foram enfraquecidas e esses testes antigos não foram alterados.
Os quatro testes existentes do quadro foram atualizados para os novos rótulos
e para exigir que retornos atrasados fiquem como bloqueio, sem liberação fictícia.

Gate final: **106/106 aprovados**, 82,100 segundos. Bateria específica final:
**34/34 aprovados**, 9,077 segundos, ambos com encerramento normal dos clusters.
Login e conectividade locais responderam HTTP 200 na porta 8000. Todos os testes
usaram bancos descartáveis. A única
escrita operacional foi a regularização autorizada das locações #95 e #134.

## Refinamentos finais: saldo inicial e aviso de quantidade

Nova conferência READ ONLY manteve 75 mesas e 303 cadeiras, configuração de
11/08/2026, sem movimentações patrimoniais. Não foi encontrada referência
cadastral ou evento que explique a informação operacional de 70 jogos. A origem
ou uma contagem física precisa ser confirmada; nenhum ajuste de patrimônio foi
executado. 75 mesas/303 cadeiras equivalem a 75 jogos completos e três cadeiras
avulsas, conforme a composição existente de uma mesa e quatro cadeiras por jogo.

O saldo físico agora é renderizado no HTML inicial da nova reserva, antes do
JavaScript e sem depender de datas. O mesmo quadro é utilizado na inicialização
do navegador, evitando repetir a consulta de abertura quando não há itens.
Datas incompletas, invertidas ou horário inválido mantêm o saldo físico e exibem
disponibilidade do período desconhecida, em vez de apresentar zero fictício.
Zero continua sendo exibido quando o depósito realmente não possui o material.

O aviso abaixo do campo Jogos aparece sincronicamente ao exceder o limite do
período já consultado, inclusive considerando avulsos. Alterar datas/horários
invalida o limite anterior até a nova resposta; o mecanismo existente continua
descartando respostas atrasadas. A validação transacional do servidor permanece.

Rodada específica: **38/38**, 10,988 segundos, incluindo abertura sem JavaScript,
datas ausentes/inválidas, estoque zero legítimo, aviso antes da consulta seguinte,
limite exato, avulsos e navegador desktop/celular. As regularizações #95/#134,
pagamentos, financeiro, patrimônio e as demais melhorias permanecem preservados.
Gate após esses refinamentos: **106/106 aprovados**, 79,905 segundos, com
encerramento normal do banco descartável. Sistema local confirmado por HTTP 200.

## Acabamento visual do painel

Incluídas no início as linhas Patrimônio total cadastrado (azul-escuro) e Material
atualmente alugado (laranja). Saldo físico mantém verde e disponibilidade do
período mantém azul. Os valores reutilizam `configuracao`, `rua_total` e a
composição de jogos já calculados, sem novas consultas ou regras de reserva.
Renderização inicial e atualização automática mostram as duas novas linhas.

Validação: **38/38 testes**, 10,912 segundos, com números, ordem, cores computadas
e ausência de rolagem horizontal em 1366, 390 e 320 pixels. Nenhum dado real foi
alterado nesta etapa visual; sem migrations, commit, push ou deploy.

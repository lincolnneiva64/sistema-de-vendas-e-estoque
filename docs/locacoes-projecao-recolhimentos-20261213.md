# Disponibilidade comercial de locações - 13/12/2026

Base: `c5b7d0efe842cfa9e889b3cbcb6692456e1b3ad3`.
Somente desenvolvimento local. Sem commit, push, deploy ou alteração de dados reais.
O complemento prioritário e a resposta expressa do administrador prevalecem:
atrasos são apenas alertas na projeção comercial; não criar novas travas
nas saídas, entregas, recolhimentos ou checklists.

## Causa comprovada

Leitura real em transação PostgreSQL READ ONLY, reproduzindo 13/12 às 05h02:

- #138: 20 jogos, recolhimento previsto em 13/12 às 10h.
- #139, #140, #141: 47 jogos, recolhimento em 13/12 sem horário.
- #137: 8 jogos reservados para entrega em 13/12 às 08h30.
- Patrimônio: 75 mesas/303 cadeiras. Material alugado: 67 mesas/268 cadeiras.
- Físico: 8 mesas/35 cadeiras. Saldo imediato após reservas do dia: 0 mesas/3 cadeiras.

O zero imediato estava aritmeticamente correto, mas não representava a projeção
comercial. A regra anterior mantinha os 47 jogos sem horário ocupados até o fim
do dia. Também prolongava indefinidamente a ocupação quando o recolhimento
vencia sem confirmação. Isso podia impedir o cadastro antecipado de reservas.

## Regras revistas conforme o complemento

1. A projeção reutiliza o material na data programada de recolhimento. Horários
   explícitos continuam respeitados. Sem horário, a data de devolução funciona
   como fronteira do planejamento diário quando distinta da data de entrega;
   não é gravado horário fictício. Locações que começam e terminam no
   mesmo dia mantêm o fim do dia quando não houver horário.
2. Cadastro e edição continuam usando o mesmo cálculo central por pico de
   ocupação em todo o intervalo. Reservas concorrentes são serializadas pela
   proteção já existente. Não se somam recolhimentos ao patrimônio.
3. Atrasos e tarefas encerradas administrativamente continuam visíveis para
   conferência, sem prolongar a ocupação comercial por falta de confirmação.
   Canceladas não consomem capacidade. Reservas futuras não descontam períodos
   anteriores compatíveis.
4. Nenhuma reserva depende de confirmação prévia de recolhimento. É permitido
   recolher e entregar diretamente entre clientes, sem passar pelo depósito.
   A trava de saída introduzida antes do complemento foi integralmente retirada.
5. Comparação de AST confirmou que os serviços de saída, confirmação,
   recolhimento, checklists e edição estão idênticos à base publicada.
   Permanecem suas validações anteriores, sem novas exigências operacionais.
6. O saldo físico continua refletindo registros efetivos. A projeção não
   confirma entrega ou recolhimento e não altera automaticamente o histórico.
   Devoluções parciais e avarias continuam usando os mecanismos existentes.
7. O topo distingue físico e saldo imediato; abaixo de Jogos, a projeção e o
   restante após a reserva seguem as datas e horários informados. O aviso
   passou a dizer Recolhimentos a conferir, sem exigir confirmação para cadastrar.

## Comparativo do cenário real

Entrega em 13/12, devolução em 14/12, com a reserva existente de 8 jogos:

| Horário de entrega | Antes: mesas/cadeiras | Projeção revista: mesas/cadeiras |
| --- | --- | --- |
| 09h | 0 / 3 | 47 / 191 |
| 10h ou depois | 20 / 83 | 67 / 271 |

Depois das 10h, a projeção continua considerando o recolhimento programado,
mesmo sem confirmação; eventual atraso gera alerta. O estoque físico não é
alterado por essa estimativa. Cabe à equipe coordenar recolhimentos e repasses.

## Validação e rastreabilidade

As rodadas anteriores ao complemento foram preservadas como referência, não
como aprovação da versão revista. A execução geral anterior foi interrompida;
seu cluster descartável foi encerrado. A consulta de relatórios interrompida
após 319 segundos continua registrada como não aprovada.

Retomada em novo cluster protegido: 6.299 casos descobertos; 4.572 casos já
concluídos dos módulos sem alterações aproveitados; 1.727 casos retomados,
incluindo todos os casos próprios de Locações. O último caso da rodada
interrompida é reexecutado. Nenhuma asserção é ignorada para obter aprovação.
Essa retomada foi posteriormente interrompida pela determinação de escopo
estritamente limitado. Não retomar testes gerais sem nova solicitação; os
logs parciais não representam aprovação da suíte geral.

Versão revista conforme o complemento: **70/70 testes dirigidos aprovados**,
18,630 segundos, em cluster descartável encerrado. Inclui transferência direta
sem confirmação prévia, atrasos apenas informativos, períodos compatíveis,
concorrência de reservas, parcial/avaria, edição/cancelamento, navegador e
preservação das melhorias anteriores. Serviços operacionais comparados por AST
com a base publicada: idênticos.

Gate da versão revista: **106/106 aprovados**, 97,897 segundos. Integrações
financeiras que criam locações: 14 testes reexecutados, com 13 falhas de
autenticação reproduzidas também na base publicada; comparação dos
identificadores de falha sem diferenças. Nenhuma proteção foi desativada.

A base publicada, em execução isolada de Locações, já apresenta 151 falhas e
170 erros em 469 testes. Esse passivo não comprova falha em produção e permanece
separado das mudanças atuais. Logs privados: artifacts/locacoes-projecao-20261213/.

Não há migration nova ou necessária. Não foram alterados patrimônio real,
locações, pagamentos, preços, configurações ou demais módulos.

Implementação: locacoes/models.py, locacoes/views.py,
locacoes/templates/locacoes/nova.html e locacoes/templates/locacoes/includes/bloqueios_material.html.
Testes: locacoes/tests.py, tests_disponibilidade_periodo.py,
tests_quadro_disponibilidade.py, tests_reconciliacao_disponibilidade.py,
tests_total_contratado.py e o novo tests_projecao_recolhimentos.py.

## Complemento final de escopo limitado

Por determinação do usuário, os testes gerais foram interrompidos, preservando
o log `retomada-interrompida-escopo-limitado.log`; o cluster descartável foi
encerrado. A rodada geral não está aprovada e não ficou pendente em execução.
Não foram repetidos o gate nem as suítes amplas.

Adicionada a linha verde Disponibilidade prevista hoje, imediatamente abaixo
de Disponíveis agora. Usa `disponibilidade_periodo`, desde o último horário
de recolhimento previsto hoje até o início de amanhã, descontando compromissos
existentes pelo mesmo pico de ocupação comercial. Não inclui reservas que
começam amanhã e não soma retornos novamente ao patrimônio.

Leitura real READ ONLY: previsão de **67 jogos / 67 mesas / 271 cadeiras**;
validação comercial permite 30 ou 40 jogos para hoje às 12h. Nenhuma reserva
real criada. Teste isolado verifica cadastro pela própria tela para ambas as
quantidades, saldo após reserva, ausência de duplicidade, atualização da linha
e posição/cor/responsividade. Arquivo novo: `locacoes/tests_previsao_hoje.py`.
Nenhuma regra de confirmação, entrega, recolhimento ou checklist foi alterada.

Validação deste complemento: **5/5 testes aprovados**, 4,076 segundos, com
cadastro HTTP pela própria tela de 30 e 40 jogos em banco descartável e teste
de navegador da linha, cor, ordem, atualização e responsividade. O cluster foi
encerrado. Sistema local conferido com HTTP 200 na porta 8000.

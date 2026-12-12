# Conciliação automática dos boletos — validação local

Alteração restrita ao formulário existente de lançamento/edição de compras.
Correção da compra 349 e demais alterações não publicadas preservadas; snapshot
privado em `artifacts/compra-349-validacao-20261211/antes-conciliacao-boletos.zip`.
Não houve acesso nem alteração de compras, boletos ou cadastros reais nesta tarefa.

## Comportamento

- Total dos produtos continua sendo a soma normal dos itens.
- Em compras a prazo, Valor cobrado e Valor financeiro da nota são derivados
  da soma dos boletos. Os campos calculados não exigem digitação ou passagem
  por Tab/Enter.
- Diferença, no painel e no rodapé, corresponde a Valor cobrado menos Total
  dos produtos. Um valor diferente de zero não altera custos para compensá-lo.
- Digitar ou modificar uma parcela atualiza a soma imediatamente, sem
  reescrever as demais. Aumentar a quantidade conserva as linhas anteriores
  e acrescenta linhas vazias. Diminuir retira as últimas linhas da soma,
  conservando valores, vencimentos, observações e IDs das linhas restantes.
- Foram retirados os controles de redistribuição e saldo automático do último
  boleto, que conflitavam com a preservação dos valores informados.
- À vista, o painel de boletos permanece desabilitado e o Valor cobrado
  continua editável pelo mecanismo anterior.

| Total dos produtos | Boletos | Valor cobrado | Diferença |
| ---: | --- | ---: | ---: |
| 90,00 | 60,00 + 40,00 | 100,00 | +10,00 |
| 90,00 | 60,00 + 20,00 | 80,00 | −10,00 |
| 90,00 | 60,00 + 30,00 | 90,00 | 0,00 |

Todos os exemplos são de testes descartáveis, com valores em reais.
Os valores individuais permanecem como digitados no navegador, inclusive
separadores; a persistência continua obedecendo à precisão monetária existente.

## Integração e proteções

A soma usa centavos e aciona o evento financeiro já existente do formulário.
Não há requisição ao servidor a cada digitação nem nova consulta SQL.
Backend, serviços financeiros, estoque, modelos e migrations não foram
modificados. O servidor continua validando valores positivos, vencimentos,
soma do plano, permissões, transações, pagamentos existentes e duplicidade.
O cálculo automático não salva nada por conta própria: é necessário confirmar
o salvamento/finalização pelo fluxo existente.

Os trechos da correção do incidente 349 foram comparados com o snapshot e
permaneceram idênticos, inclusive a revisão de preços e os dois serviços
anteriormente ajustados. A investigação dos 18 testes antigos não foi retomada.

## Testes e limites

- Cinco testes novos de navegador passaram (18,996 s), em desktop e celular:
  diferenças positivas/negativas/zeradas, adicionar/retirar parcelas, separadores,
  preservação dos valores, rascunho direto e por lista, edição financeira de
  compra finalizada e comportamento à vista.
- Seleção de regressão: 35 verificações; 34 passaram, incluindo os seis testes
  do incidente 349 e fluxos de reabertura, falha de comunicação, revisão,
  preservação dos boletos e edição de compra finalizada.
- Uma verificação adicional de backend, sobre alterar simultaneamente itens
  e boletos, falhou também na pasta fixa com a base publicada `b199ba45`, sem
  estas alterações. Sua expectativa de mensagem `conciliação específica` não
  corresponde à resposta atual. Não foi alterado o teste nem o comportamento
  de backend nesta tarefa; a seleção de 35 não foi declarada integralmente
  aprovada. A reprodução foi limitada a esse caso, fora dos 18 testes antigos.
- Todos os testes utilizaram PostgreSQL descartável com conexões protegidas e
  encerramento confirmado, sem migrations. Evidências ficam em
  `artifacts/compra-conciliacao-boletos-20261211/`.

Sem commit, push, deploy, migration ou regularização comercial.

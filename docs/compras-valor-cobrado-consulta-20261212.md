# Valor financeiro das compras — validação local

## Compra #355: diagnóstico somente de leitura

Consulta em transação PostgreSQL explicitamente READ ONLY em 12/12/2026:

- Fornecedor Nestlé, compra de 12/12/2026, finalizada, a prazo, não cancelada.
- Total dos produtos: R$ 224,40.
- Total cobrado e valor da nota/boleto: R$ 224,36.
- Ajuste: −R$ 0,04.
- Boleto único: R$ 224,36, vencimento 30/12/2026.
- Conta a Pagar #176: valor original e saldo em aberto de R$ 224,36, situação aberta.

O financeiro estava correto. A consulta atribuía à coluna de valor a soma de
`ItemCompra.valor_total`, ignorando o valor financeiro já persistido.

## Correção

Nas compras a prazo, consulta desktop/celular e total cobrado no detalhe usam
o valor da nota do plano existente de boletos (direto ou na lista de origem).
Sem esse plano, usam o total persistido da compra, para compatibilidade.
A consulta à vista mantém sua regra anterior. Não foram alterados serviços
de gravação, custos, estoque, contas, parcelas ou tratamento de conciliação.

O detalhe mantém o total dos produtos separado e apresenta a diferença em
relação ao valor cobrado. Isso também cobre a edição financeira já existente,
que pode conservar o total comercial e guardar o valor cobrado no plano.
Os vínculos com listas são carregados com `select_related`, sem consulta por
compra para obter o valor. Não há novo serviço, tabela, migration ou cache.

## Testes e limites

Todos os testes foram executados em PostgreSQL descartável, com conexões
restritas ao cluster temporário. Nenhum registro comercial real foi alterado.

- Gate habitual: **106/106**, 86,384 s, encerramento normal.
- Seleção final: **29/29**, 7,594 s: 13 cenários novos de compras e 16 de
  preservação do marco/cancelamento de entregas. Cobrem o caso de R$ 224,40
  versus R$ 224,36, criação com boleto único e múltiplos, diferenças negativas,
  positivas e zeradas, edição direta e por lista, valores individuais,
  custos/estoque preservados, compra à vista e ausência de consulta adicional
  para obter o valor de um plano já carregado.
- Seleção ampliada: **46/47**. Passaram os cinco testes de navegador da
  conciliação automática em desktop/celular, os cenários de compras canceladas
  e as demais proteções financeiras selecionadas. Falhou o teste antigo
  `BoletosFinalizadaTests.test_alterar_itens_e_boletos_juntos_nao_ignora_boletos`,
  que espera a mensagem “conciliação específica”. Essa divergência já estava
  documentada em `compras-conciliacao-automatica-boletos.md`; não foi corrigida
  nem se declara a seleção ampliada integralmente aprovada.

Melhorias locais de pendências de entrega preservadas. Sem commit, push ou deploy.

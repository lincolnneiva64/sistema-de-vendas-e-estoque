# Compra 349 — auditoria e correção local de 11/12/2026

Escopo autorizado: leitura da compra real, reprodução em banco descartável,
correção local e testes. Sem autorização para alterar a compra real, publicar,
fazer commit ou aplicar migrations. Base do código: `b199ba45`.

## Estado encontrado em leitura

Auditoria por conexão com `default_transaction_read_only=on` e transação
`REPEATABLE READ READ ONLY`, conferida por `SHOW transaction_read_only`.
Nenhuma navegação de finalização nem comando de escrita foi usado na compra real.
Evidência privada: `artifacts/compra-349-auditoria-20261211.json`.

- Compra 349, lista 210, operador registrado: Roseli; data 11/12/2026.
- Rascunho, não cancelada, total dos nove itens R$ 2.329,38.
- Entrada de estoque não realizada; sem data de entrada ou saldo-base registrado
  nos itens; snapshots de alteração de preços vazios.
- Nenhuma conta a pagar, pagamento, movimentação financeira, lançamento em
  cartão ou edição de compra vinculada.
- Nenhum movimento observado com referência `Compra #349`, evento de estoque
  físico com documento 349 ou alteração de preços vinculados dessa compra.
- O estoque e os preços atuais não foram modificados pela auditoria.

| Produto | Quantidade | Custo cadastrado | Custo nesta compra | Valor do item |
| --- | ---: | ---: | ---: | ---: |
| Coca Cola Ls 12/1L | 8 CX | 52,75 | 52,75 | 422,00 |
| Coca Cola Lta 12/350Ml | 10 PCT | 38,71 | 42,87 | 428,70 |
| Coca Cola Zero Lta 12/350Ml | 6 PCT | 45,00 | 42,87 | 257,22 |
| Fanta Laranja 6/2L | 2 PCT | 51,05 | 51,05 | 102,10 |
| Fanta Laranja Lta 12/350Ml | 3 DZ | 35,68 | 35,68 | 107,04 |
| Fanta Uva 6/2L | 1 PCT | 51,05 | 50,76 | 50,76 |
| Fanta Uva Lata 12/350Ml | 4 DZ | 34,68 | 34,68 | 138,72 |
| Glacial 24/600Ml | 6 CX | 78,21 | 86,90 | 521,40 |
| Heineken Long Neck 4/6Un 330Ml | 8 PCT | 37,68 | 37,68 | 301,44 |

Valores em reais. A Glacial mantém preços cadastrados de 105,00/108,00;
106,00 informado no incidente não foi gravado no cadastro. A Fanta Uva mantém
63,00/65,00; os valores 6,00/54,00 também não foram gravados.
Fanta Laranja/Uva 6/2L pertencem ao grupo 6; as latas ao grupo 7.
Vínculos, versões e autoria anteriores continuam preservados.

Os dois boletos estão no plano da lista, e não como dívidas já lançadas:

| Parcela | Vencimento | Valor |
| --- | --- | ---: |
| 1 | 20/12/2026 | R$ 1.512,74 |
| 2 | 11/12/2026 | R$ 816,64 |

Soma exata de R$ 2.329,38. A lista conserva total anterior de R$ 2.329,67;
esse valor não substitui o plano financeiro informado. Nenhuma data, ordem
de boleto ou diferença foi regularizada automaticamente.

Há gravação legítima de rascunho/itens/plano antes da revisão. Não há evidência
de finalização parcialmente persistida dessa compra. Alterações cadastrais
anteriores, como a atualização da Coca lata anterior à criação da compra,
não foram atribuídas às tentativas de finalização sem evidência.

## Diagnóstico reproduzido

1. A seleção do texto no `focusin` era executada em um timer sem conferir se a
   pessoa já havia começado a digitar. No Chrome descartável, focar o campo,
   iniciar `10` e completar `6` após o timer resultava em `6`, em vez de `106`.
   A navegação da revisão também usava um helper com outro atraso de foco.
2. Os parsers JavaScript e Decimal aceitam `106`, `106,00`, `106.00` e
   `2.329,38` corretamente. Não foi necessário trocar separadores ou fatores
   de conversão. O truncamento foi reproduzido na seleção/digitação.
3. A confirmação seletiva recebia o preço já truncado e exibia a proposta
   para os vinculados. Não foi encontrada transformação de 63 em 6 pelo
   cálculo de propagação. Permanecem aprovação explícita, destinatários
   obrigatórios/opcionais, assinatura, versão e custos individuais.
4. O validador rejeitava o preço inválido com mensagem sem nome ou valor.
   A tela podia permanecer na última mercadoria revisada, por exemplo Glacial,
   embora o preço inválido pertencesse à Fanta. O teste reproduziu essa recusa.
5. Ao reabrir, os valores guardados eram restaurados depois do desenho inicial
   do primeiro produto. O desenho e o estado interno podiam divergir, e o
   próximo salvamento podia substituir a decisão anterior.

O estado do banco não conserva os eventos de teclado do navegador do operador.
A reprodução comprova o defeito compatível com a evidência; não permite afirmar
qual foi a sequência exata de teclas de cada tentativa real.

## Comparação de versões

`git blame` atribui a seleção atrasada ao commit `cb117ed1e`, de setembro,
e a restauração posterior ao desenho a `c2f6169e6`, de outubro. Ambos os
trechos estavam presentes em `b8b4a51a` e `b199ba45`.
A publicação de 10/12 aprimorou a revisão posterior pela Consulta de Compras;
não introduziu esses dois trechos da finalização. As melhorias de pendências
de entrega tampouco modificaram `compras_nova.html`.

## Correção

- A seleção atrasada só atua se o campo não foi editado desde o foco.
  A navegação da revisão seleciona imediatamente, e o foco inicial agendado
  não substitui um campo da revisão que já esteja em uso.
- Decisões anteriores são restauradas antes do desenho, no desktop e celular.
- Antes de avançar ou abrir a confirmação dos vinculados, um preço inválido
  aponta produto, tipo de preço, valor e custo; o campo recebe foco e sinalização
  acessível. Os demais produtos e os boletos permanecem na mesma tela.
- A conferência exibe processamento e bloqueia os controles até receber a
  resposta/cancelamento; Enter repetido não dispara outra conferência.
- O mesmo validador do servidor continua obrigatório. Sua mensagem identifica
  produto, preços e custo quando `Produto.clean()` recusa um preço principal.
  Nenhuma condição de aprovação foi removida ou flexibilizada.

Não houve troca do mecanismo de vinculação, transação, estoque físico,
financeiro ou idempotência, nem alteração do aviso de Vendas, pendências,
checklists ou Modo Rua. Não há novos modelos, campos, migrations ou consultas
SQL na abertura. A projeção assinada existente inclui a flag já existente de
igualdade legada para a conferência local respeitar a regra do servidor.

## Validação

O incidente é testado com nove produtos e custos equivalentes, compra fictícia,
total de R$ 2.329,38 e dois boletos, em PostgreSQL exclusivo com conexões externas
bloqueadas. O teste da seleção falhou antes da correção (`6` versus `106`) e
passou depois. O erro genérico foi reproduzido e o teste passou após identificar
a Fanta e o valor recusado. Finalização válida e reenvio comprovam uma entrada
por item e apenas dois boletos; nenhuma saída de caixa em compra a prazo.

Chrome desktop/celular verifica o erro no próprio produto, voltar, reabrir,
preservar os preços, cancelar a confirmação seletiva e confirmar por Enter.
Boletos e custos comerciais reais não foram usados como destino dos testes.
Resultados finais:

- Gate habitual: 106/106 aprovados (93,905 s), com cluster encerrado.
- Seis testes novos: 6/6 aprovados na versão final (16,711 s), com cluster
  encerrado; incluem os três testes de navegador.
- `pip check`, `manage.py check --fail-level=WARNING` nos settings isolados
  e `git diff --check` passaram.
- Bateria ampliada: 131 métodos, com falhas em 18 métodos distintos e um
  ignorado; o runner reporta 28 falhas de verificações/subcasos e dois erros.
  Não foi declarada aprovada. Os mesmos 18 métodos foram executados na base
  publicada `b199ba45`, sem esta correção, e reproduziram as mesmas 28 falhas
  e dois erros. Incluem fixtures antigos que recebem 403 pelos middlewares
  atuais, chamadas sem a decisão assinada e testes de interface com contratos
  antigos. Não foram removidos testes nem afrouxadas proteções para contorná-los.
  A adequação desses testes foi retomada na continuação descrita abaixo.
- Evidências privadas e lista dos 18 métodos ficam em
  `artifacts/compra-349-validacao-20261211/`.

Os limites de transação e os mecanismos de banco foram preservados. Na mesma
fixture descartável de nove itens, a finalização válida manteve 94 consultas
antes/depois (amostras de aproximadamente 0,09 s). Não é uma medida de latência
do Neon nem promessa de ganho de desempenho em produção.

Sem commit, push, deploy ou alteração de dados comerciais reais.

## Continuação — adequação dos testes legados

Após o pedido de continuidade, foram ajustados exclusivamente quatro arquivos
de testes; os três arquivos da correção operacional permaneceram intactos.

- `tests_compra_boletos.py`: a compra nova obtém sua própria prévia assinada
  pelo salvamento anterior à revisão; não reutiliza a assinatura da compra de
  preparação do teste. A finalização e o reenvio continuam exigindo três boletos
  e uma única entrada de estoque.
- `tests_compra_precos_desempenho.py`: o cenário usa um administrador fictício,
  coerente com a política atual das ações de finalização. Os comandos incluem
  a decisão assinada e as escolhas por produto/grupo, fora da janela medida.
  Os limites de consultas e as asserções de saldos foram preservados.
- `tests_compra_precos_bloqueios.py`: a chamada direta ao serviço passa a
  requisição autenticada com a decisão assinada. A interrupção `SystemExit`
  continua obrigando rollback integral; os testes de bloqueio e concorrência
  não foram desabilitados nem tiveram seus critérios de integridade reduzidos.
- `tests_precos_seletivos.py`: os cenários administrativos usam um administrador
  fictício, a revisão posterior informa sua prévia atual e sessão encerrada
  exige HTTP 401, conforme o middleware atual. Falta de consentimento continua
  recusada. Um teste adicional exige HTTP 403, preços preservados e nenhum
  evento de alteração quando o usuário tem somente permissão de preço, sem
  leitura de compras.

Nenhum middleware, serviço de negócio, permissão operacional, cadastro real,
modelo ou migration foi alterado nessa adequação. Os primeiros 18 casos
reexecutados passaram em 17; o restante confirmou a necessidade de distinguir
sessão encerrada (401) de permissão insuficiente (403). A expectativa foi
atualizada, mantendo obrigatória a ausência de gravações.

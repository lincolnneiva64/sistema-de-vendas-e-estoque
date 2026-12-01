# Otimização pontual autorizada — temporalidade — 01/12/2026

Continuação do diagnóstico em `validacao-suite-temporalidade-20261201.md`.
Implementadas exclusivamente as duas pendências autorizadas. Sem migrations,
commit, push ou deploy. Nenhuma operação no banco real ou no produto #1125.

## Alterações

- `inventario/contexto_ajustes.py`: IDs dos itens com proposta aplicada carregados
  em uma consulta, abrangendo todas as rodadas. O conjunto pertence à instância
  de contexto da operação. Não há cache global, persistente ou entre requisições.
- `inventario/ajustes.py`: `avaliar` usa o conjunto do lote, mantendo a consulta
  individual quando não há contexto. O contexto continua exigindo transação e
  locks na aplicação e não pode ser reutilizado após o encerramento da operação.
- `inventario/marco_fisico.py`: `referencias_estoque` informa também as rodadas
  aplicadas sem recibo compatível, usando as mesmas propostas já lidas e os
  mesmos recibos já validados. Mantida a API de retorno anterior; o conjunto
  opcional evita perder esse estado ao reutilizar os resultados.
- `inventario/views.py`: o modelo de leitura da carteira de produtos transporta
  os recibos e a indicação de ausência de recibo, já verificados nessa consulta.
- `inventario/ajustes.py`: `projetar_resultado` reutiliza esses objetos, evitando
  repetir buscas de propostas completas e JSON. Mantidas as duas consultas
  resumidas de aplicações legadas e confirmações. Se o chamador não forneceu
  recibos validados, o fallback realiza as buscas e a validação anteriores.

O reaproveitamento é restrito ao modelo de leitura. Confirmação, aprovação e
aplicação não aceitam esse modelo como autorização: reconstroem a evidência sob
os bloqueios existentes, validam assinatura/estado/cadeia temporal e documental,
e preservam rollback, idempotência e comparação entre prévia e ajuste aplicado.
Não foram alterados JSONs ou assinaturas históricos, cálculos, versões de regras,
templates, permissões ou a normalização/validação dos recibos.

## Antes/depois no mesmo cenário fictício

Medição feita pelo mesmo teste `inventario.tests_auditoria_consultas`, antes e
depois da alteração do serviço. Apenas parâmetros SQL são omitidos dos artefatos;
foram registrados SQL parametrizado e origem de cada consulta. O cenário cresce
de 2 para 30 e 100 produtos sem aplicações; ao final, dois produtos recebem
ajuste fictício para medir a projeção com aplicações. Sessão aquecida previamente.

| Consulta | Produtos | Antes | Depois |
| --- | ---: | ---: | ---: |
| Status do modal | 2 | 22 | 21 |
| Status do modal | 30 | 50 | 21 |
| Status do modal | 100 | 120 | 21 |
| Projeção sem aplicações | 2 | 3 | 2 |
| Projeção sem aplicações | 30 | 3 | 2 |
| Projeção sem aplicações | 100 | 3 | 2 |
| Projeção com dois aplicados | 100 | 5 | 2 |

O status deixa de fazer uma consulta por produto e usa uma só consulta em lote.
Na projeção, não há nova seleção de `evidencia` nem carregamento de propostas
completas quando os recibos já foram carregados/validados pelo modelo de leitura.
O teste original de duas consultas e ausência de JSON passa sem alterar o limite.

Também foi medida a página de detalhe completa: **45 → 45**, **101 → 101** e
**241 → 241** consultas para 2/30/100 produtos neste fixture. Cada produto recebe
um acesso distinto no teste, e os contadores preexistentes em `views.detalhe`
fazem duas consultas por acesso. Essa parte não foi alterada: é um custo por
acesso da página, fora dos dois pontos autorizados. Não houve transferência de
consultas individuais da projeção para a montagem das linhas; a consulta em lote
de itens aplicados acrescenta uma busca fixa ao contexto, enquanto a projeção
remove uma busca fixa sem aplicações. Os dois efeitos se compensam nesse GET.

Evidências privadas em `diagnostics/auditoria-suite-consultas/`:
`consultas-antes.json`, `consultas-depois.json` e `hashes-comerciais.json`.
Não incluir esses artefatos em publicação.

## Testes

Runner exclusivamente descartável:
`venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql`.
Host, porta, usuário, banco e diretório são verificados pelo runner; nenhuma
migration é executada e o cluster é encerrado ao término.

**Suíte integral solicitada: 129 testes aprovados em 92,491 s**, sem falhas,
erros ou testes ignorados. Cluster `inventario-confiabilidade-pg-xgub5p92`.
Os limites de consulta originais foram preservados. Rótulos executados:

```text
inventario.tests_temporalidade
inventario.tests_marco_fisico
inventario.tests_matematica_tabela
inventario.tests_ajustes
inventario.tests_confirmacao_unica
inventario.tests_ajustes_modal
inventario.tests_desempenho_detalhe
inventario.tests_auditoria_consultas
```

Inclui duplo clique/resposta perdida com um único POST, concorrência,
reaplicação, prévia antiga, bloqueios temporais/documentais, lote misto,
confirmação individual, marco sem ajuste, rollback e permissões.
O erro HTTP 500 provocado pelo teste de rollback é intencional; o teste passou.

**Três testes adicionais aprovados em 0,814 s**:
`inventario.tests_otimizacao_temporalidade`, cluster
`inventario-confiabilidade-pg-mx5rd1kg`:

1. Marco zero aplicado em rodada anterior bloqueia o item inteiro, mesmo sem
   decisão de ajuste manual; mesmo comportamento individual e em lote.
2. Proposta aplicada sem recibo permanece bloqueada, tanto com contexto
   reaproveitado quanto pelo fallback que consulta e valida os recibos.
3. Recibo é validado uma vez e reutilizado na projeção; uma nova consulta lê o
   novo saldo e continua recusando assinatura incompatível. Não há cache entre
   consultas nem supressão da validação de integridade.

Parsing AST e `git diff --check` aprovados. Os 16 arquivos da Inteligência
Comercial por Cliente foram novamente conferidos por SHA-256: sem divergências.
Sistema local completo responde em `http://127.0.0.1:8000/inventario/`, com o
redirecionamento habitual para autenticação. Nenhuma página isolada foi criada.

Esta validação local não substitui o gate do candidato de publicação exigido
pelo AGENTS.md. Publicação continua aguardando aprovação e autorização próprias.

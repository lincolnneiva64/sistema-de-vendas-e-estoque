# Diagnóstico das sete falhas do Resumo de Vendas — 29/11/2026

## Conclusão

As sete falhas já existiam no código Live
`9dde17f8313ed9b279d8da7c330160df98063646`. Não foram introduzidas pela análise
por localidades. Nos sete cenários originais, a quantidade de consultas e o SQL
parametrizado capturado foram idênticos no Live e no candidato.

Após corrigir exclusivamente os testes desatualizados, a suíte integrada passou
com **87 testes**, incluindo uma nova proteção de carregamento sob demanda e
volume. Os sete testes corrigidos também passaram no código Live, sem as duas
melhorias novas. Nenhum código de produção, cálculo ou consulta foi alterado.

## Método de comparação

O SHA foi lido diretamente pelo Git. Seus módulos Python e templates foram
carregados em memória pelo harness de diagnóstico, sem checkout, nova branch,
worktree, servidor ou cópia demonstrativa. O código candidato permaneceu na
pasta fixa de publicação existente. Cada execução utilizou PostgreSQL descartável
com identidade e conexões protegidas, sem acesso ao Neon e com migrations
bloqueadas. Não foram criadas nem modificadas operações reais.

Primeira reprodução: sete falhas no Live e as mesmas sete no candidato, com
as mesmas expectativas antigas. Capturas por teste registraram os SQLs e as
funções de origem. Na segunda comparação, somente o módulo de testes corrigido
foi sobreposto em memória; todo código de produção e templates permaneceram
exatamente na versão Live. Resultado: sete aprovações.

## Causa de cada falha

Todos os testes estão em `estoque/tests_relatorios.py`, classe `ResumoVendasTests`.

| Teste | Erro original | Live / candidato | Causa comprovada e correção |
|---|---|---|---|
| `test_totais_ticket_consumo_canceladas_limites` | `4 != 3` consultas | 4 / 4 | A expectativa anterior ignorava a consulta agregada de CMV/cobertura dos itens, já publicada. São três consultas comerciais e uma de itens. Valores, cancelamentos e consumo continuam conferidos. |
| `test_paginacao_diaria_e_totais_globais` | `9 != 5` consultas | 9 / 9 | Além das cinco consultas de grupos, paginação, série e referência semanal, o intervalo atravessa setembro/2026: há agregado de CMV, leitura dos itens com referências de compra históricas, agregado dos outros meses e receita de setembro. Essas quatro consultas já existem no Live. Permanecem as verificações de LIMIT/OFFSET, 80 dias, totais e independência da página. |
| `test_menu_zero_queries_e_filtro_invalido_zero_queries` | três ocorrências de “Em preparação”, esperadas quatro | 0 / 0 consultas; três itens pendentes em ambos | Classes e produtos já ganhou acesso ativo na base Live. O teste passou a verificar os três itens ainda pendentes e também o título/link ativo de classes e produtos, sem rótulo de preparação. O menu e o filtro inválido continuam exigindo zero consultas. |
| `test_resposta_somente_select_sem_cache_e_tempos` | `8 != 3` consultas | 8 / 8 | O relatório publicado já inclui resumo com CMV (4), análise comercial (1), origens de vendas (2) e faturamento de locações (1). A data foi fixada em dia posterior ao recorte, tornando determinística a consulta de comparação. Foram preservadas as verificações de somente leitura, cache privado, Cookie e Server-Timing. |
| `test_percentuais_e_graficos_reusam_totais_e_excluem_consumo_canceladas` | `4 != 3` consultas | 4 / 4 | A consulta agregada de CMV já foi adicionada ao serviço publicado. Mantêm-se os percentuais, soma das participações, total, exclusões e apresentação dos gráficos. |
| `test_equivalente_somente_quando_solicitado_e_sem_alterar_cards` | `6 != 5` consultas | 6 / 6 | A referência mensal já usa cinco consultas comerciais/históricas e uma de CMV. São seis com ou sem opção equivalente; a comparação reutiliza os dados. Ao incluir dois meses e duas páginas são sete, pela série completa em lote. Os valores comparados e os cards continuam testados. |
| `test_equivalente_base_zero_e_intervalo_sem_prefixo_completo` | `6 != 5` consultas | 6 / 6 | Mesma consulta de CMV ausente no contrato antigo. Permanecem as verificações de percentual indefinido para base zero e aviso para recorte incompleto. |

O mínimo histórico observado do modo mensal faz parte das cinco consultas
comerciais/históricas e é usado para avaliar cobertura. A consulta do CMV não
pode ser removida apenas para atender a um limite antigo. As referências de
compras de setembro são subconsultas em uma leitura de itens; não são consultas
executadas individualmente por cliente ou produto.

## Proteções acrescentadas aos testes

- Contagem exata de consultas por tabela principal: vendas, itens e locações,
  além do total exato. Não foi usado um limite superior arbitrário.
- Rejeição de SQL idêntico repetido e comprovação de consulta de CMV/cobertura.
- Exigência de somente SELECT. O `DECLARE ... CURSOR WITHOUT HOLD FOR SELECT`
  que o Django registra no iterador histórico é reconhecido como leitura; não
  são aceitos comandos de gravação. A identificação do FROM principal usa
  `sqlparse`, já dependência do Django, para distinguir subconsultas de compras.
- Nova regressão `test_localidades_recolhidas_nao_consultam_por_cliente`:
  oito consultas antes e oito após incluir 120 cadastros exclusivamente na fixture
  isolada; o serviço de localidades não é chamado. O HTML permanece igual,
  normalizando somente as máscaras aleatórias de tokens CSRF, cuja presença é
  exigida. A proteção CSRF de produção não foi alterada.

Nenhum teste foi desativado, excluído ou ignorado. Os sete nomes originais foram
mantidos. Métodos e alterações preexistentes fora desses sete foram preservados
nas duas pastas; não houve substituição integral do arquivo entre versões.

## Resultado e pacote

- Suíte integrada na pasta de publicação: **87/87 aprovados**, em PostgreSQL isolado.
- Código Live com os sete contratos corrigidos: **7/7 aprovados**.
- Consultas originais Live versus candidato: **SQL idêntico**, sem acréscimos
  nos cenários examinados. O carregamento recolhido continua sem consultar
  localidades. Não foi necessária otimização ou alteração financeira.
- Os 17 arquivos anteriormente preparados foram preservados por hash. O build
  de estáticos aprovado permanece aplicável porque nenhum desses arquivos mudou.
- A publicação agora terá os 17 arquivos originais mais
  `estoque/tests_relatorios.py` e este diagnóstico: **19 arquivos**. As correções
  de testes foram aplicadas na pasta principal e na pasta fixa de publicação,
  mantendo as diferenças locais preexistentes.
- Não foi acessado o Neon. Nenhuma migration, commit, push ou deploy executado.
  A branch de publicação continua no SHA Live informado. O pacote está pronto
  para retomar a publicação mediante nova autorização.

Evidências locais em `artifacts/publicacao-localidades-clientes-20261129/`:
`diagnostico-sete/live-queries.json`, `candidato-queries.json`,
`live-corrigido-queries.json`, logs das reproduções e da suíte final, auditoria
de preservação e manifesto complementar. Esses artefatos não integram o pacote.

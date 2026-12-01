# Pacote conjunto — clientes e conferências físicas — 01/12/2026

## Revisão autorizada do benchmark — resultado vigente

O usuário aprovou a investigação e autorizou atualizar exclusivamente o contrato
do benchmark `DesempenhoRelatoriosTests.test_volume_queries_tempos_e_exatidao`.
Não foi alterado código funcional. A relação permanece com os mesmos 46 arquivos.
Dos 16 arquivos comerciais preservados, **15 continuam byte a byte idênticos**;
somente `estoque/tests_relatorios.py` recebe a alteração expressamente autorizada,
restrita à classe do benchmark. O conteúdo anterior a essa classe, incluindo a
ativação aprovada do card/menu, permanece idêntico ao pacote inicial.

### Justificativa dos parâmetros

| Cenário | Orçamento exato de consultas | Composição |
| --- | ---: | --- |
| Um dia, diário | 9 | Base original 3 + CMV 1 + comparação comercial 1 + participação de clientes 1 + origens 2 + locações 1 |
| 90 dias, semanal | 12 | Base/página/série 4 + referência semanal 1 + CMV 1 + estimativa de setembro 2 + séries semanais 1 + origens 2 + locações 1 |
| Três anos, diário | 10 | Base/página/série 4 + CMV 1 + estimativa de setembro 2 + origens 2 + locações 1 |
| Três anos, semanal | 12 | Mesma composição semanal acima |
| Três anos, mensal | 12 | Base/página/série 4 + histórico mensal 2 + CMV 1 + estimativa de setembro 2 + origens 2 + locações 1 |

O diário de três anos preserva a exceção medida: a série completa exige uma
agregação além da página de 31 dias, portanto são 10, não 9. Os componentes
necessários estão explícitos no teste; qualquer acréscimo de consulta continua
reprovando o orçamento exato, em vez de receber tolerância arbitrária.

Controle de crescimento: a fixture original é carregada incrementalmente com
100, 1.000 e 100.000 vendas. O cenário semanal de 90 dias ativa o mesmo caminho
em todos os volumes, exigindo exatamente 12 consultas em cada fase e igualdade
entre as três contagens. As 100 mil linhas finais mantêm a mesma distribuição
original de datas, pagamentos, consumo e cancelamentos.

Mantidos o cálculo independente de faturamento/quantidade, os cinco cenários,
as sete medições em cada um, os tempos SQL/aplicação/HTML, a indicação de alcance
da meta de 2 s e as medições no navegador. Não foi criado um limite de tempo
artificialmente maior nem removida verificação de exatidão.

HTML: mantém-se **100.000 bytes em todos os cenários**, exceto o semanal de três
anos. Para esse caso, a página aprovada mediu **120.661 bytes**; o teto é
`ceil(120661 × 1,05) = 126.695 bytes`. A margem restrita de 5% (~6 KB) acomoda
variações pequenas de textos/metadados e continua barrando aumento substancial.
Não se mudou a página nem se suprimiu conteúdo para reduzir seu tamanho.

As verificações de navegador passaram a apontar explicitamente para a tabela
de evolução diária, porque a página completa agora contém outras tabelas. O
mesmo assert de 31 linhas e a independência entre tabela e paginação do gráfico
continuam ativos. A rota canônica é conferida sem rejeitar os parâmetros de
seleção semanal já publicados. O teste de mês atual usa a data fixa da fixture,
evitando exigir uma linha de média no dia 01/12 sem dias encerrados. O recorte
vazio usa uma semana completa, mantendo uma ocorrência do dia filtrado em todos
os modos; as verificações de datas, teclado/calendário e valores zero permanecem.
Esses ajustes são exclusivos do teste e não alteram relógio ou dados operacionais.

**Suíte conjunta ampliada: 193 de 193 testes aprovados em 163,332 s**, sem erros,
falhas ou testes ignorados. Cluster descartável
`inventario-confiabilidade-pg-zyrem70i`, encerrado. Essa rodada alcançou todas as
medições e verificações do benchmark, além dos dois pacotes e suas regressões.
As verificações direcionadas de navegador do benchmark também passaram em
21,933 s (`inventario-confiabilidade-pg-b_5asmbs`, encerrado).

Django check habitual, com RuntimeWarning como erro e `--fail-level=WARNING`:
**0 issues, 0 silenced**. Detector de migrations em configuração de teste:
**No changes detected**. Consulta READ ONLY aos metadados: plano pendente vazio.
Nenhuma migration criada ou executada e nenhum dado comercial/estoque consultado
ou alterado por essas verificações.

Após revisar o diff autorizado e concluir a suíte, o manifesto recebeu somente
o novo hash de `estoque/tests_relatorios.py`; os demais 39 hashes de fontes foram
preservados. O manifesto e o ZIP anteriores ficam preservados privadamente.

**Gate de integridade em modo auditoria: APROVADO**, dependências válidas,
Django check sem issues e **106 de 106 testes aprovados em 69,546 s**, sem skips.
Cluster descartável `inventario-confiabilidade-pg-sx58m7jw`, encerrado. Saída:
`AUDITORIA LOCAL OK; nao autoriza publicacao.` A suíte e o gate foram executados
sequencialmente, evitando concorrência entre seus navegadores de teste.

Medições finais do benchmark: 12 consultas nos volumes de 100, 1.000 e 100.000
vendas; 9/12/10/12/12 consultas nos cinco cenários, em todas as sete repetições.
O maior tempo entre as 35 chamadas foi **1.468,33 ms**, mantendo a meta observada
de menos de 2 s nesta máquina e banco isolados. HTML semanal de três anos:
**120.663 bytes**, abaixo dos 126.695 justificados; os demais cenários continuaram
abaixo de 100.000 bytes. As medições de SQL, aplicação e navegador estão guardadas
privadamente em `benchmark-v2-resultados.json`.

**Preparação técnica concluída, sem bloqueio remanescente nessas verificações.**
A seleção continua com 46 arquivos e base 064cd9e. A revisão atual está em
`artifacts/pacote-conjunto-20261201/pacote-conjunto-revisado-v2.zip`, com hashes e
CRC verificados; o ZIP inicial permanece preservado. Não incluir artefatos na
seleção Git. As duas pastas continuam no mesmo HEAD publicado, com o índice
principal vazio. O candidato está preparado na pasta principal; após autorização,
segue-se o versionamento e alinhamento da pasta fixa pelo procedimento consolidado.

**Commit, push e deploy continuam sem autorização nesta etapa.** O gate completo
do SHA versionado será executado na etapa posterior, conforme o procedimento.

## Histórico da preparação inicial

As seções a seguir preservam o diagnóstico e a seleção iniciais. Seus bloqueios
e resultados antigos são históricos; a revisão autorizada e seus resultados
vigentes estão acima.

Preparação autorizada; **commit, push e deploy não autorizados nesta etapa**.
Base publicada informada e confirmada por `git ls-remote`:
`064cd9e33434c6392e7f993afc72b728179199b7`.

## Estado da preparação

- Pasta principal e pasta fixa de publicação estão no mesmo HEAD/base acima.
- Índice Git permanece vazio; nenhuma branch, worktree, merge ou commit foi criado.
- Seleção revisada: **46 arquivos** — 16 do pacote comercial, 28 de conferências
  e 2 de controle/documentação desta preparação, relacionados integralmente abaixo.
- Todos os 16 SHA-256 comerciais conferem com os preservados antes da correção
  de estoque. Não foram alterados para acomodar esta publicação.
- Todos os demais fontes publicados devem permanecer iguais à base; o gate
  verifica isso, assim como dependências, exclusões e fontes novos não revisados.
- Manifesto de integridade atualizado após revisão dos diffs, dependências e
  execução dos testes: base 064cd9e e hashes normalizados dos 40 fontes alterados
  ou novos dos dois pacotes. Os quatro documentos técnicos são conferidos no
  inventário privado do pacote. O manifesto anterior foi preservado privadamente.
- Não integram a seleção: backups, bancos, configurações locais, amostras,
  diagnósticos, capturas, logs, outros documentos não relacionados ou artefatos.
- Nenhum serviço financeiro, venda, recebimento, estoque real ou registro do
  produto #1125 foi modificado nesta preparação. A auditoria da compensação
  aprovada permanece no banco e sua documentação permanece incluída.

## Validação técnica

- Django check na configuração habitual, com RuntimeWarning tratado como erro e
  `--fail-level=WARNING`: **0 issues, 0 silenced**.
- `makemigrations --check --dry-run --noinput` em configuração de teste isolada:
  **No changes detected**. Nenhuma migration executada ou criada.
- Consulta independente **READ ONLY somente dos metadados de migrations**:
  plano pendente vazio. Nenhum registro comercial ou de estoque foi consultado
  por essa verificação.
- Nenhuma alteração em `*/migrations/*`, modelos, Dockerfile, build.sh,
  requirements.txt ou configuração versionada de deploy.
- Parsing AST dos fontes Python selecionados e `git diff --check` aprovados.

### Suíte conjunta ampliada

**193 testes executados: 192 aprovados, 1 falha**, em 119,282 s.
Cluster descartável `inventario-confiabilidade-pg-pwwwj9cf`, encerrado pelo runner.
Inclui 12 testes da carteira, os 129 da suíte de temporalidade, 3 adicionais de
proteção e regressões dos relatórios/faturamento. Nenhum teste ignorado.
O HTTP 500 do teste de rollback é provocado intencionalmente; esse teste passou.

Falha adicional encontrada:
`estoque.tests_relatorios.DesempenhoRelatoriosTests.test_volume_queries_tempos_e_exatidao`.
No cenário de 100 mil vendas, o primeiro assert de consultas espera 3 e observa 9.
As verificações iniciais de faturamento e quantidade passam; os passos posteriores
do benchmark não são certificados, pois o teste para nesse assert.

O mesmo teste foi executado sobre uma exportação intacta da base publicada
064cd9e, em outro PostgreSQL descartável: **mesma falha 9 != 3**, em 11,886 s,
cluster `inventario-confiabilidade-pg-1y1dms64`, encerrado. Isso demonstra que a
falha não foi introduzida pelos dois pacotes. Não demonstra, por si só, que todo
o objetivo de desempenho do benchmark foi cumprido.

Não se alterou teste, limite ou código para contornar essa falha. O arquivo
afetado pertence aos 16 arquivos comerciais preservados. A divergência deve ser
tratada ou receber decisão explícita após diagnóstico próprio antes da liberação
final. Não apresentar a suíte ampliada como totalmente aprovada.

### Gate consolidado

Diagnóstico inicial obrigatório `tools/publicacao_integridade.py --auditar`
bloqueou por manifesto ainda na base anterior e ausência dos fontes novos na
seleção revisada. A revisão selecionou explicitamente os dois pacotes, em vez de
incluir indiscriminadamente arquivos locais ou renovar hashes sem inspeção.

O gate sem `--auditar` só pode certificar o candidato versionado e limpo na pasta
fixa, após autorização de commit, conforme AGENTS.md e `docs/git-publicacao.md`.
Não foi executado como se houvesse um SHA novo aprovado. A falha adicional acima
permanece registrada independentemente do resultado do diagnóstico do gate.

**Resultado final do gate em modo auditoria: APROVADO**, após a revisão explícita
do manifesto. `pip check`: **No broken requirements found**; Django check isolado:
**0 issues, 0 silenced**; **106 testes aprovados em 68,079 s**, cluster
`inventario-confiabilidade-pg-3mtu7q1_`, encerrado. Saída final:
`AUDITORIA LOCAL OK; nao autoriza publicacao.`

Este resultado não apaga o bloqueio adicional da suíte ampliada. O candidato
permanece revisado, mas **não liberado para publicação**. A seleção está preparada
na pasta principal, sem transporte para a pasta fixa enquanto esse ponto não for
resolvido. A pasta fixa continua preservada na base publicada, sem modificações
rastreadas ou inclusão no índice. A cópia ZIP privada da seleção contém somente
os 46 arquivos abaixo e serve para revisão, não para deploy.

## Configuração de publicação

O repositório e a branch oficiais foram confirmados por uma única consulta Git.
Os arquivos versionados de build/start permanecem iguais à base. Não se repetiu
auditoria de infraestrutura do Render nem se alterou qualquer configuração.
Foi solicitada somente a confirmação de que o painel Render mantém repositório,
branch `preparacao/publicacao-marco-zero`, Auto-Deploy On Commit e os mesmos
comandos. **O usuário confirmou: “Sim, permanece igual”.** Nenhuma outra auditoria
do Render é necessária nesta preparação; os gatilhos serão considerados conforme
essa confirmação, sem autorizar push ou deploy.

## Relação completa de arquivos selecionados

### Pacote 1 — 16 arquivos

```text
docs/carteira-clientes.md
estoque/forms_carteira_clientes.py
estoque/services/carteira_clientes.py
estoque/services/localidades_comerciais.py
estoque/templates/estoque/relatorios/base.html
estoque/templates/estoque/relatorios/carteira_clientes.html
estoque/templates/estoque/relatorios/carteira_painel.html
estoque/templates/estoque/relatorios/carteira_tabela.html
estoque/templates/estoque/relatorios/inicio.html
estoque/tests_carteira_clientes.py
estoque/tests_relatorios.py
estoque/urls.py
estoque/views_carteira_clientes.py
static/estoque/carteira-clientes.css
static/estoque/carteira-clientes.js
static/estoque/relatorios.css
```

### Pacote 2 — 28 arquivos

```text
docs/conferencia-temporalidade-20261201.md
docs/otimizacao-temporalidade-20261201.md
docs/validacao-suite-temporalidade-20261201.md
inventario/ajustes.py
inventario/ajustes_views.py
inventario/contexto_ajustes.py
inventario/marco_fisico.py
inventario/painel.py
inventario/templates/inventario/ajustes.html
inventario/templates/inventario/detalhe.html
inventario/templates/inventario/detalhes_tabela.html
inventario/templates/inventario/linha_tabela.html
inventario/templates/inventario/momento_fisico.html
inventario/templates/inventario/previa_ajustes_modal.html
inventario/templates/inventario/previa_produtos_ajuste.html
inventario/temporalidade.py
inventario/tests_ajustes.py
inventario/tests_ajustes_modal.py
inventario/tests_auditoria_consultas.py
inventario/tests_conciliacao_documental.py
inventario/tests_confirmacao_unica.py
inventario/tests_desempenho_detalhe.py
inventario/tests_marco_fisico.py
inventario/tests_matematica_tabela.py
inventario/tests_otimizacao_temporalidade.py
inventario/tests_temporalidade.py
inventario/views.py
static/inventario/ajustes.css
```

### Controle e documentação — 2 arquivos

```text
docs/publicacao-integridade.manifest
docs/pacote-conjunto-clientes-temporalidade-20261201.md
```

## Próximas barreiras

1. Resolver a liberação do benchmark adicional antes de transportar o candidato
   para a pasta fixa. Seu teste e limite permanecem intactos nesta preparação.
2. Somente após autorização definitiva: preparar a seleção explícita, versionar
   na pasta permitida pelo procedimento, alinhar a pasta fixa e executar o gate
   completo sobre o SHA limpo. Nenhuma etapa de versionamento/publicação foi
   autorizada implicitamente pela preparação deste documento.

As evidências e o inventário com hashes ficam privadamente em
`artifacts/pacote-conjunto-20261201/`. Não publicar esse diretório.

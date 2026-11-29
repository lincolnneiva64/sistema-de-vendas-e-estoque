# Desempenho por bairro/localidade — entrega local de 29/11/2026

## Refinamento final de legibilidade e layout — 29/11/2026

A apresentação recebeu títulos de 18 px, nomes e valores financeiros prioritários
de 16 px, ações e conteúdo principal de 14 px e explicações de 13 px. Pesos e
contrastes foram reforçados seletivamente. Crescimento e redução continuam com
cores discretas e sinais; períodos, compradores e quantidades de contas ficaram
mais legíveis.

No celular, o cartão apresenta nome e ações, situação comercial, vencido/maior
atraso e, depois, compras e saldo aberto. Os avisos comerciais e financeiros
permanecem separados. Os botões têm altura de 44 px e os textos não quebram em
320 px. A conciliação usa blocos de origem com valores anterior/atual lado a lado
no celular, preservando todas as linhas e o total, sem rolagem horizontal interna.

Arquivos de apresentação alterados nesta etapa:

- `static/estoque/relatorios-localidades.css`;
- `estoque/templates/estoque/relatorios/localidades_conteudo.html`;
- `estoque/templates/estoque/relatorios/localidades.html` (versão do CSS para cache).

Este documento registra a entrega. Nenhum serviço, consulta, cálculo, agrupamento,
regra financeira, cadastro, JavaScript funcional ou CSS de outra tela foi alterado.
Os hashes de 13 arquivos protegidos coincidem com o início desta etapa, incluindo
models/forms/views, padronização preventiva, serviços financeiros, JavaScript da
seção e estilos dos formulários e relatórios aprovados.

Validação: 37 testes pertinentes aprovados no PostgreSQL descartável protegido,
sem migrations, com o cluster encerrado ao final:

```powershell
.\venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql estoque.tests_localidades_comerciais estoque.tests_textos_clientes
```

Inspeção autenticada no sistema habitual, porta 8000, em 1366, 390 e 320 px:
fontes computadas, prioridades no cartão, toque, expansão por teclado, filtros,
ordenações, totais, atalhos (HTTP 200) e repetição após falha de conexão. Conferida
a ausência de rolagem horizontal da página e dos blocos internos da seção. Nenhum
formulário foi submetido. Capturas e evidências restritas ao ambiente local em
`artifacts/localidades-legibilidade-20261129/`.

Sem migrations, commit, push, deploy ou gravação de dados reais. Aguardando
aprovação visual final no sistema habitual. Permanecem as ressalvas de períodos
comparáveis e localização cadastral atual descritas abaixo.

Implementação para aprovação no sistema completo habitual, porta 8000. Sem
migrations, índices, commit, push ou deploy. Nenhuma atualização cadastral ou
operação financeira realizada no banco habitual.

## Acesso e uso

No Resumo de vendas, abrir **Desempenho por bairro/localidade**. A seção começa
fechada e consulta os dados apenas na primeira abertura. Fechar e reabrir mantém
o resultado; usar Consultar novamente atualiza o relatório e os períodos.

### Uso durante as rotas

Ao abrir uma localidade, o filtro inicial é **Com alertas**: clientes que compraram
apenas no período anterior, reduziram as compras ou têm saldo efetivamente
vencido. A ordem inicial prioriza quem tem alertas, maior atraso e maior queda
em reais, nessa sequência. **Todos** permite consultar os demais clientes.

Há filtros separados para ausência no atual, redução, dívida vencida, contas
com atraso de 10–20 dias e acima de 20 dias. Um cliente com contas nas duas
faixas aparece nos dois filtros correspondentes. Também é possível ordenar por
maior atraso, maior queda em reais ou nome. Contagens e totais da localidade
permanecem completos; somente a lista de clientes é filtrada ou reordenada,
no navegador, sem consultas adicionais.

No celular, cada cliente tem um cartão com os atalhos **Cadastro**, **Histórico**
e **Receber** em áreas de toque de pelo menos 44 px de altura. Os alertas
comerciais e financeiros têm rótulos e valores separados, mesmo no mesmo cartão.
As faixas de atraso informam quantidade de contas. Receber abre o fluxo existente
com retorno ao relatório; abrir o atalho não registra pagamento.

O histórico reutiliza a consulta de vendas por ID exato, evitando misturar
homônimos. O filtro é mantido ao pesquisar datas, com aviso de seleção e uso
de Limpar para consultar outro cliente. Clientes sem vendas continuam
identificados pelo nome. Os demais acessos à consulta de vendas não mudam.
Não há funcionamento offline.

Endereço conferido:

http://127.0.0.1:8000/relatorios/vendas/?periodo=personalizado&data_inicial=2026-11-01&data_final=2026-11-28&modo=mensal&comparacao=anterior#desempenho-localidades

Os filtros, permissões de administrador e rota existentes são reaproveitados.
O parâmetro `secao=localidades` retorna somente o conteúdo da seção, protegido
pelas mesmas permissões e restrição a GET/HEAD. Falhas de consulta permitem tentar
novamente; redirecionamentos de autenticação não são inseridos como relatório.

## Critérios

- Cidade **e** bairro formam a chave. Caixa, espaços e acentos são comparados
  apenas em memória, sem modificar a grafia gravada. Mosqueiro/Furo da Marinha,
  Mosqueiro/Murubira e Santa Bárbara do Pará/Centro permanecem separados.
- Clientes com cidade ou bairro ausente têm grupo explícito. Venda de Balcão
  #1126 e demais coletivos confirmados nunca recebem atribuição geográfica.
- Vendas comerciais usam o serviço de exclusões existente. Os cinco componentes
  da conciliação são localidades identificadas, clientes sem localização,
  Balcão, outros coletivos e vendas sem cliente. Os totais conferem ao centavo
  com o desempenho comercial usado na comparação.
- Compradores são cadastros distintos com notas, inclusive notas de valor zero.
  Aumento/redução exige compra nos dois períodos. Ausência em um ou nos dois
  períodos tem classificação própria. Comprar somente agora não prova cadastro
  novo. Cadastros ativos e inativos são considerados.
- Saldo usa exclusivamente `ContaReceber.valor_em_aberto`, status aberta/parcial
  e valor positivo. Não há junção com itens de venda nem recebimentos. Contas
  sem venda permanecem na consulta. Saldos de coletivos/sem cadastro têm
  conferência separada e conciliam com o total financeiro.
- Vencido significa vencimento registrado anterior à data financeira atual.
  Vencimento de hoje e futuro não é atraso. Sem vencimento integra saldo aberto,
  mas permanece sem classificação de atraso. Alertas contam contas, com rótulos
  explícitos: 10 a 20 dias, inclusive, e acima de 20. Clientes vencidos contam IDs
  distintos, e o maior atraso considera somente contas ainda abertas.
- Acerto mensal é indicação cadastral. Nenhum vencimento é recalculado e nenhuma
  observação é interpretada como pagamento. Dívida e queda de compras aparecem
  como fatos independentes.

## Limitações preservadas

A comparação segue a análise mensal existente: exige recorte dentro de um mês,
dias encerrados e cobertura comparável. Ano anterior e mês anterior respeitam os
critérios já existentes, independentemente do modo do gráfico. Quando não há
comparação confiável, a seção explica o impedimento, sem fabricar zeros. Nesse
caso o detalhamento financeiro desta seção também não é apresentado.

A localidade é a atual do cadastro; não existe histórico geográfico nas vendas.
Essa limitação aparece na interface. Percentual fica sem base quando anterior é
zero. A lista completa é adequada ao volume atual de 157 cadastros; volumes
muito maiores exigirão nova medição antes de introduzir paginação ou índices.

## Arquivos da implementação

- `estoque/services/localidades_comerciais.py`: agregação somente em leitura.
- `estoque/views_relatorios.py`: ramificação de carregamento sob demanda na rota existente.
- `estoque/views.py`: filtro opcional por ID exato na consulta de vendas e identificação no histórico vazio.
- `estoque/templates/estoque/vendas_consulta.html`: identificação e preservação desse filtro no formulário existente.
- `estoque/templates/estoque/relatorios/vendas.html`: inclusão da seção.
- `estoque/templates/estoque/relatorios/localidades.html`: seção inicialmente fechada.
- `estoque/templates/estoque/relatorios/localidades_conteudo.html`: comparação e detalhes.
- `static/estoque/relatorios-localidades.css`: estilos restritos à nova seção.
- `static/estoque/relatorios-localidades.js`: carregamento, repetição e expansão acessível.
- `estoque/tests_localidades_comerciais.py`: 26 testes dirigidos, incluindo JavaScript real executado em memória, sem servidor adicional.
- Este documento.

Não foram alterados os arquivos da padronização preventiva de clientes, o CSS
compartilhado dos formulários, nem serviços de vendas, recebimentos ou locações.
Os hashes de 10 arquivos protegidos coincidem integralmente. Em `views.py`,
removendo apenas o novo filtro de leitura e os dois campos de contexto do
histórico, o hash coincide com o original: todo o conteúdo preexistente,
inclusive a padronização preventiva aprovada, permanece idêntico. A inclusão
da seção no template e a ramificação de leitura na view do relatório continuam
restritas à funcionalidade solicitada.

## Validação

Suíte final: 46 testes no PostgreSQL descartável protegido, sem migrations:

```powershell
.\venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql estoque.tests_localidades_comerciais estoque.tests_textos_clientes estoque.tests_analise_desempenho.AnaliseTests estoque.tests_analise_desempenho.AnaliseIntegradaTests
```

Os testes cobrem agrupamentos operacionais, ausências, coletivos, exclusões,
classificações, zero anterior, variação, saldos parciais, recebimentos múltiplos,
contas sem venda/data, vencimentos e limites de atraso, acerto mensal, conciliação,
permissões, filtros, comparação anual, carregamento sob demanda e número fixo de
consultas. A padronização dos clientes e a análise comercial existente também
foram verificadas. A extensão mobile testa alertas independentes, contas nas
duas faixas de atraso, ordenação inicial, todos os filtros e ordenações,
lista vazia, uma única requisição, atalhos por ID para homônimos e histórico
sem vendas. Permanecem avisos preexistentes do runner sobre namespace
`estoque` duplicado e diretório `staticfiles` ausente no ambiente descartável.

Inspeção visual autenticada exclusivamente no sistema habitual: 1366, 390 e
320 px; expansão por teclado, recolhimento, uma requisição na primeira abertura,
clientes, indicação mensal, textos e cores, sem rolagem horizontal da página.
Em 390 e 320 px, foram conferidos os cartões, controles de 44 px, todos os
filtros, ordenações por atraso e queda, e os três atalhos reais (HTTP 200).
Testada repetição após falha de conexão simulada no navegador, sempre recebendo
o conteúdo real da rota. Não foram submetidos formulários.

Medição com o mesmo recorte e banco habitual somente em leitura, três amostras:

| Consulta | Antes | Depois |
|---|---:|---:|
| Relatório completo, seção fechada | 27 consultas; mediana 4.523,14 ms | 27 consultas; mediana 4.809,07 ms |
| Primeira abertura da seção, com filtros e cartões mobile | — | 4 consultas; mediana 697,47 ms |

As quatro consultas são a análise de períodos existente e três consultas de
vendas/cadastros/contas, sem consulta por cliente ou bairro. Os tempos incluem
latência do Neon e não demonstram ganho da página fechada; demonstram ausência
de consultas adicionais. A seção retorna cerca de 207 KB de HTML para os 156
clientes individuais atuais. Filtrar ou ordenar não repete essa transferência.
Não se justificou novo índice.

Evidências locais, sem publicação: `artifacts/localidades-comerciais-20261129/`
contém medições antes/depois, hashes dos arquivos protegidos e capturas da
inspeção. `mobile-final/` contém as evidências atuais de cartões e filtros.
O hash dos 157 cadastros coincidiu antes/depois. Capturas contêm dados
habituais e não devem integrar publicação.

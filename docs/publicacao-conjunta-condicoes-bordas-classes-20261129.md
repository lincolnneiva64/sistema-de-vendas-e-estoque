# Publicação conjunta — condições do cliente, bordas e classes/produtos

Preparação de 29/11/2026. Não autoriza commit, push, deploy ou migration.

Branch: `preparacao/publicacao-marco-zero`, na pasta fixa de publicação existente
`.worktrees/publicacao-receber-css-0fe2331`. Base e ponta remota reconferidas:
`e191b28668c570ded3f53374abce8075ebacba64`. Nenhuma branch/worktree criada.

## Escopo e preservação

1. Condição opcional de acerto mensal, sem frequência no formulário, mantendo a
   coluna e seus dados. Sugestão de vencimento no mês seguinte, limite de dias do
   calendário e preservação da escolha manual, edições antigas e Venda de Balcão.
2. Bordas neutras dos campos, com foco, erros, cores funcionais e dimensões
   preservados. Locações e pedidos recebem somente a inclusão do CSS compartilhado.
3. Navegação, comparação de classes, cores de variação e legibilidade dos produtos.
   Serviços de cálculo, indicadores financeiros e critérios permanecem na base.

Integração por patch sobre a base publicada. Excluída a propriedade de eventos da
regularização da venda 1496, misturada no modelo da pasta principal. Nenhum serviço
financeiro, rotina de estoque, configuração, rota ou código operacional de locação
foi transportado da pasta principal. O `views.py` muda somente o resumo de cliente
para vendas e seu autocomplete. O cálculo e a gravação financeiros continuam iguais.

Incluídas as dependências dos testes de compatibilidade: trechos públicos das classes
Cliente/ClienteForm da base, com manifesto de origem; não contêm cadastros reais.
O teste visual usa o menu gerencial e os subtítulos atuais, mantém seus filtros e
grava novas capturas em diretório temporário exclusivo. O dublê de opções de consumo
próprio foi completado no teste de teclado; isso não altera o aplicativo.

Os 232 arquivos-fonte/arquivos locais inventariados da pasta principal foram
preservados por hash. Também foram preservados os arquivos-fonte preexistentes da
pasta de publicação e seus arquivos locais fora da seleção.

Ressalva de evidências: a primeira execução do teste visual reutilizou 12 capturas
antigas de dados fictícios em `artifacts/investigacao-comercial/isolado/`. Três foram
recuperadas com o hash original; nove foram regeneradas com a versão-base, sem
recuperação dos bytes originais. As novas evidências do candidato foram separadas.
Essas imagens não pertencem ao commit; nenhum código ou dado operacional foi perdido.
O teste foi corrigido para impedir novas substituições.

## Banco e migration

Leitura autenticada no Neon confirmado: projeto `still-scene-99002278`, branch
`br-billowing-wind-amvlraaj`, banco `neondb`. A 0138 consta aplicada desde
28/11/2026 às 20h13 de Fortaleza. Nenhuma migration pendente.

Conferidos: `acerto_mensal` obrigatório com default permanente `false`,
`dia_acerto_mensal` opcional e `frequencia_compra` obrigatória com default permanente
vazio. Restrição `cliente_acerto_mensal_dia_valido` validada; nenhum acordo inválido.
Estado dos models compatível com o grafo das migrations, sem gerar migration nova.

O arquivo 0138 integra o código versionado para corresponder ao registro já existente
no Neon. **Não reaplicar nem reverter a 0138.** Uma reversão futura de código deve
manter as colunas e seus defaults; remover o schema apagaria os acordos posteriores.

## Validação do candidato

- 60 testes funcionais: relatórios, acerto mensal, preservação de vencimento manual,
  financeiro confirmado, crédito, cadastros e compatibilidade de inicialização.
- 1 teste visual completo: classes → produtos → clientes → notas, teclado,
  ordenações e filtros, em 320, 390 e 1366 px.
- 48 testes de teclado/mobile, avisos, idempotência e suspensão offline.
- Total: 109 testes dirigidos aprovados, usando o runner protegido e clusters
  PostgreSQL descartáveis, encerrados ao final. Testes sem banco permanecem sem banco.
- Nenhuma migration executada, inclusive nos testes; casos que aplicam/revertem
  migrations em tabelas de teste não foram selecionados nesta etapa.
- Build de estáticos com manifesto e compressão: 197 arquivos, incluindo os dois
  CSS novos e o módulo de rascunhos. Saída privada fora da seleção do commit.
- Conferência estrutural dos models/migrations sem conexão operacional de escrita.
- Serviços financeiros, serviços dos relatórios e arquivos operacionais protegidos
  conferidos iguais ao commit-base; diferenças limitadas aos caminhos relacionados.

Limites: testes dirigidos, sem repetir a suíte geral do repositório. Persistem avisos
preexistentes de namespace de URLs e diretório de estáticos no ambiente de testes.
Não houve nova alteração nem operação fictícia no Neon, reinício do servidor 8000,
teste autenticado no Render, commit, push ou deploy nesta preparação.

## Próxima etapa

Conjunto preparado para revisão/commit autorizado. Antes de um futuro push,
reconfirmar a ponta remota, o SHA aprovado e os gatilhos/comandos efetivos do Render,
conforme `docs/git-publicacao.md`. O build/start atual não é alterado pelo pacote.
Backups, bancos, credenciais, `.env`, logs, capturas e artefatos ficam fora da seleção.

## Lista exata do conjunto

### acerto mensal

- `estoque/models.py`
- `estoque/forms.py`
- `estoque/views.py`
- `manage.py`
- `estoque/compatibilidade_condicoes_clientes.py`
- `estoque/migrations/0138_cliente_condicoes_habituais.py`
- `estoque/templates/estoque/clientes.html`
- `estoque/templates/estoque/vendas_layout_teste.html`
- `static/offline/sales-drafts.js`
- `estoque/tests_acerto_mensal.py`
- `estoque/tests_compatibilidade_condicoes_clientes.py`
- `estoque/tests_migration_0138_compat.py`
- `estoque/tests_condicao_pagamento.py`
- `estoque/testdata/compatibilidade_0138/Cliente_e191b28.py.txt`
- `estoque/testdata/compatibilidade_0138/ClienteForm_e191b28.py.txt`
- `estoque/testdata/compatibilidade_0138/origem.json`
- `estoque/tests_vendas_enter_mobile.py`

### bordas

- `static/estoque/form-fields.css`
- `static/estoque/home.css`
- `estoque/templates/estoque/base.html`
- `estoque/templates/estoque/pedido_criar.html`
- `locacoes/templates/locacoes/nova.html`
- `locacoes/templates/locacoes/detalhe.html`
- `locacoes/templates/locacoes/pagamento.html`
- `locacoes/templates/locacoes/devolucao.html`
- `locacoes/templates/locacoes/configuracoes.html`
- `locacoes/templates/locacoes/lista.html`

### relatorios

- `static/estoque/relatorios-classes-visual.css`
- `static/estoque/relatorios.css`
- `estoque/templates/estoque/relatorios/classes_navegacao.html`
- `estoque/templates/estoque/relatorios/classes_produtos.html`
- `estoque/templates/estoque/relatorios/investigacao_classes.html`
- `estoque/templates/estoque/relatorios/inicio.html`
- `estoque/templates/estoque/relatorios/vendas.html`
- `estoque/templates/estoque/relatorios/base.html`
- `estoque/tests_analise_classes_produtos.py`
- `estoque/tests_investigacao_comercial.py`

### Registro da entrega

- `docs/publicacao-conjunta-condicoes-bordas-classes-20261129.md`

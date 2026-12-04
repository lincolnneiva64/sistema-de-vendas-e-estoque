# Segmentos comerciais dos clientes — primeira etapa

Implementação sobre a base publicada `275fdc2a7fc0f64c73f9f03f5bcb7d8a78de0127`.
Não havia catálogo equivalente: as classificações dos relatórios representam
comportamento financeiro/comercial calculado, não segmentos do cadastro.

## Estrutura e uso

- `SegmentoComercial`: nome, ativo e datas de criação/atualização. Nome único
  sem diferenciar maiúsculas/minúsculas; espaços excedentes são normalizados.
- `Cliente.segmentos_comerciais`: muitos para muitos, opcional, sem valor padrão.
  O par cliente/segmento é único, com índices e integridade referencial do Django.
- O catálogo pode crescer pelo administrador existente, com suas permissões de
  adicionar/alterar segmentos. Não há lista fixa de escolhas no código do formulário.
- O cadastro usa checkboxes recolhíveis e etiquetas removíveis; funciona com
  teclado e toque. A consulta exibe etiquetas e filtra por segmento ou ausência
  de classificação, combinando nome e localidade existentes.
- O vínculo pode ser removido integralmente. POSTs antigos sem o marcador do
  seletor preservam os vínculos; a atualização de WhatsApp pela cobrança também
  preserva a classificação. Cadastro e vínculos são salvos na mesma transação.
- Desativar um segmento não apaga classificações existentes. Ele deixa de ser
  oferecido para novos vínculos, mas pode ser mantido/removido pelo cliente atual.

Não há motor de recomendações, relação nova com produtos/categorias ou bloqueio
financeiro. O catálogo independente permite relacionamentos futuros muitos para
muitos, inclusive descartáveis em múltiplos segmentos. Segmento será um sinal
comercial, não uma restrição exclusiva de produtos recomendados.

## Migration 0140 — aplicada no Neon em 04/12/2026

Depende de `0139_estoque_fisico_indivisivel` e cria somente:

1. `estoque_segmentocomercial`;
2. `estoque_cliente_segmentos_comerciais`.

Insere os 13 segmentos solicitados no catálogo. A tabela de vínculos permanece
vazia. Não adiciona colunas a clientes, não classifica pessoas automaticamente,
não modifica clientes existentes, saldos, estoque ou registros financeiros.
A migration cria exclusivamente o tipo de conteúdo de `SegmentoComercial` e
suas quatro permissões nativas (adicionar, alterar, excluir e visualizar), sem
atribuições a usuários ou grupos. As dependências explícitas de `auth` e
`contenttypes` já estavam aplicadas; nenhuma outra migration foi executada.

A aplicação da migration poderá obter breves bloqueios DDL, incluindo a criação
de chaves estrangeiras; não há reescrita dos registros de clientes. A chave da
nova tabela de vínculos para cliente utiliza `ON DELETE CASCADE` no PostgreSQL:
uma exclusão legítima pela versão anterior também remove os vínculos. Nenhuma
chave ou proteção financeira/comercial anterior é alterada. A reversão é
bloqueada quando existem classificações ou alterações no catálogo que seriam
perdidas; sem esses dados, remove somente as duas tabelas novas.

O notebook foi reiniciado após a aplicação e está disponível para validação.
A publicação do código compatível no desktop e Render ainda depende de
autorização específica. Os processos atualmente publicados são compatíveis
com o schema aditivo, inclusive para excluir legitimamente clientes classificados.
O modelo e a consulta publicados foram testados sobre o schema novo, inclusive
com clientes classificados: exclusões legítimas funcionam e as restrições
existentes continuam preservadas.

Na preparação de 04/12/2026, os 12 testes focados passaram e um backup atual
foi restaurado em PostgreSQL descartável, conferindo as 106 tabelas e gatilhos.
A tentativa inicial pelo comando genérico `migrate` foi revertida integralmente:
o `post_migrate` padrão tentava completar também metadados antigos ausentes de
`estoque.ConciliacaoCompra`, `estoque.EstoqueFisicoIndivisivel`,
`estoque.EventoEstoqueFisico`, `inventario.DetalheMovimentoEstoque` e
`locacoes.CorrecaoPagamentoLocacao`. Esses metadados antigos permanecem intactos;
não foram criados ou alterados nesta etapa.

O procedimento definitivo reutilizou `MigrationExecutor`, tal como o gate
habitual de `build.sh` (`manage.py publicar_cancelamento`), com plano restrito
à 0140 e transação externa. A própria 0140 cria apenas seus metadados. Nenhum
sinal foi desconectado ou desabilitado, e não foi usado `--fake`.
O ensaio sobre a restauração descartável validou esse procedimento e depois
executou o comando habitual do build, sem pendências e sem gravar registros.
Não é necessário alterar o build ou ampliar a lista de migrations autorizadas:
na futura publicação, incluir a 0140 já aplicada junto com o código revisado.

A aplicação definitiva foi confirmada por nova conexão: duas tabelas novas,
13 segmentos, nenhum vínculo, nenhuma migration pendente. As 103 tabelas
anteriores de negócio e acesso, os gatilhos e as restrições foram comparados
na mesma transação e preservados; somente a 0140 e seus metadados foram
acrescentados. Cadastro e filtros responderam por leitura com HTTP 200.
Evidências privadas em `artifacts/ativacao-segmentos-20261204/`.

Até a autorização, o lançador local usa o padrão de compatibilidade já existente:
sondagem em processo auxiliar após `django.setup()`, antes de montar os models
do servidor. Sem as duas tabelas, omite a relação e o seletor, preservando inclusive
as exclusões antigas de clientes. Não executa migrations. Após aplicação
autorizada, reiniciar o servidor habilita os campos. Nenhum ajuste de .env é exigido.

## Desempenho e validação

O catálogo é lido uma vez por formulário; os vínculos da consulta são carregados
por prefetch em lote. Não há consulta por cliente, segmento selecionado ou clique.
A detecção do schema é mantida em cache de capacidade do processo, nunca de preços,
estoques, saldos ou classificações. A abertura de vendas/pedidos não consulta segmentos.

Teste da consulta: cinco comandos SQL, incluindo autenticação, com 1 ou 50
clientes classificados; o número não cresce por cliente. Selecionar/remover
etiquetas ocorre inteiramente no navegador. A checagem de duplicidade de nome
no blur é anterior a esta melhoria e permanece preservada.

Testes em `estoque.tests_segmentos_clientes`: classificação opcional, múltiplos
segmentos, remoção, novos tipos, inativos, filtros, duplicidade, rollback,
permissões/CSRF, cobrança e aplicação real da 0140 no PostgreSQL descartável.
Chrome verifica criação/edição, teclado e responsividade em 1366, 390 e 320 px.
Evidências ficam em `artifacts/segmentos-clientes-20261204/`, fora do commit.

Na conferência de publicação de 04/12/2026, somente por leitura, foram
confirmados 14 segmentos (incluindo Balneário, cadastrado pelo operador),
19 clientes classificados e 24 vínculos. Os 14 filtros por segmento e o filtro
de não classificados retornaram os conjuntos esperados; os formulários
recuperaram integralmente as seleções existentes. Nenhuma migration pendente,
reaplicação da 0140 ou alteração desses dados fez parte da publicação.

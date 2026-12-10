# Consolidação das melhorias aprovadas — 10/12/2026

Autorização expressa de commit, push e publicação na branch habitual
`preparacao/publicacao-marco-zero`. Confirmados pelo usuário: Auto-Deploy
On Commit, build `bash build.sh`, start Gunicorn habitual e pre-deploy vazio.
Configurações e comandos de produção permanecem intactos. A confirmação
Live com o mesmo SHA será informada pelo usuário e permanece pendente.

## Seleção e preservação

Base confirmada nas duas pastas e no GitHub:
`53ad2ced82287107cdf3b77aabdeb022e8715d4b`.
Conjunto aprovado:

- Cadastro/edição de produtos: unidades diferentes e fator positivo quando
  fracionado, erros destacados e navegação estável por Enter com código opcional.
- Mensagens de inconsistência na criação de conferência: produto, problema,
  orientação e operação recusada; seleções preservadas.
- Origem permanente Modo Rua em pedidos, vendas, pagamentos individuais e
  checklists; referências, usuário e horários de dispositivo/servidor distintos.
  Biblioteca de templates registrada; informações internas fora dos documentos
  destinados ao cliente.
- Consulta e detalhes de pedidos: largura, etiquetas e cancelamento pelo fluxo
  existente, com confirmação, permissões e filtros preservados.
- Rotas: progresso por checklist, indicadores responsivos, edição da mesma rota,
  histórico de versões, substituição, prevenção de duplicidade e proteção do uso
  operacional. Substituídas fora da consulta e de novas cargas do Modo Rua.
- Gestão de pendências no card, confirmação explícita, reprogramação e histórico,
  sem novas vendas ou movimentos de estoque/financeiro. Checklist do cliente com
  observações integradas e aviso de conexão condicional.
- Correção administrativa da contagem anterior: total e envio corrigidos,
  janela compacta, nova contagem secundária e retorno à mesma conferência.
- Minha contagem: classes por padrão, alternativa alfabética, sem classe incluída,
  mesmos campos e rascunhos preservados. Links usam o host da requisição,
  inclusive HTTPS do Render, mantendo o serviço de acesso existente.

Regularização administrativa de #216/#217 por #218 já realizada sob autorização
específica anterior; não é repetida pela publicação. Nenhuma outra rota antiga
é regularizada, nem a entrega de #218 é artificialmente confirmada.

Backups, bancos, `.env`, logs, evidências privadas e documentos locais sem
aprovação continuam fora da seleção. A pasta principal conserva esses arquivos.
O manifesto é atualizado após revisão dos trechos e dependências, sobre a ponta
confirmada, sem excluir fontes necessários ou reduzir as proteções do gate.

## Migrations autorizadas separadamente

O plano somente de leitura apresentou exatamente:

- `estoque.0146_entregarota_substituida`: opções do campo existente; sem nova
  coluna, conversão de dados ou regularização de rotas.
- `offline.0006_indice_origem_rua`: índice parcial de consultas à origem;
  criação concorrente, sem alterar registros de operações.

O usuário autorizou expressamente somente essas duas migrations nesta sessão.
Seu DDL foi exercitado em PostgreSQL descartável; índice válido e registro
fictício preservado. Sua aplicação operacional deve conferir novamente o plano
exato antes de executar e verificar a ausência de pendências ao concluir.
O build existente não é modificado para aceitar migrations desconhecidas.

## Conciliação dos testes e desempenho

Testes antigos foram alinhados à interface aprovada e às regras já existentes:
fração de embalagem correspondente a unidades inteiras, divergência projetada
separada da histórica, nova contagem explícita secundária, botão desabilitado
sem alteração, listas de pendentes/conferidos e permissão explícita de consulta
do checklist. Não foram alterados cálculos para satisfazer expectativas antigas.

A verificação de desempenho detectou leituras individuais dos controles físicos
na apresentação da conferência. Duas funções exclusivamente de consulta usam
agora contexto de leitura em lote, descartado imediatamente após o retorno.
Não envolve gravações, não mantém cache entre requisições e não elimina qualquer
prova ou validação. Escritas continuam consultando controles atuais e usando
as transações e bloqueios existentes. Testes do estoque físico indivisível
acompanham a alteração. Medições são de dados fictícios e não representam
latência ou ganho operacional comprovado no Neon.

Gate habitual de 106 testes aprovado na revisão inicial. Resultados finais da
auditoria, dos testes direcionados, do candidato versionado e da aplicação
restrita das migrations ficam nas evidências privadas desta consolidação.
Push depende de todos esses controles aprovados. Live e validação no celular
dependem da confirmação posterior do usuário.

# Planejamento e substituição de rotas — validação local, 10/12/2026

Criação, edição e substituição usam o mesmo serviço transacional. Vendas
normais não podem participar de duas rotas vigentes. Rotas distintas na mesma
data/localidade continuam permitidas quando suas vendas não conflitam.
Reentregas continuam usando a validação própria de pendências.

O formulário existente preserva seleção, ordem e observação quando encontra
conflito. Se uma única rota envolvida não tiver uso, oferece atualizar sua
composição completa ou criar uma substituta. Uma versão do planejamento evita
sobrescrever mudanças feitas depois de abrir o formulário. Checklists,
carregamentos, entregas, envios registrados e descendentes de reentrega impedem
alteração do planejamento. A edição direta pela tela está limitada às rotas
sem reentregas vinculadas; essas exigem revisão administrativa.

Reenvios usam UUID persistido no recibo existente de operações, com tipo
`entregas.planejamento`, sem atribuir origem Modo Rua. O recibo mantém usuário,
horário do servidor, composição anterior e referência à nova rota. O bloqueio
transacional serializa planejamentos; os bloqueios de venda/bloco/checklist
protegem a concorrência com a gravação física. Composição idêntica enviada com
outro UUID também reutiliza a rota vigente.

A substituição conserva os blocos e checklists anteriores e marca somente a
rota anterior como `substituida`. Ela sai da consulta operacional e das novas
cargas Modo Rua; permanece no histórico e nos detalhes, com referência à
substituta. Operações de uma carga antiga contra a rota substituída recebem
conflito e mantêm a fila local para conferência. Nenhuma marcação é transferida
automaticamente entre rotas.

## Migration preparada, não executada

`estoque/0146_entregarota_substituida` acrescenta a opção de apresentação
“Substituída” ao campo de situação existente. Não cria coluna, não converte
rotas antigas e não regulariza dados. A implementação utiliza a coluna já
existente. A migration anterior de índice `offline/0006` também permanece
sem execução.

## Classificação histórica — somente leitura

Complemento do diagnóstico existente, em transação PostgreSQL `READ ONLY`
com snapshot consistente. Nenhuma alteração nos registros operacionais.
Evidência privada em `artifacts/entregas-status-20261210/`.

Dos 22 pares semelhantes além do caso #216/#217/#218, quatro atendem aos critérios
de candidatura: anterior sem uso registrado nem descendentes e vendas
integralmente contidas na rota posterior da mesma data/localidade.

| Data | Anterior candidata | Posterior |
|---|---:|---:|
| 10/09/2026 | 86 | 87 |
| 01/10/2026 | 128 | 129 |
| 09/10/2026 | 142 | 143 |
| 18/11/2026 | 200 | 201 |

Os outros 18 pares exigem confirmação administrativa, pois a anterior tem uso
ou vínculos operacionais: 85/88, 91/93, 97/98, 103/104, 111/112,
115/117, 116/117, 122/123, 141/144, 141/145, 144/145, 153/155,
160/161, 174/175, 176/177, 180/182, 187/188 e 213/214.

No caso já conhecido de 04/12, #216 e #217 são candidatas em relação à #218.
Não considerar #216 substituída por #217: a posterior não contém todas as
vendas da anterior. A #218 tem carregamento registrado e permanece protegida.

“Candidata” não prova intenção histórica nem ausência de trabalho ainda não
descarregado de um dispositivo. Qualquer regularização real depende de
autorização e conferência administrativa das cargas offline. Nenhuma dessas
rotas foi marcada, excluída ou regularizada automaticamente.

## Verificação direcionada

27 cenários distintos aprovados: 25 no PostgreSQL descartável, um cenário
adicional do formulário em Chrome sem rede com SQLite descartável e um
cenário adicional do checklist online no PostgreSQL descartável. Os dois
cenários de proteção/edição afetados pelo último ajuste foram repetidos e
aprovados. Cobertura inclui concorrência com UUID igual/diferente, versões
antigas, criação, edição, substituição, carregamento existente, histórico,
exclusão das novas cargas, descarga antiga recusada e preservação dos
indicadores. Chrome verificou 1366, 390 e 320 pixels, conservação da seleção e
confirmação de envio. Sem migrations nem movimentações operacionais reais.

Servidor original recarregado na porta 8000 com `sistema.settings`, mesma
pasta e configuração habitual. As páginas autenticadas ficam disponíveis
para validação no navegador habitual; não foi recuperada nem criada sessão
de usuário a partir do banco operacional.

## Regularização específica autorizada — #216 e #217 → #218

Executada somente após nova autorização expressa e reconferência sob bloqueio
transacional. Ambas continuavam sem fases salvas, marcações próprias,
descendentes ou vendas exclusivas: #216 com dez vendas e #217 com oito,
integralmente contidas na #218. As 46 e 30 linhas vazias de checklist foram
preservadas. Apenas as duas situações e seus horários de atualização foram
alterados; dois eventos administrativos documentam a referência à #218 e a
execução delegada ao Codex, sem simular uma sessão de funcionário.

A verificação posterior em `READ ONLY` confirmou #218 como única vigente
entre as três, #216/#217 no histórico com referência à #218, ausência nas
pendências e na preparação real de novas cargas do Modo Rua. O snapshot da
#218 e os checklists das três rotas foram comparados e permaneceram idênticos.
Nenhuma entrega foi marcada como conferida ou concluída. Nenhum outro caso
histórico foi regularizado. Evidências privadas na pasta de diagnóstico.

A edição mantém a mesma rota operacional; os snapshots anteriores já
registrados nos recibos agora são consultáveis no detalhe em “Histórico de
versões anteriores”. Oito testes direcionados em PostgreSQL descartável
aprovados para esta intervenção, incluindo rollback, idempotência, edição,
histórico, rotas distintas, conferências protegidas e carga/descarga Modo Rua.
Nenhuma migration, commit, push ou deploy executado.

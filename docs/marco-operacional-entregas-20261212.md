# Marco operacional das entregas — 12/12/2026

Implementação local sobre `4fdaf2574d5724cf6d0cbacc0886721ee49d612d`, sem publicação.

O marco é fixo em **11/12/2026**, sem janela móvel. A fila mantém as pendências
anteriores já reconhecidas pelos critérios operacionais existentes e passa a
acompanhar também entregas anteriores em uso a partir dessa data. O mero
carregamento histórico anterior ao marco não reabre uma pendência. Não há
gravação, encerramento ou confirmação de entrega durante as consultas.

Vendas, resolução e Entregas do Dia usam a mesma fila. As permissões de tratar
entregas permitem visualizar e operar sem exigir superusuário; cancelamento
continua exigindo a permissão específica de alterar vendas, e encerramento
administrativo permanece restrito. O aviso mantém a disposição horizontal.

Duplicidades são projetadas por nota/item. Conclusões em outros checklists só
cobrem o mesmo item com confirmação válida, produto, unidade e quantidade
compatíveis. Alterações posteriores invalidam cobertura antiga sem evidência
adequada. Nenhuma marcação histórica é alterada. Reentregas programadas são
identificadas separadamente; nova tentativa com falta exige outra decisão,
inclusive após a descarga confirmada do Modo Rua.

As duas interfaces oferecem Corrigir nota de venda e Cancelar nota de venda.
A correção usa o editor atual; o cancelamento usa o formulário e a transação
existentes, com confirmação, motivo, estoque e proteções financeiras. Abrir,
abandonar ou falhar não resolve a pendência. O cancelamento confirmado retira
a nota da fila, preserva os checklists e registra a origem no próprio evento
de cancelamento, exibido no histórico. O retorno usa a URL interna validada.

## Conferência operacional somente de leitura

Em 12/12/2026, transação explicitamente READ ONLY retornou uma única nota:
**#1727**, quatro produtos pendentes, data 11/12/2026, nenhuma reentrega programada.
A nota continua ativa e os checklists 3342–3345 continuam carregados e não
entregues. Os 160 registros históricos não foram excluídos nem encerrados:
permanecem preservados fora da projeção operacional. As regularizações
administrativas existentes continuam respeitadas.

## Segurança e desempenho

Sem alteração de modelos, campos, migrations ou configurações. Testes somente
em clusters PostgreSQL descartáveis, incluindo navegador desktop/celular,
permissões, CSRF, reenvio, concorrência, estoque, recebimentos e Modo Rua.
O resumo continua carregado depois da abertura de Vendas, sem cache financeiro.
Os testes de consulta agrupada preservam duas consultas no preparo dos cards e
seis no preparo das entregas offline. Medições isoladas da fila com uma e
dezesseis notas usaram oito consultas em ambos os casos (sem N+1).

Gate habitual: **106 testes aprovados** (91,469 s). Bateria ampliada final:
**129 testes aprovados** (166,616 s), incluindo os 11 cenários de quantidades
parciais, marco, permissões, cancelamento e proteções financeiras, editor atual,
reprogramação, idempotência e descarga offline. O navegador verificou o aviso
compacto em desktop e celular e o acesso à resolução. Nenhuma nota real foi
alterada.

Uma chamada inicial continha o nome incorreto do módulo de quantidades. A
execução final acima usa `estoque.tests_entrega_parcial_quantidades` e passou
integralmente; não houve alteração de código para contornar testes.

O executor da bateria ampliada excedeu seu limite de 30 segundos ao aguardar
o encerramento do PostgreSQL temporário, depois de todos os testes aprovados.
O checkpoint terminou em 43,833 segundos; o log confirmou `database system is
shut down` e `pg_ctl status` confirmou ausência de servidor. Essa ocorrência
é do encerramento do ambiente de testes; o gate de 106 encerrou normalmente.

# Consolidação local para avaliação — 12/12/2026

**Situação:** pacote revisado e disponível localmente. Sem autorização para
commit, push ou deploy. Não foram implementadas novas funcionalidades nesta
consolidação nem alterados dados comerciais reais. Há uma falha de teste
preexistente explicitamente registrada; a bateria ampliada não está totalmente
aprovada. Este relatório não libera uma publicação.

**Base confirmada no GitHub:**
`b199ba45e0ac52d12454f1aa4028883eb499b8e5`, branch
`preparacao/publicacao-marco-zero`. A pasta principal, em
`validacao/historico-local-20261119`, e a pasta fixa de publicação têm esse
mesmo HEAD. A pasta fixa permanece limpa. As mudanças pendentes continuam na
pasta principal, sem preparação do índice ou transporte para a pasta fixa.

**O que já está publicado e será preservado**

O commit-base já contém gestão/resolução das pendências, aviso compacto de
Vendas, próxima rota ou data específica, correção pelo editor atual de Vendas,
entrega parcial com controle de quantidade, mensagem ao cliente, Modo Rua e
links internos que respeitam o ambiente. Não há complementos locais novos
de entregas nessa comparação. Serviços de vendas/entregas, os arquivos do
Modo Rua e o cabeçalho de Vendas permanecem idênticos à base publicada.
A limitação financeira da correção parcial das notas a prazo com recebimentos
continua protegida pelas regras existentes; não foi removida.

**Melhorias que compõem o pacote pendente**

| Área | Resultado proposto |
| --- | --- |
| Incidente da compra 349 | Seleção de texto não apaga dígitos já digitados; foco da revisão não interfere em campo em uso; valores guardados são restaurados antes do desenho dos modais. |
| Identificação do erro | Produto, campo, preço e custo são apresentados; o campo inválido recebe destaque/foco antes da confirmação seletiva. O validador do servidor continua obrigatório. |
| Confirmação dos vinculados | Mesma seleção, assinatura e versão; processamento visível e controles bloqueados durante a conferência; proteção contra repetição de Enter. |
| Conciliação dos boletos | Valor cobrado e valor financeiro derivam da soma das parcelas; diferença corresponde à soma menos o total dos produtos. Inclusão/alteração/retirada conserva os valores das demais parcelas. |
| Preservação comercial | Nenhum custo é modificado para eliminar diferença. À vista permanece editável. Os serviços financeiros e de estoque existentes não foram alterados. |
| Interface substituída | Retirados redistribuição e saldo automático do último boleto, que podiam sobrescrever parcelas. Usam-se os mesmos campos e a quantidade de boletos existente. |
| Testes antigos de compras | Fixtures administrativos e prévias assinadas ajustados aos contratos atuais; HTTP 401 para sessão ausente e 403 para permissão insuficiente; asserções de integridade preservadas. |

O campo existente `permitir_prejuizo` integra a projeção assinada para a
conferência visual respeitar a igualdade legada já aceita pelo servidor.
Não foi ativada exceção comercial nem autorizada venda abaixo do custo.
Após eventual publicação, uma prévia aberta na versão anterior pode ser
recusada como desatualizada; reabrir Compras obtém a projeção atual, preservando
as assinaturas e verificações de concorrência.

**Seleção proposta: 14 arquivos**

| Tipo | Arquivo | Finalidade |
| --- | --- | --- |
| Execução | `estoque/services/decisoes_precos_compra.py` | Projeção de revisão com a flag legada existente. |
| Execução | `estoque/services/precos_vinculados.py` | Contexto do produto, preços e custo nas recusas do validador. |
| Execução | `estoque/templates/estoque/compras_nova.html` | Correção da revisão/foco e conciliação automática dos boletos. |
| Teste | `estoque/tests_compra_finalizacao_revisao.py` — novo | Seis cenários do incidente, inclusive rollback e navegador. |
| Teste | `estoque/tests_compra_conciliacao_boletos.py` — novo | Cinco cenários de soma, diferenças, persistência e preservação à vista. |
| Teste | `estoque/tests_compra_boletos.py` | Prévia própria da compra nova e expectativas da soma automática. |
| Teste | `estoque/tests_compra_pre_revisao.py` | Diferença automática sem adulteração do último boleto. |
| Teste | `estoque/tests_compra_precos_bloqueios.py` | Requisição/decisão no cenário de interrupção e rollback. |
| Teste | `estoque/tests_compra_precos_desempenho.py` | Ator administrativo e decisões válidas nos cenários medidos. |
| Teste | `estoque/tests_precos_seletivos.py` | Contratos atuais e recusa explícita de usuário sem leitura de compras. |
| Documento | `docs/incidente-compra-349-20261211.md` — novo | Diagnóstico, reprodução e correção do incidente. |
| Documento | `docs/compras-conciliacao-automatica-boletos.md` — novo | Funcionamento e validação da conciliação. |
| Documento | `docs/consolidacao-publicacao-20261212.md` — novo | Este relatório e a seleção consolidada. |
| Integridade | `docs/publicacao-integridade.manifest` | Base remota atual e hashes dos dez fontes revisados. |

O manifesto anterior foi preservado em backup privado. Sua referência ainda
era `b8b4a51a`; foi atualizada após revisão e execução dos testes sobre a base
confirmada `b199ba45`. As sete exclusões de templates antigos já pertencem à
base publicada e não são exclusões novas. Não há nova retirada de arquivo,
tabela, campo ou migration. O gate e suas regras não foram modificados.

**Validação executada em 12/12**

| Verificação | Resultado |
| --- | --- |
| `publicacao_integridade.py --auditar` na principal | Auditoria local aprovada; inclui `pip check`, check Django e 106/106 testes, em 78,109 s. Não aprova SHA de publicação. |
| Compras, preços, conciliação, bloqueios e concorrência | 156 testes: 154 aprovados, um ignorado e uma falha preexistente; 177,854 s. |
| Entregas, programação, links e Modo Rua | 37/37 aprovados; 127,705 s. Inclui uso sem rede, persistência, reabertura e descarga idempotente. |
| Falha isolada na pasta fixa/base publicada | Mesmo teste e mesma resposta reproduzidos; 1,076 s. |
| Diferenças de código e arquivos | Sem regressão nova identificada nos cenários executados; `git diff --check` aprovado. |

O teste ignorado é o experimento opcional com latência sintética de 50 ms por
comando, desativado por sua flag de execução. Os testes normais de orçamento
de consultas e a experiência sintética de 5 ms foram executados. Resultados
locais não são medidas de latência do Neon e não comprovam ganho em produção.
O fluxo da conciliação não acrescenta chamadas de rede a cada digitação nem
novas consultas SQL; reutiliza os eventos existentes do formulário.

**Falhas preexistentes versus regressões novas**

Os 18 testes antigos antes apontados foram adequados na continuação anterior;
essas alterações de testes estão no pacote e passaram nesta execução.

Permanece uma falha em
`BoletosFinalizadaTests.test_alterar_itens_e_boletos_juntos_nao_ignora_boletos`.
O teste exige recusa com a mensagem “conciliação específica”. A implementação
já publicada contém um caminho explícito para corrigir somente preços e
boletos, mantendo os mesmos IDs/produtos/quantidades/unidades, sujeito ao
bloqueio financeiro e à gravação auditada. O caso recebe sucesso com histórico
preservado, também na base publicada. Não foi alterado o teste, suprimida a
falha ou criado comportamento novo para torná-lo aprovado. Essa divergência
entre expectativa e regra existente precisa ser avaliada antes de declarar
a bateria ampliada integralmente aprovada.

O runner de Compras excedeu em aproximadamente dois segundos o limite de
30 segundos para encerrar o PostgreSQL temporário. O log confirmou o
desligamento normal e `pg_ctl status` retornou 3, sem `postmaster.pid`.
A ocorrência de limpeza foi registrada separadamente da falha do teste;
nenhuma delas foi convertida em aprovação. Os demais clusters encerraram
normalmente. Nenhum teste utilizou dados comerciais reais.

**Migrations e integridade operacional**

Em transação `REPEATABLE READ READ ONLY`, com a conexão configurada como
somente leitura, o plano de migrations retornou vazio e o histórico foi
considerado consistente pelo executor. As constraints das tabelas conferidas
estão validadas. O pacote não modifica modelos ou migrations, nem os comandos
de build/inicialização; não há nova migration a executar.

A verificação dirigida das compras 349/350 encontrou:

- 349 já cancelada no estado atual do banco, sem entrada de estoque ou conta
  ativa, com nove itens preservados e totais coerentes. O cancelamento não
  foi feito por esta consolidação.
- 350 finalizada, com nove entradas — uma por produto, quantidades conferidas —
  e duas contas abertas, totalizando R$ 2.329,35. Totais comercial/financeiro
  conferidos, sem duplicidade de parcelas nessa compra.

Essa conferência é dirigida e não representa uma varredura de todo o histórico
comercial. Nenhuma compra, preço, boleto, saldo, rota ou checklist foi gravado,
cancelado ou regularizado nesta tarefa.

**Materiais preservados fora do pacote proposto**

Trinta e um backups, `.worktrees/`, bancos, `.env`, credenciais, logs,
snapshots operacionais e evidências privadas não entram na seleção. Também
permanecem fora dela os treze documentos locais preexistentes, sem alteração
funcional pendente correspondente nesta comparação:

- `docs/auditoria-plano-mestre-publicacao-20261126.md`
- `docs/clientes-frequencia-participacao-locacoes.md`
- `docs/clientes-inadimplencia.md`
- `docs/correcao-medias-consolidadas-20261126.md`
- `docs/inteligencia-comercial-integrada.md`
- `docs/locacoes-faturamento-gerencial-investigacao.md`
- `docs/margem-geral-simulada.md`
- `docs/receber-cliente-resumo-dividas.md`
- `docs/regularizacao-produto-893-variedades.md`
- `docs/regularizacao-venda-1496-plano.md`
- `docs/relatorio-clientes-blocos-pacote-conjunto.md`
- `docs/suspensao-offline.md`
- `docs/venda-carlinda-meio-cento.md`

As evidências e o backup verificado ficam em
`artifacts/consolidacao-20261212/`, fora do commit proposto.

**Etapa seguinte, ainda sem autorização**

O sistema completo está disponível em `http://127.0.0.1:8000/`, com conectividade
HTTP 200. O HEAD permanece `b199ba45`, o índice está vazio e a pasta fixa está
limpa. Somente após autorização será possível versionar a seleção aprovada,
alinhar a pasta fixa por Git e executar seu gate completo sobre o SHA exato
do candidato limpo. Não se considera a validação da principal como aprovação
desse SHA futuro. Gatilhos do Render e confirmação Live do mesmo SHA continuam
parte da etapa de publicação; não foram executados commit, push ou deploy.

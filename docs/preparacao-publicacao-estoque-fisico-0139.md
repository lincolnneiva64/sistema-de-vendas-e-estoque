# Preparação técnica isolada — migration 0139

Etapa 1 autorizada em 02/12/2026. Nenhuma autorização de execução no Neon,
ativação de produtos, mudança de saldos, commit, push ou deploy.
Base publicada usada nos ensaios: `d00d2d4166ae53805dd5bcfcdc91638f6a213608`.

## Gate específico

O comando existente `publicar_cancelamento` foi preparado para reconhecer apenas
`estoque.0139_estoque_fisico_indivisivel`, com as definições anteriores preservadas.

- A definição completa das operações, incluindo SQL de ida e retorno, possui hash
  fixo revisado. Dependências, atomicidade e ausência de operações adicionais são
  verificadas. A dependência 0138 precisa estar previamente aplicada.
- Nenhuma outra migration pendente é liberada por arrasto. Planos com reversões,
  fontes de migrations aplicadas ausentes ou migrations arbitrárias são recusados.
- `--plan` permanece somente leitura. O build comum não executa a 0139 pendente:
  exige a opção específica `--aplicar-estoque-fisico`, após autorização operacional.
  A exigência é revalidada depois da aquisição do lock.
- Conferência de colunas, tipos, nulabilidade, defaults, PKs, FKs, unicidade,
  quantidades não negativas e definição/estado dos três gatilhos e suas funções.
  Colunas ou gatilhos inesperados nas tabelas novas também bloqueiam.
- A aplicação exige tabelas novas vazias. Não registra produtos nem inicializa
  saldos físicos. Falha após o DDL reverte a transação e seu histórico de migration.

Ensaios de aplicação/reexecução, plano de leitura, adulterações, dependências,
rollback de DDL, compatibilidade e contingência foram feitos no PostgreSQL
descartável. A versão final inclui 11 testes aprovados.

## Compatibilidade comprovada e limite de publicação

Uma exportação Git íntegra do commit publicado, sem `.env`, foi executada em outro
processo contra o banco descartável antes e depois da 0139. Compra, conta a pagar,
venda e devolução mantiveram os mesmos resultados. As tabelas físicas continuaram
vazias. Não se substituíram modelos/serviços antigos por mocks.

**O gate antigo recusa a 0139 aplicada por não conhecer seu arquivo.** Isso não
interrompeu as operações comerciais ensaiadas, mas impede afirmar que um rebuild
do código antigo continuará aprovado. O gate novo reconhece e verifica a estrutura.

Portanto, a implantação futura precisa coordenar a instalação da 0139 e a entrada
do código/gate compatível. O build novo também não aplica a migration sozinho sem
a autorização específica. Não depender de reconstruir a versão antiga depois do
avanço de schema. Esta etapa não mudou configurações ou gatilhos de deploy do Render.

## Classificação das 34 falhas e cinco erros legados

As ocorrências já reproduzidas na versão publicada foram separadas assim:

| Grupo | Ocorrências | Causa e comprovação | Tratamento nesta publicação |
|---|---:|---|---|
| `tests_tabela_visual` | 19 falhas | Fixtures de linhas e rótulos anteriores ao contrato atual de comparação temporal e confirmação; expectativas de HTML/unidades antigas. Não executam ajustes. | Sem mudança de interface antiga. Cobertura atual de marco, saldo e prévia preservada nos 95 testes. |
| `tests_projecao_fisica` | 2 falhas | Espera `Sem ajuste` onde hoje há referência aguardando confirmação e rótulo antigo da comparação histórica de resíduo em UN. | Não confundir comparação histórica com aplicação; zero e recibo atual são testados. UN não foi ativado nesta entrega. |
| `EdicaoCompraTests`, produtos substitutos | 3 falhas | Produto fictício sem unidade base, embora o POST solicite UN; validação atual recusa o cadastro incompleto. | Reexecução com unidade UN explícita somente na fixture manteve as asserções e passou. |
| `EdicaoCompraTests`, anônimo | 1 falha | Espera 403 no GET; política atual redireciona o anônimo ao login. | Teste atual verifica redirecionamento ao login, POST 401 e nenhuma escrita. |
| `CorrecaoCompraSemMovimentoTests` e preview | 7 falhas + 4 erros | Fixture cria usuário comum e chama rota restrita ao proprietário: HTTP 403 impede correção, contexto/HTML esperados não existem. | Somente ator fictício foi autorizado; todas as asserções originais de negócio foram herdadas. Controle negativo confirma que usuário comum continua recebendo 403, sem alterar estoque/financeiro. |
| `EdicaoCompraBrowserTests` | 2 falhas | Automação anterior não conclui a decisão explícita de preços exigida no fluxo atual ao alterar custo. Espera navegação sem tratar essa etapa. | Fluxo atual de decisões e suas confirmações foi ensaiado separadamente; nenhum bloqueio comercial foi removido. |
| `MigrationEdicaoCompraTests` | 1 erro | Runner sem migrations cria tabelas, mas o teste tenta migrar outro histórico: `django_content_type already exists`. O teste também usa modelos atuais ao retroceder para schema antigo. | Gate 0139 ensaiado no runner com migrations reais; teste de aplicação/rollback próprio usa estados corretos. |

Total: 34 falhas e cinco erros. Não são 39 defeitos financeiros comprovados, nem
foram simplesmente considerados inofensivos por existirem no publicado.

Foram aprovados 38 testes de compras/permissões com fixtures válidas e decisões
atuais, sem mudar regras nem diminuir asserções de negócio. A suíte legada crua
permanece preservada: não foi maquiada com skips ou remoção de testes.

Uma execução adicional de suítes antigas de catálogo/correção encontrou expectativas
anteriores sobre compra em unidade secundária, versões de revisão e seletores de
modais substituídos. Esses resultados são preservados em
`artifacts/estoque-fisico-etapa1-compras-permissoes.log`; essa execução não é declarada
aprovada. Não se alteraram regras comerciais para atender expectativas antigas.

No navegador atual, nove de dez casos de decisões passaram. O décimo esperava
uma mensagem em uma página que é substituída pelo comprovante no reenvio. O cenário
foi ensaiado pelo contrato atual: resposta perdida, mensagem sem confirmação,
reenvio, retorno ao comprovante e exatamente uma entrada/um movimento financeiro.
Esse teste passou sem alterar a aplicação ou o teste antigo.

Durante a revisão foi corrigida uma chamada indevida `fisico(produto.pk)` em uma
definição legada de `compras_nova`. A definição é sobrescrita pela tela atual: não
se comprovou falha no fluxo em uso. O corpo legado foi testado diretamente, com
e sem controle físico, conservando estoque e conta a pagar. Não se corrigiram
problemas antigos fora da publicação.

## Escritores de estoque

| Escritor | Verificação de código/ensaio | Condição antes da ativação real |
|---|---|---|
| Vendas normais, edição, devolução e cancelamento | Serviço central e projeção física; testes de conservação, snapshot, reenvio e concorrência. | Reiniciar todos os servidores com a versão compatível. |
| Pedido originando venda | Mesmo serviço de baixa; cobertura própria. | Mesmo código em todos os servidores. |
| Entrada, edição/correção e estorno de compras | Integração central e auditoria; testes de compra/conta, operandos e rollback. | Conferir versão e inexistência de processos antigos. |
| Conferência e ajuste manual | Prévia assinada, aplicação transacional, referência exata e proteções temporais preservadas. | Somente confirmação manual autorizada. |
| Lote manual interno | A conferência separa produtos físicos pelo escritor individual, dentro da transação do lote. Escritas brutas incompatíveis são recusadas. | Não chamar diretamente o escritor bruto para produtos ativados. |
| Offline/sincronização de vendas | Código publicado mantém suspensão por padrão e usa serviços de venda; não se reativou offline. | Conferir suspensão e processos/caches nos três ambientes. |
| `atualizar_estoque_firebird.py --aplicar` | Escritor absoluto incompatível. Seu corpo real foi ensaiado sem extrair dados Firebird: produto ativado é recusado e permanece intacto. | Não pode permanecer executando lotes com produtos ativados. Requer suspensão/exclusão controlada ou futura adaptação autorizada. |
| Comando histórico `corrigir_compras_33_35` e operações administrativas/SQL diretas | Escritas sem evento físico são recusadas por ORM/banco; não foram executadas contra documentos reais. | Manutenção específica, sem tarefas antigas ativas para esses produtos. |

A inspeção local somente leitura encontrou o Firebird local e processos de
demonstração/testes; não encontrou servidor 8000 nem tarefa agendada Python
correspondente naquele instante. Isso não certifica ausência de futuros disparos
manuais. Não houve acesso ao computador do depósito nem aos processos/configurações
do Render nesta preparação isolada.

**A ausência de escritores incompatíveis nos três ambientes ainda não está
certificada.** Antes de ativar: registrar SHA e reinício de cada servidor/worker,
serviços, tarefas agendadas, scripts de importação e integrações; confirmar que
somente versões compatíveis podem movimentar #219 e #220. A recusa pelo banco evita
deriva, mas não substitui essa verificação operacional de disponibilidade.

## Contingência ensaiada

1. Antes de ativar: tabelas vazias não impediram operações do código publicado.
   A volta do gate antigo tem o limite de metadata descrito acima; manter schema.
2. Depois de ativar produto fictício: escritor antigo foi recusado, sem perda de
   saldo/eventos. Desligar a chave não libera o cálculo antigo.
3. A tentativa de desfazer a migration com controles existentes foi recusada.
4. Outro produto continuou operando e o código compatível pôde retomar a baixa.
   Não se apagaram eventos, desabilitaram gatilhos ou restauraram saldos antigos.

## Resultados e limites da aprovação

- 95 testes focados preservados e aprovados novamente.
- 106 testes da regressão habitual aprovados.
- 152 testes consolidados comerciais aprovados, com o adaptador de autenticação
  fictícia já existente.
- 38 testes de compras/permissões com asserções de negócio preservadas aprovados.
- 11 testes finais de gate, compatibilidade, contingência, sincronizador e entrada
  legada aprovados; reenvio com perda de resposta aprovado separadamente.
- Dependências e `manage.py check` no ambiente isolado aprovados.

O manifesto de publicação é preparado após revisão explícita dos 26 fontes e
dependências, sobre a base publicada conhecida. Isso não é aprovação de SHA.
Após essa revisão, `tools/publicacao_integridade.py --auditar` concluiu
**AUDITORIA LOCAL OK**, incluindo nova aprovação dos 106 testes habituais.
O gate do candidato versionado/limpo e a verificação da ponta remota dependem da
etapa futura autorizada; esta preparação não fez staging, commit ou push.

**A migration tem comprovação técnica isolada para tabelas vazias. Sua execução no
Neon ainda depende de autorização, plano coordenado para o gate/código publicado,
backup e conferência somente leitura das dependências no banco alvo. A ativação dos
produtos exige ainda a certificação dos escritores e a validação real na porta 8000.**

Nenhuma migration, saldo, cadastro ou ativação real foi executado. A configuração
local anterior de ajustes e as contagens reais da sessão 65 foram preservadas.

## Encerramento da questão Firebird — 02/12/2026

O proprietário confirmou que o Firebird não integra a operação atual. A verificação
somente leitura não encontrou processo ou tarefa agendada do sincronizador legado
no notebook. No Neon: nenhum movimento com origem `sincronizacao_firebird` em todo
o histórico consultado e nenhuma sessão ativa identificada como sincronizador;
o observador de estoque estava habilitado. O Firebird está retirado da lista de
impedimentos desta implantação. Não desenvolver adaptação para ele. Permanece
somente a atualização normal do código compatível nos três ambientes antes de
ativar os produtos.

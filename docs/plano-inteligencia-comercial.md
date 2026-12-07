# Plano mestre — Inteligência comercial no sistema Django

## Produtos em destaque — implementação local, migration 0145 aplicada

Publicação anterior concluída por commit e push do SHA
`2073e685a3a54023aaf05ad7af665d35a25a6377`; confirmação Live permanece a cargo
do usuário. A aplicação exclusiva da 0145 foi autorizada e concluída em
07/12/2026, após backup restaurado e conferência das 114 tabelas anteriores.
Não há autorização para outra publicação. O produto #988 foi cadastrado
posteriormente pelo operador, não por carga automática.

Não havia estrutura persistente adequada para uma seleção global e ordenada de
produtos. A 0145 prepara somente `ProdutoDestaque`: produto único (chave primária
e FK), ordem e ativo. Não possui preço, desconto, período de campanha, cliente
ou segmento. A lista inicial é vazia; nenhum incenso ou outro produto real será
cadastrado automaticamente. O operador escolherá o primeiro produto.

Administração → **Produtos em destaque** reutiliza as permissões existentes:
`view_associacaocategoriasegmento` para consulta e
`configurar_associacoescomerciais` para gravação. A view verifica autenticação,
usuário ativo e permissões, mantendo CSRF. A política central apenas reconhece
esses controles próprios, como já ocorre em Associações Comerciais; nenhum
acesso antigo é ampliado e não há novas concessões a usuários/grupos.

A página utiliza autocomplete sob demanda (pesquisa limitada e agrupada),
inclusão sem duplicidade, subir/descer, ativo/inativo e retirada. Exibe estoque e
preços vigentes à vista/a prazo por apresentação principal, sem os modificar.
As mudanças ficam pendentes até salvar; há cancelar, prevenção de saída sem
salvar, processamento visível, bloqueio de envios duplicados e confirmação verde
somente após resposta efetiva. Erros preservam as escolhas. Configuração salva
é compartilhada entre dispositivos, sem depender de armazenamento do navegador.

O salvamento é transacional, com bloqueio consultivo exclusivo da configuração
global (inclusive lista inicialmente vazia), token de concorrência, reenvio
idempotente e antes/depois na auditoria existente, com responsável/data. Não
trava o catálogo inteiro nem disputa bloqueios de movimentação de estoque.

Vendas/Pedidos mantêm o motor compartilhado. Ordem: **Sacos e sacolas** (verde,
durante a campanha vigente), **Produtos em destaque** (dourado), **Descartáveis**
e demais categorias. Tudo inicia recolhido, reutilizando cards e ações atuais.
Sacos/sacolas têm precedência mesmo quando o produto também está em destaque.
Os produtos só aparecem uma vez. Desativar/retirar um destaque devolve o produto
à organização habitual, se continuar elegível. Grupos vazios permanecem ocultos.

Destaque é uma **fonte explícita de elegibilidade comercial**, por curadoria do
administrador: dispensa associação automática da categoria e vinculação
individual, inclusive em Seleção individual, Sem associação ou cliente sem
segmento. Não cria nem altera associações. Exclusão expressa do produto em
qualquer segmento ativo do cliente prevalece sobre o destaque, mesmo quando
outro segmento o inclui. Não contorna as dez últimas vendas válidas, preferências,
suspensões, regularidade por finalidade, estoque, preço ou fracionamento.
Compra antiga isolada não impede uma oferta deliberada em destaque e não é
classificada automaticamente como abandono. Fora da curadoria, a recuperação
continua exigindo o ciclo observado. Retirar/desativar o destaque devolve o
produto às fontes e regras normais de elegibilidade, sem deixar vínculo residual.
Sugestões habituais, inclusão e dispensa na operação e seus contadores não mudam.
A lista/ordem ativa entra na consulta agrupada já existente; não há pesquisa por
produto, carregamento automático na abertura das telas ou cache de preço/estoque.
Só a existência da tabela é verificada uma vez por processo, até o reinício.

### Preparação segura da 0145

Migration aditiva, uma tabela vazia, chave única do produto, ordem não negativa,
estado ativo e FK no banco com ON DELETE CASCADE. A versão publicada desconhece
a tabela: exclusão legítima de produto por ela remove somente o destaque; as
demais proteções comerciais/financeiras permanecem. DO_NOTHING no novo ORM evita
consultar a tabela antes da aplicação autorizada. Não há carga inicial nem
alteração de permissões antigas. O content type novo é preparado pontualmente.

Aplicação somente após autorização específica: conferir backup recuperável,
hash revisado, ponta publicada e plano contendo exclusivamente 0145; reutilizar
o procedimento seletivo com MigrationExecutor utilizado nas etapas anteriores,
sem post_migrate geral, --fake ou migrations arbitrárias. Conferir tabela vazia,
FK validada, restrições, dados anteriores e ausência de outras pendências.
Reiniciar apenas o servidor local habitual para renovar a detecção do schema.
Reversão com lista preenchida é bloqueada: preservar/auditar a configuração e
obter autorização antes de removê-la. Nenhuma dessas operações é autorizada por
este documento. Até a aplicação, a página administrativa informa a pendência e
Vendas/Pedidos continuam funcionando sem consultar a tabela ausente.

### Evolução futura, não implementada

Prever campanhas temporárias e produtos em promoção em etapa própria, com
aprovação explícita de períodos, preços, condições, margem e auditoria. Destaque
nesta entrega significa somente prioridade de apresentação, nunca desconto.
Não antecipar estruturas de campanhas, reajustes automáticos ou regras financeiras.

### Conferência e apresentações comerciais — 07/12/2026

O destaque #988 está persistido e ativo. A primeira conferência identificou
que Variedades exigia seleção individual e não havia vínculo do incenso para
Rezuene #54 (Mercadinho), explicando a omissão pela regra anterior. Em seguida,
o proprietário aprovou que a curadoria torne o produto elegível sem esse vínculo.
O incenso passa a aparecer para clientes elegíveis em Vendas e Pedidos, à vista
e a prazo, sem modificar a configuração de Variedades ou associações existentes.

O painel compartilhado passa a oferecer um seletor compacto somente quando
houver mais de uma apresentação autorizada com preço efetivo para a condição
selecionada. Começa pela apresentação principal quando vendável, inclusive
fração válida quando o estoque não comportar uma embalagem inteira. Trocar a
apresentação retorna a quantidade a 1, ou à fração inicial validada quando 1
não estiver disponível. Preço, saldo e subtotal acompanham a unidade escolhida.
As opções usam o serviço atual de conversões, preços e saldo físico indivisível;
equivalente unitário informativo não autoriza avulso nem substitui seu preço.
Os dados chegam na consulta sob demanda; mudanças locais de unidade/quantidade
não fazem novas requisições. A inclusão usa o fluxo existente da operação e a
unidade selecionada. Sugestões habituais preservam apresentação e quantidade
da compra histórica válida, atualmente na janela de dez notas.

A administração mantém busca limitada sob demanda, agora com lista clara,
navegação por setas, Enter e clique, identidade dourada, preços destacados e
remoção do aviso pendente após confirmação efetiva do salvamento. Nenhuma
associação ou cadastro real é alterado por esses refinamentos.

## Continuidade e revisão rápida — 07/12/2026

Implementação local sobre a 0143 já aplicada, sem alterar sua migration, sem
preencher revisões e sem mudar vínculos. Sem commit, push ou publicação.

- Último segmento/contexto de trabalho separado por usuário. A retomada local
  usa armazenamento persistente do navegador, sobrevivendo a novas sessões e
  reinícios. O ponto de retorno é calculado pelas revisões válidas atuais do
  banco: preferências de navegação e rascunhos nunca concluem grupos.
- Após confirmação efetiva do servidor, recolher o grupo concluído, pulsar
  seu indicador verde por três segundos e destacar/focar o próximo pendente,
  sem expandir sua lista de produtos. Categorias com famílias permanecem
  abertas enquanto houver famílias pendentes; a conclusão integral recolhe a
  categoria e avança para outra. Preferência de movimento reduzido é respeitada.
- Famílias revisadas mantêm fundo verde-claro; as pendentes ficam brancas com
  indicador amarelo. O cabeçalho da categoria informa quantas famílias foram
  revisadas. A família residual “Família a revisar” faz parte desse total:
  produtos fora dos agrupamentos conhecidos não são ignorados nem confirmados.
- “Marcar como revisado” disponível no cabeçalho recolhido. Reutiliza o mesmo
  serviço, token, transação, permissão e auditoria da 0143, com escolhas vazias:
  não altera vínculos. O atalho fica bloqueado se houver rascunhos no grupo ou
  famílias ainda não conferidas. Falhas são apresentadas no cabeçalho mesmo
  recolhido; falha de rede permite nova tentativa, conflito exige conferência.
- Interação manual durante a gravação cancela o avanço automático. A posição
  é restaurada pelo produto/cabeçalho que o operador estava lendo, e não só
  pela coordenada de rolagem, pois recolher outro grupo pode alterar a altura.
- Rascunhos, expansão e confirmações transitórias estão separados por usuário
  e segmento. Rascunhos antigos sem identificação permanecem no navegador,
  sem exclusão ou atribuição automática a outro usuário; eventual existência
  é informada. Nunca são usados para marcar revisão ou gravar escolhas sozinhos.
- Somente Descartáveis possui famílias hoje (18 agrupamentos auditados, além
  do residual quando necessário). O registro existente foi organizado por
  categoria, preservando IDs e regras atuais. Interface e fluxo de revisão
  usam metadados de categoria/família, sem testar o nome Descartáveis. Testes
  exercitam uma segunda categoria com famílias sem duplicar o comportamento.

### Persistência compartilhada — 0144 aplicada em 07/12/2026

Não existia perfil de navegação persistente por usuário no cadastro anterior.
Sessões não atendem troca de login/computador; usar logs de auditoria como
preferência mutável misturaria navegação com decisões comerciais. Por isso foi
criada uma tabela pequena `ContextoAssociacoesUsuario`, uma linha por usuário,
com último segmento, chave do grupo e atualização. **0144 aplicada no Neon após
autorização específica**, sem preencher contextos ou revisões. Leitura compartilhada
habilitada no notebook após reinício somente da instância habitual da porta 8000.
Desktop e Render utilizarão o contexto quando receberem este código compatível;
o banco já é compartilhado, sem necessidade de reaplicar a migration.

- Migration aditiva, sem carga automática: PK do usuário, FK do segmento,
  grupo e data. Nenhuma permissão nova; reutilizar acesso de consulta à página
  para gravar somente o contexto do próprio usuário, com autenticação e CSRF.
- Revisões continuam exclusivamente na estrutura da 0143. A tabela nova não
  contém vínculos, escolhas de produtos ou flags de revisão.
- Recuperar contexto junto à consulta existente de segmentos, com associação
  filtrada pelo usuário: não acrescenta ida ao Neon na abertura. Atualizações
  de contexto são assíncronas, agrupadas durante navegação rápida e enviadas
  apenas quando mudam; digitar quantidades/marcações não consulta o banco.
- A preferência compartilhada prevalece sobre cópia local antiga. Na primeira
  ativação, se ainda não houver preferência compartilhada, a memória local do
  próprio usuário pode iniciar seu contexto, sem copiar dados de outro usuário.
- FKs no banco mantêm compatibilidade com exclusão legítima por código anterior:
  usuário removido elimina só seu contexto; segmento removido deixa referência
  nula, com retorno seguro a um segmento existente. Não muda proteções comerciais.
- Aplicação/reversão testadas em PostgreSQL descartável. Reversão com contextos
  gravados é bloqueada para preservar os dados até autorização específica.
- Procedimento aplicado após autorização: backup recuperável atual, confirmar hash/plano da
  0144 como única pendência, aplicação restrita sem `post_migrate` geral,
  verificar tabela vazia, índices/FKs e permissões anteriores; reiniciar somente
  o servidor habitual. Não reaplicar a 0143 nem preencher revisões/contextos em lote.

Evidências técnicas e visuais desta etapa ficam em
`artifacts/continuidade-revisoes-20261207/`, fora da publicação.

Validação: 50 testes consolidados de integração/regressão aprovados, incluindo
navegador real em 1366, 390 e 320 px, fechamento/reabertura, nova sessão, outro
perfil de navegador, isolamento de rascunhos e preferências, revisão rápida,
progresso integral e falhas. Checagens adicionais de rolagem manual e rascunhos
passaram após os ajustes correspondentes, sem enfraquecer as verificações.
Suíte habitual: 106/106 aprovados em PostgreSQL descartável. Os testes de
gravação não utilizaram o Neon. A estrutura nova foi aplicada e revertida somente
no banco descartável, inclusive com exclusão legítima pelos modelos anteriores.

Leitura anterior à aplicação: somente a 0144 pendente; 0143 aplicada com hash
original. Medição anterior da página: oito comandos SQL e mediana de 1,172 s em cinco
execuções aquecidas (processamento/render Django, sem transporte/pintura do
navegador). Mantidas as oito consultas da referência anterior de 1,218 s;
não se afirma ganho estatístico. A consulta agrupada do contexto, quando a
tabela estiver habilitada, também não acrescenta round trip, conforme teste
isolado com e sem a tabela disponível. Não há consulta por família.

SHA-256 normalizado LF da 0144 aplicada:
`f1e482815992426938b80e9ccb0bf93ce3cf6772628a77c6c260cdb188581f53`.
Após a aplicação autorizada, o compartilhamento entre notebook, desktop e
Render requer o código compatível nesses ambientes, na futura publicação.
Não executar a migration novamente em cada computador: o banco é compartilhado.

Aplicação efetiva da 0144: backup novo
`db_backups/antes-0144-20261207T074425Z/neon.dump`, restaurado em PostgreSQL
descartável com 113 tabelas e gatilhos coincidentes. Executor restrito ao hash
e plano exclusivos, mesma transação com comparação dos dados antes/depois,
sem `post_migrate` geral. Nenhum registro anterior alterado: preservadas as
153 associações, 261 exceções e quatro revisões existentes, além de preferências,
usuários, permissões, gatilhos e todas as demais tabelas. Conferidos dois índices,
PK do usuário e duas FKs válidas. Somente um content type e um registro de
migration acrescentados; tabela inicialmente vazia, nenhum teste gravado no Neon.

Conferência após ativação: registro único da 0144 e nenhuma migration pendente.
Interface habilitada para o usuário habitual; cinco GETs autenticados por
RequestFactory em transação somente leitura mantiveram oito comandos SQL,
com mediana de 1,289 s de processamento/render Django. Não inclui transporte
HTTP/pintura do navegador e não é apresentado como ganho de desempenho.
Evidências privadas em `artifacts/ativacao-contexto-20261207/`. Testes existentes
reaproveitados após conferir identidade dos fontes: isolamento entre usuários,
troca de sessão/computador e preservação de rascunhos sem concluir revisões.
Sem alterações funcionais novas, commit, push ou deploy nesta aplicação.

## Revisão persistente de categorias e famílias — 07/12/2026

**Migration 0143 aplicada ao Neon em 07/12/2026**, após autorização específica,
backup novo restaurado e conferência do hash revisado. Funcionalidade habilitada
no sistema completo local da porta 8000, aguardando validação visual e operacional.
Nenhum vínculo comercial foi alterado e nenhum grupo foi marcado automaticamente.
Commit, push e publicação desta etapa permanecem sem autorização.

- Cada grupo mostra “✓ Revisado” (verde-claro/verde-escuro) ou “A revisar”
  (amarelo-claro/texto escuro), sem substituir afinidades nem contagens.
- Salvar um grupo confirma sua revisão na mesma transação dos vínculos. Sem
  mudanças, a ação “Marcar como revisado” registra somente a conferência.
  A confirmação abrange o grupo inteiro, inclusive páginas/filtros ocultos;
  a interface explica esse alcance. Pesquisa não amplia os IDs alterados.
- Uma tabela `RevisaoAssociacaoComercial` guarda segmento, categoria, chave da
  família (vazia para categoria), responsável, data, assinatura e fotografia
  dos IDs elegíveis, afinidade e exceções. Não contém preços nem estoque.
- Entrada/saída de produtos ativos no grupo, mudança de categoria/família,
  afinidade, exceções ou elegibilidade do segmento/categoria invalidam a
  assinatura atual: o grupo volta a “A revisar”. Alterações de saldo/preço não
  desfazem uma conferência comercial. Se a configuração retornar exatamente à
  fotografia já conferida, a evidência continua válida para essa fotografia.
- Uma família não conclui as demais. A última família confirmada conclui a
  categoria somente se todas as famílias atuais estiverem conferidas, gravando
  também a fotografia da categoria. Se uma família inteira deixar o catálogo,
  a categoria pede confirmação da nova composição; as demais revisões válidas
  permanecem preservadas. Não há revisão automática pelo número de vínculos.
- Reutilizados permissão `configurar_associacoescomerciais`, bloqueio do
  segmento, token de concorrência, CSRF, feedback de processamento, rascunhos,
  paginação e auditoria `LogEntry`. Registros de revisão, inclusive os sem
  mudança de vínculo, têm responsável/data e evento explícito de conferência.
- IDs são agregados na consulta existente de contagens. Uma única consulta
  adicional lê as assinaturas do segmento, independentemente de quantos grupos
  existam. Nenhum carregamento foi acrescentado a Vendas/Pedidos ou ao motor.

### Aproveitamento da auditoria anterior

Leitura do Neon identificou 66 eventos de associações: 20 da carga automática
`carga_inicial_v1`, 3 de configuração pela interface e 43 de checkboxes. Foram
localizados vínculos alterados manualmente em 38 grupos do catálogo ativo,
principalmente Açougue, Balneário e Bar. O detalhamento privado está em
`artifacts/revisoes-comerciais-20261206/grupos-auditoria.csv`.

Esses eventos comprovam alterações de produtos/categorias, mas não registram
o escopo integral conferido nem salvamentos sem mudanças. Portanto, **nenhum
grupo será convertido automaticamente em Revisado**. Configuração inicial e
vínculo herdado nunca são usados como evidência de conferência. Todos os vínculos
existentes ficam preservados; revisar novamente não exige refazer as escolhas.

### Procedimento de implantação — aplicado após autorização

1. Conferir backup recuperável atual e a versão compatível nos ambientes.
2. Revisar o hash da 0143 e o plano completo, exigindo exclusivamente essa
   pendência e a 0142 já aplicada. Aplicar com executor restrito à 0143, sem
   `--fake` e sem emitir `post_migrate` geral para metadados antigos.
3. A migration é aditiva: uma tabela inicialmente vazia, chave única por
   segmento/categoria/família, três FKs, seus índices e um content type.
   Não cria permissões nem altera usuários, grupos ou associações.
   FKs no próprio PostgreSQL removem revisões em exclusões legítimas dos pais
   (segmento/categoria) e preservam o registro com autoria nula se o usuário
   for legitimamente removido, inclusive por código anterior.
4. Conferir estrutura/quantidades e reiniciar somente o servidor habitual
   da porta 8000. Antes da migration, a página informa a pendência e continua
   permitindo o fluxo anterior de vínculos, sem simular revisão persistida.
5. Reversão vazia é testada. Havendo revisões, reversão é bloqueada para evitar
   perda; preservar/exportar e obter autorização antes de remover a tabela.
   O código anterior continua compatível com a tabela adicional.

Aplicação efetiva: backup `db_backups/antes-0143-20261207T055410Z/neon.dump`,
restaurado em PostgreSQL descartável com 112 tabelas e gatilhos coincidentes.
Conferidos cinco índices, PK, unicidade do grupo e três FKs válidas (duas CASCADE,
uma SET NULL). Nenhuma permissão, usuário ou grupo foi alterado. Acrescentados
somente um content type e um registro de migration; dados anteriores conferidos
por hashes na mesma transação e integralmente preservados. Tabela inicialmente
vazia; nenhum grupo recuperado automaticamente. Não reaplicar em outro computador,
pois o Neon é compartilhado. Houve uma tentativa revertida antes do commit por
releitura necessária do plano do verificador; a reversão foi confirmada, o
verificador foi corrigido e há um único registro efetivo da 0143.

Evidências privadas em `artifacts/ativacao-revisoes-20261207/`. Relação dos 38 grupos
com evidências anteriores organizada por segmento/categoria/família em
`grupos-evidencias.csv` e `grupos-evidencias.txt`: Açougue 15, Balneário 14 e Bar 9.
Essas evidências continuam parciais e não foram usadas para preencher revisões.

### Diagnóstico das preferências já publicadas

Somente leitura: no notebook, a variável está efetivamente habilitada e as
respostas de oportunidades de Vendas e Pedidos para a cliente 701 retornaram
`preferencias_habilitadas=True`, acesso de gestão/consulta e a mesma URL de
preferências. Nenhuma preferência de teste foi criada no Neon. Essa evidência
é do ambiente local; não comprova o valor da variável no Render ou desktop.

### Validação desta entrega

- 25 testes focados aprovados, incluindo aplicação/reversão da migration,
  permissões, compatibilidade das FKs com código anterior, auditoria atômica,
  persistência, troca de segmento, grupo/categoria vazia sem mudanças,
  todos/alguns/nenhum vínculo, pesquisas, composição alterada e famílias parciais.
- Navegador real em PostgreSQL descartável: 1366, 390 e 320 px, sem extrapolar
  a largura. Confirmados processamento, sucesso, estados e persistência após
  recarga. Capturas privadas em `artifacts/revisoes-comerciais-20261206/`.
- Suíte habitual de regressão: 106/106 aprovados. Não é aprovação de publicação
  do candidato: commit, manifesto e gate de publicação aguardam autorização.
- Neon, somente leitura, cinco execuções aquecidas no mesmo segmento: mediana
  da view publicada 1,063 s e nova 1,056 s, sete comandos SQL em ambas enquanto
  a 0143 está ausente. A comparação usa a view publicada com o template atual;
  não representa carregamento completo no navegador nem ganho significativo.
  Com a tabela instalada no banco isolado, são dez consultas contra nove sem
  leitura de revisões; criar outras 20 categorias manteve as mesmas dez.
- A consulta ao schema é feita uma vez por processo; após aplicar a migration
  autorizada, reiniciar o servidor para atualizar essa detecção.
- SHA-256 normalizado LF da 0143 preparada:
  `10bbd6e533c63f730137ca3038dbf952d6ff13d8e99efdd7007bb691aa85c612`.
  Consulta anterior à ativação: somente essa migration pendente, tabela ausente.
  Após a aplicação: tabela presente, registro único da 0143 e nenhuma pendência.
- Comparação efetiva antes/depois da ativação, mesma página/segmento e cinco
  execuções aquecidas no Neon: 7 → 8 comandos SQL; medianas 1,065 s → 1,218 s
  (+0,152 s, aproximadamente 14,3%). O custo é a única consulta agrupada de
  revisões do segmento; não existe consulta por grupo. Inclui leitura e render
  Django, sem medir transporte HTTP/pintura do navegador. Nenhuma otimização
  adicional ou mudança funcional foi feita nesta aplicação.

## Inteligência Comercial Adaptativa — proposta de 06/12/2026

**Situação:** migration 0142 aplicada no Neon em 06/12/2026, após autorização
específica e backup recuperável; funcionalidade habilitada somente no notebook
para validação operacional. Base publicada e validada em
produção, conforme confirmação do proprietário:
`c5dc662bfb5198dbe45d912924e92b85799306ca`. A implementação foi autorizada após
aprovação do diagnóstico; a publicação do código ainda depende de autorização
específica. O layout operacional aprovado permanece
como base. A captação de demandas continua somente planejada.

### Aplicação autorizada da 0142 — 06/12/2026

Backup novo restaurado em PostgreSQL descartável: 110 tabelas e gatilhos
coincidentes com a fotografia de origem. A aplicação usou exclusivamente o
comando restrito e o hash normalizado revisado, sem `post_migrate` geral.
Conferidos: duas tabelas vazias, 11 índices, 17 restrições (sete FKs válidas),
um novo gatilho de auditoria, dois content types e seis permissões. Nenhum acesso
foi concedido a usuários/grupos. Registros, associações, metadados anteriores e
gatilhos de estoque foram preservados; nenhuma migration ficou pendente.

`PREFERENCIAS_COMERCIAIS_HABILITADAS=True` foi persistido somente no `.env` do
notebook, mantendo ajustes de inventário e estoque físico habilitados. Somente
o servidor habitual da porta 8000 foi reiniciado. Usuário habitual possui a
permissão necessária; não houve criação automática de preferências ou eventos.
Render/desktop permanecem sem ativação/código novo e não respeitam futuras
preferências enquanto não forem atualizados; a validação atual é local.

Medição no Neon, cliente #701, três pares alternados na mesma fotografia somente
leitura: Vendas à vista 0,7861 → 0,7918 s; a prazo 0,7873 → 0,7984 s; Pedidos à
vista 0,7877 → 0,7878 s; a prazo 0,7844 → 0,7884 s. Cinco consultas de negócio
antes/depois. Inclui helper JSON, não transporte HTTP, middleware ou renderização.
Mesmos produtos/preços entre módulos, com tabelas de preferências/eventos vazias.
Evidências privadas em `artifacts/ativacao-preferencias-20261206/`; backup em
`db_backups/antes-0142-20261206T211334Z/`. Nenhum commit, push ou deploy realizado.

### Refinamento visual local — 06/12/2026

Seção dos cards renomeada para **Preços e apresentação**, com tipografia maior,
texto escuro, conversão e preços principais em negrito; embalagem, equivalente
unitário e avulso continuam distintos, à vista e a prazo. Classificação,
ampliação/recuperação e evidências históricas permanecem no motor, mas deixam de
ser apresentadas nessa seção operacional.

Formulários com título destacado, produto em negrito, cliente abaixo, prazo largo,
seletor de família em largura total e confirmação/cancelamento lado a lado.
Não há campos Motivo ou Decisão do operador. Novas decisões dessa interface são
auditadas automaticamente como origem **operador**, com motivo vazio, nunca como
recusa expressa do cliente. Auditoria histórica e motivos anteriores são
preservados. Regras, banco e migration 0142 não foram alterados. Testes de
gravação somente no PostgreSQL descartável; evidências em
`artifacts/preferencias-visual-20261206/`.

### Auditoria funcional final — 06/12/2026, publicação autorizada

Layout congelado, sem refinamentos adicionais. Na rodada final foram aprovados
**16 testes específicos em 53,449 s**, com todas as gravações em PostgreSQL
descartável. Cobertura: persistência após recarregar, compartilhamento entre
Vendas/Pedidos, expiração no motor dos dois módulos (inclusive instante exato),
reativação individual, exclusão parcial/total de família, isolamento de clientes,
concorrência, reenvio, permissões/CSRF, rollback e atualização dos contadores.
Uma seleção familiar que contém produto já ausente por compra recente não reduz
indevidamente a contagem. Produto restrito foi lançado manualmente em rascunho,
sem gravar venda/pedido, alterar estoque ou remover a preferência. Sugestões
habituais e máscara das dez compras foram preservadas.

Também aprovados os **106 testes habituais em 74,326 s**, `pip check` e Django
check com RuntimeWarning tratado como erro. As evidências anteriores de motor,
migration e interface permanecem preservadas; as contagens de rodadas têm
sobreposição e não devem ser somadas como testes únicos. Preflight do comando
versionado `publicar_cancelamento --plan` no Neon, somente leitura: nenhuma
migration pendente e build liberado. Nenhuma nova migration foi aplicada ou
preferência de teste criada no Neon. Evidências finais:
`artifacts/auditoria-final-preferencias-20261206/`.

O gate de regressão não aprova um novo SHA de publicação: revisão final do diff,
manifesto e integridade da candidata limpa/versionada seguem o procedimento
habitual, somente com autorização de commit/publicação. Não atualizar hashes
automaticamente para contornar essa barreira. Nenhum commit/push/deploy ocorreu.

Publicação do pacote completo autorizada após a auditoria final, incluindo os
refinamentos visuais aprovados. Preparação restrita aos arquivos da etapa;
migration 0142 apenas versionada, sem reaplicação no Neon. Ativação de Render e
desktop permanece uma ação posterior ao push, conforme o procedimento abaixo.

### Habilitação após a publicação — Render e desktop

1. Publicar o pacote completo com o arquivo da 0142, sem reaplicá-la. Conferir
   o novo SHA no remoto e no Render Live. O preflight local já reconhece a 0142
   aplicada; não ampliar a lista de migrations autorizadas para permitir outras.
   Evitar redeploy de código antigo que desconheça a 0142 registrada no Neon.
2. **Render:** após estar no código compatível, definir somente
   `PREFERENCIAS_COMERCIAIS_HABILITADAS=True` em Environment. Salvar a alteração
   e acompanhar o reinício/deploy da mesma versão até Live. Preservar as demais
   variáveis, build/start, estoque físico, ajustes e configurações existentes.
   Isso é procedimento futuro; não houve acesso ou alteração remota nesta auditoria.
3. **Desktop:** na pasta oficial existente, conferir o Git. Se houver alterações,
   parar e preservá-las. Com pasta limpa, seguir `docs/git-publicacao.md`:

   ```powershell
   git status --short --branch
   git switch preparacao/publicacao-marco-zero
   git pull --ff-only origin preparacao/publicacao-marco-zero
   git rev-parse HEAD
   ```

   Conferir o mesmo SHA publicado e incluir/atualizar somente
   `PREFERENCIAS_COMERCIAIS_HABILITADAS=True` no `.env` local, sem expor seu
   conteúdo ou alterar as outras configurações. Reiniciar apenas o servidor
   habitual e atualizar o navegador. Não executar `migrate` nem recriar tabelas.
4. Permissão de edição/reativação:
   `estoque.gerenciar_preferenciascomerciais`; consulta pode usar
   `estoque.view_preferenciacomercialcliente`. O usuário habitual já teve seu
   acesso confirmado na ativação local; outros usuários/grupos só devem receber
   acesso se autorizados. Nenhuma permissão foi atribuída automaticamente.
5. As preferências reais já registradas estão no Neon compartilhado: não precisam
   de cópia, carga ou nova classificação. Após habilitar, conferir a mesma
   preferência em Vendas/Pedidos sem alterá-la como teste. A validação deverá
   incluir os contadores e a disponibilidade do lançamento manual, sem finalizar
   operações reais para comprovação técnica.

Até a publicação/habilitação, a configuração do notebook permanece ativa, mas
os demais ambientes não devem ser considerados adaptativos. A auditoria local
não confirmou acesso direto ao desktop nem as variáveis efetivas do painel
Render; sua conferência será parte da ativação autorizada.

### Entrega local preparada — preferências e recusas individuais

- Ações **Suspender oferta** (âmbar) e **Não oferecer mais** (vermelho) diretamente
  visíveis em uma linha compacta, sem menus, preservando Remover/Incluir e os
  detalhes de preços. Confirmação mostra cliente/produto, prazo quando aplicável,
  motivo opcional e origem declarada (cliente/operador).
- Gestão no cabeçalho do próprio painel, com pesquisa, páginas e reativação.
  Lotes familiares exigem conferir/selecionar os produtos atuais. Restrições mais
  fortes são preservadas e auditadas como preservação, inclusive no reenvio do lote.
- Estado atual em `PreferenciaComercialCliente`, eventos em
  `EventoPreferenciaComercial`. Migration **0142_preferencias_comerciais** cria
  somente as duas tabelas, suas constraints/FKs, uma função e um trigger de
  imutabilidade dos eventos. As FKs no banco permitem exclusões legítimas pelo
  código anterior, preservando IDs/autoria histórica dos eventos.
- Metadados criados apenas para os dois modelos: dois content types e seis
  permissões (incluindo a permissão específica de gerenciar preferências).
  Não alterar metadados antigos, grupos, usuários ou conceder permissões.
- `PREFERENCIAS_COMERCIAIS_HABILITADAS` inicia **False**. Com isso, a aplicação
  não consulta tabelas ainda ausentes no Neon nem exibe as ações persistentes.
  Não houve edição do `.env` operacional, aplicação no Neon ou carga inicial.
- O serviço usa associação filtrada por cliente na consulta de candidatos,
  aproveitando a unicidade cliente/produto para ler estado/versão e filtrar sem
  nova ida ao banco. Mantém sugestões habituais, dez notas, preços e estoque.
- Gravações têm permissão, CSRF, transação curta, lock por cliente sem bloquear
  inserções por FK, versão esperada e UUID idempotente. Sucesso só após resposta;
  confirmação perdida admite o mesmo reenvio sem duplicar eventos. Falha de
  auditoria reverte o estado; respostas antigas não alteram o novo cliente.
- Enter nos campos da confirmação não lança produtos. Atualizações iniciadas
  antes de salvar não podem recolocar oportunidade recém-suspensa. Não registrar
  automaticamente oferta, recusa ou venda a partir de dispensa/abandono.

### Procedimento restrito para futura aplicação da 0142

**Não executar agora.** Antes da aplicação autorizada: confirmar backup atual
recuperável e procedimento de restauração, revisar o diff e o hash normalizado
LF da 0142, verificar compatibilidade e que somente ela está pendente. Nenhum
comando abaixo concede a autorização que falta.

```powershell
venv\Scripts\python.exe -B manage.py aplicar_preferencias_comerciais
venv\Scripts\python.exe -B manage.py aplicar_preferencias_comerciais --aplicar --sha256 HASH_REVISADO_DA_0142
```

SHA-256 da 0142 preparada, normalizando CRLF para LF:
`ee11d64831904c45023fa0eb4ab23084dbfa8e96ce468ee1e959fe3aee849061`.
Se o arquivo mudar, revisar novamente; não renovar o hash para contornar recusa.

O primeiro comando é somente leitura. O segundo exige autorização específica e
o SHA-256 revisado, recusa qualquer outra migration/dependência pendente, usa o
mesmo advisory lock do procedimento existente e aplica somente a 0142 em uma
transação. Não usa `--fake` nem emite `post_migrate` geral. Confere tabelas vazias;
reexecução após sucesso não reaplica. Não habilita configuração nem concede acesso.

Após aplicação: conferir FKs, constraints, trigger, metadados/permissões e
preservação dos dados; autorizar responsáveis e habilitar a configuração local
para validar no sistema completo da porta 8000, reiniciando somente sua instância
habitual. Render/desktop anteriores permanecem compatíveis com tabelas vazias,
mas **não respeitam preferências** enquanto não receberem o código novo. Tratar
esse alcance explicitamente durante a validação local, antes de uso geral.
Não executar ajustes de dados, relatórios demonstrativos ou novas cargas.

Contingência: com tabelas ainda vazias, reversão foi ensaiada no banco isolado.
Com decisões existentes, a reversão é bloqueada para não apagar estado/auditoria.
Não desligar a flag após uso como se fosse contingência transparente: isso
retiraria a filtragem. Preservar as decisões e o código compatível; se necessário,
interromper oportunidades temporariamente e manter o lançamento manual.

### Diagnóstico da arquitetura existente

- `static/estoque/oportunidades-comerciais.js` já é compartilhado entre Vendas e
  Pedidos. `dispensar()` somente acrescenta o ID a um `Set` local, atualiza os
  contadores e avança o atendimento. Não existe gravação de recusa. Reduzir a
  quantidade a zero usa esse mesmo caminho local e deve continuar assim.
- O estado local continua ao atualizar/reabrir o painel enquanto mantida a
  instância do mesmo cliente; troca de cliente limpa as dispensas. Uma nova
  página não conhece essas decisões. Isso não é preferência persistente.
- `estoque/services/recomendacoes_clientes.py` centraliza sugestões habituais,
  máscara das dez notas, associações, recuperação, ampliação, apresentações,
  preços e saldo. O filtro persistente deve entrar nesse serviço, antes da
  ordenação, categorias/famílias e paginação, inclusive com `completo=1`.
- `estoque/views.py` já entrega oportunidades aos dois módulos pelo helper
  `_resposta_oportunidades_comerciais`. Os templates de Vendas/Pedidos adaptam
  o mesmo painel ao lançamento normal; nenhum mecanismo paralelo é necessário.
- `ExcecaoProdutoSegmento` configura associações por segmento, não por cliente;
  não deve receber recusas individuais. Não foi localizada estrutura existente
  de preferência/recusa por cliente e produto nos modelos examinados.
- As associações usam transação, token de versão e `django.contrib.admin.LogEntry`
  com antes/depois. Reaproveitar esses padrões. `EventoVenda` é específico de
  notas; não serve de armazenamento para uma decisão anterior à existência da
  venda ou tomada em um pedido. O log administrativo também não deve virar
  tabela consultada pelo motor a cada atendimento.

### Regras da primeira etapa proposta

| Ação explícita | Alcance | Persistência e duração |
| --- | --- | --- |
| Remover deste atendimento | Somente oportunidade local do cliente atual | Sem nova escrita, preservando o comportamento existente |
| Suspender por 15, 30, 60 ou 90 dias | Cliente + produto, em qualquer segmento e apresentação | Até o instante de expiração informado |
| Não oferecer mais | Cliente + produto, em qualquer segmento e apresentação | Sem prazo; reversível pelo operador autorizado |
| Reativar | Retira somente a restrição individual escolhida | Não força o produto a voltar às oportunidades |

A suspensão é global **nas oportunidades daquele cliente**, incluindo
recuperação e ampliação em Vendas/Pedidos. Não modifica sugestões habituais,
cadastros, associações comerciais, outros clientes ou venda manual. Nesta etapa,
não ampliar silenciosamente a filtragem às sugestões habituais.

Manter a identidade por `produto_id`, sem distinguir UN/PCT/CX do mesmo produto
nem presumir que outros IDs com nomes parecidos sejam o mesmo artigo. Combinar
múltiplos segmentos sem duplicar produtos e aplicar todas as exclusões antes de
“Ver mais”. Uma compra manual não cancela automaticamente uma preferência.

A máscara das dez compras e as demais elegibilidades continuam obrigatórias.
Reativar ou expirar uma suspensão não supera compra recente, inatividade,
exclusão cadastral, associação aplicável, preço/apresentação inválidos ou falta
de quantidade vendável. A operação manual preserva suas próprias validações.

Ausência de compra, card exibido, clique em Remover local, quantidade zerada,
fechamento de painel e abandono de operação **não comprovam recusa do cliente**.
Registrar motivo e origem da decisão persistente, distinguindo manifestação
declarada do cliente de decisão comercial do operador. Não treinar prioridades
ou criar bloqueios automaticamente com esses sinais ambíguos.

### Estrutura de dados — migration aditiva preparada

Implementação local: duas tabelas pequenas e específicas, sem alterar vendas, pedidos,
financeiro, estoque, segmentos ou associações existentes.

| Estrutura proposta | Conteúdo e finalidade |
| --- | --- |
| `PreferenciaComercialCliente` | Uma linha por cliente/produto, com estado `suspenso`, `nao_oferecer` ou `liberado`, `expira_em`, motivo/origem da decisão, responsável, datas e versão. Ausência de linha significa nenhuma restrição individual. Estado atual evita percorrer eventos históricos no motor. |
| `EventoPreferenciaComercial` | Histórico de suspender, substituir preferência e reativar: cliente/produto, usuário autenticado, operador de atendimento quando identificado, data do servidor, motivo, origem Vendas/Pedidos e estado antes/depois. ID próprio do evento e UUID da solicitação permitem identificar reenvios e futura correlação com abordagens. Eventos não são sobrescritos pela alteração do estado atual. |

A segunda tabela é justificada pela trilha consultável de decisões/reversões;
não criar simultaneamente outra cópia dessa mesma auditoria no `LogEntry`.
Reutilizar o padrão de autoria/transação existente, sem transformar eventos em
fonte de estado corrente. Registrar somente decisões explícitas nesta entrega;
não implementar agora o restante da telemetria comercial.

Garantias a preparar na migration e no serviço:

- Unicidade de `(cliente, produto)`; índice único atende à consulta por cliente e
  ao teste de existência por produto. Avaliar outro índice somente com plano e
  volume demonstrando necessidade, sem criar índices preventivos redundantes.
- Constraint de estado/data: somente suspensão exige expiração; `nao_oferecer`
  e `liberado` não têm expiração. Prazos permitidos validados no servidor, não
  aceitos livremente do navegador. Datas timezone-aware, armazenadas em UTC;
  proposta: N dias a partir da confirmação no servidor, com data/hora local
  visíveis e expiração quando `agora >= expira_em`.
- Suspensão vencida deixa de filtrar pela própria consulta. Não precisa de tarefa
  agendada, escrita durante GET ou limpeza de histórico. Reativação grava estado
  liberado e evento; não apaga decisões anteriores.
- Estado atual e evento gravados em uma transação curta; bloqueio/versionamento
  para concorrência e unicidade de `(solicitacao_uuid, cliente, produto)` nos
  eventos impedem duplo envio, inclusive em lotes com vários produtos. Conferir
  o conteúdo da solicitação ao reutilizar UUID; um conflito não pode sobrescrever
  silenciosamente a decisão de outro operador.
- Autor vem de `request.user`; operador selecionado é validado pelo servidor,
  nunca aceito como substituto da autenticação. Prever permissão específica para
  gravar/reverter preferências; não conceder acesso automaticamente a grupos ou
  usuários existentes. Remoção local mantém as permissões atuais do atendimento.
- Definir FKs e ações **no PostgreSQL**, considerando também código antigo que
  desconhece as tabelas novas. Preferências correntes podem acompanhar exclusão
  legítima do cliente/produto; eventos devem preservar referências históricas
  mínimas quando uma FK for anulada. Não introduzir bloqueios novos a exclusões
  legítimas nem enfraquecer as proteções existentes de vendas/dívidas/histórico.
  Preservar autoria auditável também se uma conta de usuário for removida.

A migration aditiva 0142 está preparada e foi ensaiada em banco isolado; não
foi aplicada ao Neon compartilhado. As tabelas iniciam vazias:
ninguém recebe preferência, suspensão ou classificação automaticamente. Preparar
aplicação/reversão em PostgreSQL descartável, compatibilidade com a versão
publicada e metadados/permissões novos pelo procedimento já existente. Não
executar a migration no Neon sem autorização específica e recuperação validada.
Reversão após uso deve preservar/exportar decisões e auditoria; remover as
tabelas com dados não constitui contingência segura.

Sequência futura: testar o pacote/migration, obter autorização específica para
o Neon, criar tabelas vazias, publicar código compatível e alinhar notebook,
desktop e Render antes de habilitar decisões persistentes. Código antigo pode
funcionar com tabelas vazias, mas não respeita preferências já registradas.
Após uso, contingência deve preservar o filtro e a consulta das decisões; se
isso não for seguro, suspender temporariamente as oportunidades, mantendo venda
manual e demais operações, em vez de voltar silenciosamente a oferecer tudo.

### Interface — ampliar ações sem reconstruir o painel

- Preservar o clique rápido de **Remover** e a posição de **Incluir**. Manter
  **Suspender oferta** e **Não oferecer mais** diretamente visíveis, em linha
  compacta âmbar/vermelha, sem menus ou setas. Não impor confirmação extra a toda
  remoção local. Suspensão apresenta os quatro prazos; ações persistentes
  deixam explícitos cliente, produto, alcance e motivo antes de confirmar.
- Mostrar “Salvando...” e impedir reenvio enquanto aguarda a resposta. Somente
  após sucesso efetivo remover o card/atualizar contadores e avançar o foco. Em
  erro, manter os dados e permitir tentar novamente; venda/pedido ficam livres.
- Dentro do próprio painel, disponibilizar **Produtos suspensos / Não oferecer**,
  carregado somente quando aberto, com pesquisa/paginação, prazo, motivo, autoria
  e Reativar. Pode mostrar restrições de produtos agora indisponíveis, sem
  transformá-los em ofertas operacionais.
- Após reativação, consultar a elegibilidade pelo mesmo serviço centralizado,
  usando preços e saldo atuais, antes de recolocar uma oportunidade. Se ela não
  for elegível, confirmar a reativação e explicar por que não voltou à lista;
  nunca reutilizar cegamente um card antigo.
- Preservar scroll, categoria, foco, quantidades, itens lançados e contadores.
  Diferenciar dispensa local de restrição salva, sem contar gravação falhada
  como recusa. Respostas de outro cliente não podem alterar o painel atual.
- Sem conexão, não simular preferência salva nem enfileirar decisões silenciosas:
  explicar a indisponibilidade e manter remoção local e lançamento normal.

### Família inteira — viabilidade e limite seguro

As 18 famílias atuais existem apenas no mapa versionado de IDs de Descartáveis,
em `familias_comerciais.py`. Não há entidade de família com identidade persistente
nem cobertura automática de outras categorias. `Família a revisar` é grupo de
pendência, não uma família comercial a bloquear. Não inferir famílias por nomes.

É viável reutilizar esse mapa para uma **ação em lote sobre os produtos atuais**:
resolver IDs e categoria no servidor, apresentar quantidade/relação para
conferência e gravar preferências individuais somente para aquele cliente.
Auditar a chave/versão da família, os IDs alcançados e o mesmo UUID de lote.
Produtos já sujeitos a restrição mais forte não devem ter sua proteção reduzida
silenciosamente. A reversão em lote só pode desfazer decisões ainda pertencentes
àquele lote/versão, sem apagar alterações posteriores de outro operador.

Recomendação para a primeira implementação: produtos individuais como núcleo;
ação familiar, se aprovada, como lote explícito com fotografia dos produtos,
sem uma terceira estrutura. Produtos futuros da família não serão bloqueados
automaticamente. Se o objetivo passar a ser uma regra familiar dinâmica que
inclua novos produtos, propor antes cadastro estável de famílias e suas
associações; não persistir apenas um rótulo visual como se fosse chave cadastral.
Nenhuma ação familiar deve bloquear uma categoria completa por aproximação.

### Integração e desempenho

- Serviço pequeno de preferências em `estoque/services`, reutilizado pelo motor
  e endpoints de gravação/listagem/reativação autenticados. Não colocar escritas
  em `_leitura_coerente()` nem nas transações de finalização de vendas/pedidos.
- Excluir preferências ativas na própria consulta de candidatos por associação
  filtrada de cliente/produto e validade temporal, antes de calcular margens e
  intervalos. A unicidade cliente/produto impede multiplicação dos resultados.
  Nos testes isolados, preservou cinco consultas de negócio com 0, 100 e 500
  preferências, sem leitura adicional por produto. Tempos locais não comprovam
  latência no Neon; medições reais da etapa habilitada dependem da autorização
  da migration e da ativação no ambiente compartilhado.
- A fotografia agrupada de versões permanece usada nas decisões e prévias
  familiares explícitas. Ela não acrescenta uma consulta no carregamento normal
  das oportunidades. Autenticação/permissões HTTP não integram a contagem do
  serviço, e não são removidas para ganhar velocidade.
- Zero consulta de preferências na abertura normal de Vendas/Pedidos. Quantidade,
  expansão, avanço e remoção local continuam no navegador. Leitura da gestão
  somente ao abrir; uma requisição explícita por decisão/lote persistente.
- Estado compartilhado entre módulos/terminais após salvar e na próxima consulta
  do painel. Sem polling por produto ou promessa de atualização instantânea em
  outras telas já abertas. Preservar a fotografia consistente, sem cache de
  preço, saldo ou preferências que mantenha suspensões expiradas indevidamente.

### Arquivos envolvidos e validação antes de liberar

Implementação local envolve `estoque/models.py`, a migration aditiva 0142,
`estoque/services/recomendacoes_clientes.py`, novo serviço focado de preferências,
views/rotas de preferências e `static/estoque/oportunidades-comerciais.js`.
`pedido_criar.html` e `vendas_layout_teste.html` apenas adaptarão endpoints e
contexto do operador conforme necessário; associações/famílias existentes não
serão regravadas. Reutilizar os testes do motor e navegador e acrescentar os de
preferências/migration, sem modificar asserções para acomodar regressões.

Validações executadas em banco isolado e a conferir operacionalmente após
autorização no sistema local completo:

1. Remoção local e quantidade zero sem escrita; nenhuma recusa inferida de abandono.
2. Suspensões 15/30/60/90, fronteira exata de expiração, prazo indeterminado,
   reversão e nova suspensão; isolamento entre clientes, segmentos e apresentações.
3. Máscara das dez notas em qualquer categoria/família/página e em `completo=1`;
   sugestões habituais e venda manual preservadas. Reativação não fura elegibilidade.
4. Autenticação, permissões, CSRF, autoria, motivo, reenvio, concorrência, rollback
   se falhar a auditoria, cliente trocado durante resposta e falha de rede.
5. Mesmo estado em Vendas/Pedidos; desktop e celular, foco/scroll, feedback e
   itens já lançados preservados. Nenhuma consulta ao alterar quantidade/expandir.
6. Lote de família, se autorizado: limites por categoria/cliente, IDs sem
   duplicidade, produto não mapeado, reversão seletiva e decisões posteriores.
7. Migration aplicada/revertida somente em PostgreSQL descartável, compatibilidade
   com código anterior, exclusões legítimas e preservação das proteções históricas.
8. Tempos/SQL antes e depois, mesmos clientes Marcila #701 e Márcio #31, mais
   volume crescente de preferências; medir oportunidade e escrita separadamente
   da abertura da tela. Gate habitual antes de publicação autorizada.

### Medição comercial futura e segunda etapa: captação de demandas

Eventos de preferência não são, por si, ofertas comprovadas ou recusas comerciais.
Futuramente, correlacionar abordagem/cliente/produto, responsável, canal, data,
tipo de oportunidade e decisão declarada. **Incluir** significa inclusão no
rascunho, não venda efetiva. Conversão só pode ser apurada por operação finalizada
e válida, considerando cancelamentos/devoluções e evitando atribuição duplicada.
Manter as janelas de 30/60/90 dias e a distinção já aprovada entre compra posterior
associada a oferta e crescimento incremental demonstrado. Não implementar agora
captura automática de ofertas, pontuação aprendida ou relatórios de conversão.

**Segunda etapa, somente registrada:** captar pedidos não atendidos de clientes,
inclusive produtos ainda não cadastrados, com cliente, solicitante/operador,
descrição, apresentação, quantidade/frequência quando informadas, data/canal e
vínculo opcional a produto existente. Consolidar necessidades sem perder as
origens e sem unificar produtos distintos apenas por nome; encaminhar para
pesquisa de fornecedores, cotação, análise de margem/capital e eventual compra
experimental autorizada. Separar demanda real registrada de hipótese de mercado.
Não criar estoque, produto, pedido de compra, integração externa ou aquisição
automática a partir desses registros. Estruturas e interface dessa segunda etapa
serão propostas e autorizadas separadamente.

## Organização visual por famílias comerciais — 05/12/2026

Na administração, apresentar o segmento efetivamente carregado em destaque e
as categorias salvas em ordem de prioridade: Principal, Complementar e Sem
definição; dentro das faixas, ordem alfabética. A edição é explícita, com Salvar
e Cancelar, preservando os dados enquanto o operador apenas consulta.

Organização: **categoria → família comercial → produto**, com expansões
independentes e produtos paginados carregados somente ao abrir/pesquisar.
Produtos específicos e exclusões individuais permanecem em grupos separados.
As contagens distinguem vinculados do catálogo ativo disponível; não representam
estoque físico disponível para venda.

A primeira organização de Descartáveis utiliza um mapa explícito e versionado
de IDs do catálogo auditado em 04/12/2026, em
`estoque/services/familias_comerciais.py`. Os 18 agrupamentos foram preparados
para esta apresentação com base na relação real auditada, sem criar categorias
oficiais ou inferir automaticamente produtos novos pelo nome. Produtos ainda
não mapeados aparecem em **Família a revisar**. Alterações de categoria são
respeitadas: o mapa só se aplica enquanto o produto pertencer a Descartáveis.

Limite desta entrega: famílias são organização visual, não novo cadastro
administrativo. Para mantê-las futuramente pela interface, propor cadastro de
famílias por categoria e associação explícita produto/família, com migration
aditiva sujeita a autorização própria. Não executar essa evolução agora.

Nas futuras oportunidades de expansão, utilizar famílias relevantes e produtos
selecionados, evitando oferecer indiscriminadamente toda uma categoria. Manter
as estratégias documentadas de manutenção, expansão e recuperação, sem alterar
o motor operacional nesta entrega.

## Três afinidades e estratégias futuras — 05/12/2026

Atualização aprovada em 06/12/2026: a configuração operacional é única por
categoria cadastral e, quando existente, família comercial. Não há mais áreas
independentes de produtos específicos ou desvinculados. Todos os produtos ativos
e não excluídos são acessíveis em sua categoria, inclusive os com exceções salvas.
Produtos inativos/excluídos ficam fora dessas listas, sem remover suas associações.

As quatro afinidades existentes são preservadas e editáveis: **Principal**
(verde), **Complementar** (azul), **Seleção individual** (dourado) e **Sem associação**
(cinza). As duas últimas não vinculam automaticamente produtos. O checkbox mostra
o vínculo efetivo; o salvamento administra internamente somente as exceções
necessárias. Inclusões e exclusões já registradas continuam com precedência sobre
a categoria, sem conversão cadastral ou migration. Restaurar a regra da categoria
continua como ação secundária. Um produto aparece uma única vez na configuração
de cada segmento; múltiplos segmentos continuam independentes.

As estratégias abaixo são planejamento para etapa posterior, não alteração das
recomendações operacionais atuais:

| Estratégia | Critério e evidências | Transição e origem |
| --- | --- | --- |
| Manutenção de vendas | Reutilizar `recomendar_produtos_cliente`: a versão anteriormente publicada consulta seis **notas comerciais válidas**; a implementação local amplia para dez, ordenadas por data e ID. Não são dez itens nem dez dias. | Preservar os filtros comerciais, apresentações, preços e disponibilidade já utilizados em Vendas e Pedidos, sem deixar uma lacuna entre a sétima e a décima nota. |
| Expansão de vendas | Produtos nunca comprados pelo cliente, comprovando isso no histórico comercial mais amplo, e elegíveis por categoria Principal, Complementar ou vínculo específico. | Identificar visualmente essas três origens. A primeira compra válida retira o caráter inédito para esse cliente e passa a alimentar o histórico conforme suas regras; a associação global permanece para os demais clientes. |
| Recuperação de vendas | Produtos antes comprados, ausentes das dez últimas notas válidas, cuja frequência e intervalo habitual sustentem uma oportunidade de retomada. | A ausência na janela recente não comprova abandono nem transforma o produto em oportunidade inédita. |

Priorizar poucas oportunidades relevantes, com **Ver mais**, considerando estoque,
preço atualizado, histórico, frequência, margem confiável e competitividade.
Evitar duplicidade entre as três estratégias e entre os segmentos de um cliente.
Prever oportunidades específicas por cliente além das associações por segmento.
Reutilizar um motor central em Vendas, Pedidos, cadastro de clientes, visitas,
rotas e ofertas pelo WhatsApp, preservando a velocidade operacional. Monitorar
futuramente conversão e ampliação do mix conforme as regras de atribuição já
documentadas neste plano. A configuração administrativa desta entrega não altera
as sugestões atualmente utilizadas nem implementa essas estratégias.

## Histórico individual como filtro obrigatório — 06/12/2026

Implementação local autorizada em 06/12/2026, pendente de validação operacional e
publicação autorizada. A janela só muda em produção após a publicação. Nenhuma
associação comercial foi convertida, removida ou criada pelo motor.

### Elegibilidade e classificação

- Qualquer produto presente em pelo menos uma das dez últimas vendas comerciais
  válidas do cliente fica excluído de **todas** as oportunidades desse cliente.
  A regra prevalece sobre categorias, famílias, afinidades, inclusões individuais
  e qualquer combinação de segmentos. Aplicá-la no serviço antes de ordenar,
  paginar, agrupar por categoria ou disponibilizar “Ver mais oportunidades”.
- Selecionar notas distintas, por `data_venda DESC, id DESC`, até a data de
  referência. Com menos de dez vendas, utilizar todas as válidas disponíveis.
  Reutilizar `vendas_comerciais()` para excluir cancelamentos e consumo próprio;
  impedir também que notas sem itens positivos ocupem a janela.
  Não alterar a definição de relatórios financeiros para implementar esse filtro.
- Identificar a compra por `produto_id`, independentemente de UN/PCT/CX ou outra
  apresentação. A máscara de produtos recentes não pode ser derivada somente
  da lista final de sugestões: ela omite produtos por motivos de preço,
  apresentação ou disponibilidade, que não apagam a compra realizada.
- **Recuperação:** há compra válida anterior, não há compra nas dez notas recentes
  e existe evidência de recorrência/intervalo que justifique a retomada.
  Produto ocasional ou com poucas observações não deve ser rotulado como
  abandonado. Preservar evidências e indicar insuficiência quando necessário.
- **Ampliação do mix:** produto elegível pelas configurações dos segmentos e
  sem compra localizada em todo o histórico comercial válido disponível.
  Informar a cobertura: ausência no banco não comprova ausência em períodos
  anteriores ao histórico disponível, nem em itens sem produto identificado.
- Recuperação justificada pelo histórico pode existir fora da afinidade do
  segmento, conforme a diretriz anterior. Não alterar inclusões/exclusões
  administrativas; o filtro por histórico é transitório e específico do cliente.
- Unificar segmentos por ID do produto. Categorias e famílias organizam a
  apresentação de um conjunto já filtrado, sem duplicar ou reincluir produtos.
  Produtos inativos, excluídos, sem estoque utilizável ou sem preço/apresentação
  válidos não devem ser oferecidos imediatamente. Preservar a distinção existente
  entre venda imediata e pedido futuro nas sugestões habituais.

### Integração local

#### Painéis separados e abordagem compacta — 06/12/2026

Vendas e Pedidos possuem acessos independentes: **Sugestões de produtos** mantém
os produtos habituais; **Oportunidades comerciais**, em roxo `#783EB0`, abre
diretamente seu painel, sem abas internas. O componente de oportunidades é
compartilhado, carregado apenas após o clique, e utiliza os mesmos serviços de
leitura e os fluxos normais de inclusão dos módulos.

Uma única resposta sob demanda traz o conjunto elegível, já filtrado pelas dez
notas. Categorias expansíveis mostram cinco produtos inicialmente e permitem
expandir localmente. Quantidades, dispensas, avanço para a próxima categoria e
contadores não consultam o banco. Preços e estoque são uma fotografia dessa
consulta; reabrir, mudar a condição de pagamento ou atualizar explicitamente
renova a leitura. A finalização continua com todas as validações habituais.

A quantidade inicial das oportunidades respeita o valor comercialmente válido
retornado pelo motor, inclusive frações. Saldos inferiores a uma embalagem não
excluem o produto quando as validações normais admitem uma quantidade vendável
representável em três casas decimais. Não se presumem conversões pelo nome.
Permanecem para revisão cadastral, sem correção automática, o Saco Timb #501 e
as 26 embalagens sem conversão suficiente documentadas na auditoria da Marcila.

Incluir adiciona somente à operação em elaboração. Remover ou reduzir a zero
dispensa somente a oportunidade na abordagem atual, sem alterar associações ou
histórico. Os contadores distinguem restantes, incluídas e dispensadas; o valor
adicional considera os itens efetivamente presentes na operação, acompanhando
alterações e retiradas. O contorno roxo acompanha o próximo produto; ao concluir
uma categoria ela se recolhe e a próxima disponível se abre.

Acabamento operacional: barra de ações de Vendas em uma linha no desktop, com
rótulos compactos e nomes completos nos tooltips; painel de oportunidades mais
estreito, cards compactos e foco protegido do cabeçalho fixo. O reposicionamento
temporário da quantidade da nota é compartilhado pelos dois painéis. Pedidos
reutilizam `mostrarItemPedidoAdicionado`. No Novo Pedido, a lista acompanha as
inclusões pelas oportunidades e permanece na posição alcançada, sem retorno
automático da página; os quatro segundos se aplicam somente ao destaque da
linha. Rolagem manual, categoria e foco no próximo produto são preservados.
Os demais fluxos mantêm o comportamento previamente aprovado.

Leituras operacionais otimizadas em 06/12/2026: sugestões habituais selecionam
as dez notas e seus itens em uma única consulta, trazendo apenas os campos
necessários à apresentação comercial (mais uma leitura agrupada dos controles
físicos quando habilitados). Oportunidades consultam somente os IDs da máscara
recente; categorias, afinidades e exceções são lidas em uma operação agrupada,
mantendo a interpretação em `produtos_efetivos`. Não usar cache de preços/estoque
nem ampliar timeouts como solução de desempenho. Erros de tempo excedido,
sessão e resposta inválida devem ser distintos de indisponibilidade genérica.

1. No serviço `estoque/services/recomendacoes_clientes.py`, extrair uma leitura
   compartilhada das notas recentes e dos IDs comprados. Centralizar o limite
   em dez notas para sugestões habituais e oportunidades, mantendo o contrato
   atual de `recomendar_produtos_cliente` e a apresentação compacta.
2. Reutilizar `associacoes_comerciais.produtos_efetivos()` para a união dos
   segmentos e suas exceções. Combinar esse catálogo com os candidatos do
   histórico para recuperação; aplicar a máscara recente em todas as origens.
3. Consultar histórico amplo de modo agrupado por produto: existência de compra,
   primeira/última data e frequência. Buscar somente uma amostra limitada de
   datas distintas por produto para avaliar intervalos, sem carregar todos os
   itens históricos no Python nem executar consultas por produto.
4. Acrescentar uma função de oportunidades no mesmo serviço, reutilizando
   apresentações, conversões, preços e disponibilidade. Não chamar o relatório
   completo de carteira durante o lançamento: `inteligencia_clientes` contém
   leituras úteis de frequência por cliente, não um classificador pronto de
   reposição por produto. Reutilizar critérios/evidências onde compatíveis.
5. Priorizar poucos resultados e oferecer “Ver mais oportunidades”. Preservar os
   limites visuais atuais das sugestões e o fluxo normal de inclusão. Carregar
   oportunidades somente sob demanda, sem consultas na abertura das telas,
   a cada quantidade digitada ou dentro da transação de gravação.
6. Recalcular a cada consulta e renovar resultados após uma venda concluída
   localmente. Ao reabrir/atualizar, considerar também compras concluídas em
   outros terminais. Não criar flags permanentes de “já comprado”, cache de
   preços/estoques ou consultas repetitivas em segundo plano. Descartar respostas
   de clientes anteriores e preservar a operação se as recomendações falharem.

### Desempenho, riscos e validação proposta

- O caminho habitual usa duas consultas agrupadas; com o controle físico ativo,
  uma consulta adicional busca todos os perfis envolvidos, substituindo as
  consultas individuais anteriores. A ampliação para dez notas aumenta o volume
  de itens lidos, preservando a exibição compacta.
- O caminho completo de oportunidades deve buscar aproximadamente 8–10 consultas
  agrupadas no serviço, conforme o reaproveitamento dos dados: janela/itens,
  segmentos/configurações, catálogo e histórico/frequência. A contagem depende do
  histórico e do controle físico, sem incluir autenticação/infraestrutura HTTP
  nem BEGIN/SET/COMMIT da fotografia de leitura. Medir antes/depois no mesmo
  cenário e conferir planos antes de propor índices; nenhuma migration prevista.
- Avaliar intervalos por datas distintas, sem tratar duas notas no mesmo dia
  como reposições em dias diferentes. Critério inicial conservador: pelo menos
  três datas distintas e tempo sem compra superior a 1,5 vez a mediana dos
  intervalos das seis últimas datas disponíveis. Limites centralizados no serviço;
  não inventar abandono para garantir quantidade de ofertas.
- Cadastros diferentes do mesmo artigo não podem ser unificados por nome ou
  grupo de preços vinculados: esses grupos não comprovam identidade comercial.
  UN/PCT do mesmo ID já têm identidade segura; outros casos exigem mapeamento
  comprovado. Itens históricos com `produto_id` ausente exigem ressalva.
- Uma nova venda entre consultas pode alterar a janela. Definir leitura coerente
  por requisição e renovar a elegibilidade antes de apresentar resultados antigos;
  nunca levar esse processamento para dentro da gravação da venda/pedido.
- Validar 0/1/9/10/11 vendas, canceladas/consumo próprio/notas vazias, desempate
  na mesma data, produtos somente nas notas 7–10, várias apresentações do mesmo
  ID, múltiplos segmentos, histórico ocasional/recorrente, estoque indisponível,
  nova compra concluída, paginação/categorias e ausência de alterações cadastrais.
  Gravações de teste somente em PostgreSQL descartável; validação manual futura
  no sistema completo habitual da porta 8000, após autorização de implementação.

### Interface operacional local — 06/12/2026

- Vendas: o botão existente abre a janela compartilhada, com opções distintas
  “Sugestões habituais” e “Oportunidades comerciais”. A segunda usa seis cards
  iniciais, filtros por categoria/família e “Ver mais oportunidades” sob demanda.
- Pedidos (criação e edição): nova opção no painel existente de sugestões, com
  os mesmos filtros e motor. Inclusão usa o fluxo normal do pedido.
- Cada nova página consulta novamente a máscara recente e o catálogo elegível.
  Se histórico, estoque, preços ou elegibilidade mudarem, o servidor reinicia a
  paginação e o navegador substitui os resultados anteriores,
  impedindo que uma compra concluída permaneça nas expansões seguintes.
- Quantidades, inclusão/retirada, preços e permissões continuam utilizando os
  mecanismos existentes. Não há gravação de associações ou movimentos pelo motor.
- Evidências locais e medições comparativas: `artifacts/motor-comercial-20261206/`,
  fora do versionamento. Tempos do banco descartável não representam latência Neon.

## Relevância e competitividade das futuras oportunidades — 05/12/2026

Diretrizes de planejamento, sem implementação do motor nesta entrega:

- Qualidade e relevância comercial têm prioridade sobre quantidade de sugestões.
  Afinidade com o segmento, sozinha, não basta: considerar nossa competitividade
  comercial, incluindo preço, apresentação, disponibilidade, conveniência e
  condições de atendimento comprovadas. Não presumir vantagem sobre concorrentes
  sem evidência nem iniciar pesquisa externa automática nesta etapa.
- Apresentar inicialmente poucas oportunidades de maior potencial e oferecer
  as demais em **Ver mais oportunidades**, sem sobrecarregar o atendimento.
- Distinguir produtos para revenda dos materiais utilizados no funcionamento
  do estabelecimento; explicar a finalidade da oportunidade, sem exigir mudança
  da categoria do produto ou restringir o histórico individual do cliente.
- Priorizar agilidade nas visitas, Vendas, Pedidos e abordagens pelo WhatsApp,
  mantendo preparação comercial, seleção e inclusão no fluxo operacional normal.

## Associações configuráveis — estrutura local preparada, 05/12/2026

Entrega limitada à configuração administrativa. As estratégias futuras foram
registradas na seção seguinte antes de iniciar a implementação. Não foi alterado
o serviço operacional `recomendacoes_clientes.py`, Vendas, Pedidos ou reposição.

### Estrutura e acesso

- Duas tabelas: `AssociacaoCategoriaSegmento` (afinidade por par único) e
  `ExcecaoProdutoSegmento` (incluir/excluir, motivo e par único).
- Ausência de configuração equivale a Sem associação; restaurar um produto
  remove sua exceção. Principal/Complementar herdam os produtos ativos da
  categoria ativa; Seleção individual/Sem associação dependem de inclusão.
- Exclusão é local ao segmento. A união de vários segmentos não duplica IDs e
  permite elegibilidade por outro segmento. Histórico individual permanece uma
  fonte independente no serviço operacional, ainda não integrado a estas regras.
- Contagem e relação efetivas consideram essas regras, sem presumir estoque.
  A consulta é paginada em 25 produtos, com busca, catálogo ativo e filtro de
  exceções; ações de incluir, excluir e restaurar são feitas em lote.
- Administração → Associações comerciais, rota
  `/administracao/associacoes-comerciais/`. Leitura exige
  `estoque.view_associacaocategoriasegmento`; alteração exige também
  `estoque.configurar_associacoescomerciais`. Nenhum usuário/grupo recebeu
  permissões automaticamente. A nova rota aplica login, permissões e CSRF,
  registrada explicitamente na política existente de proteção própria.
- Alterações administrativas reutilizam `django_admin_log`, com operador,
  data, origem e estado antes/depois na mesma transação. Bloqueio do segmento
  serializa gravações; versão de configuração impede sobrescrita de tela antiga.

### Migration 0141 — aplicada no Neon, 05/12/2026

Aplicação especificamente autorizada e concluída em transação restrita à 0141,
sem post_migrate global, carga inicial ou outras migrations. Backup atual
restaurado em PostgreSQL descartável: 108 tabelas e gatilhos idênticos ao snapshot.
Dados anteriores, permissões, usuários, grupos e restrições preservados por
comparação transacional. Duas tabelas novas vazias, quatro FKs CASCADE validadas,
duas restrições de unicidade, duas de valores e nove permissões novas conferidas.
Nova conexão confirmou aplicação única; nenhuma migration ficou pendente.
Servidor local da porta 8000 reiniciado, tela administrativa conferida por leitura
com HTTP 200 e zero associados. Ajustes de inventário e estoque físico continuam
habilitados. A migration não aplicou a carga; a aplicação posterior, autorizada
separadamente, está registrada na seção seguinte.
Evidências privadas e procedimento de recuperação:
`artifacts/ativacao-associacoes-20261205/`. As duas falhas legadas reproduzidas
no publicado e suas asserções permanecem inalteradas.

Depende da 0140 já existente. Cria apenas as duas tabelas vazias e nove permissões
nativas/específica dos novos modelos, sem completar metadados antigos ausentes.
Não há carga automática ou alteração de clientes, categorias, produtos, saldos,
preços ou grupos. Quatro FKs das tabelas novas têm ON DELETE CASCADE no PostgreSQL.
DO_NOTHING no coletor Django evita consultas a tabelas ausentes antes da migration;
depois, o banco limpa os vínculos em exclusões legítimas também pelo modelo antigo.
Nenhuma restrição comercial/financeira anterior é substituída. Reversão recusa
configurações não vazias; as permissões não são apagadas automaticamente, como
no comportamento padrão do Django para remoção de modelos.

### Carga inicial — aplicada com autorização específica, 05/12/2026

Os três arquivos tiveram seus hashes SHA-256 autorizados conferidos e foram
utilizados sem alteração. Tabelas vazias e todas as referências foram validadas.
Operador confirmado pelo usuário: **lincoln, ID 2**. Uma transação aplicou
**162 associações e 46 exceções**, com **20 registros de auditoria antes/depois**.
Nova conexão confirmou os conjuntos completos, sem duplicidades. A comparação
transacional preservou todos os cadastros e demais dados anteriores, exceto as
inclusões autorizadas nas duas tabelas e os registros correspondentes de auditoria.
Nenhuma migration adicional ou publicação foi executada. Evidências privadas:
`artifacts/carga-associacoes-20261205/`.

A interface da porta 8000 respondeu HTTP 200 e exibiu a configuração carregada.
Na conferência final, **Ponto de Açaí já constava como ID 16**, ativo, sem
associações ou exceções; foi preservado fora da carga de 15 segmentos. Esta
execução não cadastrou nem configurou esse segmento. Sua configuração poderá
ser feita pelo administrador na própria interface, sem alteração de código.

`estoque/dados/associacoes_comerciais_iniciais.json` prepara 15 segmentos e 20
categorias: 300 combinações, sendo 57 principais, 39 complementares, 66 de
seleção individual e 138 sem associação. Apenas as 162 não vazias são gravadas.
As propostas podem ser conferidas em `docs/associacoes-comerciais-matriz-inicial.csv`.

As 46 exceções propostas são 19 inclusões de picolés/polpas para Sorveteria,
19 exclusões desses produtos em Açougue e oito inclusões de gelo (dois produtos
em quatro segmentos). São propostas para aprovação, não correções cadastrais.
Conferir `docs/associacoes-comerciais-excecoes-iniciais.csv` antes de autorizar
a aplicação. Restaurante e Balneário têm Frios como principal; Padaria mantém
Frios como complementar, com importância destacada no planejamento. Pet Shop
e Agropecuária recebe Descartáveis/Limpeza complementares e Higiene/Variedades/
Estivas com seleção individual. Outros permanece sem associação genérica.

O comando `carregar_associacoes_comerciais` somente prepara a prévia por padrão.
Aplicação exige `--aplicar --operador ID --confirmar-hash HASH`, tabelas vazias,
permissão, identidade dos registros auditados e autorização operacional. A carga
é atômica, auditada, agrupa produtos e recusa reenvio/sobrescrita de configuração.
Nenhum produto ou segmento é criado caso a referência esteja ausente/divergente.

### Validação e disponibilização posterior na porta 8000

- 19 testes focados aprovados em PostgreSQL descartável: precedência, união,
  lote, permissões/CSRF, concorrência, rollback, auditoria, carga, constraints,
  aplicação/reversão, exclusões pelas versões antiga/nova e ausência de tabelas.
- Chrome em 1366, 390 e 320 px verificou inclusão/exclusão múltipla, restauração,
  edição das categorias, contagem efetiva e ausência de largura excedente.
- Tela administrativa: nove consultas tanto com um quanto com 81 associados;
  tempos locais de aproximadamente 11,6 e 10,9 ms, sem representar latência Neon.
- Regressão adicional do serviço existente: 11 de 13 testes passaram. Os dois
  testes antigos que exigem duas consultas encontraram três, devido à leitura
  do perfil de estoque físico. Ambos reproduzidos no código publicado 5274dfcc
  sob a mesma configuração. As asserções e o serviço não foram alterados; teste
  novo confirma resultado e quantidade de consultas iguais antes/depois das
  associações. Sem correção de desempenho fora do escopo.
- Django check e makemigrations --check --dry-run aprovados com settings de teste.

A liberação estrutural e o reinício local acima já foram concluídos com a
autorização específica. A 0141 não deve ser reaplicada. O procedimento usado foi
o mesmo MigrationExecutor restrito da 0140, com confirmação das tabelas vazias
e metadados novos. Não executar genericamente todas as migrations.

Prévia, aprovação de conteúdo/hash e aplicação separada da carga com operador
identificado já foram concluídas; não executar novamente o comando de carga.
Atribuir permissões somente aos responsáveis explicitamente
autorizados, pelo administrador existente. O gate de deploy continua recusando
migrations inesperadas; uma futura publicação deve ocorrer após a aplicação
autorizada da 0141, incluindo seu arquivo, sem ampliar o gate para migrations
arbitrárias. Migration 0141 e carga inicial já estão aplicadas no Neon. A
publicação continua sem execução e depende de autorização própria.

## Estratégias futuras registradas antes da entrega de associações — 05/12/2026

Esta seção documenta etapas posteriores. A entrega atual se limita à estrutura,
configuração e conferência das associações comerciais; não implementa campanhas,
monitoramento, expansão ou alterações nas sugestões operacionais.

### Operação comercial

- Priorizar agilidade no celular e acesso às oportunidades pelo cliente,
  Vendas, Pedidos e rotas de entregas e cobranças.
- Preparar rapidamente ofertas personalizadas pelo WhatsApp, com seleção de
  produtos, apresentações e preços atualizados, reutilizando os mecanismos
  existentes e preservando decisões e confirmação de envio do operador.
- Aproveitar visitas presenciais e atendimento no comércio; planejar a abordagem
  comercial antes de iniciar as rotas, sem atrasar entregas ou cobranças.

### Monitoramento desde a primeira implementação operacional

- Registrar abordagens desde a primeira entrega operacional, mesmo que os
  relatórios sejam posteriores: cliente, data, canal, produtos oferecidos e tipo
  de oportunidade. Não confundir o registro administrativo de associações desta
  entrega com o futuro registro de contatos comerciais.
- Acompanhar conversão, faturamento, margem com cobertura confiável, recompra e
  ampliação do mix individual em janelas de 30, 60 e 90 dias.
- Comparar WhatsApp, visita presencial, atendimento no comércio e abordagem
  durante Pedidos, considerando tempo empregado, deslocamento e eficiência.
- Evitar atribuir a mesma venda integralmente a várias abordagens; definir e
  documentar critérios de atribuição antes dos primeiros indicadores.
- Distinguir compra posterior associada a uma oferta de crescimento incremental
  efetivamente demonstrado. Associação temporal, sozinha, não comprova causa.
- Utilizar os resultados para ajustar prioridades e recomendações futuras,
  preservando evidências e permitindo revisão pelo proprietário.

### Expansão comercial

Registrar futuramente demandas ainda não atendidas, investigar catálogos dos
fornecedores e avaliar compras experimentais considerando demanda, margem,
capital necessário e recompra. Nada disso autoriza integração externa,
pesquisa automática, aquisição ou implementação nesta entrega.

## Definições vigentes — 05/12/2026

Planejamento atualizado com a auditoria real de 04/12/2026, sem nova auditoria.
Esta seção orienta as próximas etapas; não representa implementação do motor,
autorização de migration, integração externa, compra ou publicação. Os registros
anteriores abaixo são históricos e não substituem estas decisões mais recentes.

### Cadastro e diretrizes comerciais

- Manter as 20 categorias oficiais e o catálogo aberto de segmentos comerciais.
- O segmento **Pet Shop e Agropecuária** já foi localizado no Neon compartilhado:
  ID 15, ativo. Total conferido em 05/12: **15 segmentos**. Não foi criado,
  duplicado ou alterado nesta execução. Novos segmentos são cadastrados pelo
  administrador na funcionalidade existente, sem alterações de código.
- Para Pet Shop e Agropecuária, avaliar sacolas, embalagens, limpeza e materiais
  de consumo operacional já comercializados. Produtos destinados aos animais
  são oportunidades futuras de expansão, não uma linha disponível presumida.
  Não presumir a destinação animal de milho ou outros produtos apenas pelo nome.
- Frios e Embutidos é categoria principal para restaurantes e balneários,
  selecionando os itens pertinentes à operação; reforçar frios em padarias.
  Distinguir carnes, laticínios, polpas e picolés sem exigir mudança de categoria.
- Descartáveis, higiene e limpeza são oportunidades transversais, conforme uso
  operacional, apresentação, finalidade ou revenda de cada produto.
- Histórico individual pode justificar recomendações fora dos segmentos.
  Para consumidores finais, considerar frequência e perfil doméstico, sem
  atribuir o comportamento de um cadastro coletivo a uma pessoa individual.
- Combinar os segmentos de um cliente sem duplicar produtos ou somar quantidades
  sugeridas só porque o mesmo produto possui várias afinidades comerciais.

### Três situações distintas de oportunidade

| Situação | Tratamento planejado | Limite operacional |
| --- | --- | --- |
| Produto existente e disponível | Oportunidade de venda, com preço/apresentação atuais e adequação ao cliente | Inclusão pelo fluxo normal, com validações de estoque e financeiro preservadas |
| Produto existente sem estoque | Oportunidade de reposição e recuperação de demanda | Não oferecer como venda imediata disponível; negociação futura deve explicitar falta e não prometer entrega sem confirmação |
| Produto ainda não comercializado | Oportunidade de expansão do mix para avaliação do proprietário | Não criar produto fictício, estoque, pedido de compra ou compromisso de aquisição automaticamente |

A expansão futura poderá considerar solicitações de clientes não atendidas,
catálogos de fornecedores, necessidades dos segmentos, pesquisa de mercado,
margem potencial e viabilidade de compras experimentais. Distinguir evidência
registrada de hipótese: origem da demanda, clientes interessados, apresentação,
condições do fornecedor, custos conhecidos, lote mínimo, capital necessário e
riscos de conservação/validade quando aplicáveis. Uma margem potencial não é
lucro realizado nem garantia de giro. A compra experimental dependerá de decisão
humana e seguirá o fluxo normal de compras.

Não desenvolver agora captura dessas informações, integração externa, pesquisa
automática na internet, aquisição automática ou novas estruturas de cadastro.

### Arquitetura e desempenho preservados

Evoluir `estoque/services/recomendacoes_clientes.py`, reutilizando apresentações,
conversões, preços vinculados, filtros comerciais e mecanismos operacionais
existentes. Os vínculos comerciais futuros devem ser dados configuráveis entre
entidades existentes, não listas de segmentos fixadas no código, testes de nome
ou ramificações específicas para cada novo segmento. A matriz de 14 segmentos
da auditoria é uma fotografia de análise, não uma enumeração fechada do motor.
O catálogo atual já admite o 15º segmento; suas associações comerciais futuras
dependerão de configuração aprovada, sem presumir que já foram implementadas.

Vendas e Pedidos continuam com carregamento sob demanda, poucas oportunidades
pertinentes, consultas agrupadas e independência da finalização. Não executar
análise da carteira, pesquisa de mercado, análise de expansão ou consultas por
produto dentro da transação de gravação. Separar oportunidades de gestão da
oferta imediata ao operador. Não criar bloqueios automáticos de crédito nem
enfraquecer auditoria, concorrência, estoque físico indivisível ou integridade.

### Correções cadastrais especificamente autorizadas e concluídas

Em 05/12/2026 foram corrigidos somente os textos de categoria abaixo, em uma
transação no Neon compartilhado, com bloqueio dos cinco produtos, conferência
dos valores anteriores e verificação posterior por nova conexão:

| Produto | Antes | Depois |
| --- | --- | --- |
| #458 Espinafre | HORTEFRUTEGRANJEIROS | Hortifrutigranjeiro |
| #464 Limão Galego Un | HORTEFRUTEGRANJEIROS | Hortifrutigranjeiro |
| #826 Passatempo Sabor Choc 70/130G | BISCOITOS | Biscoitos e Petiscos |
| #825 Passatempo Sabor Leite 70/130G | BISCOITOS | Biscoitos e Petiscos |
| #893 Pilha Panas Peq 13Pc/4Un | VARIEDADES | Variedades |

Todos os demais campos dos cinco produtos foram comparados e preservados,
incluindo IDs, nomes, preços, unidades, fatores e saldos. Históricos dos itens
de venda, itens de compra e movimentos observados desses produtos também foram
conferidos por contagem e hash, sem alteração. O registro privado antes/depois
está em `artifacts/correcoes-categorias-20261205/registro-antes-depois.json`.
As demais sugestões cadastrais continuam pendentes de aprovação individual.
Nenhum segmento ou vínculo de cliente foi modificado.

Não foi implementado o motor, executada migration, feito commit, push ou deploy.
A organização dos arquivos de auditoria/evidências permanece um assunto
separado; nenhum arquivo ou backup foi movido ou excluído nesta etapa.

## Direção vigente — Inteligência Comercial Integrada, 02/12/2026

A carteira geral está aprovada; preservar o aumento local de altura ainda não
publicado. Base de referência: `ff4d13f8d3c9888a2e6f5717d10bce950c3b9b81`.

Evoluir para conclusões automáticas da carteira inteira, oportunidades priorizadas,
ações comerciais e evidências, sem exigir investigação individual de cada cliente.
Compartilhar recomendações entre relatórios, vendas, pedidos e rotas. Poucas
sugestões no atendimento, sempre independentes da finalização da operação.
Considerar habitualidade, produtos ausentes, redução, reposição, estoque, preços,
margem e comportamento financeiro, sem bloqueios automáticos de crédito.

Primeira entrega local: correção das apresentações/preços dos pedidos, equivalentes
informativos e serviço central de leitura. O alcance, os cuidados e o inventário
das demais telas estão em [Inteligência Comercial Integrada](inteligencia-comercial-integrada.md).
Os critérios estratégicos restantes são próximos passos, não funcionalidades já
concluídas. Sem migrations, mudanças de dados reais ou publicação nesta etapa.

Integração local seguinte: botão **Sugestões de produtos** na venda normal, com
janela não bloqueante e carregamento exclusivamente sob demanda. Inclusão direta
na nota pelo lançamento existente, sem pedidos intermediários e sem dependência
das sugestões na gravação. Consulta usa o cliente/pagamento selecionados e o
cadastro atual do produto; recomendações avançadas continuam para etapas futuras.

## Ajustes finais de Clientes — 25/11/2026, somente local

Conclusão sem repetir o principal grupo em três trechos. As três tabelas e seus
valores permanecem visíveis ao abrir a seção. As listas agora mostram “Valor
comprado antes/agora”, variação individual com duas casas e sinal, ou “Sem base
para calcular” quando o valor anterior é zero. A ordem continua pelo impacto em
reais. A interpretação por cadastro distingue ausência, presença somente agora
e notas iguais, maiores ou menores, sem presumir causas. Nenhuma consulta extra;
conciliação, regras financeiras, Etapa 1, nove indicadores e gráficos preservados.

Validação: 52 de 54 testes aprovados no PostgreSQL descartável protegido, sem
migrations. As duas falhas são contagens de consultas do comparativo semanal
(6 versus 4 e 6/9 versus 4/5), compatíveis com a pendência anterior documentada.
Clientes, Etapa 1 e média diária passaram integralmente. Teste visual ampliado
também aprovado no Edge em 320/390/1366 px, com percentuais e interpretações
visíveis, teclado, três tabelas sem cortes laterais, nove indicadores e filtros
preservados. Capturas em `artifacts/inteligencia-clientes-ajustes/`.
Uma agregação em 10.066 vendas fictícias: mediana 22,84 ms; página com bloco
127,10 ms. Medição isolada, sem representar latência do banco remoto.

Servidor habitual em 127.0.0.1:8000 respondeu HTTP 200 no login da rota protegida;
aprovação visual autenticada dos dados reais permanece com o usuário. Nenhum dado
real alterado, migration, branch, worktree, commit, push ou deploy executado.
**Data:** 23/11/2026<br>
**Situação:** planejamento aprovado conceitualmente; não representa implementação concluída.

## Objetivo
Transformar o relatório de vendas em uma ferramenta de apoio à gestão: **detectar variações → localizar classes responsáveis → localizar produtos responsáveis → consultar evidências (vendas, preços, compras e estoque) → sugerir investigação/ação**. O comerciante deve compreender a conclusão sem explicação técnica.

## Princípios inegociáveis
1. Partir do **Resumo geral de vendas**, mantendo os oito cards e gráficos já aprovados.
2. Navegar com poucos cliques entre **Geral → Classes → Produtos → Histórico/detalhes**, sempre preservando datas, período de comparação, unidade de medida e filtros; permitir voltar pela mesma trilha.
3. Mostrar valores em **R$ e %**, quantidade, CMV, lucro bruto e margem, com denominadores e períodos explicitados. Ordenar classes pela **contribuição absoluta (R$)** para a mudança, não apenas pela variação percentual.
4. Comparar apenas períodos **equivalentes**: completo x completo; parcial de N dias x os mesmos N dias; dia corrente sinalizado como **não encerrado**. Não preencher dia futuro ou ausência de dados com zero.
5. Setembro/2026 tem custos parcialmente estimados; exibir cobertura, 215 itens ainda sem custo e faturamento correspondente R$ 5.410,67 conforme verificação de 22/11. Não apresentar lucro parcial como resultado definitivo. Recortes e novos dados exigem recálculo do aviso, não copiar números fixos.
6. **Fato mensurado / hipótese / ação recomendada** separados. Não inferir automaticamente sazonalidade, concorrência ou efeito do clima sem evidência. Poucos meses não demonstram sazonalidade anual.
7. Análise automática inicialmente **determinística no Django**, sem IA externa; eventual IA somente para interpretação de resultados validados, nunca para inventar números ou alterar operação.
8. Apenas consultas de leitura. Sem alterar vendas, estoque, compras, valores financeiros, Neon ou Render sem aprovação explícita. Não duplicar páginas já existentes sem necessidade.
9. Mudanças pequenas, teste visual no sistema local real, testes técnicos em banco isolado quando disponível; commit seletivo e deploy somente autorizado. Proteger trabalho local não publicado de notebook/desktop; evitar branches/worktrees extras.

## Fluxo de navegação desejado
**Resumo de vendas** (ex.: retração de 4,01% no período equivalente) → botão **Investigar classes** (mesmos parâmetros) → tabela das classes com variação R$/%, quantidade, CMV, lucro e participação → clicar em **Cervejas** → produtos da classe ordenados por impacto absoluto na queda → clicar em produto → histórico de vendas/preço/estoque/compras e observações → voltar mantendo a pesquisa.

## Roadmap de execução
### Etapa 0 — Concluir gráfico semanal que já está em andamento
**Estado em 23/11:** implementação **local** no notebook dos dois painéis (barras semanais + linhas de acumulado diário) e controles Ver os dois/Semanal/Diário; prints mostraram a semana atual com 1 de 7 dias e as semanas encerradas preservadas. **Ainda não publicada no Render.**
- Próximo ajuste: selecionar de **2 a 4 semanas** para comparar a evolução acumulada diária, preferencialmente clicando nas barras; manter alternativa acessível de selecionar período. Identificar datas na legenda e indicar o dia atual incompleto; evitar poluição visual.
- Validar mês/semana atuais, virada de mês, ausência de registros, semanas sem venda, comparação parcial, responsividade e manutenção das comparações fechadas.
- Só após aprovação: preparar commit restrito aos arquivos envolvidos, conferir diffs e publicar com autorização.

### Etapa 1 — Análise automática no resumo geral
- Para o período selecionado, calcular faturamento, quantidade, ticket, CMV, lucro e margem; variação x referência equivalente; histórico de 2–6 meses quando houver dados.
- Exibir pequeno painel **O que aconteceu / O que investigar / Próxima ação**, com evidências e indicação de confiança/cobertura.
- Regras iniciais: variações significativas, sequência de quedas/altas, margem caindo apesar de faturamento crescendo, efeito de períodos incompletos; não inventar causa.
- Botão contextual **Investigar por classes** que carregue exatamente o mesmo intervalo e comparação.

### Etapa 2 — Análise comparativa de classes
- Confirmar o modelo atual de categorias/classes e classificação histórica do ItemVenda antes de implementar.
- Comparar cervejas, descartáveis, estiva, bebidas quentes e demais classes efetivamente cadastradas.
- Mostrar faturamento, participação %, lucro bruto e margem com cobertura de custo, unidades vendidas e evolução mensal; distinguir classes sem classificação.
- Ranking **maior contribuição em R$ para queda/alta** e ranking percentual separado. Drill-down para produtos com filtros persistentes.
- Evitar dupla contagem de produtos e respeitar unidade/embalagem; margem de produtos com custo faltante não deve ser tratada como definitiva.

### Etapa 3 — Análise individual de produtos
- Selecionar produto em cada classe e comparar 1, 2, 3 ou mais meses (e períodos personalizados).
- Métricas: faturamento, unidades em base comparável, preço realizado, custo, lucro e margem com cobertura, frequência de venda.
- Ligar, quando existir evidência, à disponibilidade/ruptura, compras, reajustes de preço e histórico do produto.
- Recomendar revisar preço, estoque ou compras apenas depois de verificar a causa provável.

### Etapa 4 — Giro de estoque e resultado operacional
- Complementar faturamento/margem com giro, estoque médio, capital imobilizado e rupturas. Definir fórmulas e cobertura confiável do histórico antes de mostrar indicadores.
- Adicionar despesas e resultado operacional em painel próprio; **lucro bruto ≠ dinheiro em caixa ≠ lucro líquido**.

### Etapa 5 — IA opcional, quando houver base de dados confiável
- Usar IA apenas como camada narrativa sobre resultados calculados, com contexto, explicações rastreáveis e confirmação humana para decisões.
- Analisar custo, privacidade, segurança e comportamento diante de dados insuficientes antes de contratar/integrar serviço.

## Critério de conclusão de cada etapa
- Resultado correto em testes de períodos equivalentes e casos-limite.
- O relatório permite entender **o que aconteceu** em segundos e clicar para aprofundar sem perder contexto.
- Não houve regressão dos gráficos/cards/regras financeiras aprovados.
- Testes/prints do ambiente local e, após autorização de deploy, validação no Render.
- Registrar commit, status local/GitHub/Render e pendências na passagem ao próximo chat.

## Estado conhecido da publicação
- Render/GitHub **Live** em 22/11/2026: commit `f8ae43c6` no ramo `preparacao/publicacao-marco-zero`, relatórios de faturamento, CMV e estimativa de setembro conferidos visualmente.
- Notebook: alterações **locais não publicadas** da Etapa 0 feitas em 23/11; backup declarado em `C:\Users\Camila Neiva\Documents\backup-evolucao-semanal-20261123-044513`.
- A sincronização notebook/desktop permanece pendência estrutural, mas não deve travar a conclusão do módulo de relatórios. Proteger alterações locais pendentes antes de qualquer sincronização.

## Primeira ação concreta na retomada
Revisar e concluir a **Etapa 0** na página local `/relatorios/vendas/`, fazendo a seleção de semanas alterar o painel diário e mostrando claramente as datas e o acumulado correspondente. **Não iniciar simultaneamente os módulos de classes e produtos.**

## Correção local de 25/11/2026 — aguardando validação no sistema completo

Identificada uma inconsistência reproduzível no código: a consulta carregava só
uma semana anterior ao filtro. Ao escolher a primeira semana disponível, o botão
de quatro semanas permanecia ativo, mas o recorte JavaScript só encontrava duas
séries. Filtros e referências diferentes podem explicar a diferença entre máquinas;
isso ainda não foi confirmado por reprodução nas duas instalações.

A consulta local agora inclui três referências anteriores, na mesma agregação
diária, mantendo os valores desconhecidos como desconhecidos. O seletor continua
oferecendo apenas semanas do intervalo original. O JavaScript conserva quantidade
e referência na URL (`semanas_comparacao`, `semana_referencia`) e nos dois formulários
de consulta; referências fora do novo intervalo voltam ao padrão válido. A URL do
script no resumo recebeu versão para evitar cache antigo. Cálculos financeiros,
layout e desenho dos gráficos foram preservados.

Verificações: nove testes sem acesso ao banco aprovados, incluindo regressão de
quatro séries no limite inicial, filtro curto e virada de mês; sintaxe JavaScript
conferida no Edge. Em seguida, o usuário confirmou o ambiente habitual:
`venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000`, com `sistema.settings`
e PostgreSQL Neon. A porta foi conferida livre antes da inicialização. Como
`DEBUG=False` forçava HTTPS, o usuário autorizou `DEBUG=True` somente no processo,
sem editar `.env` ou settings. O servidor foi reiniciado assim e confirmou-se um
único processo escutando na porta, HTTP 200 no login e no JavaScript atualizado.

O usuário conferiu os gráficos pessoalmente no navegador e aprovou visualmente a
correção de 2/3/4 semanas em 25/11/2026. Não foi usada
sessão administrativa na validação automatizada. Nenhum ambiente demonstrativo foi
criado; nenhuma migration, alteração de dados, commit, push ou publicação foi executada.

## Faturamento médio diário — implementação local de 25/11/2026

Cartão acrescentado à segunda linha de indicadores do Resumo de vendas. Reutiliza
a série comercial diária já carregada, sem consulta adicional e sem alterar filtros,
classificação de pagamentos ou cálculos dos gráficos. Divide a soma das vendas das
datas encerradas pela quantidade de dias de calendário entre o início selecionado
e o menor entre o fim selecionado e ontem, no horário de Belém. Dias sem vendas
entram no divisor. Hoje e datas futuras ficam fora do numerador e do divisor.

Exibe a observação solicitada somente quando o intervalo inclui hoje; sem dias
encerrados, exibe “Sem período encerrado”. Dezesseis testes direcionados aprovados
(sete da média e nove dos gráficos), sem conexão ou alterações em banco; templates
compilados e CSS atualizado confirmado por HTTP. Servidor habitual permanece na
porta 8000 com a autorização anterior de DEBUG somente no processo. Aguarda aprovação
visual do novo cartão pelo usuário autenticado. Sem migrations, commit, push ou deploy.

## Etapa 1 — primeira entrega local de 25/11/2026

Implementado o bloco “Análise do desempenho” no resumo existente, após os avisos
de rentabilidade e antes dos gráficos. Reutiliza a equivalência e a cobertura
mensal de `analisar_historico`, com uma agregação comercial diária adicional,
independente do modo e do alcance histórico do gráfico. Não altera os nove
indicadores, gráficos, projeções, filtros ou regras financeiras existentes.

Compara faturamento, número de vendas e ticket; informa datas, diferenças e
denominadores. Hoje e futuro ficam fora da comparação. Sem cobertura suficiente,
não conclui alta/queda; referência zero permite diferença em reais, sem percentual.
Nesta entrega, intervalos que atravessam vários meses recebem orientação para
um recorte mensal. A próxima ação leva ao detalhamento diário com filtros
preservados. Não compara rentabilidade histórica nem atribui causas.

Validação: nove testes novos passaram em PostgreSQL descartável, incluindo
integração e navegador Edge em 390/1366 px, nove indicadores e ausência de
rolagem horizontal. Rodada inicial: 48 de 53 testes passaram. As cinco falhas
existentes são de contagem esperada de consultas em serviços não modificados;
reproduzidas com a análise nova desativada em memória. Foram preservadas para
revisão separada, sem alterar regras financeiras ou relaxar suas verificações.
Um décimo teste novo (quantidade sobe/ticket cai e total ausente) passou na
rodada final de 32 testes puros, sem conexão com banco. Os dois clusters
descartáveis foram encerrados; seus registros confirmam nenhuma migration.
Capturas locais: `artifacts/analise-desempenho/390.png` e `1366.png`.

Pendente: disponibilização no servidor habitual 127.0.0.1:8000 e aprovação visual
do usuário. O início no sandbox falhou por bloqueio de conexão; a revisão
automática recusou iniciar fora dele porque a configuração habitual aponta ao
Neon e exige autorização explícita para esse acesso. Nenhum dado real foi
modificado. Nenhuma migration, branch, worktree, commit, push ou deploy executado.

## Inteligência de Clientes — versão 1 local, 25/11/2026

Implementada a seção nativa recolhível “Participação dos clientes na variação”
dentro de “Análise do desempenho”, na rota existente `/relatorios/vendas/`.
Preservados o serviço de cálculo da Etapa 1, os nove indicadores, os gráficos,
as projeções, os filtros e os avisos de rentabilidade.

A seção reutiliza exatamente os períodos encerrados e a comparabilidade da
análise principal. Uma consulta agrega as notas comerciais por ID de cadastro
e período, sem juntar itens: faturamento, número de notas e dias distintos de
compra. Os grupos são mutuamente exclusivos: presentes nos dois períodos,
ausentes no atual, presentes somente no atual, coletivos confirmados e sem
cliente vinculado. Os três primeiros permanecem com classificação pendente
enquanto não houver confirmação de sua natureza. Cada parcela aparece uma vez
na conciliação em reais; os pontos percentuais têm como denominador o faturamento
comercial anterior, sem cálculo quando ele é zero ou negativo. Arredondamentos
dos p.p. podem produzir pequena diferença visual na soma, sem alterar reais.

Nenhum cadastro é classificado pelo nome. A lista opcional de configuração
`RELATORIOS_CLIENTES_COLETIVOS_CONFIRMADOS` aceita somente IDs cuja natureza
coletiva tenha sido confirmada operacionalmente. Seu padrão é vazio; não foi
alterado o settings existente e nenhum coletivo foi presumido. O cadastro
#1126 permanece pendente e recebe aviso explícito quando participa do recorte.
Não há editor de classificação nesta versão, união automática de cadastros,
links por nome, previsão de abandono nem identificação de clientes novos.

São mostrados até cinco cadastros com maior contribuição negativa em reais,
incluindo ID, nome, faturamento, notas e dias de compra nos dois períodos.
Ausência não equivale a perda definitiva; notas do mesmo dia não comprovam
visitas distintas. Sem comparabilidade, a consulta adicional não é executada.
Se os totais por cadastro divergirem dos totais da análise geral, a atribuição
fica indisponível e orienta nova consulta. Nenhuma regra financeira é alterada.

Apresentação: `details/summary` com operação por teclado, sem JavaScript novo.
As tabelas reutilizam o padrão responsivo do ranking de produtos: linhas com
rótulos no mobile, mantendo todos os valores acessíveis sem rolagem horizontal.

Validação em PostgreSQL descartável protegido, sem migrations: 60 testes
aprovados da versão e de regressão da Etapa 1, incluindo nomes iguais com IDs
diferentes, coletivos explícitos, #1126 pendente, sem cliente, consumo próprio,
canceladas, várias linhas por venda, notas de mesmo valor e data, referência
zero/negativa, lacunas de cobertura, datas de fronteira, conciliação e divergência
de um centavo. Edge em 320, 390 e 1366 px: abrir por Enter, estado inicialmente
recolhido, ausência de cortes laterais, nove indicadores e retorno ao detalhamento
mantendo datas. A última verificação visual, ampliada para o ranking existente,
também passou. Capturas locais em `artifacts/inteligencia-clientes-v1/`.

Desempenho no mesmo cenário fictício de 10.066 vendas, com 200 cadastros
adicionais: uma consulta agregada, mediana 25,14 ms; página sem o bloco 110,71 ms
e com o bloco 142,93 ms (três execuções por cenário). Medição local, sem
representar a latência de rede do Neon.

Pendência preexistente confirmada: o teste
`ProdutosRelatoriosTests.test_layout_ranking_e_graficos_sem_servidor_adicional`
espera duas projeções no gráfico de quantidade e encontra uma. A mesma falha
foi reproduzida com o CSS anterior fornecido somente em memória. Não foi alterado
o teste, o gráfico ou sua regra de cálculo nesta entrega. Continuam registradas
as cinco divergências de contagem de consultas mencionadas na Etapa 1 anterior.

Servidor habitual já ativo em 127.0.0.1:8000 com recarga automática; nenhum
servidor demonstrativo persistente criado. A rota protegida responde com
redirecionamento ao login e o CSS atualizado responde HTTP 200. Conferência
autenticada dos registros reais fica para o usuário. Não houve gravações no Neon,
testes contra o Neon, migrations, branches, worktrees, commit, push ou deploy.

## Inteligência de Clientes — linguagem comercial, 25/11/2026

Apresentação simplificada conforme a orientação final do usuário: primeiro uma
conclusão comercial, depois os dados completos que a sustentam. Não foi criada
uma seção adicional para esconder dados técnicos. Ao expandir a análise, as
três tabelas, os valores, os pontos percentuais, as quantidades, os IDs e os
avisos ficam acessíveis e visíveis no mesmo conteúdo.

O resumo informa a mudança total, cadastros sem compras agora e suas vendas
anteriores, cadastros que continuaram comprando e a mudança em suas vendas,
e cadastros com compras somente no período atual. Mostra o principal ponto
negativo observado, o principal resultado positivo e a próxima investigação.
Sem queda observada, não inventa um problema; estabilidade pode mostrar
movimentos que se compensaram. Sem dados comparáveis, explica a limitação.
As observações não afirmam o motivo comercial da mudança.

A lista negativa passou a chamar-se “Clientes que merecem atenção”. Acrescentada
“Clientes que estão comprando mais”, com os cinco maiores aumentos em reais,
desempate por ID e sem agrupar nomes iguais. As duas listas mostram ID, nome,
tipo de cadastro, vendas antes/agora, notas, dias com compras e diferença em
reais. Reutilizam o mesmo template parcial. As colunas e explicações usam
linguagem direta; a tabela de grupos continua conferindo ao centavo com o total.

Preservadas a consulta agregada existente, as regras financeiras e de cobertura,
a separação dos coletivos confirmados, a pendência do #1126, os nove indicadores,
os gráficos, os filtros e o CSS. A escolha dos destaques e do ranking positivo
ocorre sobre os valores já conciliados, sem consultas adicionais.

Validação: 68 testes direcionados e de regressão aprovados em PostgreSQL
descartável protegido, sem migrations. Incluem crescimento, queda, estabilidade,
compensações dentro e entre grupos, dados insuficientes, referência zero e
negativa, notas com vários itens, nomes iguais/IDs diferentes, ranking positivo,
conciliação e preservação da consulta única. Edge em 320/390/1366 px: teclado,
três tabelas visíveis sem seções recolhíveis adicionais, ausência de cortes
laterais, nove indicadores, datas preservadas e ranking de produtos existente.
Capturas locais em `artifacts/inteligencia-clientes-linguagem/`.

No cenário fictício de 10.066 vendas, a agregação teve mediana de 23,74 ms;
a página com o bloco, 131,34 ms. Medição local em banco isolado.

O servidor habitual foi reiniciado para carregar o serviço atualizado, mantendo
uma única instância na porta 8000. Confirmado HTTP 200 no HTML autenticado de
01/11 a 25/11, com resumo comercial, listas negativa e positiva, três tabelas
e total visível. Foi reutilizada uma sessão administrativa existente, sem novo
login; os dados e a validade da sessão permaneceram iguais. Nenhuma gravação no
Neon, migration, branch, worktree, commit, push ou deploy executado.

## Auditoria de Clientes e apresentação — 25/11/2026, somente local

Auditoria expressamente autorizada no Neon, em uma única transação REPEATABLE
READ READ ONLY, com `default_transaction_read_only=on` desde a conexão e rollback
ao final. Confirmados 29 IDs com 44 notas comerciais de 01–24/10, somando
R$ 6.700,62, e nenhuma nota comercial de 01–24/11 nesses IDs. Conciliação:
outubro R$ 59.119,90; novembro R$ 53.018,81; diferença −R$ 6.101,09.
Dos R$ 6.700,62 de ausências, somam-se −R$ 163,62 dos que compraram nos dois
períodos e +R$ 763,15 dos que compraram só no segundo. Não houve divergência.

O histórico comercial disponível começa em 07/09/2026. Antes de novembro,
11 ausentes têm compras recorrentes observadas (R$ 4.023,17), seis têm compras
ocasionais observadas (R$ 944,40) e 12 têm histórico insuficiente (R$ 1.733,05).
Critérios conservadores e visíveis: recorrentes exigem pelo menos quatro dias
de compra, dois meses e amplitude de 28 dias; ocasionais exigem dois ou três
dias, dois meses e amplitude de 28 dias; os demais ficam sem conclusão.
Isso não prova hábito permanente, abandono ou causa da ausência.

23 IDs têm compras antes de outubro; seis têm notas entre 25 e 31/10;
nenhum dos 29 tem compra comercial posterior a 24/11 até a auditoria de 25/11.
Prioridades entre recorrentes por impacto: #1069 Raimundo Gabriel (R$ 1.720,90),
#607 Carlos Zeferino (R$ 630,00) e #7 Joelson Ferreira Dos Santos (R$ 592,13).
#1072 Carlos Nene também merece conferência pelo valor de R$ 629,00, embora
seu histórico não satisfaça os critérios de frequência.

Possível duplicidade apenas por semelhança de nome: #10 Roseli Da Costa Gama
e #1124 Roselene Da Costa Gama. Não há identidade comprovada nem compra comercial
em novembro em nenhum dos dois. #10 possui as notas #1145, #1469 e #1471 em
novembro (R$ 13,00, R$ 34,30 e R$ 26,00), todas Consumo próprio e corretamente
fora do faturamento comercial. Não houve união, reclassificação ou correção de
dados. A busca considerou nomes normalizados/semelhantes e coincidências de
documento e telefone, sem exportar documentos, telefones ou credenciais.

Evidências locais em `artifacts/auditoria-clientes-20261125/`: `auditoria.json`
com notas e histórico por ID, `29-cadastros.csv` e `notas-conferidas.csv`.
São dados privados da auditoria; não incluir em commits ou publicações.

Conferência final no próprio `127.0.0.1:8000`: HTTP 200 autenticado, usando sessão
administrativa existente, com o servidor completo temporariamente protegido por
`default_transaction_read_only=on`. Dados e validade da sessão permaneceram iguais.
Edge em 320/390/1366 px confirmou as 29 linhas da lista completa, cinco negativas,
cinco positivas, quatro tabelas sem cortes laterais e nove indicadores. Evidências
em `artifacts/auditoria-clientes-20261125/local/`. O servidor habitual foi
restaurado com recarga automática; a proteção temporária não foi deixada no
processo operacional nem gravada em settings ou `.env`.

Apresentação: meses/anos dinâmicos nos comportamentos; “Compraram nos dois
períodos”; título “Como as compras dos clientes influenciaram o faturamento”.
Aviso geral de identificação substitui o texto pendente repetido por cliente.
Preservados os cinco maiores impactos de cada lado, com R$/%, e as três tabelas
anteriores. A lista completa das ausências reutiliza o mesmo template de tabela,
com histórico e prioridades dinâmicos; não cria outra página ou editor.
Uma agregação extra para todos os IDs ausentes, sem N+1; sem ausências, apenas
a consulta original; sem comparabilidade, nenhuma consulta por cliente.
Valores do histórico e compras posteriores não entram no cálculo financeiro.

Validação: 47 testes direcionados de Clientes, Etapa 1 e média diária aprovados
no PostgreSQL descartável protegido, sem migrations, incluindo virada de ano,
comparação interanual, períodos sem cobertura, base zero, notas repetidas no
mesmo dia, consumo próprio/canceladas, futuro e compra posterior. Edge em
320/390/1366 px: quatro tabelas sem cortes laterais, navegação por teclado,
filtros preservados e nove indicadores. Capturas fictícias em
`artifacts/auditoria-clientes-apresentacao/`. Cenário de 10.066 vendas:
duas agregações de clientes, mediana conjunta 27,76 ms; página com bloco
132,55 ms. São medidas locais em banco isolado, não latência do Neon.

Reutilização para futura análise de classes, sem implementação nesta tarefa:
`PeriodoRelatorioForm`, `referencia_historica`/`analisar_historico`,
`vendas_comerciais`/`itens_comerciais`, `ranking_produtos`, os componentes de
evolução e as tabelas responsivas. `Produto.categoria` contém a categoria atual;
`ItemVenda` não congela sua categoria histórica. Antes de atribuir classes a
vendas antigas, definir a regra de classificação e conferir itens sem produto,
categoria ausente e diferenças entre soma dos itens e total das notas.
`GrupoProdutoVinculado` é agrupamento de preços e não comprova classe comercial.
Não foram calculados nem inventados valores de classes ou produtos.

Permanecem as pendências preexistentes de contagem de consultas e projeção no
ranking, registradas nas entregas anteriores. Nenhum cálculo da Etapa 1, filtro,
gráfico, indicador, dado real, migration, branch, worktree, commit, push ou deploy
foi alterado/executado por esta tarefa.

## Investigação de classes, produtos e clientes — entrega local de 25/11/2026

Implementado o caminho Resumo de vendas → classes → produtos → clientes → notas
na aplicação completa. O resumo recebeu apenas um link contextual em “Próxima
ação”, sem consulta adicional, mantendo a Etapa 1, Inteligência de Clientes, nove
indicadores, gráficos e filtros. As classes e seus produtos reutilizam a rota
`/relatorios/produtos/?investigar=classes`; a investigação dos compradores usa
a análise individual existente `/relatorios/produtos/<id>/`. Nenhuma rota nova,
página demonstrativa, editor ou ambiente operacional adicional.

### Comportamento implementado

- Classes literais do cadastro atual, incluindo as sem movimento e os casos
  sem classe ou sem produto. Não une grafias, não altera categorias, não usa
  grupos de preços como classes e informa a ausência de categoria histórica.
- Valores anterior/atual, diferença em reais, percentual da própria classe e
  contribuição em pontos percentuais sobre o faturamento comercial anterior.
  Ordem por maior mudança em reais, maiores reduções ou maiores aumentos.
- A soma das classes precisa coincidir ao centavo com os dois totais da Etapa 1.
  Uma divergência bloqueia a atribuição; não rateia nem corrige valores.
- Classe selecionada mostra os produtos responsáveis, os destaques negativos
  e positivos e uma lista paginada de 25 produtos, com ID, valores, variação,
  notas e cadastros distintos. Quantidades e preços médios realizados ficam
  separados por unidade comercial, sem fator atual ou inferência pelo nome.
- Produto mostra comparação por ID de cliente, inclusive compras anteriores
  ausentes agora, crescimentos e compras somente no período atual. Nomes iguais
  continuam separados. Coletivos confirmados e vendas sem cliente permanecem
  identificados; não se atribui uma cesta a vendas sem vínculo.
- Selecionar o cadastro abre notas dos dois períodos com paginação independente,
  reutilizando o serviço e o template de notas. A unidade escolhida no gráfico
  restringe comparação e notas. A mudança de filtros limpa a seleção do cadastro.
- Também mostra outros produtos que aparecem somente nas compras atuais daquele
  ID e permite abrir suas notas. Não comprova substituição, perda de cliente ou
  concorrência. Não recomenda descontos, compras ou aumento de estoque.
- Datas, comparação, opções dos gráficos e retorno à página da classe permanecem
  na navegação. O ranking e os compradores antigos continuam no acesso habitual
  sem `investigar=classes`. Nenhum cálculo financeiro anterior foi alterado.

Não apresenta margem por classe enquanto a cobertura não for validada. A futura
“Avaliação do comércio e sugestões” poderá consumir os resultados estruturados
do serviço, mas não foi implementada nesta entrega. Sem decisões automáticas ou
IA externa.

### Arquivos desta entrega

Criados:
- `estoque/services/investigacao_comercial.py`
- `estoque/tests_investigacao_comercial.py`
- `estoque/templates/estoque/relatorios/investigacao_classes.html`
- `estoque/templates/estoque/relatorios/investigacao_produto.html`
- `estoque/templates/estoque/relatorios/investigacao_lista.html`
- `estoque/templates/estoque/relatorios/investigacao_unidades.html`
- `estoque/templates/estoque/relatorios/investigacao_ordem.html`
- `estoque/templates/estoque/relatorios/investigacao_periodos.html`
- `diagnostics/verificar_investigacao_local_leitura.py`

Adaptados:
- `estoque/views_relatorios.py`
- `estoque/services/relatorios_compradores.py` (filtro opcional de unidade nas notas)
- `estoque/templates/estoque/relatorios/analise_desempenho.html`
- `estoque/templates/estoque/relatorios/produto.html`
- `estoque/templates/estoque/relatorios/produto_comprador_notas.html`
- `estoque/templates/estoque/relatorios/evolucao_controles.html`
- `estoque/templates/estoque/relatorios/base.html`
- `static/estoque/relatorios.css` (somente seletores da investigação)
- Este documento.

### Validação e situação local

97 testes únicos aprovados nas rodadas direcionadas, sendo 14 novos e 83 de
regressão: Clientes, Etapa 1, média diária, indicadores do produto, pesquisa,
compradores e complementos. PostgreSQL descartável protegido, encerrado sem
migrations. Incluem conciliação, divergência fictícia de um centavo, períodos
completos/parciais e insuficientes, base zero, notas com vários itens, unidades
diferentes, IDs homônimos, produtos ausentes, permissões, navegação e paginação.
Consolidação em `artifacts/investigacao-comercial/testes-resumo.json`.

Edge em 320, 390 e 1366 px: fluxo por teclado e leitura de classes, produtos,
clientes e notas sem cortes laterais; nove indicadores e Inteligência de Clientes
preservados. Foi identificada uma largura mínima antiga de 560 px no painel de
compradores; o ajuste é restrito ao novo painel, preservando o layout anterior.
Capturas fictícias em `artifacts/investigacao-comercial/isolado/`.

Desempenho isolado: 153 produtos na classe, lista paginada e unidades em duas
consultas, 14,07 ms na última medição. Classes usam duas consultas após a Etapa 1;
compradores usam quatro agregações, sem N+1. O teste anterior de 60.000 itens,
10.000 vendas e 200 clientes também passou, com três consultas e 342,23 ms.
Medições locais; não representam a latência de rede do Neon.

Conferência real no próprio `127.0.0.1:8000`, com o servidor completo
temporariamente protegido por `default_transaction_read_only=on`: HTTP 200,
conciliação disponível, Coca Cola #150 de 13 para 2 PCT e R$ 806,00 para R$ 126,00,
com clientes, notas e outros produtos acessíveis. Fluxo completo aprovado
tecnicamente em 320/390/1366 px. Reutilizada sessão administrativa existente,
sem login novo, gravação ou renovação; conteúdo e validade permaneceram iguais.
Capturas e resultado em `artifacts/investigacao-comercial/local/`.

Servidor habitual restaurado com recarga automática, uma instância na porta 8000.
Proteção temporária não gravada em settings/.env. Aprovação visual do usuário
pendente. Não houve alteração de dados reais, regras financeiras, migrations,
branches, worktrees, commit, push ou deploy. As pendências preexistentes de
contagem de consultas e projeções, registradas acima, não foram modificadas.

## Acesso à investigação — ajuste local de 26/11/2026

Verificado antes de alterar ou reiniciar o servidor: a porta 8000 executava o
repositório atualizado. As páginas autenticadas responderam HTTP 200. O resumo
continha o acesso antigo no fim da Análise do desempenho, como link de texto sem
destaque (17 px de altura, a 1.238 px do topo em uma tela de 1366×900). O acesso
direto à investigação mostrava 37 linhas de classes, incluindo a ausência de
classificação, e os totais corretos: R$ 59.119,90 → R$ 53.018,81, −R$ 6.101,09.
Diagnóstico: acesso pouco evidente; não era servidor desatualizado, link ausente
ou integração incompleta.

O acesso foi movido para logo abaixo dos filtros, antes dos indicadores, com o
texto “Investigar vendas por classes e produtos”. Reutiliza os estilos existentes
de ação e o mesmo `filtros_query`. Removido o link antigo para não duplicar o
acesso. Sem painel, tabela, CSS, JavaScript ou consulta adicional.

Arquivos: `vendas.html`, `analise_desempenho.html`, o seletor do teste visual em
`estoque/tests_investigacao_comercial.py`, o verificador existente
`diagnostics/verificar_investigacao_local_leitura.py` e este documento.

Validação: teste visual existente aprovado em PostgreSQL descartável protegido,
sem migrations, cobrindo teclado e o fluxo inteiro em 320/390/1366 px. Conferido
também no sistema completo na própria porta 8000, temporariamente protegido em
READ ONLY: acesso único, visível na primeira tela, alvo de 66 px, datas preservadas
e sequência Resumo → Classes → Produtos → Clientes → Notas sem cortes laterais.
Sessão administrativa existente preservada, sem novo login ou renovação.
Evidências em `artifacts/acesso-inteligencia-comercial-20261126/antes/` e `depois/`.
Servidor habitual restaurado. Sem alterações de cálculos, dados reais, estoque,
financeiro, configurações persistentes, migrations, branches, worktrees, commit,
push ou deploy.

## Relatório compacto e cadastro de balcão — 26/11/2026

Aplicado o parecer textual do usuário; os sete prints mencionados não vieram
anexados nesta tarefa. A validação foi feita diretamente na aplicação local.

Removidos do resumo: explicações genéricas repetidas, contagem de cadastros com
classificação pendente, aviso pendente sobre #1126, instruções por cliente,
rodapé metodológico extenso e repetição da mudança total já mostrada na Etapa 1.
A tabela de participação agora tem quatro colunas: comportamento, faturamento
anterior, faturamento atual e diferença em reais. Contagens úteis permanecem no
rótulo do comportamento. Identificação e pontos percentuais saíram dessa tabela;
não houve substituição de p.p. por porcentagens.

Parcelas financeiras originais e cálculos de pontos percentuais permanecem no
serviço. Percentuais individuais continuam usando a base anterior de cada ID;
rankings continuam pelo impacto em reais. Preservados valores, notas, dias com
compras, cinco maiores reduções/aumentos e a lista completa das ausências, com
frequência e datas do histórico. A apresentação curta só destaca relações entre
valor e notas que acrescentam informação, sem repetir orientações genéricas.

Linhas são omitidas apenas quando não há valores, cadastros nem notas em nenhum
período. Notas com valor zero e compensações não são confundidas com ausência
de registros. Para isso, somam-se as contagens de notas já carregadas, sem nova
consulta. Se houver notas sem cliente, a linha e os valores permanecem na
conciliação e um alerta explica a impossibilidade de atribuição a um cliente.
O serviço atual de gravação aceita cliente ausente; não se inventou uma regra
de obrigatoriedade nem foi classificado esse caso como erro financeiro.

Confirmação operacional do usuário: #1126, Venda À Vista Sta Bárbara, é o cadastro
intencional de vendas ocasionais de balcão, associado ao ponto comercial.
Seu ID e nome são preservados e a apresentação passa a indicar “Vendas ocasionais
de balcão”, sem pendência de identificação ou rótulo de coletivo. Isso substitui
a dúvida operacional registrada nas entregas anteriores. Não se alteraram o
cadastro, suas vendas, configuração de coletivos, partição financeira ou valores.
O ID deverá ser preservado no futuro estudo de viabilidade do ponto comercial.

Mantêm-se as regras: períodos equivalentes encerrados; canceladas e Consumo
próprio excluídos; ID identifica o registro; notas do mesmo dia não comprovam
visitas; ausência no intervalo não prova perda definitiva; coincidência de nome
não comprova identidade; compras de outros produtos não comprovam substituição.
Os critérios de frequência e a limitação ao histórico disponível permanecem no
serviço e nos testes, sem repetir sua explicação em cada linha da interface.

Validação: 64 testes direcionados aprovados em PostgreSQL descartável protegido,
sem migrations, incluindo cálculos, períodos, base zero, conciliação, linhas
vazias, notas sem cliente com valor zero, #1126, nove indicadores, gráficos e
navegação. O cenário de 10.066 vendas manteve as duas consultas de clientes
(mediana 25,49 ms na rodada isolada); não houve consulta adicional.

Sistema completo em 127.0.0.1:8000 conferido em 320/390/1366 px, com conexão
temporariamente READ ONLY e sessão existente preservada: quatro colunas e três
linhas na participação real, 29 ausências com histórico, contexto de balcão e
fluxo Resumo → Classes → Produtos → Clientes → Notas sem cortes laterais.
Os endereços curtos de todas as etapas responderam HTTP 200 autenticado; constam
em `artifacts/limpeza-relatorio-20261126/local/resultado.json`, junto das capturas.
As classes permanecem na rota existente de produtos, sem duplicação no resumo.

Arquivos alterados:
- `estoque/services/inteligencia_clientes.py` (somente metadados de apresentação)
- `estoque/templates/estoque/relatorios/participacao_clientes.html`
- `estoque/templates/estoque/relatorios/clientes_variacao_lista.html`
- `estoque/templates/estoque/relatorios/analise_desempenho.html`
- `estoque/templates/estoque/relatorios/investigacao_classes.html`
- `estoque/templates/estoque/relatorios/investigacao_produto.html`
- `estoque/templates/estoque/relatorios/investigacao_lista.html`
- `estoque/tests_inteligencia_clientes.py`
- `diagnostics/verificar_investigacao_local_leitura.py`
- Este documento.

Servidor habitual restaurado. Nenhum dado real, estoque, financeiro ou cálculo
foi alterado. Sem migrations, branches, worktrees, demonstrações, commit, push,
deploy ou início da etapa Avaliação do comércio e sugestões.


## Acabamento visual das tabelas — 26/11/2026

Alteração restrita à apresentação. O componente `.tabela-comercial` compartilha
alinhamento, espaçamento, cabeçalhos e adaptação em cartões no celular. Os três
blocos de clientes usam o mesmo colgroup e as colunas Cliente, Antes, Agora,
Variação (%), Notas, Dias e Diferença (R$). Nomes permanecem completos; valores,
IDs, percentuais, notas, dias, unidades e rankings foram preservados. Histórico
continua disponível em um details nativo por cliente, com foco visível e teclado.
Abertura do histórico não altera consultas nem cálculos.

Estilos anteriores específicos de compradores não sobrepõem esse componente.
As folhas de estilo receberam versão na URL para evitar cache visual antigo.
Nenhum serviço, modelo, filtro ou regra financeira foi alterado nesta entrega.

Arquivos alterados nesta entrega:

- `static/estoque/relatorios.css`
- `static/estoque/relatorios-gerencial-v4.css`
- `estoque/templates/estoque/relatorios/base.html`
- `estoque/templates/estoque/relatorios/clientes_variacao_lista.html`
- `estoque/templates/estoque/relatorios/participacao_clientes.html`
- `estoque/templates/estoque/relatorios/investigacao_classes.html`
- `estoque/templates/estoque/relatorios/investigacao_lista.html`
- `estoque/templates/estoque/relatorios/investigacao_produto.html`
- `estoque/templates/estoque/relatorios/produtos.html`
- `estoque/templates/estoque/relatorios/produto.html`
- `estoque/templates/estoque/relatorios/produto_comprador_notas.html`
- `estoque/tests_inteligencia_clientes.py`
- `diagnostics/verificar_investigacao_local_leitura.py`
- Este documento.

Validação: 76 testes aprovados pelo executor
`inventario.validar_confiabilidade_postgresql`, cobrindo os módulos
`estoque.tests_inteligencia_clientes`, `estoque.tests_investigacao_comercial`,
`estoque.tests_analise_desempenho`, `estoque.tests_media_diaria` e
`estoque.tests_relatorios_produtos_indicadores`. Cluster PostgreSQL descartável,
local e isolado, encerrado pelo executor; sem migrations. As expectativas dos
testes de apresentação foram atualizadas para os cabeçalhos curtos e para
permitir exclusivamente os details de histórico dentro da participação.
Conciliação, referência zero, unidades distintas, IDs, filtros, desempenho,
rankings e navegação permaneceram cobertos pelos testes existentes.

Conferência autenticada no sistema completo, na porta 8000, em 320, 390 e
1366 px pelo Edge: três tabelas de clientes com cabeçalhos alinhados e larguras
iguais no desktop; histórico aberto por Enter; nove indicadores preservados;
29 ausências mantidas; fluxo Resumo → Classes → Produtos → Clientes → Notas
sem cortes horizontais e com período preservado. Classes e produtos também
capturados com as tabelas na área visível. Sessão existente preservada; consultas
protegidas por transações somente leitura. Emulação de larguras, sem teste em
aparelho físico. Evidências locais em `artifacts/layout-relatorios-20261126/`,
incluindo `testes.log`, `local/resultado.json` e capturas. Avisos preexistentes de
namespace duplicado e diretório staticfiles ausente não impediram os testes.

Não houve alteração de dados reais, commit, push, deploy ou publicação.


## Acabamento final de classes e produtos — 26/11/2026

### Origem das classes questionadas

Auditoria autorizada no Neon exclusivamente em transação REPEATABLE READ READ
ONLY, com default_transaction_read_only ligado e encerramento sem escrita.
As classes são valores literais de `Produto.categoria`, não entidades com status
próprio de ativa/antiga. A investigação já enumerava todas as categorias do
cadastro, inclusive produtos excluídos, para permitir consultar classes sem vendas.
Não há classificação temporal de classe que permita determinar sua antiguidade
pelo sistema. As notas também não guardam snapshot da classe histórica.

| Categoria literal | Produtos vinculados | Marcados excluídos | Com código legado | Itens de venda históricos |
| --- | ---: | ---: | ---: | ---: |
| CALÇADOS | 9 | 9 | 9 | 0 |
| SANDALIAS | 4 | 4 | 4 | 0 |
| CARAMELOS | 26 | 26 | 26 | 0 |
| MIX DIGITAL | 2 | 2 | 2 | 0 |
| TAXAS | 1 | 1 | 1 | 0 |
| VASILHAMES | 1 | 1 | 1 | 0 |

São 43 produtos, todos excluídos e com código legado. Nenhum ativo/não excluído
nem inativo/não excluído nessas seis categorias. Foram conferidos vínculos brutos
com ItemVenda, histórico comercial completo e recortes 01–24/10 e 01–24/11/2026:
nenhuma venda. O código legado e a exclusão documentam os vínculos atuais;
não determinam, por si, a data ou arquivo exato de importação. Nenhum registro
foi excluído, reclassificado, renomeado ou fundido nesta tarefa. Evidência completa
com IDs em `artifacts/acabamento-produtos-classes-20261126/origem-classes.json`.

### Apresentação

Classes e produtos usam cinco colunas: nome, Antes, Agora, Diferença (R$) e
Variação (%), alinhadas e com larguras compartilhadas. Na apresentação das
classes, zero nos dois períodos fica oculto por padrão; o link Mostrar classes
sem vendas permite revelar e ocultar essas linhas. A lista exibida é derivada na
view depois da conciliação. O serviço financeiro, totais, dicionário de classes,
cálculos em pontos percentuais e ordenação permanecem intactos. Classes que
venderam antes e zeraram agora continuam visíveis, inclusive quando o produto
atual é inativo. A opção acompanha filtros, ordenação, navegação e retorno.
A coluna de pontos percentuais saiu somente da tela. Explicações técnicas longas
e instruções redundantes foram reduzidas; preservado o aviso de que a classe
usada é a do cadastro atual, sem histórico de classificação na nota.

Produtos: quantidades por unidade comercial, preços médios efetivos, notas e
clientes cadastrados permanecem na mesma linha em um details nativo, inicialmente
fechado. O usuário pode abrir por mouse, toque ou Enter; foco visível e alvo de
toque reaproveitam o estilo do histórico de clientes. Sem novas consultas, JS,
conversões, mudanças em unidades ou navegação obrigatória para ver os detalhes.
Links para investigar clientes e notas permanecem disponíveis. A apresentação
de clientes aprovada anteriormente foi preservada.

### Arquivos desta entrega

- `estoque/views_relatorios.py` (seleção exclusivamente visual e link de alternância).
- `estoque/templates/estoque/relatorios/base.html` (versão do CSS).
- `estoque/templates/estoque/relatorios/investigacao_classes.html`.
- `estoque/templates/estoque/relatorios/investigacao_lista.html`.
- `estoque/templates/estoque/relatorios/investigacao_produtos_lista.html` (parcial novo, reutilizando as unidades existentes).
- `static/estoque/relatorios.css` (variante compartilhada de cinco colunas e reutilização do details).
- `estoque/tests_investigacao_comercial.py`.
- `diagnostics/verificar_investigacao_local_leitura.py`.
- Este documento.

### Validação

78 testes direcionados aprovados em PostgreSQL local descartável pelo executor
`inventario.validar_confiabilidade_postgresql`: investigação comercial,
inteligência de clientes, análise de desempenho, média diária e indicadores de
produtos. Cobertura adicionada para classes zeradas opcionais, histórico em
produto inativo, manutenção dos totais e dos filtros/ordens, detalhes com PCT e
UN, abertura por Enter, fechamento por clique, cinco colunas, alinhamento e
altura compacta no desktop. As conciliações e demais regras financeiras seguem
verificadas pelos testes existentes. Cluster isolado encerrado; sem migrations.

Evidências desta entrega ficam em `artifacts/acabamento-produtos-classes-20261126/`.
Nenhuma alteração em serviços financeiros, modelos, migrations, estoque ou dados
reais; sem branches, worktrees, commit, push, deploy ou IA externa. A etapa
Avaliação do comércio e sugestões não foi iniciada.


Conferência autenticada real concluída em 320, 390 e 1366 px, com servidor
completo na porta 8000 protegido em leitura. 21 classes na apresentação padrão,
37 com Mostrar classes sem vendas; rodapé financeiro idêntico nas duas opções.
Cabeçalhos de cinco colunas; detalhes abertos por Enter e fechados por clique;
navegação Classes → Produtos → Clientes → Notas e períodos preservados, sem
cortes horizontais. Capturas fechadas e expandidas em `local/` e resultado em
`local/resultado.json`. Sessão existente preservada. A validação de celular usa
emulação no Edge, sem aparelho físico. Servidor habitual restaurado ao final.


## Ordenação interativa de classes e produtos — 26/11/2026

Concluída depois do acabamento e da limpeza visual das classes sem vendas.
A estrutura existente carrega os totais de todos os produtos e depois pagina
em grupos de 25; unidades e evidências são carregadas apenas para a página e
os destaques. Por isso a ordenação foi implementada no backend, antes do
Paginator, sem carregar todos os detalhes no navegador ou acrescentar queries.
Classes usam o mesmo critério numérico, após selecionar a lista exibida.

Clique em Classe/Produto começa em ordem alfabética crescente (acentos ignorados
somente para comparar nomes, sem alterar ou agrupar cadastros). Antes, Agora,
Diferença (R$) e Variação (%) começam em ordem decrescente; segundo clique inverte.
A seta e aria-sort indicam a coluna ativa. Valores monetários e percentuais são
os Decimal já calculados pelo serviço, nunca strings formatadas. Percentuais
sem base permanecem no final nos dois sentidos, com desempate determinístico
por identidade. O comportamento inicial continua por maior mudança absoluta
em reais. Os três controles de ordenação anteriores continuam disponíveis e
limpam o critério por coluna quando selecionados; não há duas ordens ativas.

Cabeçalhos são links GET acessíveis, funcionais também sem JavaScript. O
aprimoramento progressivo atualiza apenas a área de resultados com fetch,
DOMParser e History API, sem bibliotecas. O servidor retorna os registros
completos: nome/ID, valores, links e detalhes viajam juntos. Detalhes abertos
são restaurados pelo ID enquanto o produto continua na página retornada;
nenhum detalhe é atribuído à posição de uma linha. Produtos que saem da página
não têm estado de expansão persistido fora dela. TOTAL permanece no tfoot.

Trocar a coluna retorna à primeira página; paginação subsequente mantém a ordem.
Período, classe e opção de classes sem vendas são preservados. Os campos ocultos
do formulário acompanham a ordem atual, preservando a escolha em novas consultas.
Voltar/Avançar restaura os resultados pelo endereço. Requisições anteriores são
canceladas em cliques rápidos e respostas antigas não substituem a escolha mais
recente. Em falha de atualização, há retorno à navegação normal pelo mesmo link.
No celular os cabeçalhos ficam visíveis acima dos cartões, com alvos de 44 px
de altura e foco visível, mantendo a leitura natural das linhas.

### Arquivos desta entrega

- `estoque/services/investigacao_comercial.py` — ordenação dos registros, sem mudança nos cálculos.
- `estoque/views_relatorios.py` — validação de critérios e links/contexto dos cabeçalhos.
- `estoque/templates/estoque/relatorios/base.html` — versão do CSS.
- `estoque/templates/estoque/relatorios/investigacao_cabecalhos.html` — parcial compartilhado novo.
- `estoque/templates/estoque/relatorios/investigacao_classes.html`.
- `estoque/templates/estoque/relatorios/investigacao_produtos_lista.html`.
- `estoque/templates/estoque/relatorios/investigacao_lista.html`.
- `estoque/templates/estoque/relatorios/investigacao_ordem.html`.
- `static/estoque/relatorios.css` — estilos restritos aos cabeçalhos clicáveis.
- `static/estoque/relatorios-ordenacao.js` — atualização progressiva nova.
- `estoque/tests_investigacao_comercial.py`.
- `diagnostics/verificar_investigacao_local_leitura.py`.
- Este documento.

### Validação

81 testes direcionados aprovados em PostgreSQL descartável isolado, cobrindo
investigação comercial, clientes, análise de desempenho, média diária e
indicadores de produtos. Casos adicionados: positivos, negativos, zero, percentuais
sem base nos dois sentidos, identidade dos objetos/linhas, acentos, filtros,
critérios inválidos, exclusividade dos controles e 33 produtos em duas páginas.
A ordenação dos produtos continua com duas consultas no mesmo cenário, inclusive
para nome, valores e percentuais em ambas as direções. Nenhuma alteração no
cálculo de valores ou na conciliação das classes com as notas.

O teste visual percorreu os dez cabeçalhos (classes e produtos) nos dois sentidos
em 320, 390 e 1366 px, conferindo ordem numérica exibida, integridade de todas as
células/evidências, detalhes abertos pelo produto, total fixo, seta, aria-sort,
foco e documento preservado sem reload. Reexecutado também após o tratamento
final de cancelamento, com cliques rápidos, formulário sincronizado e Voltar:
1 teste visual adicional aprovado. Ambos os clusters encerrados pelo executor,
sem migrations. Logs em `artifacts/ordenacao-comercial-20261126/testes.log` e
`testes-interacao.log`; avisos preexistentes de namespace e staticfiles mantidos.

Conferência autenticada real nas três larguras na porta 8000: diferenças e
percentuais nos dois sentidos, Enter, linhas completas, total fixo, detalhes,
21/37 classes, filtros e fluxo Classes → Produtos → Clientes → Notas. A sessão
existente foi preservada e o servidor ficou protegido em leitura durante a
conferência. Capturas e medições em `local/resultado.json`: mediana de 1.879 ms
para classes e 2.181,5 ms para produtos (12 interações de cada, incluindo rede
Neon e atualização visual; não é tempo apenas de SQL nem promessa de latência).
Celular validado por emulação no Edge, sem aparelho físico. Servidor habitual
restaurado na porta 8000 ao concluir.

Sem alterações de registros reais, estoque, compras, vendas, modelos ou migrations;
sem branches, worktrees, commit, push, deploy, bibliotecas ou IA externa.
A etapa Avaliação do comércio e sugestões permanece fora deste escopo.


## Correspondência confirmada VARIEDADES → Variedades — 26/11/2026

Correção ao levantamento anterior: há cadastro Categoria com ID e estado ativa.
Variedades é a classe oficial #34, ativa; VARIEDADES não é uma segunda Categoria,
mas um texto legado em Produto.categoria (CharField sem FK). O cadastro conta
produtos por iexact, enquanto a investigação preservava literalmente os textos,
gerando duas linhas. A correspondência entre essas duas grafias foi explicitamente
confirmada pelo usuário; as demais continuam sem qualquer normalização por nome,
maiúsculas/minúsculas, acentos, espaços ou similaridade.

Confirmação somente leitura no Neon antes da alteração local: produto #893,
Pilha Panas Peq 13Pc/4Un, ativo, não excluído, código legado 1.12.0003,
Produto.categoria=VARIEDADES; Categoria #34 com nome Variedades e ativa=True.

A constante CLASSES_LEGADAS_CONFIRMADAS no serviço da investigação contém somente
VARIEDADES → Variedades, com referência à aprovação da classe #34. O mesmo mapa
é aplicado na chave Python e na expressão SQL de agrupamento e filtro, antes das
somas, sem alterar as fórmulas ou os operandos financeiros. A enumeração de classes
sem vendas também usa a chave canônica, evitando recriar uma segunda linha zerada.
Produtos, clientes, notas, unidades CX/UN, percentuais e ordenação continuam seguindo
seus serviços existentes. Não há novas queries para identificar classes nem escrita
no banco. Outros textos antigos como BISCOITOS e HORTEFRUTEGRANJEIROS permanecem
separados. As URLs antigas c:VARIEDADES são aceitas apenas como alias explícito;
links gerados passam a usar c:Variedades, inclusive retorno do produto #893.

A normalização de leitura é dinâmica para o período selecionado, sem números
financeiros fixos no relatório. Para 01–24/10 versus 01–24/11/2026, Variedades
apresenta R$ 907,10 → R$ 907,80, diferença +R$ 0,70. O geral continua conciliado
em R$ 59.119,90 → R$ 53.018,81, diferença −R$ 6.101,09. O produto #893 permanece
em R$ 58,00 → R$ 65,20, com as notas originais. Como antes, a classificação usada
é a atual; a nota não guarda classe histórica por item.

### Arquivos desta entrega

- `estoque/services/investigacao_comercial.py` — mapa explícito de leitura e chaves.
- `estoque/views_relatorios.py` — compatibilidade de URLs e retorno à classe oficial.
- `estoque/tests_investigacao_comercial.py` — simulação, escopo restrito e integridade.
- `diagnostics/verificar_variedades_local_leitura.py` — conferência autenticada protegida.
- `docs/regularizacao-produto-893-variedades.md` — proposta cadastral, não executada.
- Este documento.

### Validação e proposta pendente

82 testes aprovados no executor inventario.validar_confiabilidade_postgresql,
em banco descartável isolado, abrangendo investigação comercial, inteligência de
clientes, análise de desempenho, média diária e indicadores de produtos. O teste
novo reconcilia 907,10/907,80/0,70, confere CX/UN, identificação por produto, notas,
URL antiga e canônica e cadastro legado intacto. O teste de classes literais usa
BISCOITOS/Biscoitos para preservar a regra de não unir outros nomes. O teste
focalizado foi reexecutado e aprovado após conferir variantes não autorizadas e
os links canônicos finais. Ambos os clusters encerrados, sem migrations.

Conferência local autenticada concluída em 320, 390 e 1366 px, com o sistema
completo na porta 8000 protegido em leitura: uma única linha Variedades, valores
esperados, ordenação sem recarga, filtros e navegação Classe → Produto #893 →
Clientes → Notas; detalhes por unidade e sem cortes nas páginas conferidas.
Registros completos do produto #893, classe #34, oito itens e oito notas foram
comparados antes/depois e permaneceram iguais, inclusive os campos de estoque.
Sessão existente preservada. Evidências em
`artifacts/normalizacao-variedades-20261126/local/resultado.json` e capturas;
logs de testes na mesma pasta de artefatos. Celular validado por emulação no Edge,
sem aparelho físico. Servidor habitual restaurado após a conferência.

A proposta cadastral é restrita ao produto #893, somente ao campo categoria,
condicionada à reconferência do estado e autorização explícita futura. Não foi
criado comando de regularização e nenhuma correção cadastral foi executada.
Sem alterações reais, modelos, migrations, branches, worktrees, commit, push ou
deploy. A etapa Avaliação do comércio e sugestões permanece fora do escopo.

## Atenção gerencial consultável — 27/11/2026, somente local

A seção foi posicionada após os indicadores e antes da tabela. Margens baixas
mostram até três apresentações por faturamento (lucro bruto como desempate),
com nomes, unidades, margens, receita e lucro. A consulta completa ordena pela
menor margem. A faixa permanece 0% inclusive a 10% exclusive, sem meta de preço.
Prejuízos mostram os produtos e os valores; zero não cria lista. As reduções
priorizam a diferença em reais e incluem as apresentações sem vendas atuais,
identificadas separadamente e com acesso ao histórico existente. Períodos são
explicativos; a participação das classes fornece a navegação sem repetir o líder.

Os alertas reutilizam os próprios dicionários das apresentações da tabela.
Nenhum custo, regra financeira, conversão ou cálculo de rentabilidade mudou.
Atalhos expandem a classe/apresentação, focam e destacam a linha por cinco
segundos sem navegar ou perder filtros. Apenas um detalhamento fica aberto;
fechar devolve o foco ao controle. Ícone discreto junto ao nome e margem vermelha
sinalizam apresentações abaixo de 10%, sem colorir a linha inteira de vermelho.

Leitura real protegida por transação REPEATABLE READ READ ONLY confirmou,
de 01 a 27/11/2026: Creme Confeit Finisspronto Choc 1Kg, UN, 1,05%, receita
R$ 31,50, CMV R$ 31,17, lucro R$ 0,33; Creme Confeit Finisspronto 1Kg, UN,
8,10%, receita R$ 40,00, CMV R$ 36,76, lucro R$ 3,24; Skol Litrinho 23/300 Ml,
CX, 8,71%, receita R$ 1.229,00, CMV R$ 1.122,00, lucro R$ 107,00.
Nesse recorte, zero prejuízos e 189 reduções. As contagens e todos os valores
financeiros das linhas coincidem com a versão salva antes desta alteração.
Foram conferidos também os recortes até 24 e 26/11, sem alterações financeiras.

Validação: 44 testes aprovados em PostgreSQL 17.11 descartável, sem migrations;
após corrigir textos UTF-8, os três testes novos passaram novamente. Edge no
Django completo, em 1366/390/320 px, verificou correspondência, navegação,
expansão automática, abrir/fechar, pesquisa, ordenação e mudança de período,
sem overflow da página. Emulação mobile, sem aparelho físico. Os avisos locais
preexistentes de namespace estoque duplicado e diretório staticfiles ausente
continuam registrados, sem impedir os testes ou os estáticos do servidor local.

Evidências, cópias anteriores e capturas em
`artifacts/atencao-gerencial-20261127/`. Servidor de revisão local em
127.0.0.1:8000, com PostgreSQL somente leitura; DEBUG apenas no processo local,
conforme o procedimento habitual documentado, sem editar .env/settings.
Nenhum dado real alterado, migration, branch, worktree, commit, push ou deploy.
Implementação aguarda aprovação visual; nenhuma publicação autorizada nesta etapa.

## Atenção gerencial compacta — 27/11/2026, somente local

A seção agora inicia recolhida, com título e resumo das contagens. O clique no
título/seta expande três tópicos: Margens baixas, Prejuízo bruto e Quedas de
faturamento. Apenas um tópico abre por vez. Produtos, valores e consultas
completas permanecem dentro do tópico correspondente; zero prejuízos abre somente
a explicação, sem tabela vazia. Preservados os atalhos, expansão das classes e
apresentações, destaque temporário, filtros e comparação. Nenhum serviço ou
cálculo financeiro foi alterado; a mudança é de apresentação e teste do estado
inicial. A versão do CSS foi atualizada para evitar cache do layout anterior.

33 testes pertinentes aprovados no PostgreSQL 17.11 descartável, sem migrations.
No Django completo com dados reais em leitura, Edge em 1366/390/320 px confirmou
estado inicial recolhido, correspondência dos valores, navegação/expansão,
abrir/fechar, pesquisa, ordenação e mudança de período. Altura recolhida medida:
33,92 px no desktop e 53,11 px nos celulares emulados, sem overflow da página.
Capturas, verificações e logs em `artifacts/atencao-compacta-20261127/`.
Servidor local de revisão na porta 8000 com banco em somente leitura.
Sem dados reais alterados, migrations, branches, worktrees, commit, push ou deploy.
Resultado local aguarda aprovação visual.

## Leitura das quedas de faturamento — 27/11/2026, somente local

Os três destaques e a consulta completa compartilham o mesmo fragmento de
apresentação: Faturamento anterior → Faturamento atual | Queda no faturamento.
Valores e percentual da redução aparecem discretamente em vermelho, sem sinal
negativo redundante após a palavra Queda. O percentual é apresentado com uma
casa decimal e vírgula brasileira; o valor calculado permanece inalterado.
Ausência de base percentual continua explícita, sem percentual inventado.
O tópico informa as datas efetivamente comparadas, distintas do total do filtro
quando hoje foi selecionado. No recorte de 01 a 27/11, a comparação continua
sendo 01 a 26/10 contra 01 a 26/11. O exemplo Skol Lata 12/350Ml, DZ, apresenta
R$ 2.336,50 → R$ 1.080,00 | Queda R$ 1.256,50 (53,8%).

Nenhum serviço financeiro, ordenação ou critério foi alterado. Preservados os
atalhos, expansão automática e destaque das linhas, tópicos recolhíveis e filtros.
No celular, as linhas da consulta completa acomodam nome e valores sem rolagem
horizontal; permanece o limite de altura e a rolagem vertical da lista.

34 testes pertinentes aprovados no PostgreSQL 17.11 isolado, sem migrations,
incluindo formato compartilhado, períodos, percentual e preservação dos valores.
Conferência no Django completo em 1366/390/320 px, com dados reais somente leitura:
três destaques correspondem às primeiras linhas das 189 quedas e usam o mesmo
formato; filtros, navegação, expansão, fechar e ausência de overflow verificados.
Evidências em `artifacts/atencao-quedas-clareza-20261127/`.
Servidor local na porta 8000 para aprovação visual. Nenhuma alteração de dados
reais, migration, branch, worktree, commit, push ou deploy.

## Prioridade comercial de Sacos e sacolas — 07/12/2026 a 06/06/2027

Estratégia aprovada por seis meses: ampliar penetração na carteira atual,
recuperar compradores quando houver ciclo individual demonstrado e aumentar a
regularidade. Não é previsão de venda garantida nem autorização de compras,
descontos ou mudanças nas associações comerciais. A prioridade encerra em
07/06/2027, com datas centralizadas no serviço compartilhado.

Vendas e Pedidos utilizam o mesmo motor. O painel apresenta primeiro **Sacos e
sacolas**, com **Sacolas** e **Sacos**; em Sacos, reutiliza as famílias existentes.
**Descartáveis** vem em seguida, sem repetir os produtos destacados. As categorias
cadastrais permanecem intactas. Todos os grupos e subgrupos iniciam recolhidos,
expandem individualmente, ocultam-se quando vazios e mantêm os recursos de cinco
produtos, Ver mais, inclusão, dispensa, contadores, foco e rolagem existentes.

A campanha mantém obrigatória a máscara das dez últimas vendas válidas por ID
do produto, todas as preferências, suspensões, associações, estoque, preços,
apresentações e frações válidas. Sugestões habituais não são alteradas: a versão
local já usa dez notas, preservadas nesta entrega (não houve retorno a seis).

A regularidade é verificada por família, reunindo apresentações e tamanhos:
no mínimo três datas distintas, coeficiente de variação dos intervalos até 0,75
e última compra dentro do maior entre 1,5 vez a mediana e mediana mais sete dias.
São consideradas as seis datas mais recentes de cada família, em leitura
agrupada e limitada, coerente com a janela de ciclos já utilizada pelo motor;
não é uma repetição da auditoria completa nem uma marcação permanente do cliente.
Uma família regular não gera automaticamente ofertas de outros tamanhos, mas
não bloqueia famílias com outras finalidades. Produtos históricos são recuperação
apenas com ciclo familiar observado e atraso acima desse limite. Compra isolada
ou ausência de compra não comprovam abandono ou recusa.

Sacos de lixo sem histórico recebem identificação de **sondagem comercial**.
Para polpas/açaí/chopinho, lanche e farinha, o enquadramento depende de segmento
pertinente, compra prévia da própria família ou inclusão individual configurada;
a associação comercial continua necessária à expansão. Novos segmentos podem
ter produtos específicos autorizados pela interface já existente, sem alterar
o cadastro da categoria. Esses filtros não impedem venda manual nem mudam
preferências. As finalidades específicas não são intercambiáveis entre si.

O carregamento permanece somente sob demanda. Expandir, alterar quantidades,
incluir, dispensar e avançar operam no navegador. Datas por produto e família
compartilham uma consulta quando ambas são necessárias, sem N+1; compradores
anteriores podem exigir uma leitura de ciclo que antes não era necessária.
Não há novas consultas de oportunidades na abertura normal de Vendas/Pedidos.

### Acompanhamento mensal da estratégia (planejamento, sem novo relatório)

Conferir mensalmente faturamento, lucro bruto com cobertura explícita dos custos,
margem bruta, penetração deduplicada, compradores regulares e atrasos por família
e finalidade. Separar Mercadinho dos demais segmentos sem duplicar clientes
multissegmentados. Comparar a base cadastrada e os compradores ativos, mantendo
o denominador e a janela explícitos. Distinguir conquista de novo comprador,
recuperação e ampliação para outra finalidade; outro tamanho não comprova nova
necessidade atendida. Considerar despesas comerciais, estoque e capital de giro,
sem confundir lucro bruto com líquido ou projeção com resultado realizado.

As auditorias e projeções de 07/12 ficam em
`artifacts/auditoria-sacos-sacolas-20261207/`, como evidências privadas, sem carga
de dados. A entrega não cria categorias, tabelas, migrations, preferências,
associações ou revisões e preserva as alterações locais anteriores. Gate final
e publicação permanecem para depois da aprovação operacional do usuário.

# Modo Rua — carga e descarga

## Carga incremental local de 19/12/2026

Os comandos continuam sendo Carregar Modo Rua e Descarregar Modo Rua.
O primeiro ciclo é completo. A descarga bem-sucedida desativa a base e
arquiva as movimentações conforme as regras de confirmação existentes.
A carga seguinte pode usar a última base íntegra do mesmo escopo. Clientes
sem suporte ao protocolo continuam recebendo o pacote integral.

O POST com paginas=blocos1 e incremental=1 aceita um índice assinado pelo
Django no corpo. O índice é privado e não deve ser registrado em logs.
O índice não expira por idade. A identidade inclui instalação,
empresa quando disponível, origem, ambiente, usuário, permissões e dispositivo.
A instalação atual atende uma empresa por banco. Para bancos compartilhados,
o isolamento de consultas por empresa é pré-requisito independente do índice.

As consultas de vendas, pedidos e contas, os detalhes de vendas e pedidos,
a edição de pedidos e o recebimento individual podem ser reaproveitados.
O servidor decide antes de renderizar, com as relações carregadas em lote.
Mantém as coleções completas autorizadas e recalcula a lista de URLs atual.
O índice inclui os destinos e recursos da versão validada. O manifesto
reconfere os destinos e arquivos estáticos da geração atual. Ao alterar
templates, relações, filtros ou campos derivados, revisar também as chaves em
offline/rua_incremental.py e comparar com uma carga integral independente.
Uma família sem contrato de dependências deve continuar na geração integral.

O navegador valida a base anterior antes de enviar seu índice. A nova geração
importa apenas fragmentos referenciados, remapeia os índices e recompacta
blocos parciais. Cada página é conferida pelo hash integral. O worker inclui
o horário oficial atual no contexto das páginas reutilizáveis depois de
verificar os bytes estáveis. O SHA do transporte identifica a resposta HTTP.
O resumo local verifica a fotografia reconstruída no próximo carregamento.

O cache candidato tem nome próprio. A ativação e o ponteiro de reutilização
são gravados na mesma transação do IndexedDB após conferir a fila e a sessão.
A coleta de bases e caches substituídos ocorre após a confirmação do worker.
Não apaga operações, comprovantes, eventos ou arquivos de descarga. Não há
expurgo por temporizador com o navegador fechado. Uma revogação remota só pode ser
conhecida pelo aparelho quando houver comunicação com o servidor.

### Calendário e concorrência

Somente detalhes de vendas e pedidos e a edição de pedidos podem atravessar
a mudança do dia comercial sem renderização. Ainda precisam ter a mesma
versão dos dados e das dependências. Demais páginas passam pela classificação
diária ou são sempre regeneradas. A assinatura do índice usa a versão 2.
O índice anterior incompatível resulta em geração integral.

O dia da preparação e da tentativa de recuperação segue America/Belem.
O prazo de 15 minutos para acompanhar uma tentativa continua independente
da idade das páginas. Ao mudar o dia durante a preparação ou antes de ativar,
descartar o candidato e reiniciar uma vez com outra tentativa. As operações
locais usam a referência de hora da sessão de ativação e o tempo decorrido
no navegador. O instante de geração da base continua separado. O horário é
estimado sem rede. Não é possível garantir a hora civil se o relógio mudar
entre reinícios ou se o dispositivo suspender o contador durante o repouso.

Somente o HTTP 429 identificado por X-Modo-Rua-Ocupado permite repetição
automática. Reenviar o mesmo corpo e UUID, sem paralelismo, com espera
progressiva a partir de dez segundos, piso Retry-After e pequena variação
aleatória. O limite é de dez repetições ou quatro minutos de espera, o que
ocorrer primeiro. A requisição admitida tem até quatro minutos para concluir.
Durante a espera o botão de carga permite cancelar. O HTTP 202 acompanha
a mesma preparação. Não repetir automaticamente erros de credenciais ou
de integridade.

## Identificação permanente da origem — implementação local de 10/12/2026

As consultas internas de pedidos, recebimentos, vendas originadas de pedidos e
checklists de entrega reutilizam os comprovantes `OperacaoSincronizacao`, somente
dos tipos `modo_rua.*` confirmados. A etiqueta roxa “Modo Rua”, com caminhão,
identifica cada recebimento individualmente. A origem não depende de celular,
usuário, rota, data, total ou sessão do navegador. Não há novos campos comerciais.

Os detalhes distinguem `comando.created_at` (horário informado pelo dispositivo)
de `concluido_em` (confirmação do servidor), apresentam usuário e UUID da operação
e seguem o fuso documental existente, America/Belem. Horários ausentes não são
substituídos por estimativas. Checklists mantêm os comprovantes de cada fase.

Conversões novas de pedido em venda registram a referência do pedido no evento
`venda_gravada` já existente, na mesma transação e sem outra consulta/gravação.
Vendas parciais antigas podem reutilizar a referência explícita de seu evento.
Vendas integrais históricas sem referência confiável não recebem origem inferida.
O horário da efetivação da venda permanece separado do horário do pedido na rua.

Leituras agrupadas: uma consulta por conjunto de pedidos/recebimentos/checklists
e até duas por conjunto de vendas. A renderização da carga (`rua_shell`) não
executa essas consultas por página. A apresentação vale nas consultas internas
online; não acrescenta metadados aos snapshots comerciais nem altera a fila,
o protocolo ou a descarga. Notas e recibos para WhatsApp continuam independentes.

A migration `offline.0006_indice_origem_rua` apenas prepara um índice parcial
concorrente no PostgreSQL sobre tipo e ID do registro no comprovante confirmado.
Não cria campos nem altera registros. **Não foi executada**; sua aplicação depende
de autorização específica. A consulta local funciona sem o índice, mas seu custo
sobre um histórico grande depende dessa aplicação antes da publicação.

Validação: 22 testes direcionados aprovados em PostgreSQL descartável com
identidade conferida, incluindo navegador desktop/mobile, descarga/reenvio,
concorrência, pagamentos mistos, fases do checklist, releitura da origem e
reaproveitamento da carga. Imagens da nota e do comprovante de recebimento
permaneceram idênticas antes/depois da identificação interna. A comparação de
SQL para 1 e 100 entradas manteve 1 consulta de origem para pedidos e 2 para
vendas com pedido comprovado; a tag na carga não executou consultas. Não são
medições operacionais do Neon. Nenhuma movimentação real, migration executada,
commit, push ou deploy nesta etapa.

## Preparação idempotente — correção local de 09/12/2026

Após a publicação de `141f9f6b24ca228a54be39e52499a8caf0b32a63`, os logs
comprovaram dois POSTs com o mesmo UUID, separados por 16 s. A primeira
preparação terminou normalmente em 100,400 s, enquanto a repetição recebeu
429. O bloqueio não ficou órfão: confundia repetição da mesma tentativa com
uma carga diferente. Os logs não identificam qual camada repetiu o POST;
trocar apenas o método HTTP não garante entrega única.

- A mesma tentativa recebe 202 enquanto a original trabalha; o carregador
  acompanha a cada 10 s, com o mesmo identificador, sem outro cálculo pesado.
- Ao concluir, o resultado exato e seu SHA-256 ficam em arquivo temporário
  privado. A recuperação usa FileResponse, sem outra cópia integral em memória.
  Usuário, permissões, ambiente, origem, dispositivo e protocolo são conferidos
  em cada acesso. CSRF e os bloqueios de processo/PostgreSQL permanecem.
- São mantidos até dois resultados completos, recuperáveis por até 15 minutos.
  Expiração, falha e preparação interrompida não geram acompanhamento infinito;
  exigem nova tentativa explícita. A limpeza ocorre nas preparações seguintes.
  O armazenamento é efêmero da instância, não um backup nem uma fila comercial.
- O UUID fica nos metadados locais até a promoção atômica da carga. Uma falha
  de rede permite recuperar a mesma tentativa mesmo após reabrir o navegador.
  Receber 202 não ativa a carga nem elimina pendências. Todos os hashes e a
  sessão continuam sendo verificados antes da ativação.
- Outra tentativa continua recebendo 429 durante a preparação. As consultas
  de acompanhamento são curtas, sem manter a segunda thread aguardando o
  processamento pesado; vendas e demais operações podem continuar atendidas.

Sem migration, alteração comercial, layout, timeout ou configuração do Render.
Uma reciclagem completa da instância pode remover os arquivos temporários;
isso não remove cargas nem movimentações guardadas no dispositivo.

## Estabilidade das cargas consecutivas — 09/12/2026 (local, não publicado)

O operador confirmou `b1377cc80a2532dd6fae1b372cbb7dbcd6f98d47` Live.
Em produção, as três preparações terminaram no servidor em
112,454/107,875/106,150 s, sem novo estouro de memória informado. Apenas a
primeira foi confirmada no celular (~138 s); as seguintes apresentaram
falha de conexão/recusa por concorrência. Concluir a preparação não comprova
que o navegador recebeu, validou e ativou a carga.

Diagnóstico direcionado:

- `grupos=0` é o protocolo anterior, deliberadamente compatível; `grupos=170`
  corresponde ao leitor com suporte a blocos. Não representa perda de páginas.
  O leitor de conteúdo ficava fora da atualização de módulos de gerenciamento
  com uma carga ativa, permitindo combinar o carregador atualizado e o leitor
  guardado na carga anterior. O leitor agora integra essa atualização.
- O limite explícito do carregador é 180 s, incluindo recebimento do corpo.
  Não explica, isoladamente, as falhas relatadas aos 79–100 s. Não existe
  repetição automática da preparação no JavaScript da página.
- Uma carga ativa fazia o Service Worker intermediar o GET longo. Uma quebra
  nessa conexão não interrompe necessariamente o cálculo já iniciado no servidor.
  O bloqueio permanece corretamente ocupado até o término/rollback. Uma nova
  requisição durante esse intervalo recebe 429; não é evidência de lock órfão.
- Os logs apresentados não identificam a requisição responsável pela recusa
  nem a camada que interrompeu a conexão. Não atribuir a falha a um timeout
  específico, cache, memória ou repetição do navegador sem evidência adicional.

Correção local: preparar por POST autenticado e protegido por CSRF, sem
repetição automática ou redirecionamento de login transparente. O GET anterior
continua compatível. A preparação segue diretamente pela rede da página,
sem `respondWith`, fallback ou busca em cache do Service Worker. Sua atualização
é conferida antes da preparação pesada. Não houve aumento de timeout, mudança
de Gunicorn/Render, conteúdo, regras, compactação ou outra otimização.

Cada tentativa registra UUID técnico, método, protocolo, recusa e liberação do
bloqueio; o mesmo UUID acompanha o erro do navegador, duração e status HTTP,
sem dados comerciais ou credenciais. Sucesso de preparação continua distinto
de confirmação de recebimento pelo celular.

Carregar permanece desabilitado com modo ativo, mesmo sem movimentações, e
também com pendências/conflitos. A verificação existe na interface e no
carregador compartilhado. Apenas o encerramento confirmado libera nova carga.
Interrupções preservam snapshots, IndexedDB e operações; somente o cache
incompleto da tentativa pode ser removido. Se a ativação já foi persistida,
o gerenciamento a relê e mantém Carregar bloqueado.

Validação em produção/Android continua necessária após futura autorização de
publicação: carregar, encerrar com sucesso e só então carregar novamente.
Falha de rede não autoriza apagar a base, substituir carga ativa ou remover
o bloqueio; aguardar a preparação em andamento e tentar explicitamente depois.

## Velocidade — implementação local iniciada em 08/12 e concluída em 09/12/2026

Validação operacional aprovada pelo operador: carga completa em 36,05 s;
criação, edição e troca de cliente no pedido offline, com sugestões e
oportunidades corretas; Receber Cliente, entregas, checklists e notas
funcionando; descarga concluída corretamente. A publicação desta segunda
otimização foi autorizada em 09/12, sem novos ajustes funcionais ou de layout.

Base confirmada Live pelo operador: `e948ec7343e95dc419d70414672c398b0b2fa53e`.
Os logs reais dessa base registraram 131,379/133,462 s de servidor, incluindo
105,187/106,662 s em dados/páginas e 24,999/25,534 s no manifesto. SQL:
5,112/4,851 s, 53 consultas. As cargas completas Android levaram 187/188 s,
sem novo evento de falta de memória. A meta de 60–90 s permanece um objetivo;
os resultados locais abaixo não comprovam sua obtenção no Render.

### Alterações e garantias

- As apresentações comercialmente válidas são calculadas pelo mesmo helper do
  motor online e reutilizadas apenas dentro da fotografia da carga. Condição e
  contexto têm chaves independentes. Histórico, preferências, segmentos e
  exclusão das dez notas continuam individuais. Nenhum cache atravessa cargas.
- Templates compilados são reaproveitados dentro da preparação. Scripts,
  estilos e âncoras idênticos deixam de ser analisados repetidamente pelo
  manifesto; o cache de âncoras é limitado a 4.096 entradas. Permanecem as
  verificações de dependências externas, permissões, destinos e hashes.
- Fragmentos únicos são empacotados em grupos de até 256 KiB, com gzip nível 4.
  Cada grupo, fragmento e página mantém comprimento e SHA-256. O microensaio
  sobre os mesmos grupos reais encontrou, respectivamente nos níveis 1/3/4/6,
  7,53/5,30/4,98/4,71 MB e 113/271/292/393 ms de compactação local. O nível 1
  foi descartado como configuração final pelo aumento de tamanho; o nível 4
  foi escolhido como equilíbrio. Isso não modifica preços nem regras.
- O leitor mantém cache de blocos limitado a 4 MiB. No Python, as fatias são
  copiadas antes do join para não reter um bloco inteiro expulso do cache.
- O navegador novo anuncia `paginas=blocos1` somente quando seu leitor declara
  suporte. Clientes anteriores continuam recebendo fragmentos gzip individuais.
  Os leitores novos também aceitam os dois formatos anteriormente publicados.
- Todas as páginas ainda são reconstruídas e verificadas antes da ativação.
  Somente `/` e `/pedidos/criar/` recebem cópias HTML antecipadas no CacheStorage.
  As demais continuam completas no snapshot e usam o fallback já existente do
  Service Worker, com verificação do hash da página. Não há consulta remota
  como fallback nem outra versão visual das telas.
- Estáticos públicos podem ser reaproveitados de até dois caches anteriores,
  somente após conferir comprimento e SHA-256 contra o manifesto novo. Conteúdo
  alterado/corrompido é buscado novamente. Dados privados, preços e saldos são
  sempre os da fotografia nova. Nenhuma carga anterior ou fila é apagada.
- Mantidos bloqueios entre processos, snapshot somente leitura, staging,
  promoção atômica, identidade usuário/dispositivo e toda a descarga publicada.
  Os logs agora discriminam renderização, adaptação, empacotamento e grupos.
  Não houve alteração no Gunicorn, plano, timeout, models ou migrations.

### Medições incrementais em Windows e Neon somente leitura

| Etapa | Total servidor (s) | CPU processo (s) | Pico RSS (MiB) | JSON (MB) |
| --- | ---: | ---: | ---: | ---: |
| Base e948ec7 | 32,168 | 16,484 | 228,44 | 19,710 |
| Reutilização de apresentações | 29,760 | 14,219 | 230,95 | 19,709 |
| Análise compartilhada do manifesto/templates | 28,643 | 14,172 | 230,74 | 19,709 |
| Grupos gzip nível 6 | 30,893 | 16,062 | 206,46 | 12,807 |
| Ensaio nível 1 e seleção de trechos | 27,489 | 13,469 | 216,49 | 16,569 |
| Configuração final, nível 4 | 31,344 | 13,844 | 208,02 | 13,176 |

São intervenções sucessivas, não ensaios de produção. A latência SQL variou
entre execuções, inclusive 13,84 s na última linha contra 10,96 s na base.
Não atribuir toda variação do tempo de parede ao código. Não remover consultas
ou proteções para produzir uma contagem menor: foram mantidos 57 comandos
totais por requisição no cenário local.

Três cargas finais no mesmo PID, sem reiniciar: 29,969/28,783/34,569 s;
CPU 12,906/13,188/13,125 s; SQL 13,676/12,601/18,460 s; picos
207,05/212,89/213,48 MiB. Após liberar respostas, RSS 155,80/165,72/168,16 MiB.
Todas continham 1.346 páginas, 155 clientes, 432 produtos, 196 contas e 8 pedidos.
Uma medição posterior de concorrência encontrou 1.347 páginas devido à
fotografia operacional posterior, sem mudança nos critérios da carga.

No Chrome local instrumentado, as cargas completas passaram de 58,82/56,84 s
para 34,38/35,98 s. Preparação após receber os dados: aproximadamente 20,93 s
para 3,83/3,66 s. Descompactações: 14.527 para 223. CacheStorage: 1.389 para
45 gravações. Estáticos buscados: 42 na primeira carga e zero na segunda,
com os mesmos hashes. Nenhuma operação comercial foi criada nessas medições.

Com navegador reaberto e rede desligada na aba e no worker, a primeira abertura
completa levou aproximadamente 1,42 s no painel, 0,46 s em Novo Pedido,
0,23 s em Clientes, 0,11 s em Consultar Pedidos, 0,16 s em Receber Cliente,
0,17 s em Checklist, 0,10 s na nota e 0,11 s em Locações. São tempos do notebook,
incluindo HTML/DOM/scripts; não são previsões para Android. Nenhum template ou
CSS foi redesenhado. O painel com dados reais apresentou transbordamento em
320/390 px; Novo Pedido permaneceu sem transbordamento. Esse achado visual não
foi corrigido dentro da otimização; os HTMLs originais permanecem protegidos
por comparação byte a byte com a implementação anterior.
Uma abertura da carga antiga, ainda com fragmentos individuais, reproduziu o
transbordamento do painel; é preexistente e ficou fora do escopo visual.

Durante a carga, as views habituais continuaram HTTP 200 e a segunda carga
recebeu HTTP 429. Medianas antes/durante: Vendas 2,631/2,684 s; Novo Pedido
2,564/2,499 s; Receber Cliente 4,030/4,099 s. Mesmas contagens SQL: 8/5/19.
São leituras com duas threads no Windows, não Gunicorn Linux nem gravações
reais simultâneas no depósito. Gravações e conflitos são testados em PostgreSQL
descartável. As evidências privadas ficam em
`artifacts/modo-rua-velocidade-20261208/incremental/`, fora de publicação.

### Validação e situação da entrega

Os cenários aprovados são reaproveitados por identificador e registrados nos
planos privados de regressão; não se considera uma bateria interrompida como
integralmente aprovada. A execução por métodos expôs um problema de limpeza do
teste de collectstatic: o override externo era encerrado antes do override da
classe Django, deixando configuração temporária para a classe seguinte.
Os cleanups passaram a ser registrados em ordem LIFO; todas as asserções e o
build real de estáticos foram mantidos. Não foi alterada configuração de produção.

Conclusão de 09/12: 74 cenários do Modo Rua aprovados, consolidando os resultados
válidos por identificador e reexecutando os afetados. Nos 31 cenários adicionais
do motor, 30 passaram. A única falha é
`MotorOportunidadesTests.test_consultas_agrupadas_com_mecanismo_fisico_e_endpoints_protegidos`:
contagem 6 versus 5. Foi reproduzida isoladamente com o motor exato do commit
e948ec7, sem mudar a asserção. Gate habitual: 106/106 em 75,558 s, saída zero,
cluster parado; pip check e Django check aprovados.

Após o ajuste final que impede retenção dos blocos expulsos, uma confirmação
com três cargas no mesmo PID mediu 28,362/27,224/26,584 s, CPU
13,172/13,203/12,828 s e pico de 207,19/213,84/214,31 MiB. As três continham
1.347 páginas e cerca de 13,183 MB, com os mesmos 57 comandos SQL. A página
adicional corresponde à fotografia real posterior. Após liberar as respostas,
RSS 158,86/167,20/169,27 MiB; não houve reinício entre cargas. Esse ensaio curto
não substitui o acompanhamento de memória prolongado no Render.

Entrega local, sem commit, push ou deploy. Exige validação operacional e futura
autorização de publicação. Não se extrapola o ganho local para garantir 60–90 s
em produção. Nenhum dado real ou checklist antigo foi alterado.

## Otimização local após o esgotamento de memória de 08/12/2026

Validação operacional aprovada em 08/12/2026: carga de 56,39 s no notebook,
criação, gravação, reabertura e edição de pedido sem internet, com sugestões,
oportunidades e lançamento manual; descarga concluída sem pendências. Antes da
publicação autorizada, leitura do Neon confirmou os pedidos de teste 330 e 331
com status `cancelado` e nenhuma migration pendente. Não houve alteração desses
registros pelo agente. A configuração efetiva já utilizada no Render permanece
sob o Start Command existente: um worker, duas threads gthread e timeout 120 s;
esta publicação não modifica o painel ou as variáveis do Render.

O Render confirmou consumo acima de 512 MB na segunda preparação. Esta correção
local não altera o plano nem aumenta os limites de timeout. A configuração
Gunicorn de 1 processo, 2 threads e 120 segundos, preparada anteriormente,
permanece separada das medições Windows: Gunicorn Linux não foi executado neste
notebook, e nenhum ajuste foi enviado ao Render nesta etapa.

### Conteúdo integral e preparação

- Cada HTML habitual continua sendo renderizado com os mesmos dados. Trechos
  idênticos, inclusive scripts e estilos, são comprimidos uma única vez e
  referenciados por índice. O navegador recompõe os bytes originais antes de
  validar o SHA-256 e promover a carga. Não há outra versão das telas.
- A validação dos recursos lê uma página por vez. O cache de fragmentos
  descomprimidos é limitado a 4 MiB; não se retêm todos os HTMLs expandidos.
- Apresentações, associações efetivas e serializações comerciais são reutilizadas
  somente dentro da mesma fotografia transacional. Histórico, preferências e
  decisões de elegibilidade continuam individualizados por cliente. Não existe
  cache de preços ou saldos entre requisições.
- O bloqueio transacional PostgreSQL `pg_try_advisory_xact_lock` impede duas
  preparações pesadas simultâneas inclusive em processos distintos e com pool
  transacional. A segunda recebe HTTP 429; o bloqueio não afeta as tabelas
  comerciais e se encerra no commit, rollback ou perda da conexão.
- Os logs `offline.rua` registram duração total, dados/páginas, manifesto,
  serialização, quantidade de consultas, bytes e etapa de falha. Não contêm
  credenciais, nomes, valores comerciais nem texto SQL.
- Cargas antigas continuam legíveis. Permanecem o staging, a validação de hashes,
  a proteção das operações pendentes e as garantias de descarga já aprovadas.

### Comparação controlada com o código publicado c5289f7

Três cargas por versão no mesmo processo, sem reinício entre elas, com Neon em
somente leitura. RSS observado no Windows, não medição de memória do Render.
As duas versões prepararam 1.348 páginas, 155 clientes, 432 produtos,
196 contas e 9 pedidos. A variação em relação às 1.346 páginas anteriores
corresponde ao volume real encontrado neste novo levantamento.

| Medição | Publicado | Otimizado |
| --- | --- | --- |
| Tempo por carga (s) | 34,202 / 34,699 / 33,445 | 32,744 / 30,289 / 29,633 |
| Pico RSS por carga (MiB) | 455,83 / 457,38 / 458,72 | 230,17 / 234,82 / 233,94 |
| RSS após liberar a resposta (MiB) | 148,41 / 154,06 / 156,79 | 159,07 / 168,59 / 171,34 |
| JSON transmitido (MB decimais, aprox.) | 28,376 | 19,773 |
| SQL total por requisição | 56 | 57 |

O comando adicional é a admissão entre processos, não uma consulta por produto.
A média de duração caiu de 34,115 para 30,889 s (9,5%); o maior pico caiu 48,8%
e o JSON caiu 30,3%. Foram compartilhadas 64,38 MB de ocorrências repetidas no
HTML original. O pequeno crescimento do RSS retido em três execuções não permite
afirmar ausência de vazamento em execução prolongada; o pico, entretanto, não
cresceu progressivamente nesse ensaio.

Em ensaio separado com duas threads Windows, Vendas, Novo Pedido e Receber
Cliente responderam HTTP 200 durante a carga, com as mesmas contagens SQL
(8, 5 e 19 incluindo identificação do usuário). A carga concorrente recebeu
429. Medianas antes/durante: Vendas 2,607/3,089 s; Pedido 2,420/2,580 s;
Receber Cliente 4,035/4,235 s. São leituras locais com conexão Neon; outros testes
isolados estavam em execução no notebook. Não equivalem à capacidade de CPU do
plano gratuito do Render nem validam gravações reais simultâneas.

Evidências privadas em `artifacts/modo-rua-timeout-20261208/`, fora da publicação.
O teste de produção utiliza collectstatic/WhiteNoise reais em PostgreSQL
descartável. A confirmação de memória e tempo no Android/HTTPS do Render exige
validação posterior à publicação autorizada; não se promete que o pico Windows
seja igual ao pico da instância Linux de 512 MB.

Arquivos desta otimização: `offline/rua.py`, `rua_comercial.py`,
`rua_paginas.py`, `rua_recursos.py`, novo `rua_compartilhados.py`,
`estoque/services/recomendacoes_clientes.py`, `sistema/settings.py`,
`static/offline/rua-store.js`, `service-worker.js` e novo `rua-conteudo.js`.
Testes: `offline/tests_modo_rua.py`, `tests_preparacao_rua.py` e
`tests_compartilhados_rua.py`. Não foram alteradas as regras da descarga.

A pasta fixa de publicação continua limpa na base publicada `c5289f7`.
A principal conserva o histórico local anterior e todos os fontes físicos;
o alinhamento do histórico e o manifesto da futura candidata não foram
considerados aprovados por estes testes. Não se transportou código, não se
regeneraram hashes para contornar a auditoria e não há autorização de publicação.

### Verificação final desta otimização

Gate habitual: 106/106 aprovados em 116,316 s, cluster encerrado normalmente.
Suíte específica atual: 69/69 aprovados em 432,514 s, incluindo igualdade byte a
byte dos HTMLs, paridade comercial, bloqueio entre processos, staging,
interrupções, reabertura, idempotência, concorrência, perda de resposta,
arquivos hashados e ciclo completo sem rede nas larguras 1366, 390 e 320.
Dependências consistentes e Django check sem problemas.

No navegador Chrome com perfil isolado e volume real, sem outras baterias em
execução, a carga registrou 57,771 s até ser validada/promovida e 62,997 s até o
painel estar ativo. Foram carregadas 1.348 páginas e 19.772.778 bytes. Com a rede
desligada tanto na aba quanto no Service Worker, painel central, Novo Pedido,
checklist de entrega e gerenciamento do Modo Rua permaneceram acessíveis. Zero
operações foram criadas e a sessão existente permaneceu inalterada. Uma medição
anterior concorrente com testes registrou 99,984 s e foi mantida como evidência
de contenção local, não usada como tempo isolado nem como regressão comprovada.
Não existe comparação controlada anterior da carga completa no mesmo navegador;
o ganho percentual informado acima se refere à preparação no servidor.

Na suíte específica, o invólucro retornou erro após os testes porque o checkpoint
do PostgreSQL descartável demorou mais que os 30 s previstos para encerramento.
O log confirmou shutdown completo às 18:13:16 e `pg_ctl status` confirmou ausência
de servidor em execução. Não se enfraqueceu teste nem se alterou seu limite para
ocultar o aviso; o gate de 106 testes terminou com exit 0. Essa ocorrência é
distinta de uma falha das asserções ou da preparação da carga.

## Escopo autorizado em 07/12/2026

Referência operacional: CARREGAR → TRABALHAR NORMALMENTE → DESCARREGAR.
O programa antigo não está disponível e não é fonte de código. Todo reaproveitamento
é da aplicação Django atual. Etapa 1 entrega carga e consultas offline; pedidos,
recebimentos e confirmações locais serão implementados nas próximas etapas.
Nenhuma venda definitiva offline é autorizada.

## Direção atual: mesmas telas, sem menu paralelo

A página `/modo-rua/` gerencia carregamento, estado, pendências e, em etapa futura,
descarga. O acesso **Modo Rua** está no grupo Movimento do painel central existente,
condicionado às mesmas permissões do endpoint. O retorno usa `estoque:home` (`/`).
Não há menus próprios de clientes, produtos, cobranças, pedidos ou checklists.
Não carregado e processamento têm aparência neutra; verde significa carga validada
ou ativa. Após carregar, o operador pode retornar pelo botão **Voltar ao painel
central**, sem um timer que o retire da confirmação.

A carga e suas proteções foram preservadas. As telas operacionais habituais
agora usam a fotografia local quando o modo está ativo, mesmo com internet.
O fallback para uma interface genérica foi retirado. A preparação utiliza os
templates originais, sem executar views que possam criar registros ao abrir.

### Integração de leitura implementada

1. **Uma fonte operacional compartilhada.** Ler uma vez a fotografia ativa por
   página. Com Modo Rua ativo, dados comerciais vêm dela mesmo com internet.
   Sem Modo Rua, são mantidas as fontes online atuais. Não selecionar a fonte apenas
   pela conectividade nem misturar silenciosamente carga e consultas ao Neon.
2. **Mesmas rotas, templates e componentes.** Preparar shells neutros a partir
   dos templates atuais, com seus controles e scripts, sem credenciais, CSRF ou
   HTML autenticado em cache compartilhado. O Service Worker entrega essas
   telas para rotas explicitamente adaptadas quando o modo estiver ativo,
   online ou offline. Não criar outro menu nem substituir telas não preparadas.
   A escolha da rota deve aguardar a leitura do estado ativo no IndexedDB,
   inclusive ao iniciar um worker novo, sem depender de um flag apenas em memória.
   A carga inclui as capacidades de interface obtidas das permissões atuais;
   elas organizam os controles, mas não concedem autorização ao servidor.
3. **Adaptadores nos pontos de leitura existentes.** Injetar a fonte nas funções
   de autocomplete, catálogo, contas, sugestões e oportunidades. Não substituir
   `fetch` globalmente. Pesquisa, filtros, paginação e preços passam a usar a
   fotografia local, preservando os componentes e cálculos atuais. Recursos
   externos indispensáveis precisam integrar a carga verificada.
   Bootstrap e qrcodejs, nas mesmas versões já utilizadas, estão empacotados
   localmente para as cópias da carga. Os templates online não foram alterados.
4. **Somente depois, gravações.** Validar painel e leituras habituais primeiro.
   Em seguida implementar Salvar Pedido na fila; depois recebimentos e
   confirmações. Até autorização e implementação, não apresentar gravações como
   disponíveis offline. Nunca reativar vendas definitivas do piloto antigo.

| Tela existente | Reaproveitamento e adaptação necessária |
|---|---|
| Painel central — `home.html` | Preservar quatro colunas, grupos e links; preparar o próprio painel para abrir da carga, com atalhos autorizados e sem CRUD cadastral offline. |
| Clientes e produtos | Manter os templates existentes; alimentar controles e resultados com a carga local. |
| Pedidos — `pedido_criar.html`, `pedidos_lista.html`, `pedido_detalhe.html` | Reusar seleção de cliente/operador, itens, unidades, preços, foco e os painéis comerciais; trocar a fonte de leitura. Salvar localmente será etapa posterior. |
| Recebimentos — `receber_cliente*.html`, `contas_receber.html` | Apresentar contas e saldos da carga, incluindo os antigos. Recebimentos locais terão comando próprio, sem POST central durante o percurso. |
| Entregas e checklists — `entregas_dia.html`, `entrega_checklist*.html` e templates de locações | Preservar a conferência e o fluxo habituais, alimentando tarefas e quantidades locais. Confirmações serão adaptadas posteriormente. |

Conectividade e Modo Rua continuarão independentes. A data da carga identificará
preços, estoques e saldos de referência. Não haverá carga, descarga ou atualização
automática no retorno da rede.

Cuidados: permissões efetivas da Rose sem concessões automáticas; chamadas AJAX
e dados calculados no servidor; sessão expirada; recursos CDN; abas com digitação
não salva durante a ativação; compatibilidade dos contratos com a carga atual.
Uma mudança de modo não deve recarregar uma tela e perder o que está digitado.
Na futura descarga, o servidor revalidará autorizações, estoque e financeiro.

Painel, leituras e navegação sem rede foram validados. Pedidos, recebimentos e
confirmações locais continuam como próximas etapas. O Worker bloqueia escritas
antes de qualquer rede (HTTP 423) e nunca usa o servidor como fallback comercial.
Outra aba com formulário antigo é pausada quando a carga/fonte muda, sem
recarregamento automático nem descarte de digitação. Não há migration nesta etapa.

## Infraestrutura de carregamento preservada

- Entrada no indicador de conectividade do sistema: **Carregar Modo Rua**.
  Página integrada em `/modo-rua/`, no mesmo servidor, origem e autenticação.
- Reutiliza `Repository`, `openDB`, identificação de dispositivo e os stores
  `metadata`, `snapshots` e `operations` de `vendas-offline-pilot` versão 1.
- Não altera a versão do IndexedDB, tabelas Django, `.env` ou migrations.
- Não reativa o piloto antigo: `OFFLINE_SUSPENDED=True` permanece habilitado.
  A nova carga nunca chama o sincronizador nem os finalizadores de venda.
- **Carregar Modo Rua** prepara tudo sem seleção de clientes/rota. A ativação
  depende de conferir identidade, integridade SHA-256, recursos e conclusão
  da transação local. A sessão é reconferida antes da ativação.
- Templates preparados contêm dados privados e ficam no cache exclusivo da
  carga por usuário/dispositivo/origem, compactados e verificados por SHA-256.
  Nunca são colocados em cache público ou compartilhado entre usuários.
- Cargas e caches anteriores não são removidos. Uma falha de download, hash,
  recurso, quota ou transação não promove a carga incompleta.
- Nova carga é recusada se houver operações identificadas como Modo Rua ainda
  não descarregadas. Operações antigas permanecem intactas e não são reenviadas.
- Carregamento concorrente é protegido por Web Locks e reconferência das
  operações na mesma transação de ativação.
- Online/Offline vem do health do sistema, independentemente do Modo Rua ativo.
  Retorno da conexão só permite atualizar o indicador: não carrega nem transmite.
- **Descarregar Modo Rua** permanece desabilitado nesta etapa de consulta.

## Dados preparados

Clientes ativos com dados operacionais de contato/endereço; produtos ativos e
não excluídos, preços vigentes à vista/a prazo, apresentações, equivalentes,
conversões e saldos de referência pelo mecanismo oficial, inclusive físico.
Produtos com conversão inconsistente continuam consultáveis com aviso.

Todas as contas abertas/parciais, sem corte de idade e sem restringir aos clientes
ativos, incluindo contas legadas; itens das notas relacionadas; pedidos abertos/
parciais e itens; entregas não concluídas e seus checklists; tarefas operacionais
de locação pendentes, parciais ou não realizadas, itens e conferências existentes.
Não é aplicada a antiga limitação de 200 tarefas.

Sugestões habituais e oportunidades completas nas duas condições de pagamento,
preferências vigentes, segmentos e destaques. Prioridade de sacos e sacolas,
regularidade por finalidade e máscara das dez notas continuam sendo calculadas
pelo mesmo motor comercial, sem regras paralelas de preço ou elegibilidade.

`PreparacaoComercial` carrega as fontes em lotes. O motor aceita essa fotografia
somente para a preparação; as chamadas online normais permanecem iguais. Datas
de ciclo são limitadas às seis últimas por cliente/produto ou finalidade; o
histórico completo não é transportado. Cards idênticos são transmitidos uma vez
em `comercial_itens`, com referências nos resultados por cliente/condição.
Essa normalização não modifica os resultados ou a ordenação do motor.

## Autenticação e limites

A carga exige usuário ativo, autenticação Django e as permissões existentes:
`offline.registrar_observacao`, consulta de clientes, produtos, contas a receber,
pedidos, rotas, locações e tarefas operacionais. Não são criadas permissões novas.
O shell público contém apenas a interface, sem dados de clientes, usuário ou CSRF.

Depois de carregar, consultas continuam disponíveis no perfil do navegador
mesmo sem sessão válida no servidor: isso não equivale a autenticação offline e
não concede autorização para chamadas ao servidor. Nova carga exige sessão válida.
Troca conhecida de usuário e saída explícita desativam o acesso à carga, sem
apagá-la. Não são armazenadas senhas ou tokens de sessão no snapshot.
O armazenamento local não é criptografado: usar aparelho/perfil protegido.

Os formulários operacionais atuais dependem do servidor e aguardam os adaptadores
descritos na proposta acima. A gestão da carga não os substitui. Login, APIs,
POSTs e a tela de vendas não ganham fallback de gravação.

Não há garantia contra limpeza de dados, perda/dano do aparelho ou revogação
de armazenamento pelo navegador. É solicitada persistência quando suportada.
Não há expurgo/retencão automática de cargas nesta etapa. Exportação de operações
e política de retenção devem ser concluídas antes da fase que gravará movimentações.

No celular é necessária origem HTTPS estável; `127.0.0.1` é exceção segura para
o navegador do próprio notebook, não endereço de acesso pelo telefone. Não houve
publicação antecipada para teste móvel.

## Medições anteriores da carga sem as telas habituais, 07/12/2026

Neon somente leitura; carga completa no notebook. A base é compartilhada e os
totais refletem o instante da medição, não a auditoria anterior.

| Medida | Resultado |
|---|---:|
| Clientes ativos | 155 |
| Produtos ativos | 432 |
| Contas abertas/parciais | 195 |
| Pedidos abertos/parciais | 5 |
| Registros de entregas não concluídas | 316 |
| Tarefas de locação pendentes | 7 |
| JSON antes de compartilhar cards repetidos | 27.405.151 bytes |
| JSON final | 3.380.946 bytes |
| Recursos de consulta medidos | cerca de 52 KB |
| Comandos SQL da preparação | 25 |
| Preparação no carregamento pelo navegador | 12,62 s |
| Tempo SQL nessa preparação | 5,47 s |
| Carga completa até ativação local | 19,93 s |

Redução de aproximadamente 87,7% do JSON. Estimativa gzip calculada separadamente
em memória: 243.511 bytes; não representa transferência comprimida medida.
Os recursos podem variar ligeiramente com documentação/correções posteriores.

Comparação pelo motor online existente, duas condições por cliente: Marcila #701,
17 comandos/5,81 s; Rezuene #54, 18 comandos/3,74 s. O lote completo usa 25 comandos
para toda a carteira, sem executar esse conjunto individualmente para cada cliente.
Esses tempos não são uma comparação de cargas de volumes iguais nem devem ser
extrapolados como ganho percentual. Os resultados completos dos dois clientes
conferiram nas duas condições (123 e 211 oportunidades à vista, respectivamente).

## Validação

44 testes direcionados/regressivos aprovados em PostgreSQL descartável, incluindo
motor, campanha de sacos e sacolas e suspensão do piloto. Casos próprios da etapa:
carga sem escrita, contas antigas, hash, permissões, paridade e ausência de SQL
por cliente depois de preparar as fontes, custo de consultas constante ao adicionar
clientes, falha de recurso, checksum e quota, preservação da carga e das operações,
bloqueio por pendências, navegação sem rede, reabertura do navegador sem cookie
de sessão, isolamento de identidade e ausência de envios no retorno de conexão.

Navegador real no servidor habitual 8000: carga, consultas sem rede e layout em
1366, 390 e 320 pixels, sem overflow horizontal. Usada cópia temporária da sessão
vigente, sem login novo; a sessão habitual permaneceu idêntica. Nenhuma mensagem,
operação comercial ou preferência foi criada. Evidências privadas em
`artifacts/modo-rua-etapa1-20261207/`, fora do pacote de código.

## Validação manual

1. Entrar no sistema habitual e acessar `/modo-rua/` ou o atalho no indicador.
2. Clicar **Carregar Modo Rua** e aguardar confirmação verde de carga validada.
3. Conferir estado, data e pendências; clicar **Voltar ao painel central**.
4. Utilizar os menus habituais de clientes, produtos, pedidos, recebimentos,
   consulta de notas, entregas e checklists, com e sem conexão. Conferir a faixa
   de base local. Cadastros, finalizações e confirmações continuam bloqueados.
5. Retorno de rede não deve disparar carga ou descarga automática.

Sem migrations, gravações comerciais reais, commit, push ou deploy nesta etapa.

## Arquivos desta etapa

- `offline/rua.py`, `offline/rua_comercial.py`, `offline/urls.py`.
- `estoque/services/recomendacoes_clientes.py` (fontes opcionais em lote).
- `sistema/acesso.py` (registro das views com proteção explícita).
- `offline/templates/offline/rua.html`.
- `estoque/templates/estoque/includes/offline_global.html`.
- `estoque/templates/estoque/home.html` (acesso no painel central).
- `static/offline/rua.js`, `rua-store.js`, `rua-entry.js`, `rua.css`.
- `static/offline/service-worker.js`.
- `offline/tests_modo_rua.py` e este documento.

## Medições da integração concluída, 07/12/2026

Leitura real do Neon, sem operações comerciais. Navegador temporário autenticado
na instância habitual 8000; sessão original preservada.

| Medida | Resultado |
|---|---:|
| Clientes / produtos ativos | 155 / 432 |
| Contas abertas/parciais | 194 |
| Pedidos / entregas / tarefas de locação | 5 / 316 / 7 |
| Pacote JSON, incluindo HTML compactado | 23.054.825 bytes |
| Recursos descompactados descritos no manifesto | 88.609.618 bytes |
| Comandos SQL da preparação | 49 |
| Tempo SQL | 8,57 s |
| Preparação dos dados e templates | 23,64 s |
| Carga completa até validação e ativação | 39,58 s |

Os 88,61 MB representam a soma lógica de recursos e páginas descompactadas,
não o tráfego adicional: páginas já chegam compactadas dentro do JSON e assim
permanecem no cache. O pacote cresceu porque agora inclui as telas habituais,
notas e checklists; não é comparável ao antigo pacote de consultas genéricas.
Não há consulta SQL por cliente ou template; a renderização rejeita SQL implícito.
Paridade completa com o motor online confirmada para Marcila e Rezuene nas duas
condições. A diferença de uma conta frente à medição anterior corresponde à
fotografia mais recente do banco compartilhado, não a uma escrita desta etapa.

Validações específicas cobrem integridade, interrupção, quota, identidade,
preservação de operações, custo SQL constante, navegação habitual online/offline,
filtros, bloqueio de POST, modo inativo e reabertura sem conexão. Checklists de
locação pagos mas ainda pendentes também integram a carga.

Resultado final: 24 testes direcionados aprovados em PostgreSQL descartável
(9 de Modo Rua e 15 regressivos de suspensão/fluxo online). Após o ajuste final
de contexto/conectividade, os três testes reais de navegador de integração foram
reexecutados e aprovados em 23,21 s. A ativação em outra aba preserva a digitação
e pausa o formulário antigo, sem misturar fontes. Os 44 testes prévios do motor,
campanha e suspensão permanecem como evidência anterior; não foram repetidos.
`git diff --check` sem problemas. Sem migrations ou publicações.

### Limitações explícitas

- Somente consulta e composição transitória de itens: nada é salvo offline ainda.
  Não preparar um pedido real esperando recuperá-lo após fechar a tela.
- Consulta de notas abrange contas abertas e notas vinculadas às entregas
  carregadas; não carrega indiscriminadamente todo o histórico de vendas.
- Telas e registros fora da carga são bloqueados com aviso, sem misturar Neon.
- Preços, estoque, saldos e preferências são a referência do instante da carga;
  o modo ativo não atualiza silenciosamente esses dados quando a rede volta.
- Cargas anteriores à integração precisam de novo carregamento explícito.
  São preservadas, assim como quaisquer operações pendentes.
- Acesso sem rede reutiliza a identidade da carga no dispositivo já autorizado.
  Saída/troca conhecida de usuário bloqueia o acesso local; sair do servidor
  requer conexão. Não guardar a carga em aparelhos compartilhados sem controle.
- Requer navegador com Service Worker, IndexedDB, Web Locks e DecompressionStream.
  Celular deverá usar origem HTTPS apropriada; 127.0.0.1 refere-se ao notebook.
- Caches anteriores continuam preservados; não foi criada rotina de exclusão.

Arquivos adicionais: `offline/rua_paginas.py`, `offline/rua_recursos.py`,
`static/offline/rua-dados.js`, `rua-operacional.js`, `rua-operacional.css`,
`rua-filtros.js`, arquivos licenciados em `static/vendor/`. `offline/views.py`
fornece CSRF atual somente quando solicitado explicitamente ao sair de uma tela
local, sem gravar o token na carga nem alterar a resposta normal de sessão.

## Correção de Entregas do Dia — 07/12/2026

A carga inicial reutilizava indevidamente as notas de contas/entregas como lista
de vendas disponíveis e o Worker ignorava `?data=`. Na situação real auditada,
isso mostrava 404 vendas para 07/12. O GET online seleciona vendas por
`data_venda` e rotas por `data`, independentemente uma da outra.

`offline/rua_entregas.py` prepara essas consultas com quatro leituras agrupadas
na mesma transação da carga, incluindo vendas do dia sem conta aberta/entrega.
O template original é preparado por data; Buscar seleciona a cópia correta no
cache, sem rede nem SQL. A ordenação e a identificação de entregas existentes
seguem os critérios e o helper online. Nenhuma alteração em Receber Cliente.

Datas preparadas: dia da carga e datas de notas/entregas já carregadas. Não é
transportado todo o histórico indiscriminadamente. Data fora da carga gera aviso
explícito, nunca resultado falso ou fallback ao Neon. Cargas anteriores precisam
ser refeitas pelo comando habitual, com as proteções de pendências preservadas.

Comparação independente READ ONLY no Neon: 05/12 = 13 vendas e nenhuma rota;
06/12 = 13 vendas e nenhuma rota; 07/12 = 12 vendas e uma rota. Mesmos IDs e ordem
na consulta online e na preparada. O online mantém rotas concluídas e permite
notas anteriores dentro de rotas agendadas no dia: isso é regra existente e foi
preservado. Não autoriza incluir essas notas no quadro de vendas de outra data.

Regressões isoladas cobrem vendas sem entrega, datas diferentes, rotas concluídas,
notas anteriores em rotas atuais, equivalência com o GET online e cliques reais
sucessivos em Buscar, com e sem internet, sem gravações ou consultas ao servidor.

Resultado: 11 testes do Modo Rua aprovados em 50,80 s. Navegador autenticado no
servidor habitual 8000 confirmou os mesmos IDs/ordem do online para 05, 06 e 07/12,
usando Buscar no Modo Rua com conexão e depois totalmente sem rede. Sessão habitual
preservada. Carga medida: 24.572.370 bytes, 79 datas, 53 comandos de preparação
(quatro adicionais agrupados), 28,67 s de preparação e 44,16 s até ativação.
Essa medição inclui a seleção completa das vendas por data; os tempos dependem
da conexão e não representam um teste controlado de ganho de velocidade.
Evidências privadas em `artifacts/modo-rua-entregas-20261207/`, fora da publicação.

## Checklists concluídos e integridade da navegação — 07/12/2026

O checklist da rota 219 estava excluído da preparação antiga: seu bloco 809
continua com status textual `pendente`, mas possui `entrega_concluida=True` e
`conferido_cliente=True`. Seus quatro itens estão carregados e entregues. A
consulta online permite abrir esse registro; a carga filtrada só por pendências
não podia representar os mesmos links de Entregas do Dia. Nenhum estado real foi
alterado para corrigir a apresentação.

A preparação de entregas passou a incluir detalhes, checklist global, checklist
individual e notas de todas as rotas das datas contempladas, incluindo concluídos.
Os templates originais são reutilizados. Estados, quantidades, unidades,
responsáveis, observações sincronizadas e horários existentes são preservados.
Quando o GET online criaria campos ainda ausentes de um checklist normal, a carga
apresenta objetos pendentes apenas em memória, sem gravação ou datas inventadas.
Pendências reprogramadas usam o mesmo helper de restrição da origem, com os dados
carregados em lote; a execução online padrão desse helper permanece igual.

Não executar as views de checklist contra o Neon para preparar/testar a carga:
seus GETs podem criar itens. A preparação continua em transação somente leitura.
O índice de consultas concluídas é independente da fila de movimentações pendentes.
Checklists e comprovantes existentes das locações carregadas também mantêm seus
links para os templates originais de consulta, sem permitir compartilhar/gravar.

O manifesto valida automaticamente os links de consulta adaptados antes de
aceitar a carga: painel/aliases, entregas, checklists, notas, pedidos e consultas
de locações. Um destino necessário ausente interrompe a nova carga e preserva
a anterior. Cadastros, relatórios e operações ainda não adaptados não ganham
autorização nem execução no servidor por essa verificação.

A página de indisponibilidade usa o padrão claro do sistema, com retornos ao
painel, Entregas do Dia e Modo Rua, inclusive em 320 px. Com carga íntegra, o
retorno anterior funcionou no teste sem rede; não foi possível atribuir a falha
observada pelo operador a um erro específico desse link. Foi reproduzido e
protegido também o caso de perda da entrada do painel no Cache Storage: o Worker
agora recupera a página do snapshot local, conferindo tamanho e SHA-256, sem rede.
Não apaga carga, fila ou evidências, e não usa o Neon como fallback.

Na conferência do notebook foram encontrados processos Django antigos, inclusive
com recarga automática. Foram encerradas somente as instâncias desta pasta e
mantido um único servidor habitual na porta 8000, com a versão local atual.

Validação inicial da carga real READ ONLY: checklist 219 presente com quatro
produtos conferidos, 545 consultas individuais, 676 páginas de checklist e 1.589
destinos de consulta verificados. Todas as gravações continuam bloqueadas.
Evidências privadas: `artifacts/modo-rua-links-20261207/`.

Validação final em navegador autenticado na porta 8000: checklists 219, 218 e 217
abriram com HTTP 200 e sem rede; o 219 exibiu seus quatro itens conferidos. Retorno
para Entregas do Dia e para o painel aprovado, inclusive removendo a entrada do
painel apenas do cache do perfil temporário. Página de aviso conferida em 1366,
390 e 320 pixels. Sessão habitual preservada e nenhuma gravação comercial enviada.

A carga completa de consultas passou a 43.778.533 bytes (43,78 MB), 52 comandos
SQL de preparação e 75,88 s até ativação no navegador. Ela inclui mais notas e
checklists concluídos que a carga anterior; o aumento de volume/tempo não deve
ser ocultado como ganho de desempenho. A navegação continua local, sem SQL por
clique. A medição refere-se a 07/12 e não é uma nova medição após o reinício.

Retomada em 08/12/2026: arquivos funcionais e evidências anteriores preservados;
17 testes do Modo Rua aprovados anteriormente reaproveitados, com reexecução dos
três cenários essenciais de checklists concluídos, retorno com cache incompleto
e integridade dos links — todos aprovados em 17,84 s, em banco descartável.
Instância habitual já existente da mesma pasta preservada na porta 8000; acesso
autenticado ao painel, Modo Rua e Novo Pedido confirmado com HTTP 200, sem nova
carga ou login. Não houve migrations, commit, push ou deploy. Para incorporar a
correção em uma carga antiga, usar explicitamente Carregar Modo Rua antes de
desconectar, mantendo a proteção contra sobrescrita de movimentações pendentes.

## Retenção dos checklists — 08/12/2026

Substitui a retenção anterior de todas as rotas das datas consultáveis. A unidade
é o checklist da entrega/rota, como o 219. Entram todos os checklists com pendência,
sem corte de data, e no máximo cinco totalmente concluídos. Uma rota mista fica
integralmente disponível: seus blocos conferidos são contexto da operação ainda
pendente e não consomem a cota de cinco rotas totalmente concluídas.

A classificação usa os blocos e as conferências reais, não apenas o status textual
da rota. Conclusões explícitas permanecem respeitadas; conferências parciais não
finalizadas continuam pendentes. A ordem dos concluídos usa a atualização mais
recente dos seus itens de checklist, com atualização da rota como fallback legado
e data/ID como desempate. Não se inventa uma data de conclusão nem se altera o
histórico. A seleção é global, inclusive para pendências anteriores às datas das
notas e contas inicialmente carregadas.

As telas locais por data mostram apenas os checklists retidos, com indicação da
regra de carga. Não há links para os excluídos; nota fora das operações/contas
carregadas aparece identificada, sem link. O template online mantém o comportamento
anterior. A validação automática de destinos continua obrigatória antes de ativar
a carga. Notas e itens necessários às rotas retidas são preservados, inclusive
quando a pendência antiga não estava na seleção anterior.

Todas as contas abertas/parciais continuam sem limite de data ou quantidade.
Uma dívida antiga conserva sua nota mesmo que o checklist da respectiva rota
tenha ficado fora dos cinco concluídos. Nenhum recebimento, saldo, associação ou
preferência é alterado pela retenção. Gravações permanecem bloqueadas.

Medições reais na porta 8000 em perfis temporários, mesma metodologia, Neon apenas
por leitura; sessão habitual preservada em ambas:

| Medida | Antes | Depois |
|---|---:|---:|
| JSON da carga | 43.800.622 bytes | 26.817.406 bytes |
| Carregamento até ativação | 79,26 s | 58,73 s |
| Preparação | 42,69 s | 32,42 s |
| Comandos SQL de preparação | 52 | 52 |
| Páginas preparadas | 2.385 | 1.328 |
| Checklists de entrega/rota | 131 | 92 (87 pendentes + 5 concluídos) |
| Consultas individuais de blocos | 545 | 411 |
| Contas abertas/parciais | 194 | 194 |

Os itens brutos das notas passaram de 1.701 para 2.069 para manter consistentes
as referências das operações retidas, incluindo pendências antigas. Isso não
significa aumento do histórico de checklists: o total de páginas e bytes caiu.
Os tempos são amostras operacionais locais sujeitas à latência, não garantia de
tempo fixo em outro dispositivo/conexão. A navegação não ganhou consultas SQL.

17 testes de regressão e três testes novos aprovados em PostgreSQL descartável.
Os novos cobrem retenção/ordem dos cinco, pendência de 900 dias, rota mista,
conferência parcial, dívida antiga com nota preservada e ausência de links para
checklists excluídos no navegador sem rede. Evidências em
`artifacts/modo-rua-retencao-20261208/`, fora da publicação. Sem migrations,
alterações comerciais reais, commit, push ou deploy.

## Diagnóstico do aumento do tempo de carga — 08/12/2026

Complemento de desempenho, sem nova mudança funcional ou estrutural. Foram
reaproveitadas as medições anteriores e realizada instrumentação privada do
servidor e de um perfil temporário de navegador. Nenhuma credencial, texto de SQL
ou parâmetro de cliente foi registrado; as leituras do Neon foram protegidas.

### Por que passou de 39,6 para aproximadamente 76 segundos

| Etapa histórica | JSON | Tempo registrado | SQL de preparação |
|---|---:|---:|---:|
| Primeira integração às telas habituais | 23,05 MB | 39,58 s | 49 |
| Inclusão abrangente de notas/checklists históricos | 43,78 MB | 75,88 s | 52 |
| Retenção atual: pendentes + cinco concluídos | 26,82 MB | 58,73 s | 52 |

São registros de etapas e volumes diferentes, não um benchmark controlado de
uma mesma versão. Nas duas primeiras amostras, o SQL passou de 8,57 s para
10,67 s: isso explica apenas uma parte pequena dos 36,30 s adicionais. O aumento
principal acompanhou a preparação, varredura, transferência e armazenamento de
mais documentos HTML, incluindo consultas individuais e notas de rotas antigas.
Na comparação específica da retenção em 08/12, os documentos passaram de 2.385
para 1.328 e o pacote caiu 38,77%, com 25,90% menos tempo registrado na amostra.

### Perfil detalhado da carga atual (instrumentado)

Uma execução privada do endpoint levou 43,40 s, com 52 comandos SQL e 1.328 páginas:

| Trabalho no servidor | Tempo |
|---|---:|
| SQL da preparação | 11,42 s |
| Renderização dos templates | 8,75 s |
| Compactação das páginas | 1,66 s |
| Outras etapas da preparação e montagem dos objetos | 12,01 s |
| Manifesto de recursos e validação dos links | 9,14 s |
| Serialização final do JSON | 0,29 s |

Os tempos de subetapas abaixo estão contidos nos totais, não devem ser somados
novamente. Dos 9,14 s do manifesto, 6,88 s foram gastos na validação dos links e
0,19 s na descompactação de páginas que haviam acabado de ser compactadas. A
leitura física dos arquivos estáticos levou apenas 0,02 s.

Os maiores grupos de documentos foram 463 notas, 411 checklists individuais,
156 páginas de Receber Cliente, 92 checklists de rota, 92 detalhes de rota e 81
páginas de Entregas do Dia. Juntos com as demais telas, geraram cerca de 104,64 MB
de HTML antes da compactação. O conteúdo fixo dos templates se repete entre os
documentos, embora cada URL mantenha seu contexto e seus dados próprios.

Não houve renderização repetida da mesma URL. Houve apenas um HTML idêntico
adicional, correspondente às formas de acesso ao dia padrão. Portanto, não foi
identificado um laço produzindo repetidamente as mesmas páginas. O excesso
histórico removido pela retenção era desnecessário; os documentos atualmente
retidos dão suporte às operações e dívidas que devem continuar consultáveis.

Não foi identificado N+1: os testes de custo constante continuam válidos e a
renderização rejeita consultas implícitas. A única reexecução de SQL exatamente
igual foi a leitura de permissões do backend padrão do Django (duas execuções,
0,32 s somadas), não consultas por produto/cliente. Existem projeções sobrepostas
de clientes, produtos e itens entre catálogo, notas e entregas; reaproveitá-las
pode reduzir custo, mas não explica isoladamente a duplicação do tempo.

Em outra amostra, instrumentada no navegador, o total até a mensagem verde foi
60,97 s: 46,59 s até o primeiro byte da resposta, 0,095 s para receber o corpo e
aproximadamente 14,29 s depois de recebê-lo. O total inclui os tempos abaixo:

| Trabalho no navegador | Tempo | Quantidade |
|---|---:|---:|
| Descompactação/leitura das páginas | 1,12 s | 1.328 |
| Gravações sequenciais no Cache Storage | 4,11 s | 1.358 |
| Verificações SHA-256 | 0,57 s | 1.359 |
| Interpretação do JSON principal | 0,048 s | 1 |
| Transação final de IndexedDB | 0,20 s | 1 |

O restante inclui inicialização/confirmação do Worker, conversão dos bytes,
checagens, alocações e demais esperas do navegador; não foi atribuído
integralmente a uma única função. Não somar o perfil privado do endpoint com
esta amostra de navegador, pois são execuções distintas.

Um microbenchmark separado, sobre os mesmos 1.328 documentos já no snapshot
local e sem consultar o Neon, isolou uma ineficiência pequena mas comprovada:
converter 17,10 MB com `Uint8Array.from(texto, callback)` levou 2,28 s; um laço
simples levou 0,099 s e a API nativa `Uint8Array.fromBase64`, disponível no Chrome
testado, 0,025 s. Os bytes foram comparados e coincidiram integralmente. Esses
valores são de microbenchmark, não uma promessa de redução idêntica na carga.

### Precisão do indicador e próximos ganhos possíveis

O campo histórico `carregamento_ms` é calculado antes da transação de promoção
e da confirmação final do Worker. A expressão anterior "até ativação" era
imprecisa: na amostra instrumentada foram 60,73 s registrados e 60,97 s até a
confirmação verde. Essa diferença de 0,25 s não explica o aumento para 76 s,
mas deve ser distinguida nos próximos relatórios. Não foi alterada a persistência
das medições nem criada outra gravação de snapshot nesta investigação.

Prioridades objetivas, sem implementação adicional neste complemento:

1. Trocar a conversão de bytes por uma opção sem callback por byte, mantendo
   fallback compatível e as mesmas verificações SHA-256/tamanho.
2. Tornar mais eficiente a extração/validação dos links sem remover qualquer
   verificação e evitar comprimir/descomprimir novamente o mesmo HTML no servidor.
3. Avaliar reaproveitamento dos objetos de itens/produtos já carregados, sem
   eliminar consultas que atendam a conjuntos diferentes ou à consistência.
4. Compartilhar trechos fixos dos documentos apenas mediante aprovação de uma
   refatoração estrutural; não reduzir consultas necessárias nem cortar dívidas.

A retenção autorizada permanece concluída e com 20 testes aprovados. Neste
complemento foram adicionados somente scripts/evidências privados e este relatório,
sem mudanças no funcionamento, banco, configuração, migrations ou publicação.
Evidências: `artifacts/modo-rua-desempenho-20261208/`.

## Pedidos locais — etapa de gravação (08/12/2026)

A tela habitual Novo Pedido passa a salvar exclusivamente no IndexedDB quando
o Modo Rua está ativo, com ou sem conexão. Não há POST para o servidor,
sincronização automática ou descarga nesta etapa. Os pedidos centrais da carga
permanecem consultáveis; somente pedidos criados localmente podem ser editados.
Recebimentos, checklists, preferências comerciais persistentes e vendas definitivas
continuam bloqueados. Os 87 checklists pendentes não são modificados.

Reutilizados: formulário e validações de pedidos, catálogo/apresentações,
sugestões e oportunidades, Service Worker, snapshots e os quatro stores existentes
do IndexedDB. Não é necessária migration nem mudança de versão do banco local.

Cada novo pedido recebe UUID no endereço antes da digitação. Após salvar, a
consulta habitual mostra “Local” e “Aguardando descarga”, com acesso à mesma tela
para consultar/editar. O UUID local não é um número definitivo de pedido central.
Os dados financeiros, itens e observações vêm do formulário habitual; preços
negociados são preservados. Os totais locais são somados em centavos inteiros.

Uma transação IndexedDB grava pedido, versão, movimentação pendente, sequência do
dispositivo e recibo de auditoria. O sucesso só é apresentado após o commit.
Reenvio idêntico retorna o recibo; versões concorrentes são recusadas, preservando
o formulário. Uma edição atualiza a única movimentação pendente do pedido,
mantendo recibos separados das revisões. Falha de armazenamento aborta o conjunto.
O comando `modo_rua.pedido` não deve ser enviado pelos sincronizadores legados:
o futuro descarregamento precisará validar permissões, versão, dados e UUID no
servidor antes de produzir um pedido central, com idempotência própria.

As leituras da consulta usam intervalo de chaves dos pedidos do usuário,
ambiente e dispositivo, evitando copiar todos os snapshots. Nas outras telas,
contadores e conexão leem apenas metadados/fila local. Quantidades e unidades
continuam passando pelo formulário e pelas apresentações autorizadas da carga.
Estoque permanece referência; gravar um pedido não movimenta estoque/financeiro.
A elegibilidade do motor de oportunidades não é exigida para gravar um pedido
manual: cadastros com conversões pendentes continuam seguindo o formulário
habitual, sem flexibilizar a futura finalização de vendas ou o controle de estoque.

Após carga validada: confirmação e retorno automático ao painel central. Com
carga ativa, o gerenciamento apresenta “Modo Rua carregado” e “Atualizar carga”
como ação secundária, bloqueada se houver movimentações pendentes (com segunda
proteção transacional já existente no carregamento).

Validação manual: atualizar uma vez a carga antes de criar os primeiros pedidos;
usar Novo Pedido, salvar e conferir na Consulta de Pedidos; desligar a conexão,
editar/reabrir um pedido local e conferir o contador em Modo Rua. Não limpar os
dados do navegador nem trocar de origem/perfil/dispositivo para acessar esses
pedidos: até a descarga futura, eles pertencem ao armazenamento deste navegador.

### Validação desta etapa

- Suíte focada completa: **22 testes aprovados**, PostgreSQL descartável,
  124,85 s. Após a conferência final dos pedidos manuais e filtros, os dois
  cenários afetados foram ampliados e reexecutados: **2 aprovados**, 18,55 s.
- Navegador real nas larguras 1366, 390 e 320 px, sem transbordamento horizontal;
  criação/edição com conexão, sem conexão e após seu retorno, reabertura do
  navegador, quantidades fracionadas, consulta, filtros e ordenação.
- Cliques repetidos, recibo idempotente, concorrência, isolamento e permissões;
  falha durante a transação preserva a versão anterior, campos e bloqueio de
  venda definitiva; nova tentativa funciona.
- Nenhum POST nem consulta comercial de pedidos/clientes alcançou o servidor
  durante o cenário de gravação local. Registros centrais das fixtures de
  pedidos, itens, vendas, financeiro e checklists foram comparados e preservados.
- Aplicação habitual na porta 8000 verificada com um listener; health HTTP 200
  e configuração PostgreSQL Neon confirmada sem exibir credenciais.

Arquivos desta etapa: `pedido_criar.html`, inclusão offline de checklists de
locações (somente texto), `offline/rua_paginas.py`, `offline/rua_recursos.py`,
gerenciamento `offline/templates/offline/rua.html`, `static/offline/rua.js`,
`service-worker.js`, `rua-operacional.js/css`, `rua-filtros.js`, os módulos novos
`rua-pedidos.js` e `rua-pedidos-ui.js`, testes e este documento. Alterações das
etapas anteriores foram preservadas. Nenhuma migration, gravação comercial real,
commit, push ou deploy foi executado.

## Recebimentos locais — etapa autorizada em 08/12/2026

Reutiliza `receber_cliente.html`, suas confirmações, seleção de dívidas,
calculadora, prévia e regras de abatimento. A gravação é exclusivamente no
IndexedDB enquanto o Modo Rua está ativo, inclusive com internet. Não cria
recebimentos, créditos, baixas de Pix ou movimentos financeiros no Neon.

### Regras preservadas e consistência local

- Dívidas selecionadas exigem quitação exata; pagamento parcial usa a distribuição
  automática sem seleção. Ordem de contas idêntica à consulta online; locações
  seguem depois das contas, respeitando a seleção explícita.
- Valores são tratados em centavos; a conversão usa o mesmo arredondamento
  `Decimal.quantize` do servidor. Crédito existente permanece informativo, sem
  consumo automático. Excedente confirmado sobre contas gera crédito local;
  a restrição online de excedente aplicado a locações também é preservada.
- Uma transação grava abatimentos locais, crédito gerado, recebimento pendente,
  recibo idempotente e sequência. Falha aborta o conjunto. O formulário permanece
  preenchido e permite nova tentativa; o botão indica processamento e bloqueia
  reenvios até a confirmação efetiva.
- Cada recebimento tem UUID próprio. Reenvio idêntico retorna o mesmo resultado;
  duas abas com a mesma versão de saldo não podem gravar simultaneamente.
- Receber Cliente, Consulta de Contas e o financeiro do autocomplete usam os
  saldos locais. Contas quitadas deixam de ser selecionáveis. O histórico local
  participa dos avisos de valor repetido, sem interpretar pagamentos iguais como
  duplicidade automática: pagamentos distintos válidos continuam possíveis.
- Guarda cliente, data informada, registro local, responsável, rota, forma,
  observações, valor recebido/aplicado, crédito, dívidas atingidas e saldos antes
  e depois para a futura emissão/conferência de recibos.

Os recebimentos anteriores usados nos avisos são preparados em consultas
agrupadas com limites por cliente, incluindo os registros do dia, reutilizando
os payloads existentes e excluindo operações desfeitas. Não há consulta SQL por
cliente na preparação nem requisições comerciais durante a gravação local.

### Contrato obrigatório para a futura descarga (não implementada)

Comando `modo_rua.recebimento`, com UUID, sequência, contexto usuário/dispositivo,
distribuição explícita, saldos esperados, referências da carga e `depende_de`
apontando os recebimentos locais anteriores do cliente. O campo
`exigir_conferencia_saldos` exige que a futura descarga bloqueie e confira as
dívidas no servidor: recebimento simultâneo no depósito não autoriza sobrescrever
saldos, repetir baixa, transferir o valor para outra dívida ou gerar crédito
silenciosamente. A cadeia de recibos locais/centrais deve ser considerada ao
validar recebimentos sucessivos. Revalidar autenticação, permissões e regras
financeiras atuais antes de qualquer lançamento definitivo.

Não há descarga, sincronização automática, gravação de checklists ou vendas
definitivas nesta etapa. Os quatro stores existentes do IndexedDB são suficientes;
não foram criadas tabelas, migrations ou nova versão do banco local.

### Dois pedidos de teste explicitamente preservados

Responsável pela confirmação: usuário lincoln (ID 2). Identificadores completos
conferidos no perfil operacional e confirmação de gravação lida na página:

- `8f7dfaea-8783-41b0-8482-8a750ccd6242` — R$ 751,70, entrega 10/12/2026.
- `409b66fc-4431-4f43-a3c6-3a055d7d6ac2` — R$ 608,59, entrega 09/12/2026.

Ambos de Rezuene Roseno Da Costa. Foram preservados integralmente, com
`nao_descarregar=true`, status da operação `teste_preservado` e auditoria local
da confirmação atual, sem retroagir datas. Permanecem visíveis e identificados
como testes; uma edição não remove a proteção. Não são pendências comerciais
para descarga. Qualquer futura implementação de descarga deve excluir esses
registros, incluindo o sinalizador de não descarregar.

A regularização usa manifesto privado em `artifacts`, somente na página local
autenticada com DEBUG; ele não integra snapshots, produção ou publicação. Todos
os dados confirmados são conferidos antes da transação. A marcação também funciona
com a carga bloqueada após saída do usuário, sem reativá-la ou substituí-la.

### Segurança da origem local no reinício do navegador

O teste detectou um GET especulativo do Chrome após reiniciar o worker, embora a
resposta exibida ainda fosse local. Foi adotado o opt-out documentado do
[ServiceWorkerAutoPreload](https://github.com/WICG/service-worker-auto-preload#opt-out),
encaminhando as requisições ao `fetch-event` antes da decisão de fonte. Navegadores
sem essa API preservam o handler existente. A validação mantém a exigência de
zero POST e zero GET comercial no servidor durante os recebimentos locais.

### Melhorias registradas para outra etapa — não implementadas

- Botão Modo Rua verde no painel central quando a carga estiver ativa.
- Avaliar retorno à Consulta de Pedidos depois de salvar um pedido.

### Validação final dos recebimentos

Em PostgreSQL descartável e perfis temporários de Chrome: **28 testes aprovados**
(179,305 s), reunindo 22 cenários anteriores do Modo Rua e seis de recebimentos.
Inclui comparação com o serviço online, quitação e parciais, crédito, locações,
pagamentos sucessivos, falha de armazenamento pelo formulário, nova tentativa,
reenvio, concorrência, permissões, isolamento entre clientes e simulação de
pagamento simultâneo no depósito. Desktop 1366 px e celulares 390/320 px, sem
transbordamento horizontal; persistência após reiniciar o navegador e conexão
desligada nos contextos da aba e do worker.

Os recebimentos locais foram confrontados com os registros centrais das fixtures:
nenhum POST ou GET comercial atingiu o servidor nos cenários de gravação; não
houve alteração de contas, financeiro, pedidos, locações ou checklists no banco
central por essas ações locais. As únicas gravações financeiras de comparação
foram feitas deliberadamente no cluster descartável, nunca no Neon.

Evidências privadas: `artifacts/modo-rua-recebimentos-20261208/`. Arquivos principais:
`estoque/templates/estoque/receber_cliente.html`, `offline/rua_paginas.py`,
`offline/rua_recursos.py`, `offline/rua.py`, os três módulos
`static/offline/rua-recebimentos*`, `service-worker.js`, adaptadores/gerenciamento
do Modo Rua e testes. A preservação dos testes utiliza `rua-testes-pedidos.js` e
mantém a marca ao editar pedidos; o manifesto com dados do operador fica somente
em `artifacts`, fora do versionamento.

Para validar no notebook: entrar em Modo Rua e carregar/atualizar a base uma vez,
depois usar **Receber Cliente** normalmente. A carga anterior e os dois pedidos
de teste são preservados. A funcionalidade não depende de nova migration nem de
mudança em `.env`; não foi feito commit, push ou deploy.

Retomada após a interrupção de cota: arquivos e evidências preservados. Foi
concluído somente o teste pendente da proteção contra indisponibilidade do
`BroadcastChannel`: **1 aprovado em 11,186 s**, com PostgreSQL e navegador
descartáveis. A confirmação depende do commit local, não da notificação opcional
entre abas. Reenvio, concorrência, falha transacional, permissões e crédito
continuaram aprovados nesse mesmo cenário; os 28 testes anteriores não foram
repetidos. Servidor habitual conferido na porta 8000, com um único listener;
acesso às telas continua exigindo o login normal.

## Checklists de entrega: gravação local — 08/12/2026

As telas originais de carregamento e entrega recebem o estado local confirmado,
sem interface paralela. Cada salvamento afeta somente o bloco e a fase escolhidos;
preserva as marcações da outra fase, demais clientes, produtos e quantidades.
É possível salvar com faltantes, editar a conferência, resolver pendências e
registrar observações separadas por fase. Os critérios de conferido/concluído
continuam sendo os da tela online. A consulta individual permanece somente leitura.

A transação IndexedDB grava conjuntamente estado, operação e comprovante local.
Cada envio possui UUID, impressão do conteúdo e versão; reenvio idêntico retorna
o comprovante e versões concorrentes são rejeitadas sem descartar as marcações.
A confirmação aparece somente após o commit. Não há POST de checklist no servidor,
mesmo com internet; falha de armazenamento mantém o formulário para nova tentativa.
Os registros sem linha de checklist central usam identidade local vinculada ao
item da nota, sem criar registros centrais durante a carga.

A futura descarga deverá conferir a versão/base original, respeitar a cadeia de
operações anteriores do bloco e revalidar permissões e regras atuais em transação.
Conflito no depósito não autoriza sobrescrever silenciosamente uma conferência.
Nenhuma descarga foi habilitada. Vendas definitivas, alterações financeiras e
checklists de locações continuam bloqueados. Os 87 checklists antigos não foram
regularizados; somente uma ação explícita do operador altera o estado local.

Reaproveitados: IndexedDB existente, Service Worker, snapshot, identificação de
usuário/dispositivo, fila, templates e controles originais de edição/conferência.
Não há migration, nova versão de IndexedDB nem estrutura no Neon. A carga continua
com todos os checklists pendentes e os cinco concluídos mais recentes.

Para validar: abrir o gerenciamento; após conferir e proteger os testes autorizados,
atualizar a carga uma vez para preparar os novos recursos. Abrir Entregas do Dia e
o checklist habitual. Salvar carregamento/entrega, editar, resolver uma falta e
reabrir o navegador sem internet. As confirmações e o contador são exclusivamente
locais, aguardando descarga. Carga com movimentações comerciais pendentes continua
protegida contra substituição.

### Recebimentos de teste: identificação antes da proteção

A leitura da base operacional identificou dois candidatos com os valores, data e
operador informados, mas com o nome cadastrado **Ivanildo Patricio Jr**:

- `572d9173-7654-44bd-a168-e484d40458f7`: R$ 1,00, 08/12/2026, lincoln.
- `f81161c5-ae59-404e-b54c-b7579078aa2d`: R$ 3,65, 08/12/2026, lincoln.

Foi solicitada confirmação por causa da diferença em relação a “Vanildo Patrícia”.
Até essa confirmação, nenhum desses registros é marcado. O procedimento preparado
confere UUIDs, cliente, valores, data, responsável e dependências antes de uma
transação única. Preserva os registros completos em arquivo local lógico de testes,
a auditoria e a operação com `nao_descarregar=true`; desfaz somente os abatimentos
simulados desses testes na base local. Um recebimento real posterior dependente
impede essa regularização automática. Nada é enviado ou alterado no Neon.

### Pendências registradas para antes da publicação

- Exibir recebimentos locais na consulta de pagamentos do dia, identificados como
  aguardando descarga.
- Disponibilizar os recibos para envio posterior pelo WhatsApp.
- Botão Modo Rua verde no painel central quando carregado.

Esses três itens estão documentados, não implementados nesta etapa.

Confirmação posterior do operador recebida nesta conversa: os dois UUIDs acima são
os testes autorizados. A transação foi executada na base local e a confirmação
verde foi lida na janela operacional: ambos preservados e bloqueados para descarga.
O gerenciamento passou a indicar nenhuma movimentação comercial pendente. Foram
retirados somente os efeitos simulados desses recebimentos dos saldos locais;
o arquivo lógico de testes e a auditoria foram preservados. Os pedidos de teste
anteriores continuam protegidos.

### Validação integrada final dos checklists

**32 testes aprovados em 214,370 s**, PostgreSQL descartável e perfis temporários
de Chrome. Inclui a regressão de pedidos e recebimentos, salvamento de carregamento
e entrega, todos/alguns/nenhum item marcado, observações, edição e resolução de
faltantes, proteção contra reenvios, falha transacional, permissões e concorrência.
Validada persistência após reiniciar o navegador sem internet, consulta individual
e telas originais em 1366, 390 e 320 px. As gravações locais não enviaram POST nem
GET comercial de checklist ao servidor; o estado central das fixtures permaneceu
inalterado. A comparação com o comportamento online ocorreu somente nas fixtures.

Evidências privadas: `artifacts/modo-rua-checklists-20261208/`. Os quatro testes
focados iniciais também passaram (32,452 s), antes da regressão integrada. Servidor
habitual disponível com único listener em 127.0.0.1:8000; nenhum commit, push,
deploy ou migration foi executado nesta etapa.

## Correção: gerenciamento local independente do Neon — 08/12/2026

Causa confirmada: `/modo-rua/` usava rede primeiro. Um erro de DNS do Neon chegava
como resposta HTTP 500 do Django, que não rejeita `fetch`; o fallback tratava
somente falhas de transporte. Além disso, a preparação legada da sessão de
inventário consultava `django_session` inclusive nas requisições públicas de
infraestrutura, prejudicando atualização do worker/shell quando o Neon falhava.

Com carga ativa validada, o gerenciamento passa a usar diretamente o shell já
armazenado e a identidade da carga, assim como o painel central usa seu template
local. A falta de cookie remoto não invalida essa consulta local. Saída explícita
e troca conhecida de usuário continuam bloqueando a carga sem apagar seus dados.
A autenticação remota é exigida para uma nova carga solicitada pelo operador,
antes da preparação e novamente antes da promoção. A preparação explícita do shell
recebe o original do servidor para validar hashes; não recebe o HTML personalizado
da navegação. Pendências continuam impedindo substituição da carga.

A atualização opcional do worker acontece em segundo plano e não bloqueia a
consulta preservada. Recursos do gerenciamento usam a cópia local também diante
de falhas HTTP/redirecionamentos indevidos dos arquivos estáticos. Nenhum banco
local, snapshot ou cache de carga é apagado para corrigir a versão.

A sondagem `health/?conectividade=1` verifica disponibilidade HTTP, sem SQL.
O health legado mantém a verificação do banco para seus consumidores anteriores.
Em localhost, a resposta confirma acesso ao servidor local, não prova acesso à
internet; o estado Offline informado pelo navegador continua respeitado. Somente
worker, shell público e essa sondagem deixam de carregar os marcadores legados da
sessão de inventário. Requisições operacionais mantêm seus controles anteriores.

Validação final: **5 testes aprovados em 42,933 s**, PostgreSQL e perfis temporários
de Chrome. Inclui HTTP 500, cookie ausente, bloqueio de rede na aba e no worker,
reinício do navegador, preservação integral dos snapshots e operações pendentes
(incluindo pedidos/recebimentos de teste protegidos), ausência de consulta remota
de sessão/carga na navegação, interrupção/quota/hash inválido na atualização e
zero SQL nos três acessos públicos. Não houve limpeza de IndexedDB, alteração de
dados no Neon, migration, commit, push ou deploy.

No perfil operacional, o worker foi atualizado pelo shell público, sem carregar
ou substituir a base. Conferidos o gerenciamento e o retorno ao painel central,
com a carga original de 08/12/2026 às 08:51:19 preservada. Para validar, acessar
`/modo-rua/` e o painel habitual; não é necessário atualizar a carga para essa
correção. Evidências privadas em `artifacts/modo-rua-gestao-local-20261208/`.

## Descarga manual e segura — 08/12/2026

Implementação reutiliza `OperacaoSincronizacao`, UUID único, protocolo/hash de
comando, transações PostgreSQL e os quatro stores IndexedDB existentes. Nenhuma
migration ou tabela adicional. Endpoint exclusivo `/api/modo-rua/descarga/`;
nenhuma venda definitiva é aceita. Não foi reativada a sincronização antiga.

Fluxo: clicar **Descarregar Modo Rua**. A interface mostra processamento/progresso,
bloqueia cliques duplicados e apresenta confirmadas, pendências e motivos. Exige
sessão válida, CSRF e permissões atuais por tipo de movimentação. Não existe
sincronização automática ao conectar, abrir páginas ou voltar da rua.

Somente comandos locais do mesmo usuário, ambiente e dispositivo são enviados,
na sequência e respeitando dependências. A base de clientes/produtos não é enviada.
A operação é congelada no dispositivo antes do POST. A confirmação só é aceita
com UUID, hash, estado confirmado e identificador central válidos. O comprovante
central e os efeitos do negócio são gravados juntos; confirmação local e histórico
também são transacionais. Resposta perdida, interrupção ou falha local mantém o
mesmo comando para reenvio idempotente. Operações nunca são apagadas da fila física;
as confirmadas deixam somente de contar como pendências.

Um pedido que já entrou na descarga não pode ser editado silenciosamente enquanto
seu resultado é incerto. Recebimentos/checklists preservam registros imutáveis e
suas dependências. Uma recusa não redistribui pagamentos, não muda preços nem
sobrescreve o depósito. O registro e o motivo permanecem no dispositivo. Repetir
a descarga reavalia os conflitos sem efeitos anteriores, sob os mesmos bloqueios;
confirmadas retornam o comprovante original. Alterações das condições negociadas
que exijam revisão não são corrigidas automaticamente.

### Integração com as regras existentes

- Pedidos: validações e gravação original dos itens, produtos ativos, apresentações,
  conversões e quantidades autorizadas. Preserva preços negociados e subtotais
  originais, inclusive arredondamento de quantidades fracionadas. Produto/dados
  divergentes recusam o pedido inteiro. Não reserva nem movimenta estoque ou
  financeiro. Produtos já carregados e bloqueados são reutilizados no serviço.
- Recebimentos: mesmo serviço original de recebimento do cliente. Bloqueia dívidas,
  confere saldos e versões, calcula pelas regras atuais e compara a distribuição
  efetiva com a registrada na rua; divergência reverte toda a operação. Não aceita
  quitação/redistribuição silenciosa após pagamento no depósito. Confere o saldo
  global diretamente nas dívidas, incluindo locações. Preserva observação no
  comando/comprovante e responsável, data e forma de pagamento nos registros nativos.
- Checklists: fase original extraída para serviço compartilhado com a tela online.
  Compara composição, quantidades e estados antes de gravar somente o bloco/fase
  solicitado. Bloqueios seguem a ordem venda → itens → bloco → checklist, compatível
  com os serviços de vendas e regularização. Anotações e eventos são auditados.
  Nenhum GET operacional nem regularização em massa dos 87 checklists é utilizado.

**Entrega concluída e checklist com pendência:** o fluxo online permite marcar
conclusão mesmo com produtos não marcados. A descarga preserva exatamente essa
regra: o bloco pode estar concluído e continuar exibindo pendência; não marca
produtos como entregues automaticamente. A comparação dos estados e classes da
tela original é testada; não foi criada interpretação financeira/operacional nova.

O Modo Rua só é encerrado quando não restam movimentações operacionais pendentes.
Os overlays de saldos/checklists confirmados são arquivados, mantendo histórico e
operações, para que a próxima carga não aplique abatimentos novamente. Pedidos
centrais não reaparecem duplicados como locais na nova carga. Se houver pendência,
a base continua ativa e a carga nova permanece bloqueada.

Sair continua bloqueando o acesso local sem apagar registros. Após autenticar-se
novamente, o mesmo usuário pode descarregar sua fila pendente mesmo sem reativar
ou substituir a base. Não há retomada automática de acesso aos dados nem acesso
à fila de outro usuário. Expiração ou indisponibilidade da sessão não descarrega
nenhuma movimentação.

### Testes operacionais preservados e impedidos de descarga

Confirmação local lida na interface: seis operações do checklist 219, venda 1674,
Lisandra De Oliveira Da Silva, no contexto de lincoln. UUIDs:

- `0595b1cb-36fb-4a1f-a6e9-a72ed7d7f2c7`
- `9428ac11-9f63-4d40-847a-4a4e005b01b2`
- `b19beced-e7f4-4906-ab11-960935383e46`
- `b1b9ba59-a512-4d48-919d-def4b307d0a8`
- `cb6fbae7-e296-437f-822a-7a33da388dd8`
- `f23c83cb-78e3-4c62-883f-cb5d2fe6e528`

Registros integrais e estado de teste foram arquivados localmente, com autoria,
data atual e origem da autorização. As operações mantêm `nao_descarregar=true`
e `teste_preservado`; não compõem a fila operacional. Não houve envio ao Neon.
Também permanecem protegidos os dois pedidos 8f7dfaea…/409b66fc… e os dois
recebimentos 572d9173…/f81161c5… documentados acima. Além da exclusão local, o
servidor rejeita os UUIDs de teste e os identificadores dos pedidos antes de criar
qualquer registro central de sincronização.

A conferência privada de testes é uma ação explícita, autenticada, no notebook
(`/modo-rua/?conferir_testes=1`); a navegação normal continua usando o shell local
sem depender do Neon. Manifestos/evidências privados ficam em `artifacts`, fora
do versionamento. Nenhuma dessas operações de teste deve ser convertida em real.

### Validação e pendências

Todos os testes de gravação no servidor utilizam PostgreSQL e navegadores
isolados. A regressão inclui interrupção de rede na aba/worker, reinício, resposta
perdida após commit, reenvio, concorrência, falha de servidor, confirmação parcial,
pagamento simultâneo no depósito, checklist alterado, saldo após nova carga,
permissões, CSRF e reautenticação. Desktop 1366 px, celulares 390/320 px.

Não foram implementadas novas telas de resolução automática de divergências,
recibos locais por WhatsApp, pagamentos locais na consulta do dia nem o botão verde
do painel central. Permanecem as pendências antes da publicação já registradas.
Há também um texto legado com acentuação incorreta na seção online de entregas
salvas; a comparação dos estados usa as classes e dados de pendência, preservando
o layout aprovado, sem ampliar esta entrega para um refinamento visual.

Resultados consolidados: os 35 cenários anteriores de regressão foram aprovados;
a implementação tem 16 cenários específicos de descarga. Houve reexecuções
focadas após os ajustes: 17 testes finais (descarga e gerenciamento) aprovados em
101,823 s; oito financeiros/transacionais aprovados em 16,685 s. Evidências
intermediárias são mantidas: a primeira bateria integrada encontrou o total do
pedido ainda não persistido no cabeçalho (corrigido, com teste do valor no banco)
e uma comparação textual com acentuação legada (substituída por comparação mais
forte dos estados e da classe de pendência da tela original). Não foram removidas
verificações de integridade para aprovar a entrega.

Pendência financeira legada identificada, sem alteração nesta entrega: no
recebimento misto sem seleção explícita de dívidas, `_criar_operacao_recebimento_cliente`
monta os campos resumidos de saldo do comprovante a partir das contas. As baixas
reais de contas e locações foram testadas e são corretas; a descarga compara esses
saldos efetivos, sem usar o resumo legado para aprovar a distribuição. Revisar
pontualmente a apresentação desse resumo antes da publicação, sem confundir esse
problema de comprovante com duplicidade ou erro de aplicação dos pagamentos.

Arquivos centrais: `offline/rua_descarga.py`, `static/offline/rua-descarga.js`,
`estoque/services/checklist_entrega.py`, `offline/tests_descarga_rua.py`, adaptadores
e gerenciamento do Modo Rua, templates originais, rotas/permissões e este documento.
Evidências privadas em `artifacts/modo-rua-descarga-20261208/`. Nenhuma descarga foi
simulada no servidor operacional/Neon; somente no PostgreSQL descartável.

Verificação final da interface: dois testes de navegador aprovados em 19,509 s,
com resumo por tipo, nova carga sem reaplicar abatimentos, ausência de duplicação
de pedidos e layout em 1366/390/320 px. A conferência privada dos testes exige o
parâmetro explícito `conferir_testes=1`, para não disparar manutenção nem avisos de
arquivo de teste na navegação normal, especialmente após encerrar o Modo Rua.
Servidor operacional conferido com um único listener na porta 8000. Nenhum POST
de descarga foi executado no servidor operacional durante esta implementação.

## Refinamentos após validação do encerramento — 08/12/2026

Concluídos os cinco ajustes autorizados. A pendência dos comprovantes mistos
registrada acima está resolvida para novos recebimentos: no serviço original
`_criar_operacao_recebimento_cliente`, o saldo anterior sem seleção explícita passa
a somar contas e locações já carregadas/bloqueadas. Saldo atual, campos persistidos
na operação e JSON do comprovante derivam da mesma base. Online e descarga chamam
o mesmo serviço; nenhuma distribuição, baixa, crédito ou movimentação financeira
foi reformulada. Nenhum recebimento histórico real foi regravado.

No painel central, a identidade/local metadata controla o botão: verde e “Modo Rua
carregado” quando ativo; azul original e “Modo Rua” após encerrar. A atualização
ocorre na abertura, mensagens entre abas, foco, pageshow e retorno de visibilidade,
sem consultas SQL. O painel de navegação acompanha o estado sem bloquear seus links.

Na gestão, o fim da descarga limpa somente o estado visual ativo e restaura o
botão verde “Carregar Modo Rua”. “Atualizar carga” aparece com carga ativa sem
pendências e conexão disponível; quando há impedimento, fica “Modo Rua carregado”,
desabilitado para nova carga. A carga e os históricos físicos continuam preservados.

Abas operacionais antigas são pausadas com os campos intactos e instrução para
reabrir a tela. O estado não é convertido silenciosamente para gravação online.
Pedidos, recebimentos e checklists também validam o marcador ACTIVE na gravação
local e dentro das transações, recusando novos lançamentos depois do encerramento.

Validação: cinco testes específicos aprovados em 21,993 s, incluindo saldos mistos,
somente locação, quitação, seleção explícita e igualdade entre online/descarga.
Teste de interface ampliado aprovado em 13,034 s nas larguras 1366/390/320 px,
com abas antigas de pedidos, recebimentos e checklists bloqueadas, sem POST nem
perda do texto digitado. A verificação de cor aguarda a transição CSS existente;
não foram enfraquecidas as verificações de aparência ou estado persistido.

Neon conferido novamente em 08/12/2026 às 12:59:53 (Fortaleza), em transação
`READ ONLY`: zero registros de sincronização dos dez testes, zero recebimentos
nativos vinculados aos UUIDs de teste e zero eventos de checklist correspondentes.
A ausência do comprovante central transacional confirma que as dez operações
protegidas não foram efetivadas pelo mecanismo de descarga. Não houve inspeção
ou regularização em massa dos 87 checklists.

Evidências privadas: `artifacts/modo-rua-refinamentos-20261208/`. A interrupção pela
cota preservou os arquivos; na retomada foram executados somente os testes finais
necessários. Servidor habitual mantido em 127.0.0.1:8000, com um único listener;
sem migrations, commit, push ou deploy.

## Consolidação final para avaliação de publicação — 08/12/2026

A faixa superior não presume mais que existem pedidos aguardando descarga. O
texto inicial identifica somente a base local; a contagem dinâmica usa todas as
movimentações operacionais, excluindo testes protegidos. Com zero, apresenta
“Nenhuma movimentação operacional pendente”. O texto residual de `rua-filtros.js`
também foi corrigido, evitando reapresentar a informação antiga.

O botão azul passa a mostrar **Modo Rua descarregado** após uma descarga concluída
sem pendências. O comprovante desse estado é salvo atomicamente nos metadados
existentes do IndexedDB, por usuário/ambiente/dispositivo e origem. Persiste ao
fechar/reabrir o navegador e é removido somente pela próxima carga concluída.
Fila vazia, logout ou tentativa interrompida não criam esse estado. Pendências e
conflitos impedem sua exibição. Encerramentos anteriores sem esse novo marcador
não são presumidos como concluídos apenas pela ausência de fila.

### Resultados

- Regressão habitual: **106 testes aprovados**, 99,646 s.
- Suíte completa do Modo Rua: **56 testes aprovados**, 605,217 s.
- `pip check`: dependências consistentes. Django check: zero problemas.
- Online normal, navegação offline, persistência, carga interrompida, proteção de
  operações locais, permissões, CSRF, descarga parcial/completa, reenvio, duplicidade,
  concorrência, resposta perdida, falha de servidor, pagamentos simultâneos,
  retomada de autenticação, revisões de checklist e nova carga foram verificados.
- O novo estado foi verificado após reiniciar o navegador e ocultado diante de
  conflito, até a próxima carga. Telas em 1366/390/320 px e abas antigas preservadas.
- Leitura atualizada do Neon em transação `READ ONLY` às 13:23:36 de 08/12/2026:
  dez testes protegidos; zero registros centrais de sincronização, zero recebimentos
  vinculados aos UUIDs e zero eventos de checklist correspondentes.
- Nenhum teste de gravação utilizou o Neon; os bancos descartáveis foram encerrados.
  Não houve alterações nos 87 checklists antigos nem nova migration.

### Impedimentos identificados — publicação ainda não liberada

1. **Manifesto de integridade:** `tools/publicacao_integridade.py --auditar`
   permanece BLOQUEADO por diferenças/fontes novos ainda fora da revisão registrada
   (62 apontamentos). A base do manifesto é `7152b11…`; pasta principal e pasta fixa
   continuam em `859f00e3688765d6610aa6be05fc6e7dbb678b4f`. Nenhum hash foi renovado
   automaticamente, arquivo transportado, índice preparado ou commit criado.
   As suítes foram executadas separadamente para comprovar a regressão local;
   isso não equivale à aprovação da barreira de publicação ou de um novo SHA.
2. **Estáticos em produção:** o Render usa `collectstatic` e
   `CompressedManifestStaticFilesStorage`. Os templates podem gerar URLs hashadas,
   enquanto `offline.rua_recursos.arquivo` lê apenas a pasta-fonte `static/`.
   Reprodução isolada, sem banco/servidor: `/static/estoque/home.0d5ce75700df.css`
   existe no diretório coletado, mas é recusado pelo leitor da carga como ausente.
   É necessária correção pontual da resolução dos arquivos de produção e sua
   validação contra os bytes efetivamente servidos. Não foi implementada nesta
   consolidação para não ampliar o escopo; impede liberar o Modo Rua no Render.

Antes de publicação também permanece a conferência operacional na origem HTTPS
apropriada do celular. Os testes móveis acima simulam as larguras em Chrome; não
representam, por si, validação de todos os navegadores e dispositivos físicos.
Recebimentos locais na consulta do dia e recibos locais para WhatsApp continuam
registrados para decisão posterior, sem implementação adicional nesta etapa.

Evidências privadas: `artifacts/modo-rua-consolidacao-20261208/` (gate, Modo Rua,
validações dos clusters, leitura do Neon, auditoria de integridade e reprodução
isolada dos estáticos). Sistema habitual preservado com um único listener em
127.0.0.1:8000, sem descarregar operações reais, commit, push ou deploy.

## Revisão dos dois impedimentos — 08/12/2026
Base efetivamente conferida por `git ls-remote`: `859f00e3688765d6610aa6be05fc6e7dbb678b4f`. A pasta principal e a pasta fixa já descendem dessa mesma base; não foi necessário transportar ou substituir arquivos. O manifesto anterior ainda usava `7152b11…`, anterior ao Pix. As antigas exceções já incorporadas à base deixam de ser exceções.
A seleção abaixo foi examinada por finalidade, diferenças e dependências. Os hashes SHA-256 normalizados em LF registram essa seleção explícita; não foram usados para dispensar revisão ou testes. O script do gate e suas verificações permanecem intactos.
Revisão de segurança: snapshot em transação somente leitura; autenticação e permissões por operação; CSRF; UUID, hash imutável e confirmação durável; bloqueios e comparação de versões antes dos efeitos; reutilização dos serviços nativos; abas antigas bloqueadas; proteção dos dez testes antes da gravação; nenhuma migration ou regularização de checklist antigo. O caminho online padrão mantém os parâmetros opcionais desativados.
Dependências: includes e URLs examinados, importações compartilhadas e módulos transitivos incluídos. Bootstrap e QRCode locais preservam os componentes existentes sem CDN durante a navegação offline. Helpers de marcação de testes exigem manutenção explícita, autenticação, DEBUG e loopback. Evidências e backups não integram a seleção.
Correção de estáticos: DEBUG usa finders; produção lê o storage coletado, incluindo nomes hashados e CSS pós-processado. Ausência de recurso falha de forma explícita, sem fallback de produção para fonte desatualizada. Foram removidos somente comentários sourceMappingURL que apontavam para mapa de depuração ausente nos dois Bootstrap; estilos e licenças não mudaram.
Validação adicional: collectstatic real com CompressedManifestStaticFilesStorage/WhiteNoise, DEBUG=False, sem finders de produção; HTTP e SHA dos bytes coletados conferidos; carga, navegação offline, quatro operações locais, descarga e encerramento em PostgreSQL descartável, larguras 1366/390/320. Três testes adicionais aprovados em 12,063 s. Os 162 testes anteriores permanecem evidência reaproveitada; o gate habitual será executado novamente pelo diagnóstico obrigatório.
A auditoria local não aprova um SHA para push. Após futura autorização de commit, a candidata versionada e limpa ainda deverá passar pelo gate sem --auditar na pasta fixa. Não há autorização de commit, push ou deploy nesta intervenção.

### Integração das telas habituais, sem nova interface operacional
| Arquivo revisado | SHA-256 normalizado |
| --- | --- |
| `estoque/templates/estoque/entrega_checklist.html` | `d111de4130ab77490389e3370cc934b185d7ca9ac2bb675c02b087b3a9d46e33` |
| `estoque/templates/estoque/entrega_checklist_cliente.html` | `c6e5e8c83bc33971b3f78cef9781ec48dc8bd678caa46cfcf81b2ed8abca3698` |
| `estoque/templates/estoque/entregas_dia.html` | `53a4b877bf2bde47f3e2c97f98a712b11c62b62a423bd497b3d1b5395d8e2072` |
| `estoque/templates/estoque/home.html` | `84dc31be27403d5c8beec11750c4428b9ee99eb2defea0c2a8faab4c36c7236b` |
| `estoque/templates/estoque/includes/offline_global.html` | `07cd76738d47ec51db7a3475b020fb65ed047ccb05261239424543b88bd6e4d1` |
| `estoque/templates/estoque/includes/rua_contexto.html` | `c36c1f74b0139d197c948b74e9522ef8c61202d7657fd7da7cf134195aba97e1` |
| `estoque/templates/estoque/pedido_criar.html` | `5c986f47b6c5b3f3a96f728610a21a2a40f702449de1f6a6b56377650a868459` |
| `estoque/templates/estoque/pedido_detalhe.html` | `b0cbdce70790c4271e3dd66d8f7f789e3a0ec444c5fb55d7fc29c38534c8f9c1` |
| `estoque/templates/estoque/pedidos_lista.html` | `d734abdea90968061f2bc533a2e3c12deec9219e8c43d8aef067c35f970c653e` |
| `estoque/templates/estoque/receber_cliente.html` | `a335366dd70155ac6dd465bfde35693dfb2178c67301fb8571befaff16fe63fd` |
| `estoque/templates/estoque/venda_detalhe.html` | `359025ea14dc19e583edc97b0a0a6317a69c73018e4fa1349b03fcade508de7d` |
| `locacoes/templates/locacoes/checklist_operacional.html` | `9e145c471ed1f7518f2674a727a66f477b62b012a0ff4c39b88c0a3a1e611810` |
| `locacoes/templates/locacoes/conferencia_entrega.html` | `678dd23f69594945300fa354f4614f6acff5ae8a697746d8f912425c21d7a4f6` |
| `locacoes/templates/locacoes/conferencia_recolhimento.html` | `d3361105f13a6562aa433cb73cfd3f5909b1ac552427cf97e7a840dd9a2d2620` |
| `locacoes/templates/locacoes/detalhe.html` | `6afe71057460e348c67c84875fce40f9c220efbc4d3840a248cc2cb0c70a5458` |
| `locacoes/templates/locacoes/includes/offline_checklist.html` | `8fa3409a32a2adbc2b87211fe0acba5f7f9e7b6ef5183aed7dbae683856dc26c` |
| `locacoes/templates/locacoes/lista.html` | `38b1c86caf2656f9123110b9f59ebd6b737b623607f599aa182bf4050c77dd5d` |

### Serviços originais compartilhados, leituras agrupadas e segurança de acesso
| Arquivo revisado | SHA-256 normalizado |
| --- | --- |
| `estoque/services/recomendacoes_clientes.py` | `43e2ee0f486b30c2a771a663851f23c6a3e3ed356168208c9396d5b712ca5b1f` |
| `estoque/services/checklist_entrega.py` | `c92c966131eade267da5353649367fcde5a9634b91e6bea9d47e6fe78fa35c87` |
| `estoque/views.py` | `a458fce2e56db0300df26c7e41a5656ae126460ba0812024a5d0d3576dfc93a2` |
| `inventario/sessoes.py` | `935b0072f505e26161eecefef0eb6d77e548774326fba92827914693a23c0274` |
| `sistema/acesso.py` | `e610e0e7f4687c05bf418b5d9c4fa3bf626c6ecc7f68ce054bd765f1ad754348` |
| `offline/urls.py` | `5ebcea5a3e75bf2aa4b6035117914416f901b1c68545466419cd3f146fcbded6` |
| `offline/views.py` | `9e5fa0014cea1139027c22d72f06b8437ab89579efbb7e974e8337b6cb0d1526` |
| `offline/rua.py` | `8787686539ec75fa4212b65fd38db75e22e1edc3ca9b57ab61d7706901c099bb` |
| `offline/rua_comercial.py` | `3d33f204659c67a908b5badfd12f48514ad009fbc9bef202e7c8d8b241e7ecef` |
| `offline/rua_entregas.py` | `b1aa7745a61b1ada0e1b443766c138bd001fc0c00f08dd206cdaf594d5be6171` |
| `offline/rua_paginas.py` | `da46fa067d9af83754c9641eefa005e11215061f104bfda6b6928916ba5f3d45` |
| `offline/rua_recursos.py` | `0839b072fbbb74f9573ed03f69cddd6bec55e09a2bf6f7b2eec840dcdeaef5c8` |
| `offline/rua_descarga.py` | `9797a10f2a7c843c72287ffbe0c772dc649048067c5060e8376b517074c6009b` |

### Gestão, cache, adaptação local e transações IndexedDB
| Arquivo revisado | SHA-256 normalizado |
| --- | --- |
| `offline/templates/offline/rua.html` | `f57baed690b3ab509eeb755104d544c4ae0b758b779489ea564b2ef0c9de61ee` |
| `static/offline/service-worker.js` | `ccea219e5ef13444c5148461bb3e91e851c6500bb8367fea8160ecc840ec27fb` |
| `static/offline/rua-checklists-core.js` | `1502ce13d1a71ba3a2f555e1c7821ea48939ca5f969e7955c6399533679ebc2d` |
| `static/offline/rua-checklists-dom.js` | `1892c9d6b17b48bf9602e9dd211268cbfbf3c21d217d0537492ec184a86c16e4` |
| `static/offline/rua-checklists.js` | `cd64fafcbbbb5a188eaf010ef22f9df93ec5221dec434f259114e0850067a966` |
| `static/offline/rua-dados.js` | `bd02ead9ab16d21c651e3f583ddae5227b01a518f251db91860bdedb03d83736` |
| `static/offline/rua-descarga.js` | `3a8a7d8a6314f166b70a6f608c58af568e9b7d5bd05c8c4a1f17b95402fe51d3` |
| `static/offline/rua-entry.js` | `228f043af98e146297f2591dd07b1d20d5c72e6db40e039f7329f382fd19c602` |
| `static/offline/rua-filtros.js` | `39979e1389d5a580917f57f75e04e353a5188a38fbf6f0ed2cba1e44206c458a` |
| `static/offline/rua-operacional.css` | `f43fd49058e7fc1f5a23c320e1abec8e0263d77f1ca7b48803fdc0eacc97ef8c` |
| `static/offline/rua-operacional.js` | `24fe332b2def6ac07ca7dfcd44fd054e260be07ff0bb41199fd2c968bdc358bd` |
| `static/offline/rua-pedidos-ui.js` | `0dbb7adea8641730b6565b009a2f8cdec610fb047c8d15b5076a3c3e3e038422` |
| `static/offline/rua-pedidos.js` | `70aa86ee37f04eec37717728ac02e8b4387c1f43791659a1ee9daf2da1e7b448` |
| `static/offline/rua-recebimentos-core.js` | `9a31083e525debfc2f469b49eededeb7b1b4fc84445ac3dd13926d298db670da` |
| `static/offline/rua-recebimentos-dom.js` | `fef7138f3018f07e0d9a8d2e15722560486b59cd5994dc47ff23806e80c8344a` |
| `static/offline/rua-recebimentos.js` | `50f829018eaf766c92ec01f608e96313000c4b8d93bd4fefd26ad141f1525216` |
| `static/offline/rua-store.js` | `e4027a686fc6d4b899a7bf360c87e0974ca5b0219a6d9eebb06f6a80603027be` |
| `static/offline/rua.css` | `947a93236d74bc32ba6113ff2145ba9a6b7e105e0ea007efc796622aad096379` |
| `static/offline/rua.js` | `2b8208570765199f4afb034c81b3adfa9771165a68d381f8bcc3a347b595388a` |

### Proteção explícita das operações de teste, restrita à manutenção local
| Arquivo revisado | SHA-256 normalizado |
| --- | --- |
| `static/offline/rua-testes-checklists.js` | `2c069be2ea795606b2d05b6a1ae9818ca40d8c3b23e676b96eb95f04f2afcd4f` |
| `static/offline/rua-testes-pedidos.js` | `4278a083be7bfe3d905ea010298165bd0bcbc1aadee823f17d30512a0f894ac5` |
| `static/offline/rua-testes-recebimentos.js` | `a3cce7c0460c7558f48a82337a988aad817564e9ba8bb7cc5540d0b4976c3bef` |

### Dependências locais já utilizadas pelas telas, com licenças preservadas
| Arquivo revisado | SHA-256 normalizado |
| --- | --- |
| `static/vendor/bootstrap-5.3.0.min.css` | `c6e9088a8d5ab202745f06f5579795b6e8d3d7505a39049e6a620a6ac995da9b` |
| `static/vendor/bootstrap-5.3.3.min.css` | `26db49828d6701fcfce37a96da6ec3f0ed481abae49c8c9969a575b064413cad` |
| `static/vendor/qrcodejs-1.0.0.min.js` | `c541ef06327885a8415bca8df6071e14189b4855336def4f36db54bde8484f36` |
| `static/vendor/LICENSE.qrcodejs.txt` | `aaa1f349028a59432eb00222b8ddfe4d2ccebdce04cf8348dcb8d41b7068107b` |

### Testes isolados das funcionalidades aprovadas e produção
| Arquivo revisado | SHA-256 normalizado |
| --- | --- |
| `offline/tests_modo_rua.py` | `6e68a0ab161fa4a46fd19689604d4d93f9b84065969135c0c30f6237e4beef59` |
| `offline/tests_recebimentos_rua.py` | `232cd5b197b465a811ddb6d1ba1724fa8b7742c5e1e9478301e479fcce783da8` |
| `offline/tests_checklists_rua.py` | `3d34928673dbe6fa3b39d44be2133f19e224df96855dae5a72ae1ea8d46de283` |
| `offline/tests_gestao_rua.py` | `b97c416473fcbf07a3e0aca5a660a01d91b20ceadb78c38d57fa414b7f725d22` |
| `offline/tests_descarga_rua.py` | `a407cc9cdabcad79eddd0258f889ca85d0b06139fcc1cf636074721bd822cc1c` |
| `offline/tests_refinamentos_rua.py` | `c9f583b100879d6157d4bb0c1fe5eba487373b4558b986eefe344cf8c9014e3c` |
| `offline/tests_estaticos_rua.py` | `7b8042be9e7a4da5e34951bc8b3249bb1dd43312b29315e354be2e0f210a3661` |

### Conclusão da verificação local

Gate obrigatório reexecutado: 106/106 aprovados em 76,658 s. Dependências consistentes e Django check sem problemas. O comando oficial com --auditar terminou com AUDITORIA LOCAL OK. Os três testes adicionais de produção passaram; 56 testes anteriores do Modo Rua foram reaproveitados, totalizando 165 cenários distintos aprovados. Os dois clusters adicionais foram encerrados e não executaram migrations. Nenhum mecanismo do gate foi modificado.

Os dois impedimentos técnicos foram resolvidos na pasta principal. O gate de uma candidata versionada na pasta fixa permanece para a etapa posterior à autorização de commit, conforme o procedimento; não há novo SHA ou publicação nesta intervenção. O teste de produção usa WhiteNoise e collectstatic reais em ambiente descartável, com HTTP local para automação; não altera o Render nem substitui a conferência operacional no celular por HTTPS. Nenhum dado real ou checklist antigo foi modificado. Uma única instância habitual permanece na porta 8000.

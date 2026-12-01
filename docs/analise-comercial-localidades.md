# Desempenho por bairro/localidade

## Reutilização da cópia em Vendas e na nota — 30/11/2026

Sobre a base consolidada `572e6384`, a operação já aprovada de copiar o PNG foi
extraída para `static/estoque/copia-imagem-whatsapp.js`. O adaptador de cobrança
é carregado pelo include compartilhado, atendendo Vendas e localidades com os
mesmos IDs, botões manuais e orientações. O novo botão ocupa a linha inteira
no rodapé fixo da janela, inclusive com muitas contas. A navegação por teclado
também considera o novo botão. O código de localidades não precisa prepará-lo
separadamente: a própria janela compartilhada recebe o cliente correto.

A tela existente Imagem / WhatsApp da nota usa o mesmo mecanismo com o endpoint
`venda_whatsapp_imagem`. A imagem original é copiada inteira, sem canvas de captura
da tela nem alterações nos geradores. A instrução principal é clicar, colar com
Ctrl+V e enviar; a alternativa manual e os acessos a imagem, conversa, PDF e
retorno permanecem disponíveis. Não há POST novo nem confirmação automática de
envio. O registro manual existente continua separado da cópia.

As garantias anteriores permanecem: escrita de image/png solicitada no clique,
validação de origem, tipo, assinatura e final do PNG, sucesso somente após a
promessa de escrita resolvida e abertura da conversa somente depois disso.
Permissão negada, resposta de login/HTML e PNG incompleto impedem a conversa.
Sem número válido, a ação permite apenas copiar; cadastro ou informação manual
do telefone continuam pelos fluxos existentes. Fechar/trocar a cobrança ou sair
da nota invalida operações pendentes. Nenhuma mensagem é enviada automaticamente.

Testes e evidências desta alteração ficam somente em
`artifacts/copia-vendas-nota-20261130/`. A validação usa o runner PostgreSQL
descartável e Chrome/Edge com aberturas externas interceptadas. Não publicar
capturas, logs, perfis ou arquivos desse diretório. Esta implementação não
autoriza commit, push, deploy ou migrations.

Validação final: 22 testes dirigidos aprovados no PostgreSQL descartável, sem
migrations, com o cluster encerrado. A cópia nativa da nota longa no Chrome
preservou 1080 × 8096 pixels e o SHA-256 dos pixels RGBA do gerador. A cobrança
em Vendas foi copiada com o PNG real e seus botões foram conferidos com 45 contas,
no começo/fim da rolagem, em 1366, 390 e 320 px. Aberturas de conversa foram
interceptadas; não houve envio nem POST de confirmação e o estado das vendas,
contas e eventos permaneceu idêntico no teste. Celular foi emulado em navegador
desktop; colagem dentro de WhatsApp autenticado fica para validação do usuário.
`manage.py check` e a conferência estrutural do manifesto passaram. A nova suíte
foi incluída no gate existente para futuras publicações; o gate completo não é
executado como substituto dos testes dirigidos nesta etapa de desenvolvimento.

## Sugestão de vencimento e retorno rápido — 30/11/2026

A correção mostra a data original da compra (`Venda.data_venda`) junto à
identificação da conta/venda. Um vencimento já cadastrado é mantido. Quando
está ausente, a sugestão visual considera, nesta ordem: vencimento já informado
na venda; acerto mensal cadastrado (dia do mês seguinte, limitado ao último dia
do mês, conforme a regra da tela de Vendas); prazo próprio do cliente; sete
dias corridos após a compra. Sem venda/data de compra confiável, não se deduz
a compra pela emissão da conta. Nenhuma sugestão é gravada por GET. A data
permanece editável e depende de “Salvar vencimento”.

O diagnóstico medido mostrou que a demora vinha do retorno à página completa:
download do relatório, consulta de localidades e consulta das dívidas em
sequência. A correção agora abre o mesmo formulário protegido em um diálogo
sobre o relatório existente. Cancelar, Escape e Voltar do navegador fecham o
diálogo, preservando o DOM e a rolagem, sem consultas financeiras. Salvar usa
o mesmo serviço e a mesma transação; não há redirecionamento HTTP nesse fluxo.
Após confirmação, somente localidades e dívidas são consultadas, em paralelo,
para atualizar também os totais vencidos, os alertas e os filtros de atraso.
O formulário em página continua disponível como alternativa sem diálogo.

Falhas de validação/concorrência permanecem no formulário. Se a gravação foi
confirmada e a atualização da tela falhar, a mensagem informa “Vencimento
salvo” e permite repetir apenas a consulta. O teste de falha comprovou um
único POST e um único evento de auditoria. A lógica financeira de correção
permaneceu igual; não se removeram permissões ou verificações.

Medições antes/depois, Chrome e mesmo cenário/banco PostgreSQL descartável,
três amostras por ação; medianas em ms:

| Etapa | Antes | Depois |
|---|---:|---:|
| Processamento do POST no servidor (sem transporte HTTP) | 11,37 | 10,43 |
| Retorno completo após cancelar | 567,52 | 33,32 |
| Retorno completo após salvar | 598,63 | 212,46 |
| Redirecionamento no retorno após salvar | 76,30 | 0 |
| Download do HTML do relatório após salvar | 99,20 | 0 |
| Restauração após o HTML/POST, incluindo consultas parciais | 301,00 | 137,66 |

São medições independentes; as medianas das etapas não devem ser somadas.
Os tempos completos incluem interação e observação pelo CDP. No cenário
habitual, apenas consulta/cancelamento da conta #1359, com banco forçado a
somente leitura, em 1366/390/320 px: mediana de **11.610,79 ms para 39,87 ms**.
O novo cancelamento não fez nenhuma requisição ao relatório. Não se mede
salvamento real com escrita no Neon. As amostras brutas, backups verificados,
capturas e logs estão em `artifacts/vencimento-refino-20261130/`.

Foram testados virada de mês/ano, fevereiro bissexto, prazo próprio, prioridade
do acerto mensal, datas confirmadas, edição manual, GET sem gravação, segurança
financeira, concorrência e retorno. Os 23 testes do conjunto direcionado
passaram; os dois testes afetados pela paralelização final também passaram.
O banco habitual já continha vencimento **03/10/2026** na conta #1359 ao iniciar
esta etapa. Ele foi preservado integralmente, assim como a auditoria da venda.

## Correção restrita de vencimento — 30/11/2026

O diagnóstico anterior foi recuperado: o editor do cabeçalho da venda chama
`_sincronizar_conta_receber` e pode modificar valores e situação. Ele permanece
inalterado. A ação discreta “Corrigir vencimento”, no detalhamento da conta,
abre um formulário com um único campo editável, com a sugestão visual descrita acima.

A gravação usa transação e bloqueio da conta selecionada, permissão de
administrador igual à do relatório, CSRF e confirmação assinada por conta,
cliente e usuário, válida por uma hora. Uma conta alterada após a consulta
precisa ser consultada novamente. Reenvios idênticos não duplicam a auditoria.
Somente `data_vencimento` é atualizada; valores, saldo, recebimentos, status,
demais contas e até o timestamp financeiro são preservados. Não se sincroniza
o cabeçalho da venda nem se recalcula vencimento mensal automaticamente.

A auditoria reutiliza `EventoVenda` com data anterior/nova, conta, cliente e
usuário; contas sem venda usam `LogEntry` já existente. Falha na auditoria
desfaz a alteração. Nenhum modelo ou migration foi criado. Salvar ou cancelar
reutiliza o retorno do relatório, incluindo filtros, cidade, bairro, cliente,
dívidas abertas e rolagem. A consulta após salvar carrega data e atraso atuais.

Testes exclusivamente em PostgreSQL descartável: proteção de todos os demais
campos, contas e recebimentos; permissões, CSRF, identidade, data inválida,
expiração, alteração concorrente, reenvio e rollback. Chrome validou salvar e
cancelar com retorno em 1366, 390 e 320 px. Evidências e backup verificado:
`artifacts/vencimento-conta-20261130/`. As cópias de cobrança e seus botões
manuais permanecem inalterados.

No sistema habitual, a conta real #1359 / venda #543 / cliente #1146 foi
consultada com PostgreSQL forçado a somente leitura e submissões bloqueadas
no navegador. GET e cancelar foram validados nas três larguras, inclusive
restauração da rolagem. O snapshot integral da conta e a quantidade de eventos
da venda coincidiram antes/depois; a conta continua sem vencimento. A estrutura
de auditoria já está disponível no banco habitual. `manage.py check` concluiu
sem erros, com o aviso preexistente de namespace `estoque` duplicado.

## Cópia do PNG de cobrança — validação retomada em 30/11/2026

A implementação salva antes do reinício foi inspecionada e preservada, sem
refazer funcionalidades. O módulo `localidades-copia-cobranca.js` e sua integração
ficam restritos ao relatório; Vendas e o gerador de imagem não foram modificados.
Os arquivos anteriores e seus hashes estão em `artifacts/localidades-copia-20261130/`.

Com número válido, Copiar imagem e abrir WhatsApp solicita a escrita de um único
ClipboardItem image/png no próprio clique. O PNG é obtido do gerador existente,
sem cache financeiro, validando tipo, assinatura e final do arquivo. A promessa
do PNG é entregue à Clipboard API antes de aguardar a rede. Somente após a escrita
confirmada tenta-se abrir a URL de conversa já existente, incluindo sua mensagem
pronta. A janela informa: Imagem copiada. Cole no WhatsApp com Ctrl+V e envie.
Nenhum envio é automático. O diálogo continua disponível para orientação.

Sem telefone, a ação se chama Copiar imagem e não abre conversa. O aviso,
Cadastrar WhatsApp e seu retorno com contexto continuam funcionando; após voltar,
a imagem não é copiada e o WhatsApp não é aberto sem novo clique. Os botões manuais
Abrir WhatsApp e Abrir imagem da cobrança conservam seus manipuladores originais.

Se a cópia falhar ou for bloqueada, não há mensagem de sucesso nem abertura de
conversa. A orientação manual aparece junto aos botões. Se a cópia funcionar, mas
o navegador bloquear a nova janela, a orientação informa que o PNG já foi copiado
e pede usar Abrir WhatsApp. Contexto inseguro ou navegador sem suporte mostra o
procedimento manual. Fechar o diálogo ou trocar de cliente cancela a preparação
pendente e impede abertura posterior da conversa antiga.

Referências técnicas primárias: [Async Clipboard no Chrome](https://web.dev/articles/async-clipboard)
e [especificação Clipboard API](https://www.w3.org/TR/clipboard-apis/).

Validação concluída na retomada:

- Sete testes no PostgreSQL descartável passaram: cópia, recusa de permissão,
  conteúdo inválido/truncado, cliente sem número, fechamento, popup bloqueado,
  ausência do recurso em Vendas e cadastro/salvamento/retorno no navegador.
- Chrome real 158.0.8127.88, no sistema habitual 127.0.0.1:8000 protegido por
  READ ONLY: clique nativo solicitou a cópia com ativação de usuário. A leitura
  posterior encontrou image/png. O PNG gerado e o copiado tinham 1080 × 1034 px
  e hashes SHA-256 idênticos dos pixels RGBA, incluindo valores e vencimentos.
- Ctrl+V nativo colou o PNG em um alvo temporário do roteiro, sem enviar ou
  inserir mensagem; os pixels colados também coincidiram com o gerador. Esse
  alvo não integra o produto nem substitui o teste dentro do WhatsApp Web.
- Cliente real sem telefone copiou o PNG sem abrir conversa; o cadastro correto
  e o retorno à cobrança foram conferidos sem salvar. As larguras 1366, 390 e
  320 px foram conferidas; mobile foi emulado no Chrome desktop, não em aparelho físico.
- A permissão de clipboard-write foi negada no perfil temporário de teste:
  houve falha visível, nenhuma conversa aberta e os dois botões manuais funcionaram.
  Telefones e contas permaneceram iguais à leitura anterior. A tela de Vendas
  não carregou o módulo nem apresentou o novo botão.

**Limitação restante:** a colagem dentro do WhatsApp Web depende de conferência
em uma sessão autenticada do usuário. Não havia sessão conectada acessível ao
navegador de teste; as aberturas externas foram interceptadas, sem ler mensagens
ou enviar cobrança. A cópia real do sistema e a colagem nativa foram confirmadas.

Evidências: `validacao-clipboard-chrome.json` e capturas no diretório desta etapa.
Sem migrations, alterações de dados reais, commit, push ou deploy.

## Cobrança sem WhatsApp — refinamento local de 30/11/2026

A janela compartilhada informa Cliente sem WhatsApp cadastrado quando não há
número com o formato esperado, explica por que Abrir WhatsApp está indisponível
e conserva a imagem da cobrança. Com número válido, a explicação e a ação de
cadastro não aparecem; o envio continua dependendo do clique do funcionário.

Cadastrar WhatsApp abre o cadastro habitual pelo ID do cliente. Nessa entrada,
apenas o WhatsApp fica editável, com foco inicial. O mesmo ClienteForm e o mesmo
salvamento do cadastro são reutilizados. A gravação é limitada a whatsapp,
whatsapp_normalizado e atualizado_em: nome, endereço, crédito, acerto mensal,
contas e demais campos não são gravados. O ID do POST deve coincidir com o
selecionado na URL e nenhuma criação ou alteração de status é permitida nessa
entrada. As validações e a proteção CSRF existentes permanecem. O cadastro aberto
pelos acessos comuns continua com seu comportamento anterior.

Salvar ou Voltar retornam ao relatório com período, parâmetros, cidade, bairro,
cliente, painel e rolagens preservados. A marca de retorno reabre a prévia com
nova consulta dos dados atuais; não abre WhatsApp nem envia mensagem. Se o cliente
deixar de ter um painel de dívidas disponível, não se força uma cobrança.
O retorno passa pela validação existente de URL local, sem redirecionamento externo.

Validação: 23 testes pertinentes passaram no PostgreSQL descartável e um teste
de navegador percorreu cadastro, Voltar e salvamento em 1366, 390 e 320 px.
O salvamento foi executado somente no cluster isolado e confirmou a preservação
dos demais campos e contas. Na porta 8000, com PostgreSQL READ ONLY, cliente real
sem telefone e cliente com número foram conferidos; cadastro e Voltar foram
percorridos sem salvar, mantendo telefones e contas reais inalterados. A imagem
foi gerada normalmente e nenhum WhatsApp foi aberto pela validação.

Cópias anteriores com hashes e evidências ficam em
`artifacts/localidades-whatsapp-20261130/`. A hierarquia e todos os refinamentos
anteriores foram preservados. Sem migrations, commit, push ou deploy.

## Separação dos clientes e cobrança — refinamento local de 30/11/2026

O trabalho local da hierarquia foi preservado e copiado, antes desta etapa,
para `artifacts/localidades-cobranca-20261130/antes/`, com hashes conferidos.
As linhas principais receberam divisórias mais visíveis, faixas alternadas
discretas e espaçamento vertical moderado. O detalhamento continua dentro do
cliente; a lista de contas tem altura máxima de 320 px e rolagem acessível por
teclado para não alongar excessivamente clientes com muitas dívidas.

Cada conta apresenta seu ID e a venda de origem, quando existe, com link para a
nota habitual. Vencidas mostram os dias individuais de atraso; contas com data
de hoje ou futura mostram Em dia junto ao vencimento. Sem data, o texto é
Vencimento não informado, sem classificá-la como em dia ou vencida. Os mesmos
valores originais, abatimentos e saldos continuam sendo usados, sem recalcular
datas ou interpretar acerto mensal como vencimento novo.

Enviar cobrança, próximo de Abrir recebimento, consulta o resumo atual existente
de Vendas e abre a mesma prévia. O HTML, o CSS e o JavaScript da prévia foram
extraídos para um componente compartilhado; não foi criada uma cobrança paralela.
A abrangência de Vendas é mantida, inclusive locações abertas quando houver.
O gerador de imagem e a abertura manual do WhatsApp continuam sendo os existentes.
Vendas também consulta novamente os dados ao abrir a prévia. A representação de
vencimento ausente foi corrigida na prévia e na imagem. Nada é enviado ou
registrado automaticamente ao abrir a cobrança.

O retorno da consulta da origem e do recebimento inclui a rolagem da página e
da lista interna de dívidas, além de período, demais filtros, cidade, bairro,
cliente e painel aberto. A nota habitual mantém sua auditoria de visualização;
o texto do seu retorno identifica o relatório quando esse for o destino.

**Correção do vencimento não implementada nesta etapa:** o diagnóstico confirmou
que editar o cabeçalho da venda chama `_sincronizar_conta_receber`, que também
pode atualizar valores, saldo, status e observação e não identifica uma conta
escolhida por ID. Contas a Receber não tem editor isolado de vencimento, nem há
um editor de ContaReceber no admin. Não foi encontrado fluxo existente adequado
às garantias solicitadas. Nenhum botão foi ligado ao editor amplo da venda e
nenhuma gravação nova foi criada. O diagnóstico completo está em
`artifacts/localidades-cobranca-20261130/diagnostico-vencimento.txt` para decisão
posterior. A conta real #1359, venda #543, cliente #1146, permanece com saldo
R$ 51,00 e vencimento ausente.

Testes e evidências ficam em `artifacts/localidades-cobranca-20261130/`.
As suítes pertinentes passaram no PostgreSQL descartável, sem migrations,
incluindo conta parcial, múltiplos atrasos, vencimento futuro/ausente, cliente
sem dívida, imagem PNG, permissões, auditoria da nota, retorno e JavaScript
compartilhado. Na porta 8000 foram conferidos clientes reais, incluindo #1146
(sem data), #94 (39 contas), #478 (saldo parcial), #80 (conta em dia) e #553
(sem dívida), em 1366, 390 e 320 px. O resumo de Vendas também abriu a mesma
prévia e só tentou abrir WhatsApp depois de clique explícito, interceptado no teste.
Na inspeção, o servidor e o PostgreSQL foram protegidos por READ ONLY e os
formulários bloqueados. A nota real não foi aberta, pois sua auditoria gravaria
nota_visualizada; essa rota, sua auditoria e seu retorno foram testados no banco
descartável. O retorno exato gerado pelo link foi conferido na porta 8000 com os
dados reais. As janelas de WhatsApp foram interceptadas na validação; não houve
envio. Os saldos, vencimentos e demais campos das contas foram conferidos antes
e depois da inspeção. Sem migrations, commit, push ou deploy.

## Hierarquia por cidade — refinamento local de 30/11/2026

Sobre o commit publicado `cc0d4cc27772ea4684a40d662b2cf5b6506b8081`, a seção
passa a apresentar cidade → bairro → clientes, com cidades abertas e bairros
recolhidos. As duas ordens são alfabéticas, usando a normalização em memória já
existente. Mosqueiro permanece independente. Nenhum cadastro é reclassificado.

Cada cidade mostra faturamento anterior/atual, diferença e percentual válido,
saldo aberto e vencido. São somados os mesmos bairros previamente conciliados,
sem consultas adicionais. Localização incompleta fica em seção separada; Balcão,
outros coletivos e vendas sem cliente continuam fora dos totais geográficos.
Os totais individuais e a conciliação geral anteriores permanecem disponíveis.

Na lista principal ficam compradores de qualquer período (inclusive notas de
valor zero) e clientes com saldo atual positivo, vencido, a vencer ou sem data.
O filtro inicial agora é **Todos**, mantendo os filtros anteriores e a ordem
**Atenção primeiro**. Isso evita ocultar saldos ainda não vencidos. Os clientes
sem compras nos dois períodos e sem dívidas ficam em uma seção nativa recolhida,
com contagem e aviso de que a ausência não significa inatividade definitiva.
Quando os períodos não são comparáveis, não se presume ausência no período
anterior: todos os clientes permanecem na lista principal.

Não se apresenta uma data de última compra: a consulta existente cobre apenas
os períodos selecionados e não fornece uma data histórica confiável. Não houve
consulta adicional por cliente nem varredura do histórico para este refinamento.

Os cartões de crescimento/redução agora abrem a cidade e o bairro de destino.
Seleção, destaque e segundo clique para desmarcar foram preservados. O retorno
do recebimento mantém período, demais parâmetros, filtro, ordem, cidade, bairro,
cliente e painel de dívidas. Se a quitação levar o cliente à seção sem compras e
sem dívidas, essa seção é aberta e o cliente recebe foco, sem reaplicar pagamentos.

Reutilização: a tabela anterior de bairros/clientes foi extraída para
`localidades_bairros.html`; `localidades_cidade.html` contém apenas o cabeçalho e
o agrupamento. Estilos e JavaScript continuam restritos à seção. Sem alterações
em vendas, CMV, recebimentos, saldos, vencimentos, models, forms ou migrations.

Verificações: 46 testes pertinentes no PostgreSQL descartável protegido e mais
dois cenários JavaScript no Edge passaram, sem migrations. A conciliação dos
registros reais foi comparada à implementação anterior no mesmo snapshot
REPEATABLE READ / READ ONLY: todos os totais comerciais, financeiros, compradores
e classificações por bairro coincidem; os totais das cidades conciliam sem
duplicidade. A agregação manteve três consultas antes e depois. A amostra de tempo
registrada inclui aquecimento/latência e não demonstra ganho de desempenho.

Evidências e cópias anteriores ficam em `artifacts/localidades-hierarquia-20261130/`,
somente locais. Esta entrega não autoriza commit, push, deploy ou alteração de dados.

Conferência visual autenticada no sistema habitual em 1366, 390 e 320 px: cidades
abertas, bairros recolhidos, separadores, valores e controles de toque, seleção e
desmarcação, filtros e ordens existentes, seção sem compras e ausência de rolagem
horizontal. A legenda móvel recebeu largura total. O percurso real de abrir
dívidas → Receber → Voltar restaurou cidade, bairro, cliente, painel, filtro Todos,
ordem Nome e as datas consultadas. A sessão já existia; nenhum formulário foi
enviado. O servidor e as leituras usaram PostgreSQL READ ONLY durante a inspeção.
No recorte de 01–28/11 contra o anterior, 107 clientes ficam na lista principal e
49 nas seções recolhidas, distribuídos em 14 bairros de três cidades.

## Histórico da entrega de 29/11/2026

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

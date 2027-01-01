# Git e publicação: procedimento único

## Barreira obrigatória de integridade — 30/11/2026

Antes de transportar alterações, executar na pasta principal
`venv\Scripts\python.exe -B tools/publicacao_integridade.py --auditar`.
Seguir `docs/consolidacao-base-local.md`: integrar sobre a ponta publicada,
transportar também o gate e seu manifesto revisado e executar o gate completo
na pasta fixa sobre o candidato limpo após commit expressamente autorizado.
Qualquer falha bloqueia o próximo passo. O modo de auditoria não aprova um SHA.
Não renovar hashes automaticamente, não ignorar fontes novos e não publicar
backups/evidências. O roteiro abaixo continua sujeito a essa barreira.

Em 11/12/2026, foi autorizado registrar a retirada dos sete templates do editor
antigo de vendas. `reviewed_deletions` exige, para cada template, o SHA-256
normalizado do conteúdo na base publicada e uma justificativa. O gate bloqueia
exclusões não registradas, hashes divergentes, reaparecimento, dependências
literais ativas e retirada ainda não versionada na candidata. Revisar também
URLs, referências dinâmicas, histórico, Modo Rua, estoque e financeiro; a análise
estática não substitui essa revisão nem os testes. Não autoriza excluir outros
fontes, tabelas, campos, migrations ou registros históricos.

Registrado em 25/11/2026. Este documento não autoriza commit, push, deploy ou migration.

## Regressões obrigatórias do Modo Rua e das vendas

Durante o desenvolvimento, executar `venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql --essencial`
e os testes específicos da mudança. A bateria essencial usa parte dos mesmos testes
da bateria completa. Não executá-la de novo como etapa adicional do gate.

O gate de integridade executa `inventario.validar_confiabilidade_postgresql --gate-publicacao`
em um PostgreSQL novo, com perfis temporários de navegador. A execução avulsa desse
comando permite diagnosticar as regressões e não aprova a integridade da árvore ou do SHA.
Instalar previamente Chrome e Edge e manter o histórico Git necessário à comparação
da carga antiga. A falta de navegador ou do objeto Git bloqueia a aprovação.

As seleções BASE, RUA, VENDAS e LOCACOES estão em `tools/publicacao_integridade.py`.
RUA inclui os testes de configuração administrativa e de navegador de
`offline.tests_permissoes`. A classe EstruturaTests fica na validação isolada
de migrations. O inventário da Fase 1 soma os 15 testes aos 255 anteriores.
Em Locações, o gate inclui as classes Recuperacao e Incidente. A classe
MigrationReserva fica na bateria específica em PostgreSQL descartável, pois
o gate de publicação não executa migrations.
Conferir os identificadores individuais em `tools/testes_obrigatorios.txt` ao
alterar testes. Revisar inclusões e renomeações individualmente. Um teste ausente,
duplicado, pulado, com falha esperada ou inesperada, ou uma contagem executada
divergente bloqueia o gate. Não regenerar o inventário para silenciar divergências.

Manter nos relatórios as duas seções seguintes, incluindo testes, resultados,
limitações, compatibilidade e riscos em cada uma.

### INTEGRIDADE DO MODO RUA

Informar preparação completa e incremental, integridade e renderização sem SQL,
regressões das entregas e locações, navegação sem rede, históricos e bases anteriores,
permissões, isolamento, rascunhos, pendências e descarga idempotente.

### INTEGRIDADE DA RECUPERAÇÃO DAS VENDAS

Informar recuperação por UUID, janela de reenvio, encerramento, concorrência,
respostas tardias, continuidade de atendimento e efeitos de estoque e financeiro.

## Decisão

Usar sempre a branch `preparacao/publicacao-marco-zero` para publicar. No notebook,
reutilizar a pasta limpa que já contém essa branch:
`.worktrees/publicacao-receber-css-0fe2331`. Não criar novas branches ou worktrees
por publicação. A pasta principal continua preservando o desenvolvimento em curso.
O nome antigo da pasta não muda sua função: ela passa a ser a pasta fixa de publicação.

O fluxo tradicional continua sendo **selecionar → revisar → commit → aprovar → push**.
Publicar exclusivamente o candidato revisado na pasta fixa. A pasta principal
deve acompanhar o mesmo histórico aprovado; arquivos locais ainda não aprovados
devem permanecer separados e fora dos commits de publicação.

### Alinhamento permanente da pasta principal

Na consolidação autorizada de 30/11/2026, versionar somente a seleção aprovada
da pasta principal e integrar a ponta publicada por merge Git baseado no ancestral
comum. Resolver conflitos por trechos e conferir que o conteúdo validado continua
idêntico. A branch fixa pode então avançar por `git merge --ff-only` para esse
mesmo commit. Nenhuma nova branch ou worktree é necessária.

Executar o gate completo na candidata limpa antes do push. Após a publicação,
conferir o mesmo SHA nas duas pastas, no GitHub e no deploy Live do Render.
Se a publicação for preparada diretamente na pasta fixa em uma tarefa futura,
incorporar o commit aprovado à pasta principal por avanço direto quando possível.
Se houver alterações locais sobrepostas, preservar e revisar antes de integrar;
nunca usar reset, clean, stash ou sobrescrita integral como atalho. Não iniciar
outra funcionalidade deixando as duas bases divergentes.

## Notebook: preparar a sessão

Na pasta principal, entrar na pasta fixa:

```powershell
Set-Location .worktrees/publicacao-receber-css-0fe2331
git status --short
git pull --ff-only origin preparacao/publicacao-marco-zero
```

Executar cada comando separadamente; parar se algum falhar. Antes do pull, o status
deve estar vazio. O pull explícito é necessário: o fetch padrão deste repositório
está configurado para buscar somente a branch de backup.

Preparar nessa pasta somente a alteração aprovada, com suas dependências. Para
alterações já feitas na pasta principal, transportar e revisar apenas os trechos
necessários sobre a versão atualizada. Não copiar arquivos inteiros antigos sobre
arquivos publicados mais recentes. Isso é preparação da alteração, não uma nova
investigação de Git a cada publicação.

## Notebook: cinco comandos por publicação aprovada

Exemplo em PowerShell; substituir os caminhos e a mensagem pelos da alteração real.
Os caminhos abaixo são exemplos, não uma seleção autorizada nesta tarefa.

```powershell
git add -- caminho/arquivo1.py caminho/arquivo2.html
git diff --cached
git commit -m "Descreve a alteracao aprovada"
$aprovado = git rev-parse HEAD
git push origin "${aprovado}:refs/heads/preparacao/publicacao-marco-zero"
```

1. Seleciona somente os arquivos indicados. Quando um arquivo tiver mudanças
   misturadas, usar `git add -p -- caminho/arquivo.py` no lugar do primeiro comando.
   Para arquivos novos, revisar seu conteúdo antes de adicioná-los explicitamente.
2. Exibe exatamente o que entrará no commit. Conferir todos os arquivos, inclusive
   dependências, e excluir backups, segredos, bancos, evidências e logs.
3. Grava apenas a seleção revisada. Não usar `commit -a` nem `git add .`.
4. Guarda o SHA completo que será aprovado e enviado.
5. Envia exatamente esse SHA para a branch do Render, sem force.

**Entre os comandos 4 e 5:** conferir `git status --short` vazio, anotar o valor de
`$aprovado` e testar/aprovar essa versão na pasta fixa, em ambiente e banco de teste
isolados. Se houver mudanças após o teste, revisar, fazer novo commit e repetir a
aprovação. Não considerar o teste da pasta principal suja como aprovação do commit.

### Configuração de referência aprovada do Render

| Campo | Valor aprovado |
| --- | --- |
| Repositório | `lincolnneiva64/sistema-de-vendas-e-estoque` |
| Branch | `preparacao/publicacao-marco-zero` |
| Auto-Deploy | On Commit |
| Build | `bash build.sh` |
| Start | `python -m gunicorn sistema.wsgi:application --bind 0.0.0.0:$PORT` |
| Pre-Deploy | Vazio |

Antes do push, conferir no Git o repositório, a branch e a ponta remota.
Usar a referência acima sem pedir nova conferência manual de Settings.
Solicitar essa conferência somente em caso de alteração de configuração,
divergência de branch, falha de deploy ou mudança no procedimento de build.
Se houver divergência, interromper a publicação até esclarecê-la.

Continuam obrigatórios a auditoria de integridade, o gate completo de testes,
a autorização expressa para publicar o SHA e a confirmação final desse mesmo
SHA como **Live** no Render. Não usar mensagem com marcador de supressão de
deploy quando a intenção for publicar.

Com Auto-Deploy configurado conforme informado pelo usuário, o push é a ação de
publicação: não há comando adicional de deploy. Não enviar outra versão antes de
conferir o resultado. Se o push for rejeitado, parar; atualizar com avanço direto
e revisar/testar novamente se a base mudar. Nunca forçar nem juntar históricos
automaticamente para vencer a rejeição.

Após o envio, conferir:

```powershell
git ls-remote origin refs/heads/preparacao/publicacao-marco-zero
```

O SHA retornado deve ser `$aprovado`. No Render, o deploy **Live**, não apenas um
build iniciado, deve mostrar o mesmo SHA. Registrar SHA e resultado da publicação.
Isso garante a identidade do código versionado; configurações, dependências,
dados e cache podem causar comportamento diferente com o mesmo commit.

## Desktop: atualização em quatro comandos

Executar na pasta do repositório do desktop, um comando por vez:

```powershell
git status --short --branch
git switch preparacao/publicacao-marco-zero
git pull --ff-only origin preparacao/publicacao-marco-zero
git rev-parse HEAD
```

1. Confere branch e alterações locais. **Se houver arquivos modificados ou novos,
   parar antes do switch.** Não usar stash, reset ou limpeza como atalho.
2. Entra na branch oficial existente. Se ela não existir localmente ou estiver
   ocupada em outra worktree, parar e localizar a pasta oficial existente antes
   de continuar; não criar estruturas automaticamente.
3. Atualiza somente por avanço direto: não cria merge e recusa histórico divergente.
4. Mostra a versão instalada. Comparar o SHA com o aprovado e com o Live do Render.

Se o desktop tiver trabalho local, primeiro revisá-lo e, mediante autorização,
versionar explicitamente os arquivos/trechos que precisam ser guardados na sua
branch atual. Depois retomar a atualização com a pasta limpa. Se o trabalho já
estiver na branch oficial e gerar divergência, parar para integração específica.
Não existe atualização genérica de quatro comandos que concilie qualquer trabalho
local e ainda garanta identidade com o notebook. A parada preserva esse trabalho.

Não iniciar Django nem comandos de banco como parte deste roteiro. Reiniciar o
processo local já existente após a atualização, usando sua configuração habitual
previamente conferida; não executar migrations automaticamente.

## Situação encontrada em 25/11/2026

- Pasta principal: `validacao/historico-local-20261119`, HEAD `7bb9a0e`.
- 26 arquivos rastreados modificados; índice sem alterações preparadas para commit.
  Alterações em inventário, locações, entrada de relatórios e documentação.
- Arquivos novos incluem relatórios, testes, telas e estáticos de inventário,
  scripts de validação, além de backups e pastas locais de evidências/diagnósticos.
  Nada disso foi removido ou selecionado para publicação.
- Branch oficial local: `b7061e1`, na pasta fixa limpa indicada acima.
- Referência local `origin/preparacao/publicacao-marco-zero`: `6874cf8`.
  É uma referência armazenada, não confirmação da ponta atual do GitHub.
- Último Live informado pelo usuário: `7fa83692fe5bb4ff99d6ae7fefeebac1ffce3000`.
  Esse commit existe localmente em `publicacao/conferencia-fisica-20261125`, sucede
  `6874cf8` e pode atualizar a branch oficial local por avanço direto.
- GitHub central: `https://github.com/lincolnneiva64/sistema-de-vendas-e-estoque`.
  O conector confirmou a existência da branch oficial; a consulta Git por rede
  falhou neste ambiente, portanto sua ponta atual não foi confirmada.
- Não houve acesso ao desktop nem ao painel Render; configurações e Live atuais
  permanecem conforme relato do usuário, a conferir antes de futura publicação.

Branches locais existentes (nenhuma criada ou removida nesta tarefa):

| Branch | SHA local |
| --- | --- |
| backup/wip-pedidos-base-2026-06-04 | 992de68 |
| correcao/matematica-conferencia-1349cd9 | 3f0ce52 |
| desenvolvimento/receber-alinhamento-20261115 | 0fe2331 |
| implementacao/marco-zero-c3a0237 | e01fb01 |
| integracao/local-recente-20261114 | 59e1e40 |
| integracao/vendas-produto-20261121 | 4f5404f |
| preparacao/publicacao-marco-zero | b7061e1 |
| publicacao-extrato-20261111 | c3a0237 |
| publicacao/conferencia-fisica-20261125 | 7fa8369 |
| publicacao/graficos-20261123 | 6874cf8 |
| publicacao/historico-estrutural-20261120 | 991df60 |
| validacao/historico-local-20261119 | 7bb9a0e |

Documentação anterior consultada: `vendas-enter-mobile.md` confirma a branch
oficial, aprovação no Django local e push que permite Auto-Deploy; os manifestos
de publicação já exigem seleção explícita de arquivos. Não foi encontrada uma
receita única dos onze meses anteriores; este roteiro consolida esses mecanismos.
Documentos antigos de deploy manual descrevem etapas específicas e não comprovam
a configuração atual. `Dockerfile` coleta estáticos e inicia Gunicorn; `build.sh`
também chama `publicar_cancelamento`. Não presumir que um desses arquivos define
o build efetivo no Render. Seguir a referência aprovada e as exceções acima.

## Pendência separada: gráficos de quatro semanas

Aberta: o usuário relata que, no notebook, a seleção de quatro semanas mostra
somente duas linhas, embora tenha funcionado no desktop com o commit `6874cf8`.
Nenhuma correção foi incluída nesta reorganização.

Próxima verificação, em tarefa própria: comparar SHA e alterações locais das duas
máquinas, mesmos filtros/período e dados de teste, processo em execução e estáticos
carregados/cache. Reproduzir quatro semanas e conferir séries e legenda antes de
atribuir a diferença ao Git. Resolver antes de melhorias menos prioritárias.

# Consolidação local e integridade da publicação

Procedimento de 30/11/2026. A validação visual foi aprovada e o usuário autorizou
commit, push e deploy exclusivamente da consolidação descrita aqui. Comandos
documentados continuam sem constituir autorização para tarefas futuras.

## Conclusão autorizada do histórico

A seleção aprovada será versionada na branch existente da pasta principal,
seguida de merge da ponta publicada `e26462c93c9d268cf587fbd413ce1be2d40b6717`.
Conflitos serão resolvidos por trechos, mantendo os hashes do código validado.
A branch fixa de publicação avançará por fast-forward para esse mesmo histórico.
O gate completo deverá aprovar a candidata limpa antes do push normal.

O teste local de classificação de consumo e os dois validadores locais de
locações não integram esta entrega. Foram separados em cópias privadas
verificadas, em `artifacts/conclusao-consolidacao-20261130/nao-aprovados/`,
preservando também as cópias preexistentes da pasta fixa. O roteiro antigo
não rastreado da pasta fixa foi preservado no mesmo local; este procedimento
e o roteiro geral aprovado passam a ser as referências versionadas.
As três entradas correspondentes foram retiradas do manifesto após revisão
do escopo; nenhuma proteção do gate foi desativada.

Os demais documentos não aprovados, backups, evidências e configurações locais
continuam fora dos commits. O snapshot adicional `antes-integracao.zip`,
com 1.242 arquivos, foi relido e verificado antes de alterar o histórico.
Os resultados e SHAs efetivos serão registrados nas evidências locais desta
execução, sem publicar logs ou dados operacionais.

As seções abaixo registram a etapa anterior de consolidação de conteúdo.

## Base e preservação

A pasta principal permanece na branch `validacao/historico-local-20261119`,
HEAD `cc0d4cc27772ea4684a40d662b2cf5b6506b8081`. A ponta oficial confirmada
no GitHub é `e26462c93c9d268cf587fbd413ce1be2d40b6717`, filha direta desse
HEAD. Ponta da branch não comprova, isoladamente, o estado Live do Render.

Antes de editar, criou-se `artifacts/consolidacao-base-20261130/recuperacao-integral.zip`:
12.631 arquivos, incluindo os rastreados, modificados, não rastreados visíveis
ao Git, evidências, backups locais e metadados do repositório principal. O `.env`
foi preservado somente nesse arquivo privado. Venv, mídia, bancos ignorados e
conteúdo interno ignorado de worktrees não foram copiados; continuam intactos
nos locais originais. O arquivo não é backup do banco nem deve ser publicado.

Cada entrada tem SHA-256 no `RECOVERY-MANIFEST.json` interno. Todas as entradas
foram relidas e conferidas, além da verificação CRC do ZIP. O hash do arquivo
e a confirmação estão em `backup-verificado.json`, na mesma pasta. Para recuperar,
extrair primeiro em pasta separada e comparar os arquivos necessários; não
extrair sobre o trabalho atual indiscriminadamente nem substituir `.git` ativo.

## Integração realizada

Comparação Git em três vias: base comum, conteúdo local e ponta publicada.
Normalização de CRLF/LF somente na comparação; nenhuma conversão geral de arquivos.
Foram examinados os 21 arquivos do avanço publicado e suas dependências.
Quinze coincidem com o publicado. Os outros seis são:

| Arquivo | Resolução |
| --- | --- |
| `localidades.html` | Mantida a inclusão local do editor de vencimento. |
| `localidades_conteudo.html` | Restauradas apenas as duas linhas do cabeçalho e rodapé de totais/compradores. |
| `localidades_dividas.html` | Mantido o atalho local de correção de vencimento. |
| `tests_localidades_comerciais.py` | Restauradas as duas asserções publicadas para totais e compradores. |
| `relatorios-localidades.css` | Mantidos estilos locais do diálogo e atalho de vencimento. |
| `relatorios-localidades.js` | Mantidos retorno, atualização parcial e abertura local do editor. |

Os caminhos resumidos da tabela pertencem a `estoque/templates/estoque/relatorios/`,
`estoque/` e `static/estoque/`. A simulação de `git merge-file` registra conflitos
onde alterações já integradas e adições locais se sobrepõem. Eles foram resolvidos
pela comparação dos trechos, sem aplicar marcadores e sem substituir arquivos
inteiros. Nenhum merge, commit, branch ou worktree foi criado. O índice não foi
alterado. A consolidação de conteúdo não modifica a ancestralidade do HEAD;
o futuro candidato deve ser preparado sobre a ponta publicada na pasta fixa.

Mantidos cobrança compartilhada, hierarquia cidade/bairro/clientes, dívidas,
cópia de imagem, sugestão e correção individual de vencimento, retorno rápido,
filtros, rolagem e correções de inicialização/namespace do Django. Alterações
preexistentes dos demais módulos e arquivos operacionais foram preservadas.

## Gate reutilizável

Na pasta principal:

```powershell
.\venv\Scripts\python.exe -B tools/publicacao_integridade.py --auditar
```

Na pasta fixa, com candidato revisado e commit expressamente autorizado:

```powershell
..\..\venv\Scripts\python.exe -B tools/publicacao_integridade.py
```

O diagnóstico local verifica conteúdo, dependências e regressões. O modo completo
também exige branch oficial, ancestralidade da publicação, índice/pasta limpos,
fontes necessários rastreados e ponta atual confirmada por `git ls-remote`.
Falha de rede bloqueia aprovação. Não aceitar `--auditar` como liberação do SHA.

O manifesto `.manifest` contém JSON sem segredos: SHA publicado e hashes SHA-256
normalizados das diferenças revisadas. Fontes publicados sem exceção devem
permanecer idênticos. Exceções devem corresponder ao conteúdo revisado, inclusive
arquivos novos. Perdas, exclusões e alterações novas exigem revisão. Não atualizar
hashes às cegas para fazer o gate passar. Para a próxima alteração, revisar seu
diff e dependências e somente então atualizar as entradas afetadas. Se a publicação
avançar, integrar primeiro e renovar a referência após confirmar a ponta oficial.

Retiradas de templates expressamente revisadas usam `reviewed_deletions`:
chave com caminho publicado e objeto com `sha256` da base e `reason` da retirada.
A autorização de 11/12/2026 abrange os sete templates aposentados do editor
antigo de vendas. A candidata deve versionar a retirada e preservar os
redirecionamentos compatíveis ao editor atual. O gate recusa referências
literais ativas, reaparecimento e exclusões fora desse registro; dependências
dinâmicas e regras comerciais continuam sujeitas à revisão e aos testes.

O script reutiliza `pip check`, `manage.py check --fail-level=WARNING`, o runner
PostgreSQL descartável e as suítes existentes. Não conecta testes ao banco
habitual. Não prepara índice, não corrige arquivos, não executa migrations e
não publica. O runner PostgreSQL depende dos binários locais já utilizados
em `%TEMP%/offline-phase1-pg/pgsql/bin`; ausência ou bloqueio desses binários
é falha explícita. Browser tests exigem o Chrome local já usado pelo projeto.

O gate é uma barreira local obrigatória documentada, não proteção do servidor
GitHub/Render contra alguém que ignore o procedimento. Instalar hooks ou mudar
CI/deploy não faz parte desta consolidação. Antes do push, seguem obrigatórias
a autorização do SHA e a verificação da branch e da ponta remota no Git.
Para o Render, seguir a referência aprovada e as exceções de conferência
manual em `docs/git-publicacao.md`. Após o deploy, confirmar o SHA Live.

## Validação e limites

Resultado final de 30/11/2026:

- Auditoria local completa aprovada: `pip check`, Django check e **96 testes**
  em **43,957 s** no PostgreSQL descartável identificado no arquivo de evidências.
- Runner confirmou `migrations_executed: false`, resultado zero e cluster encerrado.
- Testes incluem cidade/bairro/clientes, conciliação dos totais e compradores,
  dívidas, imagem de cobrança, retorno e filtros, vencimento individual, sugestão,
  auditoria, reenvio, concorrência, permissões e CSRF. Chrome em 1366, 390 e 320 px
  verificou Salvar/Cancelar/Voltar, rolagem e recuperação após falha de consulta.
- Nove testes novos do gate cobrem perdas, exclusões, fontes novos mesmo já
  adicionados ao índice, dependências esquecidas e interrupção após regressão.
- `python manage.py check --fail-level=WARNING` também passou na configuração
  habitual, com RuntimeWarning tratado como erro. Ausentes `urls.W005` e o aviso
  de consulta durante a inicialização das aplicações.
- Gate completo executado sobre a pasta principal recusou a preparação como
  esperado: arquivos ainda não rastreados, alterações sem commit, branch/base
  inadequadas para publicação e impossibilidade de confirmar a ponta por Git
  nesta rede. A ponta foi confirmada separadamente pelo conector GitHub; isso
  não desativa a exigência automática de rede numa publicação futura.
- Comparação final com os hashes do backup: **nenhum arquivo original ausente**.
  Fora das evidências/metadados, só quatro arquivos originais foram alterados
  nesta tarefa: AGENTS.md, docs/git-publicacao.md, o template do rodapé e suas
  duas asserções. Os demais arquivos originais permaneceram byte a byte iguais.
  HEAD e índice permaneceram inalterados. Arquivos novos desta tarefa: gate,
  testes do gate, manifesto, este procedimento e evidências privadas.

Sistema completo disponível em `http://127.0.0.1:8000/`, com banco habitual.
O servidor usa DEBUG apenas no processo local de loopback; `.env` permanece
intacto. Essa configuração foi necessária porque o padrão de produção redireciona
HTTP para HTTPS. Login e três scripts afetados responderam HTTP 200; as duas
rotas de relatório redirecionaram corretamente ao login. Não houve submissão
de formulário no banco habitual. As operações autenticadas e gravações foram
verificadas somente no banco descartável; a validação manual com registros reais
fica para o usuário. O servidor permanece sem autoreload para esta validação.

Evidências locais: `artifacts/consolidacao-base-20261130/` contém
`auditoria-final.log`, `postgresql-tests.log`, `postgresql-validation.json`,
`preparacao-bloqueada.log`, `http-8000.json` e `preservacao-final.json`, além do
backup verificado e da comparação em três vias. Não publicar esses arquivos.

Limites restantes: não se executou a suíte integral dos módulos não modificados;
seus fontes foram preservados por hash. Não se confirmou o estado Live do Render.
A consolidação foi de conteúdo: versionamento e ancestralidade do futuro candidato
dependem de commit autorizado e integração na pasta fixa. O modo de publicação
continuará bloqueado até esse preparo. Os testes registram um UserWarning distinto
sobre `staticfiles/` ainda não gerado; não é um dos dois avisos corrigidos. Os
estáticos locais foram conferidos por HTTP via finders, sem collectstatic nem
alteração da infraestrutura de publicação.

Resultados finais e evidências estão no relatório local em
`artifacts/consolidacao-base-20261130/`. Não publicar esse diretório.
Registros reais são reservados à validação manual do usuário na porta 8000.
Nenhum teste automatizado deve gravá-los. O estado Live do Render e a aprovação
visual/manual continuam pendentes; não confundir consolidação com publicação.

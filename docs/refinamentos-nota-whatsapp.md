# Refinamentos da nota para WhatsApp - 01/12/2026

A tela existente foi compactada, mantendo mensagem opcional, alternativa manual,
imagem, conversa, PDF e retornos. Voltar para Vendas usa o mesmo destino do detalhe.

A escrita e a abertura aprovadas continuam na mesma ordem. O controlador apenas
emite whatsapp-aberto depois de copiar e abrir a conversa, para reaproveitar o
lembrete local e o endpoint de abertura existentes. Abrir ou copiar nunca confirma
o envio. A cor e a animacao douradas originais foram preservadas.

Notas confirmadas oferecem reenvio, inclusive sem alteracoes. O PNG continua vindo
do endpoint atual, requisitado sem cache. Eventos anteriores sao preservados.
Alteracoes posteriores a uma confirmacao continuam usando a evidencia de edicao
ja existente. Nao se infere uma versao antiga quando nao existe evidencia.
Confirmacoes repetidas da mesma preparacao sao protegidas por transacao e bloqueio
da venda; uma nova abertura permite uma nova confirmacao manual auditada.

Validacao: inventario.validar_confiabilidade_postgresql com as suites
estoque.tests_copia_vendas_nota e estoque.tests_localidades_copia_cobranca.
Banco temporario exclusivo, sem migrations; WhatsApp interceptado no navegador.
Evidencias visuais privadas: artifacts/refinamentos-nota-20261201/.
Aprovacao final no WhatsApp real permanece com o usuario. Sem commit ou publicacao.

## Reenvio opcional da mesma nota - 01/12/2026

Melhorias anteriores aprovadas manualmente, inclusive copia integral da nota 1540
com 19 produtos no WhatsApp real. Layout, copia e navegacao preservados.
Nota confirmada sem eventos posteriores de alteracao nao cria lembrete ao
reenviar, nem reaproveita lembrete local antigo. A abertura continua auditada,
sem desmarcar a confirmacao ou exigir outra. Notas ainda nao enviadas e notas
alteradas continuam com o lembrete habitual. Ajuste restrito aos dois templates.
Teste dirigido em navegador: envio pendente, confirmado sem alteracao e alterado,
pelos eventos de copia automatica e pela abertura manual; registros anteriores,
status confirmado e financeiro preservados. Sem commit ou publicacao.

## Correcao visual do reenvio opcional - venda 1561

A regra CSS .edit-review-whatsapp .whatsapp-acao aplica dourado e animacao
independentemente da classe de pendencia. O bloco redundante de nota confirmada
sem alteracoes foi removido; permanece o reenvio discreto no cabecalho e a faixa
verde. CSS, layout de preparacao e copia permanecem intactos.
Inspecao no Chrome da venda real 1561: antes havia dois links, o inferior com
animationName lembrete-whatsapp; depois ha apenas o link do cabecalho com
animationName none e sem gradiente. Captura inspecionada visualmente.
A abertura da nota registra automaticamente Nota visualizada pelo mecanismo
habitual. Nenhuma acao de envio, confirmacao ou edicao foi executada; os registros
anteriores, dados da venda, itens e contas foram preservados. Evidencias privadas
em artifacts/refinamento-visual-1561/. Nao remover eventos de auditoria.

## Destinatario avulso e copia automatica - venda 1564

O modal manual anterior foi preservado. Sem WhatsApp cadastrado, o cartao da
nota permite digitar o destinatario usando a mascara progressiva do cadastro
de clientes. O mesmo montador de URL atende ao campo e ao modal, validando o
numero com DDD. Numero valido prepara o controlador de copia existente;
sem numero permanece Copiar imagem. O PNG e o mecanismo compartilhado nao mudam.
O numero e passado ao registro de abertura como avulso; nunca ao cadastro.
Nao ha persistencia do telefone em storage e o retorno por cache limpa o campo.

Seis testes dirigidos aprovados no PostgreSQL descartavel: copia nativa do PNG,
mascara, numero invalido, abertura manual e isolamento entre vendas do coletivo
1126. Na venda real 1564, a comparacao dos pixels da imagem copiada passou e os
registros de cliente, venda, itens, contas e eventos permaneceram identicos.
POSTs e janelas externas interceptados: nenhuma mensagem, abertura externa ou
gravacao real. Evidencias privadas em artifacts/numero-avulso-1564/.
Sem migrations, commit, push ou deploy.

## Foco depois de copiar sem telefone - 01/12/2026

Depois do sucesso da copia sem destinatario, a nota mostra a instrucao curta
Imagem copiada. Informe o WhatsApp para abrir a conversa. O adaptador da nota
revela o campo, destaca e posiciona o cursor, rolando ate ele quando necessario.
Digitar remove o destaque e reutiliza a mascara e a preparacao ja existentes.
A cobranca mantem sua mensagem e comportamento; o controlador compartilhado
apenas aceita instrucoes opcionais para o retorno de sucesso sem numero.
Seis testes dirigidos aprovados em banco descartavel, incluindo foco real,
estilo computado, campo oculto, copia integral e numero temporario.

## Publicacao do conjunto aprovado - 01/12/2026

O usuario aprovou manualmente todas as melhorias de cobranca e envio de notas e
autorizou commit, push normal e deploy do conjunto completo. Base confirmada no
GitHub e nas duas pastas: 572e6384c1225218fa3ff6d74a5f6361ae1222fa.
Selecao revisada: 16 arquivos, incluindo os dois JavaScripts novos, testes,
documentacao, gate e manifesto. Sem alteracao de migrations, dependencias,
build, start ou configuracao de producao. Evidencias e backups ficam privados.

Configuracao do Render reconfirmada pelo usuario: branch
preparacao/publicacao-marco-zero, Auto-Deploy On Commit, build bash build.sh,
start python -m gunicorn sistema.wsgi:application --bind 0.0.0.0:$PORT e
pre-deploy vazio. O push dispara a publicacao. Confirmacao Live e conferencia
funcional em producao serao feitas pelo usuario no painel do Render.

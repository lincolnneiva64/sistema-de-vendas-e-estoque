# Conferência física — projeção e momento físico

Trabalho local sobre `064cd9e33434c6392e7f993afc72b728179199b7`.
Sem migration, commit, push ou deploy. A preparação não alterou dados operacionais;
a regularização exclusivamente autorizada posteriormente está registrada abaixo.

## Etapa A — procedimento proposto, aguardando autorização

Consulta operacional exclusivamente de leitura em 01/12/2026, em transação
READ ONLY: produto #1125 permanece com **0 DZ**. Última sequência: 42,
movimento #3317. Não foram encontrados movimentos posteriores. A sequência 41
é o movimento #3315, da venda #1573, reduzindo 2,833 para 1,833 DZ.
A sequência 42 é a regularização manual #1039, reduzindo 1,833 para zero.

Procedimento existente recomendado: ajuste compensatório pelo serviço
`estoque.services.estoque_manual.conferir_ou_ajustar_estoque`, com alvo absoluto
**1 DZ**, responsável autenticado, motivo e observação explícitos. Usar o callback
de atribuição `estoque.services.rastreabilidade_manual.registrar`, preservando
também unidade, operador e identificação do novo movimento. Não usar UPDATE
direto, nem editar, excluir ou reaplicar a confirmação original.

Antes de executar, após autorização:

1. Reconfirmar o saldo físico e consultar novamente o produto e a sequência.
2. Na transação, bloquear o produto e conferir que saldo 0 e sequência 42 ainda
   correspondem à evidência revisada. Qualquer movimento novo exige nova análise;
   não aplicar cegamente +1 DZ sobre um saldo diferente.
3. Procurar regularização já registrada para esta ocorrência, evitando reenvio.
4. Registrar alvo 1 DZ: no cenário consultado, 0 + 1 = 1 DZ (12 latas).
5. Vincular motivo/observação à conferência #64, rodada #1815, confirmação #746,
   venda #1573, movimentos #3315/#3317 e aplicação
   `c4d1ea52-d230-4e5e-b6a6-47e89031a5cb`. Conferir o novo movimento e o saldo.

Interpretação gerencial proposta: acrescentar uma anotação auditada, com autoria
e vínculo ao novo movimento, explicando que houve compensação de 1 DZ por
projeção temporal indevida. O valor histórico de -1,833 DZ registrado na aplicação
continua intocado; não deve ser apresentado como perda física comprovada atual.
O valor inclui comparação com saldo documental que ainda não refletia a venda
anterior. Não há evidência para atribuir automaticamente o restante a perda.
A anotação e o ajuste operacional dependem da autorização da etapa A.

## Etapa B — cálculo único

`inventario.marco_fisico.previa` fornece os números ao painel e à avaliação
assinada, reexecutada na aplicação sob os locks existentes:

- Referência projetada = contagem original + efeitos físicos posteriores.
- Ajuste aplicável = referência projetada − saldo documental atual.
- Saldo final previsto = referência projetada.

Painel, detalhes, confirmação tradicional e modal habitual distinguem o ajuste
aplicável da comparação histórica. Sem comprovação, a comparação histórica
permanece informativa e a aplicação é bloqueada. Aplicações antigas não são
recalculadas nem substituídas. O token existente incorpora cadeia, documentos,
sequência, saldos e decisões temporais; a revalidação recusa prévia desatualizada.

## Etapa C — evidência temporal sem alterar o documental

`inventario.temporalidade` detecta data comercial anterior ao dia da contagem,
ações ambíguas de ajuste/edição/cancelamento/sincronização e origens de correção
de compra, estorno e sincronização tardia. A cadeia documental continua exigida
integralmente antes de aceitar qualquer decisão temporal.

Para venda/compra retroativa corroborada, o gestor responde à pergunta sobre o
momento físico. Os três rádios começam vazios; a justificativa é obrigatória.
Anterior mantém o efeito documental e usa efeito físico zero; posterior usa o
delta comprovado; incerto solicita uma nova rodada pelo serviço existente e
bloqueia a referência anterior até uma nova contagem. A decisão não aplica estoque.

O evento `momento_fisico_decidido` acrescenta ao diário existente responsável,
data/hora, movimento, decisão, justificativa, evidência e eventual nova rodada.
Uma revisão acrescenta outro evento; não sobrescreve o testemunho anterior.
A evidência vincula versão/corte da contagem, movimento, saldos e data comercial.
Mudanças relevantes invalidam a decisão ou a prévia assinada. Sem nova tabela.

Edições/cancelamentos sem prova de quantidade/unidade continuam bloqueados e
exigem saneamento documental ou nova contagem: a resposta temporal não os libera.
Devoluções atribuídas e contemporâneas preservam a validação existente; vínculo
retroativo exige decisão temporal. Sincronização sem unidade/efeito comprovável
permanece bloqueada. Atribuição de venda/compra é carregada em lote, inclusive
consumo próprio e retornos vinculados; consumo próprio também movimenta estoque.
Datas comerciais não guardam hora física: uma data do mesmo dia, isoladamente,
não permite inferir lançamento retroativo. Dúvidas podem usar a sinalização ou
nova contagem já existentes. Não há determinação automática de anterioridade.

Arquivos principais: `inventario/temporalidade.py`, `marco_fisico.py`,
`ajustes.py`, `ajustes_views.py`, `contexto_ajustes.py`, `painel.py`, `views.py`,
templates de painel/prévia/decisão e CSS restrito ao formulário temporal.

## Validação e preservação

Runner `venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql`:
PostgreSQL descartável com validação de host, porta, usuário, banco e diretório;
sem migrations. Dados fictícios, incluindo reprodução de 2,833 DZ documentais,
1 DZ / 12 latas contadas e venda retroativa de 1 DZ.

Suítes direcionadas: `inventario.tests_temporalidade`,
`inventario.tests_marco_fisico`, `inventario.tests_matematica_tabela`.
Rodada final: **41 testes aprovados em 21,497 s**, cluster descartável
`inventario-confiabilidade-pg-mw2f5up6`, encerrado pelo runner. `git diff --check`
e parsing AST aprovados. Textos dos templates conferidos em UTF-8.
Cobrem anterior/posterior/incerto, compra retroativa, atribuição, edição e
cancelamento bloqueados, ajuste manual, sincronização, lote misto, reenvio,
concorrência, prévia antiga, nova contagem, permissões, CSRF e leitura histórica.
Navegador no sistema Django completo com banco fictício: decisão, nova prévia e
aplicação; 1366, 390 e 320 px. Capturas: `diagnostics/temporalidade/`.

Os 16 arquivos preexistentes do trabalho comercial foram comparados por SHA-256:
nenhuma alteração. A porta habitual 8000 responde e encaminha ao login existente.

### Pendências anteriores identificadas na suíte ampliada

A rodada de 99 testes terminou com 86 aprovados e 13 falhas. As mesmas 13 foram
reproduzidas no SHA publicado, exportado para pasta temporária, com outro banco
descartável. Não são um gate aprovado; deverão ser tratadas antes da publicação.
Não foram alteradas regras fora desta correção para contornar os testes.

- PreparacaoTests: cadastro modificado (bloqueio esperado ausente).
- AjustesModalHTTPTests: texto do acesso histórico; quantidade de consultas 2/30.
- PrecisaoModalTests: seleção antiga de oito itens, igualdade preliminar e texto
  da prévia (três testes).
- ConciliacaoDocumentalTests: antiga expectativa de não criar marco sem diferença.
- DetalheLeveTests: bloqueio local, rótulo do saldo aplicado e número de consultas
  da projeção (três testes).
- ConfirmacaoUnicaTests: seleção sem diferença (agora também confirma referência).
- AjustesModalBrowserTests: duas expectativas antigas do texto de sucesso.

Logs privados mantidos nos diretórios temporários dos runners. Não publicar
bancos, logs, capturas, credenciais ou cópias temporárias junto do código.

## Etapa A — execução expressamente autorizada

Executada em **01/12/2026 às 10:41:27, UTC−03:00**, pelo mecanismo existente
`conferir_ou_ajustar_estoque`, com atribuição pelo callback `registrar`.
Responsável administrativo: **lincoln, ID 2**; execução assistida pelo Codex e
autorização do proprietário explicitadas na observação, sem atribuir uma ação
manual à operadora da confirmação original.

Sob a mesma transação e bloqueio do produto, foram confirmados saldo zero,
último movimento #3317/seq.42, unidade DZ e fator 12, ausência de registro manual
posterior ao #1039 e ausência da chave de regularização. O observador de estoque
foi verificado. Somente após essas condições foi chamado o serviço de ajuste.

| Evidência | Resultado confirmado |
| --- | --- |
| Saldo anterior | 0,000 DZ |
| Compensação | +1,000 DZ |
| Saldo final | 1,000 DZ — 12 latas |
| Movimento observado | #3330, sequência 43, origem ajuste_manual |
| Movimento manual | #1040 |
| Atribuição imutável | #160, unidade DZ |
| Evento da conferência | #2126, ação compensacao_temporal |
| Chave da ocorrência | REG-TEMP-1125-746-3317 |

A observação do movimento manual e o evento #2126 vinculam conferência #64,
rodada #1815, confirmação #746, venda #1573, movimentos #3315/#3317 e aplicação
original `c4d1ea52-d230-4e5e-b6a6-47e89031a5cb`. A classificação registrada é
`compensacao_documental_por_erro_temporal`, com `entrada_fisica=false` e
`sobra_de_estoque=false`.

Uma consulta independente, READ ONLY, após o commit da transação confirmou saldo
1 DZ, os quatro novos registros acima e **um único evento para a chave**.
Nenhum teste foi executado no banco operacional.

Venda #1573, rodada #1815, confirmação #746, movimentos #3315/#3317, aplicação
original e movimento manual #1039 foram comparados integralmente antes/depois,
sem alteração. SHA-256 do conjunto serializado dos originais:
`111b13f453648afcc269abbdad4637b0a94c771d4c1e8fd25bcc0656506428ac`.

Tratamento gerencial: a diferença histórica de -1,833 DZ permanece registrada.
A anotação explica que a projeção descontou novamente 1 DZ cuja saída física
precedeu a contagem. A compensação não é compra, entrada física, sobra ou receita.
Não se classificou o restante da divergência como perda ou sobra e não se
recalcularam indicadores históricos. Trata-se de anotação auditada, não de nova
regra de relatórios ou substituição das evidências antigas.

Os mesmos 16 hashes comerciais foram reconferidos após a execução: idênticos.
Nenhuma outra correção de código foi iniciada neste atendimento.

## Treze falhas preexistentes — causa observada e risco

Todas foram reproduzidas na base publicada `064cd9e`. A causa abaixo distingue
a expectativa que falhou de um defeito operacional comprovado. Os demais asserts
de cada teste não são considerados aprovados se o teste parou antes deles.

| Teste (módulo / classe / método) | Causa observada | Possível risco operacional |
| --- | --- | --- |
| tests_ajustes / PreparacaoTests / test_cadastro_modificado_bloqueia_sem_converter | O teste exige bloqueio inclusive para mudança de nome; cadastro_compativel ignora deliberadamente nome/código/categoria, mantendo comparação dos campos físicos. | Baixo para alteração descritiva; a falha isolada não comprova liberação de unidade incompatível. |
| tests_ajustes_modal / AjustesModalHTTPTests / test_finalizada_autorizacao_historica_no_clique_e_bloqueio_sem_token | Texto esperado “Revisar ajustes de estoque” não encontrado na interface atual. | Divergência de interface/teste; a interrupção no assert textual não comprova falha de permissão. |
| tests_ajustes_modal / AjustesModalHTTPTests / test_status_sem_n_mais_um_2_vs_30 | 50 consultas onde o limite era 24; a consulta de proposta aplicada em avaliar continua executada por produto. | Lentidão crescente em conferências maiores; não demonstra escrita ou saldo incorreto. |
| tests_ajustes_modal / PrecisaoModalTests / test_previa_antiga_com_oito_recusada_integralmente_no_servidor | O mock de ajustes.exigir_precisao_ajuste já não desativa a segunda validação em marco_fisico; a fixture gera 7 candidatos, não 8. | O teste não chega ao cenário de token antigo pretendido; lacuna dessa fixture, não evidência de aplicação indevida. |
| tests_ajustes_modal / PrecisaoModalTests / test_projecao_preliminar_tambem_separa_precisao_sem_bloquear_igualdade | Espera “Sem diferença”; a projeção leve usa “Requer prévia”, pois igualdade não substitui validação. | Clareza e alinhamento do teste; não demonstra movimentação indevida. |
| tests_ajustes_modal / PrecisaoModalTests / test_sete_aptos_um_continuo_pendente_confirmacao_e_reenvio_sem_perdas | Quantidade inicial de aptos passa, mas o texto antigo “7 produtos que serão atualizados” não corresponde ao texto atual de referências físicas. | As etapas posteriores desse teste ficam sem execução por causa do texto; não atribuir isso a falha de estoque. |
| tests_conciliacao_documental / ConciliacaoDocumentalTests / test_sem_diferenca_nao_cria_proposta | Espera “Sem ajuste” e ausência de token; o sistema permite confirmar referência física de diferença zero. | Expectativa anterior à regra de marco sem movimento; risco de invalidar cobertura se apenas se ignorar o teste. |
| tests_desempenho_detalhe / DetalheLeveTests / test_bloqueio_local_sem_confirmacao_original_nao_oferece_atualizacao | O produto está bloqueado, mas o botão geral de revisão continua visível. | Possível confusão de interface; visibilidade do botão não equivale a autorização para aplicar o produto bloqueado. |
| tests_desempenho_detalhe / DetalheLeveTests / test_finalizada_com_aplicado_bloqueado_e_pendente_preserva_saldos | Os asserts de estados/saldo passam antes de falhar na frase exata “Saldo registrado: 8 CX”, alterada na apresentação. | Legibilidade e manutenção de testes; não demonstra alteração do saldo aplicado. |
| tests_desempenho_detalhe / DetalheLeveTests / test_projecao_duas_consultas_sem_json_de_evidencia | Executa 3 consultas, não 2, após a inclusão da busca de marcos aplicados. Essa busca carrega propostas completas. | Custo adicional de consulta/JSON histórico; o assert posterior de ausência de JSON não foi alcançado. |
| tests_confirmacao_unica / ConfirmacaoUnicaTests / test_sem_diferenca_e_bloqueados_fora_do_lote | Espera excluir a referência com diferença zero; a regra atual inclui essa confirmação no lote. | O teste precisa refletir marco sem movimento, preservando a exigência de não alterar quantidade. |
| tests_ajustes_modal / AjustesModalBrowserTests / test_desktop_mobile_previa_somente_diferencas_bloqueado_sucesso_e_f5 | Espera “1 produto”; a confirmação mostra “1 referência(s) física(s) confirmada(s) nesta operação”. | Falha textual bloqueia os passos seguintes do teste de navegador. |
| tests_ajustes_modal / AjustesModalBrowserTests / test_finalizada_duplo_clique_resposta_perdida_confirma_por_recibo | A mesma expectativa textual antiga “1 produto” falha no comprovante. | Esse teste para antes das verificações seguintes; a falha textual não prova duplicação. |

Não foram iniciadas correções dessas pendências nem alteradas expectativas para
silenciar falhas. A publicação continua dependendo de autorização e de gate próprio.

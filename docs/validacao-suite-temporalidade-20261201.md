# Validação da suíte ampliada de temporalidade — 01/12/2026

Escopo autorizado: investigar as 13 falhas preexistentes, atualizar somente testes
desatualizados e medir consultas. Nenhuma regra funcional ou serviço de aplicação
foi modificado nesta etapa. Nenhum dado operacional foi acessado ou alterado;
nenhuma nova ação no produto #1125. Sem migrations, commit, push ou deploy.

## Classificação das 13 falhas

Os identificadores abaixo referem-se aos métodos originais; os nomes de alguns
foram atualizados para expressar a regra efetivamente testada.

| Classe / método original | Categoria | Tratamento e validações preservadas |
| --- | --- | --- |
| PreparacaoTests.test_cadastro_modificado_bloqueia_sem_converter | Regra funcional aprovada | Mantidos bloqueios para fator/unidade; teste separado garante que mudar apenas nome conserva quantidade e projeção. |
| AjustesModalHTTPTests.test_finalizada_autorizacao_historica_no_clique_e_bloqueio_sem_token | Texto desatualizado | Verifica o botão existente; executa recusa sem autorização histórica (403), confirmação válida e preservação da conferência. |
| AjustesModalHTTPTests.test_status_sem_n_mais_um_2_vs_30 | Desempenho real | Limite original mantido; diagnóstico identifica consulta por item em ajustes.avaliar. Continua falhando. |
| PrecisaoModalTests.test_previa_antiga_com_oito_recusada_integralmente_no_servidor | Fixture não alcançava cenário | Removido mock incompleto de precisão. A seleção assinada simula sete aptos mais rodada inelegível, com assinatura obsoleta; POST precisa rejeitar especificamente pela precisão de 148 KG e preservar todos os saldos, sem aplicação/manual. |
| PrecisaoModalTests.test_projecao_preliminar_tambem_separa_precisao_sem_bloquear_igualdade | Regra funcional aprovada | Igualdade ainda requer prévia; os sete marcos elegíveis incluem diferença zero. Produto de precisão insuficiente continua bloqueado. |
| PrecisaoModalTests.test_sete_aptos_um_continuo_pendente_confirmacao_e_reenvio_sem_perdas | Texto desatualizado | Atualizados títulos da prévia; execução alcança token, recusa sem confirmação, aplicação, reenvio sem duplicação, produto bloqueado e contagens originais preservadas. |
| ConciliacaoDocumentalTests.test_sem_diferenca_nao_cria_proposta | Regra funcional aprovada | Prepara marco de diferença zero, mas a consulta não grava proposta/aplicação. Confirmação sem movimento é exercitada no lote e na suíte de marco físico. |
| DetalheLeveTests.test_bloqueio_local_sem_confirmacao_original_nao_oferece_atualizacao | Regra funcional aprovada | Botão geral de revisão pode existir. Testa que não há produto elegível, formulário de aplicação ou liberação via token antigo; POST retorna 400 sem mudar estoque. |
| DetalheLeveTests.test_finalizada_com_aplicado_bloqueado_e_pendente_preserva_saldos | Texto desatualizado | Atualizada frase do saldo; mantém verificações de aplicado/bloqueado/pendente, saldo histórico e aplicação única. |
| DetalheLeveTests.test_projecao_duas_consultas_sem_json_de_evidencia | Desempenho / carga real de evidências | Conservado limite de duas consultas. Subtestes independentes agora executam tanto o limite quanto a proibição de JSON histórico; ambos falham. Leitura somente SELECT e ausência de autorização também são verificadas. |
| ConfirmacaoUnicaTests.test_sem_diferenca_e_bloqueados_fora_do_lote | Regra funcional aprovada | Lote contém ajuste e marco zero; inclui também produto bloqueado para comprovar exclusão. Reenvia o mesmo token e verifica dois marcos, um ajuste, um recibo zero e nenhuma alteração do bloqueado. |
| AjustesModalBrowserTests.test_desktop_mobile_previa_somente_diferencas_bloqueado_sucesso_e_f5 | Texto desatualizado | Texto atual do recibo e pendências; executa F5, verifica ausência de reaplicação e preservação do produto bloqueado em desktop/mobile. |
| AjustesModalBrowserTests.test_finalizada_duplo_clique_resposta_perdida_confirma_por_recibo | Texto desatualizado | Executa perda efetiva da resposta e duplo clique: um POST, uma aplicação, um movimento manual, um observador e um evento de confirmação; saldo correto, conferência finalizada e navegação sem sucesso residual. |

Total: **5 textuais, 5 incompatíveis com regras aprovadas, 1 fixture inadequada,
2 testes de desempenho pendentes**. Não se classificou falha de permissão ou
duplicação apenas porque um assert textual impedia os próximos passos.

O teste de resposta perdida foi adicionalmente instrumentado para provar que a
simulação ocorreu e que o recibo foi consultado. Como o fluxo real recarrega a
página, flags guardadas em `window` são descartadas. O testemunho do teste usa
`sessionStorage` (sem alterar o aplicativo) e confirma perda da resposta, uma
consulta do recibo antes do reload e um único POST. Os três testes de navegador
passaram com esses asserts: **3 testes em 13,944 s**, cluster descartável
`inventario-confiabilidade-pg-zl9pt4dy`, encerrado. Uma rodada intermediária detectou
apenas essa limitação do marcador volátil da própria fixture; ela foi corrigida.

Arquivos de testes alterados nesta etapa: `inventario/tests_ajustes.py`,
`tests_ajustes_modal.py`, `tests_conciliacao_documental.py`,
`tests_confirmacao_unica.py` e `tests_desempenho_detalhe.py`.
Novo diagnóstico: `inventario/tests_auditoria_consultas.py`.

## Medição das consultas

Dados inteiramente fictícios; PostgreSQL descartável. Instrumentação de SQL com
origem da chamada, sem registrar valores de parâmetros. Evidência privada em
`diagnostics/auditoria-suite-consultas/consultas.json`.

| Cenário | Consultas | Origem |
| --- | ---: | --- |
| Status do modal, 2 produtos | 22 | 20 consultas fixas + 2 verificações de proposta aplicada |
| Status do modal, 30 produtos | 50 | As mesmas 20 fixas + 30 verificações por item |
| Projeção, 2 produtos, sem aplicações | 3 | Aplicações antigas, propostas aplicadas completas e confirmações originais |
| Projeção, 30 produtos, sem aplicações | 3 | As mesmas buscas em lote; não cresce por produto |
| Projeção, 30 produtos, dois aplicados | 5 | As três anteriores + duas buscas em lote do serviço de recibos |

O crescimento exato de **28 consultas** está no `exists()` de proposta aplicada
em `inventario/ajustes.py:61`, executado em `avaliar` mesmo com `_lote` disponível.
A busca em lote atual de propostas não basta sozinha para substituí-lo: o teste
de aplicado considera o item inteiro, inclusive rodadas anteriores. Uma mudança
deve preservar esse alcance.

Na projeção, `ajustes.py:403` lê aplicações resumidas; `:409` lê propostas completas,
incluindo `evidencia`; `:416` lê confirmações. Havendo aplicações, `recibos` faz
mais duas buscas (aplicações e eventos de marco zero), também com evidências.
Parte dessa informação sustenta validação de assinatura, vínculo e aritmética:
remover JSON ou validações indiscriminadamente reduziria segurança.

Não foi encontrado N+1 dentro dessa projeção no cenário medido: **3 → 3** sem
aplicações. O problema ali é duplicação/carga de dados, além da meta original.
Não foram aumentados limites, usados skips/expectedFailure ou ignoradas falhas.

## Proposta de otimização — não implementada

1. **Verificação de aplicado por item:** carregar uma vez os IDs de itens com
   qualquer proposta aplicada, abrangendo todas as suas rodadas. Reutilizar esse
   conjunto em `_lote` e manter o fallback individual fora de lote. A consulta
   deve permanecer na transação protegida durante confirmação e aplicação;
   não usar cache global. Meta: custo constante em 2/30 produtos e satisfação
   do limite existente, com recibos e bloqueio de reaplicação preservados.
2. **Projeção de leitura:** reaproveitar os recibos e estados já carregados e
   validados por `linhas_revisao`/`referencias_estoque`, evitando buscar novamente
   os mesmos JSONs e relações. Conservar explicitamente estados de proposta
   aplicada sem recibo compatível, referências de outras rodadas e marcos zero.
   Avaliar a eliminação das consultas redundantes para atingir a meta original
   de duas consultas na projeção isolada, sem transferir N+1 para a montagem das
   linhas e sem perder a validação de integridade feita anteriormente no pedido.
3. Medir o pedido completo e a projeção com os mesmos dados antes/depois,
   incluindo casos sem aplicações, com ajuste, marco zero, histórico incompleto
   e outras rodadas. Reexecutar concorrência, reenvio, lote misto, tokens antigos
   e permissão. Nenhuma migration é proposta para essas mudanças pontuais.

Essa proposta depende de autorização. Não houve reformulação de desempenho.

## Execução e limitações

Runner: `venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql`.
Ele valida host, porta, usuário, banco e diretório, cria banco descartável sem
migrations e encerra o cluster ao terminar. Nenhuma conexão ao banco operacional
foi feita nesta etapa.

A primeira rodada de revisão executou **128 testes em 89,297 s**, com **126
aprovados e 2 métodos reprovados de desempenho**. O unittest conta **3 falhas**:
uma do N+1 e dois subtestes da projeção (quantidade e JSON). Nenhum teste foi
ignorado. Diagnóstico separado: um teste aprovado, com medições acima.

Os asserts de segurança posteriores aos antigos bloqueios textuais foram
executados. A suíte continua reprovada por desempenho; não constitui gate
pré-publicação aprovado nem autorização para commit/push/deploy.

**Rodada consolidada final:** 129 testes em **87,024 s**, **127 aprovados e os
mesmos 2 métodos reprovados de desempenho**, totalizando 3 falhas de assert.
Sem erros de execução e sem testes ignorados. Cluster
`inventario-confiabilidade-pg-ns_bc5wo`, encerrado; log e `validation.json` privados
no diretório temporário correspondente. O HTTP 500 registrado durante a suíte
é provocado intencionalmente pelo teste de rollback; esse teste passou.

Comando final (todos os rótulos passados ao runner acima):
`inventario.tests_temporalidade inventario.tests_marco_fisico
inventario.tests_matematica_tabela inventario.tests_ajustes
inventario.tests_confirmacao_unica inventario.tests_ajustes_modal
inventario.tests_desempenho_detalhe inventario.tests_auditoria_consultas`.

Os 16 arquivos comerciais foram novamente comparados com os SHA-256 preservados:
nenhuma divergência. Evidência privada: `hashes-comerciais.json`, no mesmo diretório
de diagnóstico. Não incluir artefatos, bancos, logs ou capturas na publicação.

# Princípios permanentes do sistema de vendas e estoque

Aplicam-se a todo o repositório. Antes de alterar uma área, consulte sua documentação e preserve as regras de negócio e os cuidados existentes. Planos e comandos documentados não constituem autorização para executá-los.

Este arquivo é a fonte única das regras permanentes compartilhadas pelo Codex e pelo Copilot. A entrada `.github/copilot-instructions.md` apenas encaminha para estas instruções; não manter cópias da política nem criar outro agente para aplicá-la.

1. **Desempenho desde a concepção.** Trate abertura, pesquisa, navegação e gravação rápidas como requisitos. Evite consultas desnecessárias, carregamentos excessivos e processamento redundante. Investigue gargalos com evidências; quando necessário, meça antes e depois no mesmo cenário.

   No PostgreSQL Neon, considere o custo de cada ida ao banco: evite N+1, consultas repetidas, releituras e acessos sequenciais dispensáveis. Prefira consultas e atualizações agrupadas e reutilize dados já carregados quando sua validade e os bloqueios necessários estiverem garantidos. Considere o crescimento de produtos, clientes, compras, vendas e movimentações financeiras; evite soluções cujo custo ou volume inicial de dados cresça desnecessariamente com todo o histórico. Priorize liberar rapidamente a tela para operar, carregando informações secundárias posteriormente quando isso não comprometer o fluxo, as permissões ou a consistência. Não utilizar cache que apresente preços, estoques ou saldos desatualizados.

2. **Intuitividade.** Projete para funcionários sem familiaridade técnica. Prefira interfaces compreensíveis sem explicações e linguagem simples, familiar ao trabalho do depósito.

3. **Menos etapas e digitação.** Reutilize dados que o sistema já possui e automatize operações previsíveis, respeitando escolhas explícitas do usuário. Elimine confirmações repetidas e escolhas técnicas desnecessárias.

**4. Ergonomia operacional.** Não presumir que os hábitos do programador são os hábitos do usuário. Priorizar o fluxo real de trabalho, inclusive a posição das mãos, a sequência de digitação, o número de movimentos e as interrupções desnecessárias. Considerar teclado, teclado numérico, Enter, Tab, mouse e toque. Verificar foco e ordem de navegação. Preservar os padrões existentes quando forem úteis, mas permitir alternativas mais naturais.

   Nas gravações, apresentar imediatamente um estado de processamento visível (por exemplo, “Salvando alterações...”, com indicador animado), impedir envios duplicados e mantê-lo até a resposta efetiva do servidor. Confirmar sucesso somente após essa resposta, sincronizando contadores e pendências com o estado persistido. Em caso de erro ou resposta não confirmada, explicar o problema, preservar os dados digitados/marcações e permitir nova tentativa. Desabilitar a ação quando não houver alterações pendentes. Aplicar esse padrão gradualmente nas telas autorizadas, sem reformular outros módulos automaticamente.

5. **Segurança sem burocracia.** Preserve integridade transacional, auditoria, validações, autenticação, permissões, CSRF e proteção contra duplicidade, inclusive em reenvios e sincronização offline. Implemente as garantias nos bastidores e exponha apenas decisões necessárias. Não remova bloqueios ou dados para contornar falhas.

   Ganhos de velocidade nunca justificam eliminar ou enfraquecer proteções, validações, bloqueios de concorrência, transações, auditoria ou mecanismos contra duplicidade. As otimizações devem preservar as regras comerciais, financeiras e de estoque, incluindo o mecanismo de estoque físico indivisível.

6. **Simplicidade primeiro.** Escolha a solução mais simples que resolva corretamente o problema. Não acrescente recursos, opções ou fluxos para hipóteses remotas sem necessidade demonstrada. Evolua gradualmente com base no uso real.

   Equilibre desempenho, segurança, escalabilidade e manutenção. Evite otimizações prematuras, novas estruturas sem necessidade comprovada e investigações intermináveis. Com a causa comprovada, avance na solução autorizada e limite novas medições ao necessário para verificar o resultado e os riscos restantes.

7. **Evitar retrabalho.** Entenda o fluxo completo antes de modificar código. Preserve funcionalidades e layouts aprovados, respeite particularidades de desktop e mobile e reutilize componentes e serviços quando apropriado. Limite as alterações ao escopo solicitado.

   Preserve também os ganhos de desempenho já conquistados. Verifique se novos componentes, consultas ou funcionalidades tornam mais lentas a abertura, a navegação ou a gravação das operações existentes.

8. **Testar a experiência.** Faça verificações proporcionais à mudança para comprovar correção e ausência de regressões. Avalie cliques, digitação, tempo de resposta e clareza em cenários reais de atendimento e depósito, nos dispositivos afetados. Para testes técnicos automatizados, use ambiente e banco descartáveis e isolados. Confirme a configuração antes da execução e preserve bancos operacionais e manuais. Informe o que foi verificado e eventuais limitações.

   **Conferência visual e operacional pelo usuário.** Disponibilize as melhorias no sistema local habitual em http://127.0.0.1:8000, com as credenciais do próprio usuário, os cadastros existentes e o acesso normal ao sistema completo. Não substitua essa conferência por ambientes temporários, portas alternativas, outras contas ou cadastros fictícios. Se houver uma migration pendente ou outra dependência que impeça a validação habitual, apresente previamente o procedimento seguro, os impactos, os riscos, o backup e a recuperação previstos. Aguarde autorização expressa antes de aplicar migrations no Neon. A conferência local não autoriza gravações de teste no banco operacional.

   Em alterações relevantes para desempenho, compare tempos e quantidade de comandos SQL antes e depois, com a mesma metodologia, cenários e volumes representativos. Separe o processamento da operação do carregamento da página seguinte e identifique claramente medições operacionais reais, testes locais/descartáveis e estimativas. Não reexecute operações reais para medir gravações; aproveite evidências anteriores que continuem válidas e registros de desempenho sem informações sensíveis.

   Funcionar e passar nos testes são condições necessárias, mas não suficientes para concluir: a entrega deve também apresentar desempenho adequado ao atendimento e ao crescimento previsto, segurança, consistência e facilidade de uso. Relate limitações ou regressões relevantes, sem apresentar estimativas como ganhos comprovados.

9. **Controle das alterações.** Ideias em discussão não autorizam implementação. Não acesse nem modifique dados de produção sem autorização. Não faça commit, push, migrations ou deploy sem autorização explícita. Antes do push autorizado, use a referência aprovada do Render em `docs/git-publicacao.md`. Solicite conferência manual de Settings somente em caso de alteração de configuração, divergência de branch, falha de deploy ou mudança no procedimento de build. Revise o estado local e preserve alterações preexistentes, arquivos não rastreados, segredos e backups; não use reset, clean ou stash para limpar o trabalho. Em integrações, combine os trechos necessários sem substituir arquivos inteiros por `ours`/`theirs`; siga os planos de revisão e integração aplicáveis. Não inclua bancos, credenciais, logs ou artefatos locais em publicações.

**10. Priorizar urgências e eliminar pendências na estabilidade.** Problemas que interrompem ou prejudicam operações essenciais têm prioridade. Durante sua resolução, pendências não urgentes podem ser adiadas e devem ser registradas. Assim que a operação estiver estabilizada, antes de iniciar melhorias de menor prioridade, revisar e resolver as pendências acumuladas, priorizando as que comprometem a manutenção, a confiabilidade e as futuras atualizações. Não deixar problemas conhecidos indefinidamente para depois.

**11. Reutilizar antes de criar.** Antes de implementar uma nova tela, editor, procedimento ou componente, identificar as funcionalidades existentes que já atendem à necessidade. Preferir reutilizá-las ou adaptá-las, preservando os fluxos conhecidos pelos funcionários. Criar uma interface nova somente quando houver necessidade comprovada que não possa ser atendida adequadamente pela existente.

## Proteções permanentes do Modo Rua e das gravações

Em toda alteração, avaliar o impacto direto e indireto no Modo Rua, inclusive
em views, serviços, templates, componentes compartilhados, JavaScript, CSS,
URLs, rotas, models, migrations, permissões, autenticação e consultas SQL.
Rastrear dependências de vendas, pedidos, entregas, compras e listas por
fornecedor, estoque, produtos, recebimentos, financeiro, checklists, locações,
painel central, indicadores de pendências e demais fontes usadas pelo Modo Rua.
Preservar carga completa e incremental, integridade, renderização sem SQL
implícito, navegação sem rede, isolamento, compatibilidade de bases anteriores,
rascunhos, pendências, descarga idempotente e vendas exclusivamente online.

Gravações comerciais devem preservar a tentativa original até decisão segura.
Recuperar automaticamente o resultado quando houver comunicação, conferir
identidade e conteúdo e proteger todos os efeitos com idempotência transacional.
Ausência em uma consulta ou timeout não prova que a gravação falhou. Respeitar
decisões do funcionário, impedir repetições tardias e só confirmar encerramento
após decisão do servidor. Preservar o próximo atendimento diante de respostas
atrasadas. Aplicar a outros módulos somente mediante autorização específica.

No desenvolvimento, usar a bateria essencial e testes pertinentes à mudança.
Antes de qualquer publicação, executar pelo gate a bateria completa descrita
em docs/git-publicacao.md. Falhas, omissões, testes pulados e dependências
indisponíveis bloqueiam a publicação. Nunca reduzir o inventário para obter
aprovação. Todo relatório de publicação deve conter as seções **INTEGRIDADE
DO MODO RUA** e **INTEGRIDADE DA RECUPERAÇÃO DAS VENDAS**, cada uma com testes
executados, resultados, limitações, compatibilidade e riscos identificados.

**Modo Rua.** Preservar a experiência operacional aprovada no sistema online, incluindo organização, controles, atalhos e fluxo de trabalho. Reutilizar componentes, estilos e estruturas existentes sempre que possível. Não redesenhar nem substituir uma interface aprovada ao adaptar funcionalidades para uso offline sem autorização expressa. Manter bloqueadas as ações que exigem o servidor.

## Verificação obrigatória antes de preparar uma publicação

Preservar os onze princípios acima. Manter o ciclo de desenvolvimento e testes locais, validação e aprovação do usuário, revisão e gate, commit e push autorizados e confirmação de que o mesmo SHA está Live no Render, conforme o procedimento existente. Respeitar autorizações e delegações já concedidas; quando o usuário assumir a confirmação Live, registrar essa confirmação como pendente até recebê-la. Seguir `docs/git-publicacao.md` e
`docs/consolidacao-base-local.md`. Antes de transportar alterações, executar
`venv\Scripts\python.exe -B tools/publicacao_integridade.py --auditar` na pasta
principal. Esse diagnóstico usa banco descartável e não aprova publicação.
Na pasta fixa de publicação, executar o mesmo script sem `--auditar` sobre o
candidato revisado e versionado, somente após autorização de commit. Qualquer
falha bloqueia o procedimento; nunca contorná-la com limpeza ou troca integral
de arquivos. O script não faz add, commit, migration, push ou deploy.

O manifesto `docs/publicacao-integridade.manifest` registra a base publicada e
os hashes normalizados das diferenças revisadas. Não regenerá-lo automaticamente
para silenciar falhas. Atualizar somente após revisar os trechos e dependências,
integrar a nova ponta publicada e executar os testes. Não considerar um teste da
pasta principal como aprovação do SHA da publicação. Rede indisponível, fonte
necessário não rastreado, exclusão, alteração sem revisão, dependência ausente ou
regressão impedem aprovação. Preservar evidências e backups privados fora do commit.

## Carregamento das instruções nos clientes

O Codex utiliza o `AGENTS.md` da raiz deste repositório como instrução de projeto. O Copilot deve ler o mesmo arquivo pela entrada `.github/copilot-instructions.md`, além do suporte a `AGENTS.md` disponível em seu cliente. Trabalhar com a raiz correta do repositório aberta, para que os caminhos relativos e a descoberta das instruções funcionem.

Ao configurar outro ambiente ou trocar de cliente, conferir nos recursos de contexto/referências de instruções se os arquivos foram incluídos. Se o carregamento estiver desativado ou não for suportado, informar a limitação e fornecer o arquivo ao contexto, sem criar outra cópia da política. Os arquivos orientam os agentes; a comprovação de qualidade e a autorização de publicação continuam dependendo das validações e do procedimento acima.

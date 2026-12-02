# Estoque físico indivisível — proposta de ativação

Implementação local de 02/12/2026. Não autoriza migration, ativação cadastral,
ajustes reais, commit, push ou deploy. Desenvolvimento e ensaios em PostgreSQL
descartável, com identidade verificada pelo runner existente.

## Regra e escopo

Pacotes fechados de 1 KG podem ter saldo físico inteiro separado da projeção
comercial em FD. Não se presume que todo KG seja discreto, não se infere pelo
nome e não se usa o saldo decimal antigo para preencher o saldo físico.

`EstoqueFisicoIndivisivel` guarda produto, unidade física KG, fator inteiro
congelado, autorização, justificativa, versão e saldo físico. O saldo começa
desconhecido. `EventoEstoqueFisico` registra autorização e cada transição, operandos,
referência, saldos físicos e comerciais e sequência do observador existente.

O fator continua sendo o cadastrado: para os açúcares, 1 FD = 30 KG. As unidades
comerciais, os preços e os documentos históricos não são reescritos. O saldo
operacional continua com três casas. Exemplo: 44 pacotes -> 1,467 FD; após vender
um pacote, 43 pacotes -> 1,433 FD. A baixa operacional é 0,034 FD, enquanto o
efeito físico é exatamente um pacote. O resíduo não é falta ou sobra física.

Cada escrita usa a transação e o lock do produto, recalcula o saldo resultante,
registra o evento e valida o observador. Três gatilhos adicionais protegem a
imutabilidade dos eventos, o saldo físico e as escritas/alterações estruturais do
produto ativado. Os gatilhos antigos não são substituídos nem desabilitados.

Foram integrados os lançamentos normais de vendas, devoluções, vendas originadas
de pedidos, entradas, correções e estornos de compras, ajustes manuais e a prévia/
aplicação das conferências. Escritas que não apresentem quantidade física segura
são recusadas, inclusive por SQL direto. Peso variável permanece no fluxo anterior.

A conferência reutiliza as contagens originais, conversor e mecanismo de resíduos.
O saldo final parte da contagem física e dos efeitos posteriores comprovados.
Decisões temporais anteriores/posteriores continuam obrigatórias onde já eram.
Movimentos antigos fracionários ou sem evidência não são arredondados para pacotes.
O histórico distingue efeito físico exato da variação decimal projetada.

## Migration preparada e impacto

`estoque.0139_estoque_fisico_indivisivel` cria duas tabelas e três gatilhos, sem
data migration, mudança na precisão de `Produto.quantidade`, recadastro de produtos
ou alteração das contagens. Não há produto automaticamente ativado.

As operações da migration foram ensaiadas somente no banco descartável. A reversão
é recusada enquanto houver características físicas registradas: apagar as tabelas
não é um procedimento aceitável de retorno após a ativação.

A chave nova `ESTOQUE_FISICO_INDIVISIVEL_HABILITADO` permanece desabilitada por
padrão. É independente de `INVENTARIO_AJUSTES_HABILITADOS`, que continua habilitada
no `.env` local. Com a chave nova desligada, os serviços não consultam as tabelas
novas; o código pode permanecer no local antes da migration do banco compartilhado.

**Banco compartilhado:** registrar um produto aciona proteções também para o
Render e outros escritores. Uma versão antiga desses processos será recusada ao
tentar movimentar o produto ativado. Não ativar somente pelo processo local enquanto
outros escritores continuarem incompatíveis. A proteção continua no banco mesmo
se a chave nova for posteriormente desligada.

## Sequência proposta — requer autorização antes do banco compartilhado

1. Revisar código, migration, evidências e pendências de regressão. Validar a mesma
   versão nos processos que escrevem estoque. Esta etapa não autoriza publicação.
2. Autorizar e aplicar a migration aditiva no banco compartilhado, após os cuidados
   de backup e implantação do procedimento habitual. Nenhuma contagem é alterada.
3. Autorizar a chave nova e registrar explicitamente os produtos #219 e #220 pelo
   serviço `estoque.services.estoque_fisico.autorizar`, com usuário gerencial e
   justificativa de que são pacotes fechados de 1 KG. Não cadastrar outros por nome.
4. O saldo físico começa desconhecido; até confirmar sua referência, movimentações
   desses produtos ficam recusadas. Planejar essa transição em janela coordenada.
5. Revisar manualmente a sessão 65 e confirmar as referências pelo fluxo existente.
   A implementação não executa essa confirmação. Preservar o bloqueio do Negresco.
6. Conferir auditoria, quantidades físicas e projeções após a primeira operação.

## Ensaios e pendências

A bateria específica inclui 44/2/27 vendas unitárias até zero, fardos, entradas,
devoluções, alternância repetida, compra/venda completas, pedido originando venda,
conferências com movimentos posteriores, referência inicialmente desconhecida,
zero, reenvio, rollback, concorrência, proteção do banco e ensaio da migration.
Históricos de contagem são comparados antes e depois; frações históricas não são
normalizadas. Peso variável fracionário permanece permitido.

Casos UN são apenas diagnóstico, sem ativação: fator 12 deixou 0,004 PCT após
12 baixas; fator 6 recusou a sexta unidade após cinco baixas (saldo 0,165 PCT,
equivalência 0,990 UN); fator 20 terminou em zero. São produtos fictícios com
esses fatores, não comprovação de saldos atuais de Skol, Coca-Cola ou óleo reais.

Na regressão inicial de 40 testes, 38 passaram. Duas falhas foram reproduzidas
também com os módulos publicados do HEAD carregados apenas em memória:
`test_painel_residuo_nao_rotula_como_falta` e `test_sem_diferenca_nao_cria_ajuste`.
Não foram removidas, ignoradas ou tiveram asserções enfraquecidas. São pendências
de alinhamento entre expectativas e a regra/interface atualmente publicada,
separadas da bateria específica desta solução. Não representam aprovação de gate.

Evidências privadas ficam nos diretórios temporários `inventario-confiabilidade-pg-*`
e em `artifacts/estoque-fisico-validacao-final.log`; não publicar logs ou bancos.

## Retomada e validação final

Após a retomada, a bateria focada concluiu **95 testes aprovados em 54,106 s**:
conservação física, marco físico, temporalidade, saldo documental e extrato.
Uma última execução específica concluiu **18 testes aprovados em 5,962 s**, após
acrescentar a checagem explícita da sequência do observador. Todos os clusters de
testes foram encerrados. A migration foi executada somente no cluster descartável.

Foram corrigidos o snapshot de edição (também projetado do saldo físico exato),
a captura da autoria de venda, a limpeza de contexto após falhas transacionais e
o isolamento do teste de migration. Este último não deixa uma folha aplicada sem
suas dependências no histórico artificial do runner.

A regressão ampliada anterior executou 183 testes, com 34 ocorrências de falha e
5 de erro. Uma exportação íntegra do HEAD publicado, sem `.env`, executou os mesmos
167 testes legados e reproduziu os mesmos casos: 34 falhas e 5 erros. Houve diferença
na mensagem do teste de migration, decorrente do registro artificial mencionado
acima, corrigido na retomada. As falhas de autenticação/fixtures e expectativas
legadas não foram contornadas com permissões relaxadas, skips ou asserções menores.
Essa suíte ampliada não é declarada aprovada, nem substitui o gate de publicação.

Logs: `artifacts/estoque-fisico-validacao-focada.log`,
`artifacts/estoque-fisico-validacao-especifica.log` e
`artifacts/estoque-baseline-regressao.log`.

## Demonstração local isolada

Sistema completo em **http://127.0.0.1:8001/inventario/sessao/2/**. Usuário fictício
`validacao-fisica`, senha exclusiva da demonstração `Demo-Fisica-2026!`.
Os produtos possuem sufixo DEMONSTRAÇÃO. A conferência nº 2 é fictícia e não é a
conferência real nº 65. As contagens 44 KG/2 KG estão aguardando confirmação manual.

Banco PostgreSQL temporário restrito a loopback, com identidade de diretório,
porta, usuário e banco conferida. O conector recusa endpoints externos. Cookies
de sessão/CSRF possuem nomes próprios para não interferirem no login da porta 8000.
O processo da porta 8000 e a habilitação local dos ajustes foram preservados.

Desktop (1366 px) e celular (390 px): login normal, abertura/fechamento do modal
real, duas referências elegíveis e botão de confirmação habilitado. Nenhuma
confirmação foi enviada pelo teste de navegador. Capturas e resultados ficam em
`artifacts/estoque-fisico-demo/`; os arquivos são evidências privadas, não publicação.

A demonstração serve para validar o fluxo antes de autorizar a migration e a
ativação no banco compartilhado. Não existe ativação automática dos açúcares reais.

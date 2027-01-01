# Funcionários e permissões do Modo Rua

## Fase 1 — configuração administrativa

A rota online `/modo-rua/funcionarios/` e a pesquisa exigem administrador ativo,
staff e superusuário. O shell público e a carga não recebem a ficha. A rota
não abre exceção no service worker durante o trabalho local. Antes da
`offline.0007_configuracao_vendedor`, a tela funciona em prévia, sem gravação.
Não aplicar a migration fora de banco descartável sem autorização expressa.

A configuração usa o ID de Funcionario. Acesso autorizado e Acesso bloqueado
indicam apenas a decisão administrativa. A ficha não cria contas nem altera
a autenticação, o aparelho ou os privilégios de usuários existentes. Vínculos
anteriores permanecem internos. Autenticação e vínculo seguro são etapas futuras.

As permissões iniciais são personalizáveis. Fichas novas e registros sem a
permissão explícita `todos_clientes` usam Clientes selecionados. Nesse modo,
nenhum cliente selecionado significa nenhum autorizado. Todos os clientes
preserva os vínculos individuais gravados para uma futura volta à seleção.
O histórico registra a abrangência nas permissões de cada versão.
Um intervalo diário
vale para os dias escolhidos, dentro das datas de validade. Na ficha nova,
as duas datas e o único dia marcado indicam o início do turno em Belém.
A saída sugerida fica três horas após a entrada. Nesse turno de data única,
uma saída anterior à entrada ocorre no dia seguinte, sem autorizar novo turno.
A ficha nova inclui as quatro operações, ainda sem liberar acesso operacional.
Reabrir uma configuração gravada preserva os valores, inclusive os vazios.
O histórico fica recolhido e preserva internamente os dados dos vínculos anteriores.

A gravação bloqueia a linha do funcionário, confere a revisão, salva configuração,
diferenças de carteira e histórico na mesma transação. Cada versão guarda
os IDs da carteira e da conta, agenda, situação, aparelho, permissões e autor
administrativo. A tela exibe as 20 versões mais recentes. Uma aba desatualizada
não pode substituir a revisão atual.

## Contratos para as etapas futuras, ainda sem execução

- Na ativação, exigir convite individual de uso único, autenticação, prova de posse
  de chave do dispositivo e política efetiva validada no servidor. A conta de
  vendedor não pode herdar acesso às rotas gerais do sistema. Recusar por padrão.
- Registrar em cada atendimento o UUID original, ID estável do funcionário,
  conta autenticada, revisão da autorização, aparelho, nome histórico e instante.
  O servidor determina o vendedor pelo vínculo daquela revisão. Não aceitar
  identidade arbitrária do seletor de operador nem inferi-la pelo nome.
  Ao converter pedido em venda, manter a autoria original e registrar separadamente
  quem concluiu e quem recebeu. Para métricas, agrupar novos eventos por ID,
  preservando a leitura e os cálculos dos eventos legados sem reatribuição.
- Emitir autorização assinada de validade curta, no fuso da empresa, limitada pelo
  fim do turno e da vigência. Revalidar bloqueio, funcionário, conta, aparelho,
  revisão, horários e carteira na conexão. Sem rede, a revogação remota não é
  instantânea. Bloquear novas ações no vencimento ou diante de relógio suspeito.
- Construir um pacote de vendedor separado. Filtrar no servidor clientes, preços,
  produtos, histórico, recomendações, páginas, anexos e índices antes de transmitir.
  Não incluir custos, dados administrativos ou relatórios. Separar chaves de
  reutilização por ambiente, funcionário, conta, dispositivo e revisão. Invalidar
  fragmentos antigos na alteração de escopo. Preservar o fluxo administrativo.
- Separar a base de consulta da fila pendente. Usar criptografia autenticada,
  chaves distintas, proteção local pelo dispositivo e autenticação do titular.
  Prever recuperação da chave da fila pelo servidor autorizado, sem armazenar
  a chave aberta junto aos dados. Testar reinício, logout, troca de conta e aparelho.
- Ao bloquear ou expirar, impedir consultas e novas operações, mantendo a fila
  cifrada e os identificadores originais. Permitir entrega restrita para conciliação
  sem reabrir a carteira. Conferir identidade, conteúdo, revisão e dependências.
  Reaproveitar a idempotência transacional da descarga. Reter casos incertos
  para decisão administrativa, sem execução financeira automática. Remover
  pendências apenas depois da confirmação segura. Vendas definitivas só online.

## Proteção do banco

Conferir dependências, integridade do histórico, colisões de tabelas e plano
exclusivo antes da mudança. Fazer backup completo protegido e validar a restauração
em ambiente isolado. Registrar contagens de funcionários, contas, clientes e
operações pendentes antes e depois. Prever janela para bloqueios de chaves
estrangeiras. Após autorização específica, verificar as três tabelas vazias e as
restrições. Se houver falha depois de criar configurações, bloquear novas edições
e voltar ao código anterior preservando as tabelas e o histórico. Não desfazer
a migration nem restaurar sobre dados recentes sem conciliação e nova autorização.

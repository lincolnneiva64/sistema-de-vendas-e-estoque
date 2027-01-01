# Proteção da criação e edição de reservas

A página nova ou de edição mantém um rascunho por conta, origem e alvo no IndexedDB. Uma fila ordena as escritas e a transação confere a revisão antes de substituir ou apagar. A tentativa passa a ser imutável antes do POST. Sem armazenamento seguro, o envio fica bloqueado. Uma aba em conflito deve permanecer aberta até a conferência do atendimento original.

## Chave e recuperação

O servidor deriva 32 bytes por HMAC-SHA256 com SECRET_KEY, domínio próprio e identidade da conta, incluindo data de cadastro, instalação e host. O POST autenticado exige CSRF e usa resposta privada sem cache. Produção exige HTTPS e segredo forte e estável. No navegador, Web Crypto importa a chave sem permissão de exportação. AES-GCM usa um vetor aleatório de 96 bits por gravação e autentica o identificador do rascunho. Apenas vetor, cifra com tag e revisão ficam no registro. A identificação do alvo e o identificador opaco do titular aparecem no índice.

Ao reabrir, entre na mesma conta no mesmo perfil e endereço do sistema. Ao voltar à aba, a identidade é verificada em segundo plano. A troca do cookie CSRF bloqueia a tela imediatamente. Uma recusa de autenticação pelo servidor também bloqueia o acesso. Uma sessão expirada requer novo login. Outra conta recebe outra chave. Não há desbloqueio offline após fechar a página. Antes de trocar segredo, host ou ambiente, reconciliar as pendências e preservar o segredo anterior sob controle administrativo. Não há recuperação automática após perda do segredo, limpeza do perfil ou remoção dos dados pelo navegador. A cifra não protege uma sessão autenticada acessível a terceiros ou código malicioso executado na própria página. Usar contas individuais e bloquear o computador ao sair.

## Decisão comercial

O servidor confere UUID, conta, ambiente, alvo, dispositivo e SHA-256 do comando original. Recibo e efeitos ficam na mesma transação. Uma falha de validação desfaz os efeitos e registra a recusa. A edição verifica a versão sob bloqueio. O serviço existente reavalia disponibilidade e valores. O pagamento inicial faz parte da criação. Não há fila de reservas no Modo Rua.

Em caso de dúvida, reabra a mesma tela. A consulta automática não cria reservas. Se já houver confirmação, confira a reserva ou recibo indicado. Se o resultado continuar desconhecido, revise cliente, datas, itens e pagamento. Confirmar nova tentativa consulta primeiro e só reenvia com autorização recente para o mesmo comando. Interromper envio disputa o mesmo UUID e só libera a revisão após decisão do servidor. Nunca redigite em outro dispositivo enquanto o resultado estiver indefinido.

Cancelar descarta apenas os dados ainda não enviados, mediante confirmação. A opção não cancela uma reserva existente e fica bloqueada durante uma tentativa sem decisão.

## Validação

Os testes automatizados usam exclusivamente PostgreSQL descartável. O gate inclui Recuperacao e Incidente. Para testar também a migration aditiva em esquema isolado, execute a bateria específica na raiz.

```powershell
venv\Scripts\python.exe -B -m inventario.validar_confiabilidade_postgresql locacoes.tests_recuperacao_reserva locacoes.tests_gravacao_segura locacoes.tests_total_contratado locacoes.tests_formulario_erros
```

A conferência operacional do usuário ocorre em http://127.0.0.1:8000 com sua conta habitual. Não gravar operações fictícias no Neon.

## Publicação

A migration 0020 cria somente a tabela de recibos e já foi aplicada no Neon. Confira sua presença e o plano vazio antes da publicação. O build bloqueia uma 0020 pendente e também uma versão anterior do código que desconheça a migration aplicada. Em caso de retorno, preserve a definição da migration e os recibos existentes.

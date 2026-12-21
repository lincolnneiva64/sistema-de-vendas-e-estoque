# Recuperação de vendas online autenticadas

Após conferir conexão, sessão e custos, o navegador protege cada envio em
`localStorage` por ambiente, usuário, página e UUID. A montagem e o comando
possuem hashes separados. O formato anterior de envio em `sessionStorage` é
transferido após conferir a cópia persistente. As filas offline continuam suspensas.

Após resposta perdida, o navegador consulta o recibo e confere identidade,
comando e resultado. Duas consultas negativas permitem tentar o mesmo comando
até duas vezes nos primeiros 15 segundos, dentro do mesmo dia em Belém.
A janela começa na criação do comando e não reinicia ao reabrir a página.
O tempo local decorrido e o horário informado pelo servidor devem ser compatíveis.
Sem Web Locks, com data futura ou depois do limite, a repetição exige decisão
comercial. As consultas podem prosseguir. A ausência de recibo aos 15 segundos
não representa rejeição. O servidor também verifica a idade do comando.
Para tentativas antigas, um POST da versão anterior só pode consultar um
recibo existente. A decisão explícita usa autorização assinada por 30 segundos,
vinculada ao UUID, usuário, ambiente, dispositivo, hash e ação. Ela não muda o
comando original nem é persistida pelo navegador.

Se o cliente já recebeu a mercadoria, conferir a ausência de outra nota e
usar **Confirmar venda já entregue**. Conferir cliente, produtos, valores,
data e vencimento antes de confirmar. A transação registra a entrega anterior
no histórico e impede nova separação ou rota. Não usar essa opção para vendas
que ainda aguardam entrega.

Com respostas rápidas, as consultas são previstas para 2 e 5 segundos, e,
se necessário, 10 e 13 segundos. Aguardar cada resposta antes de prosseguir.
A decisão do operador pode antecipar a tentativa. A intenção de encerrar
fica em chave própria e impede novos reenvios inclusive após reiniciar.
Somente o recibo do servidor confirma a decisão.

O banco decide entre gravar e encerrar usando a mesma chave única e transação.
O encerramento explícito usa um envelope próprio que não pode ser interpretado
como gravação comum. A decisão definitiva permanece em OperacaoSincronizacao.
Uma rejeição permite corrigir os dados. Um resultado desconhecido mantém a
proteção. O botão **Atender próximo cliente** separa a tentativa anterior da
montagem atual. Um resultado tardio fica disponível no aviso separado.

Para diagnóstico, procure por `venda_online` e pelo UUID nos logs do servidor.
As etapas registram validação, processamento, consulta e encerramento, com
indícios da falha observada pelo navegador na consulta seguinte. Uma requisição
que não alcança o servidor não produz registro próprio.

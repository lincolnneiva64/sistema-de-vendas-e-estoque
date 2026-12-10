# Correção pontual da contagem anterior

Investigação restrita ao editor administrativo, usando como referência o caso
Bala Icekiss Eucal 500G. Consulta operacional exclusivamente `READ ONLY`
confirmou a rodada #2105, conferência #78, com 34 PCT e cadastro congelado
sem fracionamento nem conversão. Não foram encontrados impedimentos de
cadastro, confirmação original, observador ou ajuste aplicado nessa rodada.
O caso real não foi corrigido por esta implementação.

## Causa reproduzida e ajuste

A janela inseria um campo opcional de avulsos mesmo quando ainda não havia
relação física confirmada. O calculador interpretava a existência desse campo
como conversão ativa e tentava usar o fator zero. Por isso o total ficava em
“—” ao digitar 1 PCT. A reprodução em Chrome com HTML e JavaScript reais
confirmou o problema. O envio e a resposta do endpoint também foram testados
com a mesma configuração, exclusivamente em registros fictícios.

Quantidade principal e campos aplicáveis ficam dentro do formulário correto.
Sem relação física, avulsos não participam do formulário nem da validação.
A relação continua disponível em uma seção secundária, quando necessária,
sem ser exigida para corrigir pacotes completos. Os atributos numéricos usam
o formato nativo do HTML; a apresentação do total permanece em português.

A correção anterior é a ação principal, sem rádios. A nova contagem física é
uma opção recolhida e explícita, mantendo o ciclo de recontagem existente.
Cancelar essa opção ou reabrir a janela retorna à correção, preservando o
rascunho anterior. Confirmar uma relação física preserva a intenção e os
valores digitados, sem enviar a contagem automaticamente.

A janela tem largura máxima de 28 rem, títulos e espaçamentos menores e
ações proporcionais. O salvamento bloqueia reenvios e alterações enquanto
aguarda a resposta, mostra processamento, preserva valores em erro e volta
ao resumo da mesma conferência com mensagem confirmada pelo servidor.
Sem alterações nos números da correção, o botão fica desabilitado.

## Integridade e validação

Não houve alteração em `contagem_admin.confirmar`, conversores, observador,
marcos físicos ou cálculo de projeções. Continuam as permissões, CSRF,
assinatura, versão, locks, histórico imutável, idempotência e bloqueio após
ajuste aplicado. Corrigir preserva `ok_em`, `esperado` e `sequencia_ok`; uma
nova rodada somente é aberta por intenção explícita de nova contagem.

Vinte testes direcionados passaram em PostgreSQL descartável, incluindo
34→1 PCT, retorno à mesma conferência, divergência recalculada, histórico,
referências temporais, movimentos posteriores, concorrência, frações,
avulsos e bloqueio após aplicação. Chrome sem rede verificou 1280×900,
390×844 e 320×640, total atualizado, envio de `tipo=corrigir`, modo secundário,
erro com valores preservados, foco e ausência de rolagem inicial desnecessária.
Nenhum teste corrigiu contagem ou movimentou estoque operacional.

### Pendência anterior dos testes legados

A execução ampliada encontrou quatro expectativas antigas divergentes das
regras de frações/projeção e dos rótulos já existentes. Os mesmos quatro
resultados foram reproduzidos usando o template anterior do editor, sem
modificar os arquivos ou o banco operacional. Um teste ainda espera rejeitar
1,5 embalagens com relação física inteira; três esperam matemática/rótulos
anteriores da comparação. As regras atuais e esses testes não foram
reescritos para silenciar as falhas. Registrar para a consolidação da suíte:

- `ContagemAdminTests.test_embalagens_avulsos_unidades_discretas_continuas_e_validacao`.
- `ComparacaoContagemTests.test_chopp_venda_posterior_projecao_zero_nao_e_sobra_atual`.
- `ComparacaoContagemTests.test_corrigir_anterior_preserva_tempo_referencia_e_documentos_originais`.
- `ComparacaoContagemTests.test_sacola_estoque_dois_contagem_meio_exibe_menos_um_e_meio_sem_autorizar`.

O runner isolado foi configurado com o middleware de acesso limitado do
inventário, necessário aos testes de contagem móvel. Esse ajuste é somente
da execução dos testes; não altera a configuração operacional.

Sem migration, commit, push ou deploy. Evidências de leitura e diagnóstico
permanecem privadas em `artifacts/correcao-contagem-icekiss-20261210/`.

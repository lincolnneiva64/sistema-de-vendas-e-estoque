# Inteligência comercial por cliente — etapa 3.3

Implementação local sobre `064cd9e33434c6392e7f993afc72b728179199b7`.
Destino: `/relatorios/clientes/`, disponível pelo quarto card dos relatórios.
Sem migrations, alterações financeiras ou gravações de dados operacionais.
Publicação depende de aprovação visual e autorização posterior.

## Reutilização e limites

- `desempenho_intervalo_localidades` mantém as regras mensais e dos intervalos,
  a exclusão do dia atual e o bloqueio de comparação sem cobertura documental.
- `analisar_localidades(..., incluir_carteira=True)` fornece classificações,
  notas e saldos já conciliados. O argumento é opcional e seu padrão preserva
  a saída e as consultas dos relatórios aprovados. Não há segundo cálculo de
  recebimentos. O serviço reutiliza as definições de `resumo_dividas_cliente`.
- `selecionar_carteira` aplica cidade/bairro/nome/código, projeta os totais
  existentes e pagina em 25 clientes. Filtros rápidos recortam só a tabela;
  os cards mantêm o universo selecionado nos filtros principais.
- Frequência e última compra reutilizam `historico_ausencias` em lote para a
  página visível. A leitura vai até o fim comercial encerrado do recorte;
  não confundir última compra nessa data com última compra posterior ao recorte.
- Ordenação por nome, faturamento e diferença reutiliza `ordenar_coluna` da
  investigação comercial; impacto absoluto e dívida usam os valores já apurados.
- Consumo, canceladas, Balcão #1126 e outros coletivos confirmados não integram
  indicadores individuais. Coletivos/sem cliente aparecem em detalhe separado,
  com valores gerais antes dos filtros individuais.
- Todos inclui cadastros sem movimento e inativos identificados; comprador exige
  nota no período, mesmo se a nota tiver valor zero. Sem referência comprovada,
  anterior, ausências e variações ficam indisponíveis, mantendo os saldos atuais.
- Saldos são atuais, independentes do recorte, apenas de contas de vendas abertas
  ou parciais com saldo positivo. Não incluem locações. Vencido segue a data da conta.
- Não há CMV, lucro, estimativa nova de custos ou painel individual nesta etapa.
  Nomes não são links até existir destino individual aprovado.

## Arquivos

`forms_carteira_clientes.py`, `views_carteira_clientes.py`,
`services/carteira_clientes.py`, extensão opcional em
`services/localidades_comerciais.py`, rota em `urls.py`, template
`relatorios/carteira_clientes.html`, CSS/JS exclusivos da carteira e ativação
do card no menu. A versão do CSS compartilhado foi atualizada para o card roxo.
O teste do menu passa a esperar dois relatórios em preparação.

## Validação

Testes em PostgreSQL descartável com conexão protegida por identidade de cluster,
sem migrations. A suíte da carteira cobre conciliação, filtro principal/rápido,
ordens, código/ID, paginação, custos não utilizados, coletivo, cancelamento,
consumo, indisponibilidade comparativa e permissões administrativas/somente GET.
O navegador usa o Django completo e sessão fictícia criada no banco de teste,
em 1366, 390 e 320 px, incluindo Enter, retorno e preservação dos filtros.

Conferência real somente leitura em 01/12/2026 confirmou 94 compradores em outubro;
novembro: 74 atuais, 94 anteriores, 67 em ambos, 27 somente no anterior e 7
somente no atual. Saldos: R$ 24.058,63 abertos e R$ 12.356,75 vencidos.
Outubro mantém comparação indisponível pela cobertura de setembro.
São evidências, não constantes. Serviços da carteira: cinco consultas em lote;
a view acrescenta uma para o catálogo dos filtros, além da autenticação padrão.

Evidências visuais privadas em `artifacts/carteira-clientes-20261201/`.
Consultas automatizadas aos dados reais protegidas em leitura. O servidor
habitual completo na porta 8000 foi preservado para a validação pelo usuário.

## Padrão visual de localidades, carteira individual única

Reutiliza diretamente `relatorios-localidades.css` para molduras, fundos,
cabeçalhos, nomes, divisões horizontais e alternância branco/azul-claro.
Cidade e bairro são exclusivamente filtros superiores; não existe organização
geográfica nem alternância de visualizações nesta página. A ordenação é global,
antes da paginação em 25 clientes. As nove colunas, os seis cards e os filtros
principais permanecem preservados.

Os seletores Mostrar clientes e Ordenar por mantêm o painel visual de localidades,
com aplicação por GET e preservação de filtros. Sem JavaScript, o botão Ordenar
continua disponível. Não há consultas parciais por bairro, expansão geográfica,
agregação adicional por região ou estado de cidades/bairros no navegador.
Parâmetros das URLs da apresentação descartada não restringem a carteira e não
são propagados na navegação. O serviço de localidades e seus componentes
originais continuam disponíveis para os demais relatórios, sem alteração.

## Cabeçalho e ordenação

Na apresentação tabular (acima de 760 px), o cabeçalho usa `position: sticky`
na área de rolagem própria da tabela, com fundo opaco e limite de altura.
Não ocupa o topo fixo da página. No celular, preserva-se a apresentação aprovada
em linhas/cartões com os rótulos das nove informações junto aos valores.
Frequência tem cabeçalho e conteúdo alinhados à esquerda.

Diferenças e percentuais não zerados recebem negrito e as cores já utilizadas
por localidades; vencidos positivos recebem vermelho e negrito. Zero fica neutro.
Maior mudança em reais ordena por magnitude absoluta, tanto redução como aumento.
A antiga opção Maior diferença em reais repetia Maior crescimento e foi retirada;
URLs antigas com `ordem=diferenca` são normalizadas para `crescimento`.

## Compactação dos filtros superiores

Somente o formulário superior foi compactado, tomando como referência o bloco
de filtros da Análise de Classes e Produtos: espaçamento curto, campos baixos
no desktop e botão azul #0868c9. A grade dimensiona os sete campos pelo conteúdo
e mantém Consultar na mesma linha em telas largas; em larguras menores quebra
em quatro, duas ou uma coluna, com alvos de toque e fonte preservados no celular.
Cliente é o rótulo curto do mesmo campo de nome/código/ID. A tabela, seus parciais,
serviços, cards e ordenação não são alterados por esta compactação.


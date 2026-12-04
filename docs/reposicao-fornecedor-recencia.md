# Reposição por fornecedor — regra aprovada em 04/12/2026

O serviço `estoque/services/reposicao_fornecedor.py` compartilha a quantidade
sugerida entre criação automática, catálogo manual e edição. O mínimo é integral,
independentemente do período ou ciclo do fornecedor. A reserva é o maior valor
entre mínimo e 120% das vendas do período. Pedidos de clientes consomem o estoque
disponível uma única vez. Os filtros antigos de consumo permanecem apenas quando
não há necessidade pelo mínimo nem pedidos pendentes.

A recência usa a última compra efetivada (finalizada ou com entrada confirmada,
não cancelada) ou venda comercial válida (não cancelada, sem consumo próprio),
sem limitar a busca ao período da lista. Eventos futuros e quantidades não
positivas não renovam a recência. Duas agregações atendem ao catálogo completo.

- Até `DIAS_AUTOMATICOS` (30): sugestão automática, quando há necessidade.
- Até `DIAS_REVISAO` (40), após a faixa automática: seção recolhida para revisão.
- Acima disso, ou cadastro antigo sem histórico: somente escolha manual.
- Pedidos pendentes e cadastro nos últimos `DIAS_CADASTRO_RECENTE` (30) mantêm
  elegibilidade automática, sempre condicionada à necessidade calculada.

Os limites são constantes do serviço; não existe tela de configuração nova.
Abrir a seção não consulta o servidor. A inclusão aciona o botão manual existente,
respeitando as proteções de coleta. O produto só passa ao total após a inclusão;
a seção oculta itens já presentes e não gera duplicidades.

GET de edição não recalcula nem remove itens gravados. Produtos antigos mantêm
quantidades, preços e unidades salvos, inclusive inclusões manuais. O catálogo
manual continua permitindo escolher produtos fora das faixas de sugestão.

Não há desconto novo de reposições pendentes. Essa questão permanece separada:
listas antigas abertas/enviadas podem estar associadas a compras já finalizadas.
Não somar essas listas como entradas futuras sem conciliar seus vínculos.

Validação: `estoque.tests_reposicao_fornecedor`, testes de geração em
`estoque.tests.ComprasSugestaoFornecedorGeracaoTests`, totais móveis e seleção
manual. Executar pelo runner PostgreSQL descartável do projeto. Evidências e
medições ficam em `artifacts/reposicao-fornecedor-20261204/`, fora da publicação.

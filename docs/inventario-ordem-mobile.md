# Minha contagem — ordem por classe ou alfabética

Refinamento local restrito à ordenação da tela individual de contagem.
O seletor compacto fica abaixo dos contadores, com “Por classe” selecionado
por padrão e “Alfabética” como alternativa. A escolha vale na página aberta;
ao abri-la novamente, o padrão continua sendo por classe.

A classe é a categoria já registrada no cadastro congelado da conferência.
Nenhuma classe nova é criada e nenhum cadastro é alterado. Ausência de classe
usa o cabeçalho “Sem classe”. Cada cabeçalho informa a quantidade de produtos
daquela lista; a separação existente entre pendentes e conferidos permanece.
Dentro das classes, o índice alfabético original determina a ordem. A opção
alfabética restaura integralmente esse índice, sem influência da classe.

O JavaScript move os mesmos cartões no DOM, sem recriar formulários ou campos
e sem requisições, reload, armazenamento adicional ou reenvios. Mantém nós,
listeners, quantidades, observações, dados de versão, horários e estados de OK.
Cabeçalhos e contadores são atualizados quando um produto muda de lista após
a resposta do salvamento. Digitar quantidades não provoca nova ordenação.

Para conservar a abertura rápida, a preparação mobile reutiliza a função
existente de carregamento das relações físicas em lote. O teste com oito e
trinta produtos confirma consultas agrupadas, sem leitura por produto. Não
há mudança no conversor, nas relações válidas ou nos serviços de gravação.

## Verificação

Dezoito testes direcionados aprovados em PostgreSQL descartável: ordenação,
escopo da atribuição, metadados congelados, produtos sem classe, uma classe,
várias classes, rascunhos, contagens guardadas, OK, horários, bloqueios de
envio e finalização, recontagem, histórico e consultas. Chrome sem rede
verificou larguras de 390 e 320 pixels e alternância repetida preservando
os mesmos elementos e seus valores. A alternância durante resposta pendente
do salvamento também foi exercitada, sem perder a observação em andamento.

Nenhum dado operacional foi modificado. Não há migration nem alteração nas
regras de conferência, estoque, permissões, salvamento ou sincronização.
Melhorias anteriores preservadas. Sem commit, push ou deploy.

## Endereço dos links de contagem

A geração de atribuições, links adicionais e renovações usava o domínio do
Render fixo. Passou a usar `request.build_absolute_uri` sobre a mesma rota e
o mesmo código gerado pelo serviço existente. No local, preserva host/porta;
no Render, preserva o endereço HTTPS da requisição. Nove testes direcionados
de links aprovados em banco descartável. Nenhuma conferência ou acesso real
foi criado, renovado ou revogado por essa correção de apresentação.

Links já emitidos conservam o mesmo código: para uso local, substituir apenas
o domínio por `http://127.0.0.1:8000`. O código em claro só é apresentado na
emissão; o banco armazena seu hash, não permitindo reconstruir a URL antiga.

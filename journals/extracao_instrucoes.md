# Extração de taxa, prazo e tipos de artigo das páginas de instruções aos autores

Objetivo: para cada arquivo de revista da lista que você recebeu, ler os trechos das páginas oficiais da revista e devolver, em JSON, quatro dados, sempre com o TRECHO LITERAL que os sustenta e o ENDEREÇO da página de onde o trecho veio. Um programa vai conferir cada trecho contra o texto guardado da página: trecho que não for cópia exata é descartado. Não invente nada; dado ausente é `null`.

## Entrada
Cada arquivo `trechos/<ISSN>.txt` tem:
- `REVISTA: <título> (ISSN <issn_l>)` na primeira linha;
- uma ou mais seções `=== PÁGINA: <endereço> ===`, cada uma com blocos `--- trecho ---` (linhas contíguas copiadas da página).

## Saída
Um único arquivo JSON (o caminho vem na sua tarefa) com uma lista; um objeto por revista, nesta forma exata:

```json
{
  "issn_l": "0102-311X",
  "tipos_artigo": ["Artigo", "Revisão", "Ensaio", "Comunicação breve"],
  "tipos_trecho": "<cópia exata do trecho que lista os tipos>",
  "tipos_artigo_url": "<endereço da PÁGINA onde está o trecho>",
  "apc_valor_pagina": 0,
  "apc_moeda_pagina": "BRL",
  "apc_trecho": "<cópia exata>",
  "apc_valor_pagina_url": "<endereço>",
  "tempo_1a_decisao_dias": null,
  "tempo_trecho": null,
  "tempo_1a_decisao_dias_url": null,
  "taxa_aceite_pct": null,
  "taxa_trecho": null,
  "taxa_aceite_pct_url": null
}
```

## Regras de cada campo
- **tipos_artigo**: os tipos ou seções de manuscrito que a revista aceita para submissão (ex.: "Original Article", "Review", "Experience report", "Relato de experiência", "Ensaio", "Carta"), escritos como a página escreve. Não inclua editorial, errata nem seções só por convite, a menos que a página não diga que são por convite. Se a página não lista tipos, `[]` e trecho `null`.
- **apc_valor_pagina**: a taxa que o autor paga para publicar um artigo comum (taxa de publicação, APC, "article processing charge", "taxa de publicação"). Número, sem símbolo e sem separador de milhar (ex.: 3090, 2300.5). Se a página diz expressamente que não há taxa ("no fees", "não cobra taxa", "free of charge" para autores), use 0. Se há taxa de submissão e de publicação, use a de publicação e cite o trecho dela. Ignore descontos, isenções e taxas extras (cor, páginas a mais, tradução). **apc_moeda_pagina**: código ISO (USD, EUR, GBP, BRL, CHF, AUD...).
- **tempo_1a_decisao_dias**: o prazo, em dias, da submissão até a PRIMEIRA decisão editorial (ou "first decision", "initial decision", "primeira decisão", "primeira resposta", "desk decision"). Converta semanas ×7 e meses ×30. NÃO use prazo até aceite, até publicação ou "tempo de revisão" que não seja até a primeira decisão.
- **taxa_aceite_pct**: porcentagem de aceite. Se a página dá só a taxa de rejeição/recusa, use 100 menos ela (e cite o trecho da recusa).

## Regras do trecho (decisivas)
1. Copie o trecho CARACTERE POR CARACTERE de UM ÚNICO bloco `--- trecho ---` (pode atravessar linhas do mesmo bloco; quebras de linha podem virar espaço). Nunca junte dois blocos, nunca use reticências, nunca traduza, nunca corrija grafia.
2. Trecho curto e suficiente: até 300 caracteres (o de tipos pode ter até 500, se a lista for longa; nesse caso, copie a parte inicial e contígua da lista).
3. O `_url` de cada campo é o endereço da seção `=== PÁGINA: ... ===` onde o bloco está.
4. Sem certeza, `null`. Um dado errado é pior que um dado ausente.

## Proibido
Abrir sites, buscar na internet, editar os arquivos de entrada, escrever fora do arquivo de saída.
Ao terminar, confira que o JSON é válido e que há um objeto para cada ISSN da sua lista.

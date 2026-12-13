# tools/journals — Radar Qualis (recomendador de periódicos)

Subsistema para responder **"onde submeter"** um manuscrito/semente/tema.

**Critério VIGENTE (ciclo CAPES 2025-2028, Área 22)**, relido nos
documentos oficiais em 07/12/2026: o Qualis Periódicos foi descontinuado e
a CAPES não publica lista de revistas. Vale a **consolidação** do periódico,
por duas vias: **Scopus ou Web of Science** (percentil 50 ou mais em área de
indexação relacionada à Saúde Coletiva) ou **SciELO** (coleção Saúde Pública
com h5 do Google Scholar acima de 25). O veredito tem três estados:
`consolidado`, `incerto` (depende de definição da área ou de dado que
falta) e `nao_consolidado`. A shortlist é ranqueada por consolidação ×
aderência × APC × OA × tempo × chance estimada. **Todo dado tem fonte +
data; ausência é "não disponível", nunca chute.**

**Filtro por área (07/12/2026).** Por padrão só concorrem as revistas das
áreas de interesse de Raphael (saúde coletiva, políticas, atenção primária,
saúde digital, educação, tecnologia e IA). Revista de outra área (imunologia,
microbiologia etc.) fica na base e aparece, sinalizada, quando a busca de um
tema de fronteira a encontra. Ajuste em `pesos.yaml` (`areas_de_interesse`);
`--todas-as-areas` desliga o filtro.

**Duas réguas.** O Qualis 2021-2024 não vale mais para a CAPES, mas ainda
pontua no credenciamento do PPG em Saúde Pública (Resolução 02/2025). O
relatório e o comando `painel` mostram o veredito e os pontos lado a lado.

O que continua aproximado, sempre dito: (1) o percentil vem do quartil SJR
do Scimago quando não há percentil oficial registrado (`registrar-percentil`);
(2) a lista de categorias de saúde é curadoria (a área não nomeia nenhuma);
(3) a Web of Science não é consultada. Ver `consolidacao.py`.

Tarefa distinta do pipeline de busca de literatura (`tools/`, nível-artigo)
— aqui a unidade é o periódico (ISSN). Skill que orquestra a parte com LLM:
`skills/radar-qualis/SKILL.md`.

## Uso

```bash
cd ~/bin/escrita-tooling && source .venv/bin/activate
python -m tools journals checar "nome ou ISSN"     # status de qualquer revista, sem rede
python -m tools journals status                    # estado da base
python -m tools journals recommend --tema "..." -o finalistas.json
python -m tools journals report --finalistas finalistas.json -o rel.md
python -m tools journals melhor-qualis --tipo relato-de-experiencia -o escada.md
```

Bootstrap (base vazia):
```bash
python -m tools journals init-db
python -m tools journals download-qualis           # XLSX Sucupira (LEGADO)
python -m tools journals ingest-qualis --arquivo data/journals/raw/qualis_2021_2024.xlsx
python -m tools journals ingest-scimago-categorias --csv data/journals/raw/scimago_categorias_2025.csv  # quartis por categoria
python -m tools journals ingest-scielo-sp          # coleção SciELO Saúde Pública
python -m tools journals ingest-scopus --xlsx data/journals/raw/scopus_ext_list_Oct_2026.xlsx  # indexação e categorias oficiais
python -m tools journals download-scielo           # coleção SciELO Brasil (articlemeta)
python -m tools journals ingest-scielo-colecao
python -m tools journals capturar-h5 --idioma pt -o data/journals/raw/h5_google_pt_AAAA-MM-DD.csv
python -m tools journals ingest-h5 --csv data/journals/raw/h5_google_pt_AAAA-MM-DD.csv
python -m tools journals ingest-scimago --csv <CSV SJR>   # SJR geral (opcional)
python -m tools journals seed-from-vault           # Nota curada da Wiki
python -m tools journals enrich --all              # calcula a consolidação
python -m tools journals recalcular                # reaplica as regras a toda a base, sem rede
python -m tools journals painel -o painel.md       # as duas réguas, base inteira
python -m tools journals registrar-percentil --issn ... --base scopus --categoria "..." --percentil 97 --fonte "URL e trecho"
```

As fontes estáticas da consolidação — `scimago_categorias_2025.csv`
(categorias Scopus por quartil) e `scielo_saude_publica.json` (coleção
`spa` do articlemeta) — vivem em `data/journals/raw/`. A de categorias é
gerada do parquet do pacote `ikashnitsky/sjrdata` (coluna `categories`);
atualizar anualmente (Scimago sai em junho).

## Módulos

| Arquivo | Papel |
|---|---|
| `db.py` | Schema SQLite + proveniência (`<campo>_fonte`, `_verificado_em`); migração de colunas |
| `consolidacao.py` | **Motor Área 22**: veredito em três estados (via Scopus/WoS e via SciELO), versão das regras em `REGRAS_VERSAO`; conjunto curado de categorias de saúde |
| `scopus.py` | Ingere a lista pública de fontes da Scopus (indexação ativa/inativa e categorias ASJC oficiais; sem CiteScore) |
| `h5.py` | Captura o h5 do Google Scholar Metrics (listas por idioma), casa título com ISSN e ingere o CSV revisado |
| `painel.py` | Tabela das revistas das áreas de interesse nas duas réguas: veredito de consolidação e pontos do Qualis 2021-2024 no credenciamento (`--todas-as-areas` inclui o resto) |
| `checar.py` | **Checagem por nome ou ISSN** de qualquer periódico das bases locais (64 mil), sem rede: comando `checar`; `exportar-indice` grava `data/journals/indice_checagem.json`, que o site usa na página "Checar uma revista" (`recalcular` já o regenera) |
| `interesse.py` | **Filtro por área de interesse**: marca em `area_interesse` as revistas que dialogam com as áreas de Raphael (lista em `pesos.yaml`, `areas_de_interesse`); `recommend` e `painel` filtram por padrão, e a revista de fora volta quando a busca do tema a encontra |
| `qualis.py` | Baixa/ingere o Qualis 2021-2024 (LEGADO — retrospectivo) |
| `scimago.py` | Ingere SJR geral + `ingerir_categorias` (quartis por categoria) |
| `scielo.py` | Ingere a coleção SciELO Saúde Pública e baixa/ingere outras coleções (SciELO Brasil) |
| `seed_vault.py` | Parseia a Nota de Revistas e resolve ISSN por título |
| `apis/` | Clientes nível-periódico: OpenAlex /sources, DOAJ, Crossref /journals, NLM Catalog |
| `enrich.py` | Enriquecimento cache-first por TTL + cálculo da consolidação (sem LLM) |
| `candidates.py` | Descoberta (OpenAlex /works) ∪ curados; comando `recommend` |
| `rank.py` | Ranqueia pelo veredito de consolidação (eixo dominante) + fit + APC (`pesos.yaml`); nada é excluído por não-consolidação |
| `report.py` | Relatório Markdown com veredito, motivo e pendências; Qualis 2021-2024 e pontos como segunda régua |
| `snapshot.py` | Captura páginas de editora (base auditável da extração) |
| `instrucoes.py` | Comando `instrucoes`: acha e guarda a página de instruções aos autores (SciELO, DOAJ, padrões de editora, link da página inicial); estado da leitura em `instrucoes_status`; `montar_trechos` corta os trechos para a extração (`extracao_instrucoes.md`) |
| `ampliar.py` | Comando `ampliar`: carrega as revistas do Qualis 2021-2024 de uma área (padrão Saúde Coletiva, A1 a B1) que ainda não estão na base, só as das áreas de interesse, com CSV de auditoria |
| `melhor_qualis.py` | Comando `melhor-qualis --tipo ...`: melhor Qualis que aceita o tipo de artigo, com veredito, quartil, SJR, h5, taxa, prazo e o trecho literal da página |
| `import_extraction.py` | Grava extrações LLM validando trecho por substring (anti-alucinação) |
| `llm.py` | Backend Ollama opcional (re-varredura em massa local) |
| `export_nota.py` | Regenera a Nota da Wiki agrupada por consolidação + APC verificada (preview) |

## Cache e manutenção

O banco é o cache: cada família de campos tem TTL (Qualis ∞; métricas
365d; DOAJ/APC 180d; snapshots 180d). `enrich` nunca reconsulta dado
fresco. O banco `periodicos.db` é a fonte única (gitignored, regenerável
pelo bootstrap); em `data/journals/` versiona-se só as listas de curadoria
em markdown (`raw/*.md`).

**Desde 13/12/2026 (melhorias 1, 5 e 6 da revisão de 07/12/2026):**

- **Um banco só, na VPS** (o que o site radar.sus.wiki.br lê). Em outra
  máquina, `python -m tools journals ...` se encaminha sozinho para a VPS
  (`remoto.py`): copia os arquivos de entrada, roda lá e traz os de saída.
  `RADAR_QUALIS_DB=<arquivo>` aponta para uma cópia de trabalho (testes) e
  desliga o encaminhamento. `fundir --de <outro.db> --auditoria <csv>` junta
  bancos campo a campo, sem perder dado.
- **Toda recomendação no site:** `recommend` grava em `data/journals/relatorios/`
  e `report` com julgamento sobrescreve o mesmo arquivo.
- **Busca pelo tema:** palavras-chave em pares no OpenAlex (só revistas,
  desde 2016); concorrem as revistas achadas e as da base cujos tópicos cobrem
  as palavras-chave; sem bônus fixo de curadoria (`rank.aderencia_topicos`).
- **Rotina:** `rotina` (cron da VPS, 15/01 e 15/07) carrega a edição nova do
  Scimago (parquet do sjrdata), renova os dados vencidos e recalcula;
  `faxina` reaplica as correções de dados conhecidas.

## Fontes de dados

**Consolidação (critério vigente)**: Scimago categorias por quartil
(aproximação do percentil); lista pública de fontes da Scopus
(`ext_list_<mês>_<ano>.xlsx`, elsevier.com/products/scopus/content:
indexação e categorias ASJC); coleções SciELO Saúde Pública e Brasil
(articlemeta); h5 do Google Scholar Metrics (listas públicas por idioma);
percentis oficiais registrados à mão. **Qualis 2021-2024** (Sucupira,
XLSX): não vale para a CAPES a partir de 2025; segue pontuando no
credenciamento do programa. OpenAlex /sources: ISSN, métricas, tópicos, OA,
apc_usd. DOAJ v4: APC (valor+moeda), licença, peer review, waiver. Crossref
/journals: fallback de identidade. NLM Catalog: indexação MEDLINE. Scimago:
SJR/quartil geral. Tempo/taxa/tipos: só por extração de página de editora
(best-effort, sempre com URL+trecho).

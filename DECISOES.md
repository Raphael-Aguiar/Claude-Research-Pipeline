# Decisões Arquiteturais — Pipeline de Pesquisa Acadêmica

Registro de todas as decisões tomadas no design e implementação do pipeline.
Insumo para futura publicação sobre o processo.


## Decisões do Autor

| # | Data | Decisão | Alternativa rejeitada | Justificativa |
|---|---|---|---|---|
| D1 | 2026-02-18 | Duas modalidades (pesquisa-base vs revisão-literatura) usando mesmo pipeline | Pipeline separado por modalidade | São produtos diferentes (intermediário vs final), mas a infraestrutura técnica (scripts Python) é a mesma. Evita duplicação de código. |
| D2 | 2026-02-18 | Gestão de referências em 3 camadas (.bib → Index → Zotero) | Zotero desde o início | O .bib é subproduto natural da verificação CrossRef — os metadados já existem. Zotero seria conveniência futura, não dependência. |
| D3 | 2026-02-18 | MVP = pipeline completo (10 etapas) | MVP mínimo (apenas busca + verificação) | As etapas são relativamente simples individualmente; o valor está no pipeline completo. |
| D4 | 2026-02-18 | Arquitetura híbrida: Skills (Markdown) + Tools (Python) | Apenas scripts Python | Skills são instruções para o Claude; Tools são automação. Skills documentam o "porquê" e "quando"; Tools fazem o "como". |
| D5 | 2026-02-18 | Deploy local primeiro, VPS depois | Cloud desde o início | Simplifica desenvolvimento e debugging. VPS não é necessário para o MVP. |
| D6 | 2026-02-18 | Documentação completa para futura publicação | Documentação mínima | O autor pretende publicar artigo sobre o processo. Documentar decisões e metodologia é investimento, não overhead. |


## Decisões Técnicas

| # | Data | Decisão | Alternativa rejeitada | Justificativa |
|---|---|---|---|---|
| T1 | 2026-02-18 | TIER_MAP extraído integralmente de check_refs.py | Reescrever do zero | ~200 domínios já classificados empiricamente na auditoria de 288 refs. Código testado. |
| T2 | 2026-02-18 | 4 subtipos de revisão (pesquisa-base, integrativa, sistemática, escopo) | Apenas 2 (pesquisa-base vs revisão-literatura) | Cada subtipo tem parâmetros qualitativamente diferentes (tipo de triagem, documentação, avaliação de qualidade), baseados em literatura metodológica estabelecida. |
| T3 | 2026-02-18 | Parâmetros quantitativos como defaults configuráveis, não prescrições | Valores fixos por modalidade | A literatura metodológica NÃO prescreve números mínimos de referências ou limites de resultados. Valores são orientações, ajustáveis via scope.yaml. |
| T4 | 2026-02-18 | Reference como dataclass com preenchimento progressivo | Múltiplas classes por etapa | Uma única dataclass simplifica serialização e passagem entre etapas. Campos opcionais (`None`) representam "ainda não processado". |
| T5 | 2026-02-18 | JSON intermediário entre etapas (refs-raw, refs-dedup, etc.) | Banco de dados | JSON é legível, versionável no Git, e permite retomar o pipeline de qualquer etapa. Para o MVP, suficiente. |
| T6 | 2026-02-18 | Fuzzy matching com rapidfuzz (threshold 85%) | Correspondência exata apenas | DOI resolve ~80% das duplicatas; fuzzy pega variações de título (maiúsculas, pontuação, typos) nos ~20% restantes. |
| T7 | 2026-02-18 | PubMed + OpenAlex como APIs primárias | Todas as APIs desde o início | Cobrem >90% da literatura biomédica. Semantic Scholar e Europe PMC planejados para Fase 6. |
| T8 | 2026-02-18 | check_refs.py original preservado sem modificação | Refatorar in-place | O script original permanece funcional para auditoria ad hoc. As funções reutilizáveis foram extraídas (não copiadas) para o pipeline. |
| T9 | 2026-02-18 | CLI com argparse (subcomandos) | CLI mínima ou sem CLI | Subcomandos permitem execução parcial, debugging e integração com scripts. Mais flexível que um único `main()`. |
| T10 | 2026-02-18 | Keywords de relevância no scope.yaml (não hardcoded) | Keywords fixas no código | Cada projeto tem escopo diferente. O scope.yaml é o ponto único de configuração por projeto. |
| T11 | 2026-02-19 | Facts Registry como camada preventiva separada do verify-claims | Integrar no mesmo módulo | São responsabilidades diferentes (prevenção vs correção). Desacoplamento permite evolução independente. |
| T12 | 2026-02-19 | Extração em 2 camadas (Python automático + Claude interativo) | Extração totalmente manual | Automatizar ~30% (quantitativos) reduz trabalho; qualitativos requerem julgamento semântico. |
| T13 | 2026-02-19 | Validação cruzada independente de números (_cross_validate_value) | Confiar na extração do Claude | O mesmo LLM que pode hallucinar é quem extrai. Validação cruzada por regex é defesa mecânica contra fabricação. |
| T14 | 2026-02-19 | JSONL como formato intermediário (pending), JSON como registry | Tudo em JSON | JSONL permite append incremental (1 ref por vez) e processamento linha a linha com tratamento de erros. |


## Radar Qualis — subsistema de recomendação de periódicos (`tools/journals`, 2026-07-11)

Recomendação de onde submeter — tarefa distinta da busca de referências.

| # | Data | Decisão | Alternativa rejeitada | Justificativa |
|---|---|---|---|---|
| J1 | 2026-07-11 | Subpacote `tools/journals` no escrita-tooling | Repo novo `~/bin/qualis-revistas` | Reusa venv, `config.py`, padrões de cliente e a skill-roteadora. Público e metade das APIs coincidem. Pacote autocontido (importa só `tools.config`) → migração futura barata. |
| J2 | 2026-07-11 | Persistência em SQLite (`data/journals/periodicos.db`) | JSON por periódico | Consulta multiobjetivo (Qualis ∧ APC ∧ OA ∧ tema) é o caso central; SQL trivial. Export CSV versionado para diff. |
| J3 | 2026-07-11 | Proveniência por campo (`<campo>_fonte`, `_verificado_em`); NULL = "não disponível" | Um único `verificado_em` por linha | Cada dado vem de fonte distinta com validade distinta. Anti-alucinação estrutural: dado sem fonte não entra. |
| J4 | 2026-07-11 | Qualis 2021-2024 tratado como tabela ESTÁTICA | Re-scraping periódico | A CAPES descontinuou o Qualis de periódicos (2025-2028 classifica artigos por consolidação do veículo). É o último Qualis — ingerir uma vez. Classificação única por periódico (verificado: 0 divergências entre áreas em 33k ISSNs). |
| J5 | 2026-07-11 | Métricas via OpenAlex `2yr_mean_citedness` como proxy de JIF/CiteScore | Scopus/CiteScore API | Sem rota aberta legítima para CiteScore; proxy aberto e declarado evita dependência de credencial institucional. |
| J6 | 2026-07-11 | Tempo/taxa/tipos só por extração de página de editora (best-effort) | DOAJ ou API única | DOAJ removeu o campo de tempo em 2020; não há fonte aberta estruturada. Extração LLM barata validada por substring, sempre com URL+trecho+data. |
| J7 | 2026-07-11 | Pré-score só seleciona finalistas; ranking final é narrativa de trade-offs | Score único no output | Score escalar esconde trade-offs incomensuráveis (A1 caro/lento vs A2 gratuito/rápido — depende do prazo). O número serve só para não mandar centenas de candidatos ao modelo forte. |
| J8 | 2026-07-11 | Multi-modelo por custo: Sonnet perfila, Haiku extrai páginas, modelo forte julga fit | Um só modelo forte para tudo | Scraping/extração é volume barato; julgamento de fit é o caro. Ollama como backend opcional de re-varredura em massa. |
| J9 | 2026-07-11 | Chance de aceite = rótulo qualitativo do LLM (não persistido) + taxa publicada como fato separado | Probabilidade calculada | Não há base para probabilidade honesta. Taxa de aceite só quando publicada pela editora (com fonte); a estimativa é rotulada "qualitativa, não probabilidade". |
| J10 | 2026-07-14 | **Virada de critério: consolidação Área 22 (2025-2028) substitui o filtro Qualis** | Manter estrato Qualis como eixo | A CAPES descontinuou o Qualis Periódicos; a lista 2021-2024 é a última e só classifica artigos até 2024. Para submissões atuais vale a "consolidação": Porta A (categoria de saúde ≥ P50 no Scopus/WoS) ou Porta B (SciELO Saúde Pública). Qualis virou campo LEGADO retrospectivo. |
| J11 | 2026-07-14 | Porta A por **quartil SJR (Scimago) por categoria** como proxy do CiteScore/Scopus | Scopus CiteScore API (paga/institucional) | Não há rota aberta de CiteScore-por-categoria em massa. Scimago (também Scopus-derivado) dá categoria×quartil aberto. Sempre rotulado proxy; verdict positivo pede confirmação no CiteScore, e negativo NÃO é definitivo (pode valer via CiteScore/JIF real ou WoS). |
| J12 | 2026-07-14 | Conjunto CURADO de categorias de saúde (HEALTH_CATEGORIES) para operacionalizar "categoria relacionada à Saúde Coletiva" | Aceitar qualquer categoria; ou keyword-match | O Doc. de Área lista exemplos (Public Health, Epidemiology, Health Policy, Health Informatics, Medicine…). Curadoria explícita evita a armadilha (Educação/CS pura não conta) e falsos positivos (Information Systems, Public Administration excluídos); a categoria que casa é sempre mostrada para auditoria. |
| J13 | 2026-07-14 | Não-consolidado é **sinalizado, não excluído** do ranking | Filtro duro por consolidação | A rota do "destaque qualitativo" continua aberta para periódicos fora da Porta A. Excluir esconderia opções legítimas; o ranking rebaixa e marca (⚠️/❌) com a razão. |
| J14 | 2026-12-07 | **Veredito em três estados** (`consolidado`, `incerto`, `nao_consolidado`) no lugar do sim/não | Manter o booleano com ressalvas em texto | Raphael mandou valerem as regras novas. A releitura dos documentos oficiais (Documento de Área e ficha de 02/05/2025; APCN de 19/06/2026) mostrou pontos que a área não definiu; "incerto" diz isso em vez de esconder num sim ou num não. Corrige J12: o Documento de Área **não** lista categorias de exemplo; a lista é curadoria. Revista com percentil 50 só fora da saúde sai `incerto`. |
| J15 | 2026-12-07 | Via SciELO exige **h5 > 25** (antes bastava estar na coleção Saúde Pública) | Calcular o percentil 60 do universo da área | O universo não é publicado. O APCN de 19/06/2026 escreve "H5 maior do que 25", que é o número operacional mais recente da própria área. Coleção Saúde Pública + h5 > 25 = consolidado (cumpre as duas redações); outra coleção SciELO + h5 > 25 = `incerto` (só a redação de 2026). h5 capturado das listas públicas do Google Scholar Metrics. |
| J16 | 2026-12-07 | **Lista pública de fontes da Scopus** como fonte da indexação e das categorias oficiais; **percentil oficial registrado à mão** vence o Scimago | Esperar a planilha com CiteScore (login institucional) | A lista pública (elsevier.com) não traz CiteScore, mas responde "está na Scopus?" (antes: "sem dado") e dá as categorias ASJC. O percentil oficial lido em página oficial entra por `registrar-percentil` (caso JMIR Medical Education: percentil 97 em General Medicine, que o Scimago não trazia). |
| J19 | 2026-12-08 | **Checagem por nome ou ISSN no próprio Radar** (`checar.py`: comando `checar`, índice estático para o site) | Serviço web dinâmico atrás do porteiro; ou consulta só à base de 300 periódicos enriquecidos | Pedido de Raphael: "O radar deve ter, ele próprio, um recurso para checar automaticamente o status [...] a partir do nome ou do ISSN". O veredito sai das tabelas locais (Scimago, lista da Scopus, SciELO, h5, Qualis), então vale para as 64 mil revistas conhecidas, sem rede. No site, um índice estático (11 MB, 1,7 MB comprimido) é buscado no navegador: nenhum serviço novo para manter. ISSNs do mesmo periódico são juntados por `irmaos()` (par da Scopus, título no SciELO e no Scimago). |
| J18 | 2026-12-07 | **Filtro por área de interesse ligado por padrão** (`interesse.py`, coluna `area_interesse`, lista em `pesos.yaml`) | Deixar toda a base concorrer; ou apagar as revistas de fora | Pedido de Raphael: "O radar deve filtrar, por padrão, periódicos que não me interessem por serem de áreas sem diálogo comum com a minha (ex: imunologia, microbiologia etc). Obviamente, se eu tiver algum trabalho em fronteira menos óbvia (ex: já fiz ML para endócrino), aí essas revistas aparecem, caso a caso". Regra: curadoria e SciELO Saúde Pública sempre entram; categoria decisiva (Health Policy, Health Informatics, Education, Artificial Intelligence...) basta; categoria de apoio não pode ser minoria; só neutras (Medicine (miscellaneous)) = revista geral, entra; sem categoria, decide o tópico do OpenAlex. Nada é apagado: no `recommend`, a revista de fora que a busca do tema encontrou entra sinalizada. A lista de áreas é uma primeira proposta do agente, a ajustar por Raphael. |
| J17 | 2026-12-07 | **Duas réguas** no relatório e no `painel`: veredito de consolidação e pontos do Qualis 2021-2024 (Resolução 02/2025 do PPGSP) | Tratar o Qualis só como legado | Raphael decide também pelo credenciamento no programa, que ainda pontua por estrato. Qualis C em revista bem colocada rebaixa o veredito para `incerto` (a CAPES elimina artigo de revista sem boas práticas). |
| J20 | 2026-12-13 | **Candidatos pelo tema**: busca no OpenAlex por pares de palavras-chave (só revistas, desde 2016) e, da base, só as revistas cujos tópicos cobrem as palavras-chave; sem bônus fixo de lista de curadoria; aderência ao tema pesa 0,40 | Uma busca com todas as palavras (devolvia quase nada); toda a base concorrendo com bônus de curadoria | Melhoria 1 da revisão de 07/12/2026, escolhida por Raphael em 08/12/2026: a lista quase não dependia do tema (10 das 12 primeiras iguais em dois artigos sem relação). No teste de 13/12/2026, caiu para 2 |
| J21 | 2026-12-13 | **Banco único na VPS**, com encaminhamento automático do comando a partir de outra máquina e gravação de toda recomendação na pasta que o site lê | Dois bancos com junções aditivas à mão | Melhoria 5: os bancos divergiam (1.001 e 1.024 revistas, com dados mais novos dos dois lados) e as recomendações reais não chegavam ao site. Fusão campo a campo, com auditoria (`fundir.py`) |
| J22 | 2026-12-13 | **Rotina semestral** (15/01 e 15/07) na VPS: Scimago novo, dados vencidos e recálculo, com ping ao Healthchecks; **faxina** idempotente para correções conhecidas; resolução de ISSN por `token_sort_ratio` | Atualização só sob pedido; correções avulsas no banco | Melhoria 6: nada rodava sozinho e a base envelhecia sem aviso; a curadoria tinha uma revista trocada por colisão de título |
| J23 | 2026-12-13 | **Carga das revistas do Qualis 2021-2024 da Saúde Coletiva, A1 a B1, só as das áreas de interesse** (`ampliar.py`, CSV de auditoria) e consulta **"melhor Qualis que aceita este tipo de artigo"** (`melhor_qualis.py`) | Carregar as 3.151 que faltavam, sem filtro; ou o recorte da escada da Denise (título da saúde, até B2) | Melhoria 2 da revisão de 07/12/2026. O filtro por área é a regra já decidida (J18): 344 entraram, 2.807 de fora das áreas continuam consultáveis pelo `checar`. A consulta responde à pergunta que Raphael fez duas vezes ("a revista com o melhor Qualis possível que aceitaria esse tipo de trabalho") com os tipos lidos na página da revista, nunca inferidos |
| J24 | 2026-12-13 | **Leitura da página de instruções aos autores** (`instrucoes.py`), com trecho literal e endereço guardados por campo; extração em lote por Sonnet ou Antigravity sobre os trechos com palavras-chave, conferida por substring; taxa da página em colunas próprias (`apc_pagina_*`) | Página inicial (etapa antiga, 3 prazos em cinco meses); navegador sem tela para passar por bloqueio | Melhoria 3. Bloqueio não se contorna: SAGE e Taylor & Francis nem são tentadas; Springer/BMC, Elsevier, Wiley e OUP respondem com desafio anti-robô e ficam "não lida" com o motivo, para conferência à mão. A taxa da página fica separada da do DOAJ para a rotina semestral não apagá-la |


## Decisões Metodológicas

| # | Data | Decisão | Fonte | Justificativa |
|---|---|---|---|---|
| M1 | 2026-02-18 | Diferenciação qualitativa entre modalidades baseada em literatura | Grant & Booth (2009), Cochrane, PRISMA, JBI | Parâmetros como tipo de triagem (keywords vs LLM vs humana), documentação (search log vs protocolo) e avaliação de qualidade (nenhuma vs GRADE) são fundamentados em metodologia publicada. |
| M2 | 2026-02-18 | PRISMA obrigatório para sistemática, PRISMA-ScR para escopo | Page et al. (2021), Tricco et al. (2018) | Standards estabelecidos e amplamente adotados. |
| M3 | 2026-02-18 | Postura na dúvida varia por modalidade | Cochrane MECIR, Munn et al. (2018) | Pesquisa-base exclui; revisão-escopo inclui. Coerente com o propósito de cada modalidade. |
| M4 | 2026-02-18 | Avaliação de qualidade obrigatória apenas para sistemática | Cochrane Handbook, Peters et al. (2020) | Revisão de escopo não requer avaliação de qualidade (Peters). Pesquisa-base é intermediário, não produto final. |


## Fontes Autoritativas

1. Grant MJ, Booth A. A typology of reviews: an analysis of 14 review types and associated methodologies. *Health Info Libr J.* 2009;26(2):91-108.
2. Cochrane Handbook for Systematic Reviews of Interventions, Cap. 4 — MECIR standards.
3. Page MJ et al. The PRISMA 2020 statement: an updated guideline for reporting systematic reviews. *BMJ.* 2021;372:n71.
4. Tricco AC et al. PRISMA Extension for Scoping Reviews (PRISMA-ScR). *Ann Intern Med.* 2018;169(7):467-473.
5. Whittemore R, Knafl K. The integrative review: updated methodology. *J Adv Nurs.* 2005;52(5):546-553.
6. Arksey H, O'Malley L. Scoping studies: towards a methodological framework. *Int J Soc Res Methodol.* 2005;8(1):19-32.
7. Peters MDJ et al. Updated methodological guidance for the conduct of scoping reviews. *JBI Evid Synth.* 2020;18(10):2119-2126.
8. Munn Z et al. Systematic review or scoping review? Guidance for authors when choosing between a systematic or scoping review approach. *BMC Med Res Methodol.* 2018;18:143.
9. Levac D, Colquhoun H, O'Brien KK. Scoping studies: advancing the methodology. *Implement Sci.* 2010;5:69.

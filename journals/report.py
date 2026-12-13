"""Relatório Markdown da recomendação — todo dado com fonte e data.

Critério VIGENTE: consolidação da Área 22 (ciclo 2025-2028), em três
vereditos. O Qualis 2021-2024 aparece como segunda régua: não vale mais
para a CAPES, mas pontua no credenciamento do programa.

Sem julgamento LLM: tabela + fichas com proveniência.
Com julgamento (JSON do modelo forte): shortlist narrada primeiro.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .consolidacao import (H5_CORTE, REGRAS_VERSAO, rotulo_status,
                           rotulo_veredito)

CAVEATS = (
    "> **Como ler a consolidação (Área 22, ciclo 2025-2028).** O Qualis "
    "Periódicos foi descontinuado e a CAPES não publica lista de revistas. "
    "Para artigos de 2025 em diante vale a *consolidação* do periódico. "
    "**Via Scopus ou Web of Science**: indicador de impacto no percentil 50 "
    "ou acima em área de indexação relacionada à Saúde Coletiva. **Via "
    f"SciELO**: coleção SciELO Saúde Pública com h5 acima de {H5_CORTE} no "
    "Google Scholar.\n"
    ">\n"
    "> **Três vereditos.** *Consolidada*: cumpre uma das vias. *Incerta*: "
    "depende de ponto que a área não definiu (quais categorias contam; qual "
    "redação da via SciELO vale) ou de dado que falta. *Não consolidada*: "
    "não cumpre nenhuma via pelo que foi conferido.\n"
    ">\n"
    "> **O que é aproximado.** O percentil vem do quartil do Scimago quando "
    "não há percentil oficial registrado; a lista de categorias de saúde é "
    "curadoria do Radar; a Web of Science não é consultada.\n"
    ">\n"
    "> **Duas réguas.** O Qualis 2021-2024 não vale mais para a CAPES, mas "
    "ainda pontua no credenciamento do Programa de Pós-Graduação em Saúde "
    "Pública (Resolução 02/2025). A coluna de pontos mostra essa segunda "
    f"régua.\n>\n> Regras: {REGRAS_VERSAO}."
)

_MARCA = {"consolidado": "✅", "incerto": "❓", "nao_consolidado": "❌"}


def _consol_curto(f: dict) -> str:
    """Rótulo curto de consolidação para a tabela."""
    veredito = f.get("veredito")
    texto = f"{_MARCA.get(veredito, '·')} {rotulo_veredito(veredito)}"
    if veredito == "consolidado" and f.get("veredito_via") == "scopus_wos":
        if f.get("porta_a_categoria"):
            texto += f" ({f['porta_a_categoria']} {f['porta_a_quartil']})"
    elif veredito == "consolidado":
        texto += f" (SciELO Saúde Pública, h5 {f.get('h5')})"
    return texto


def titulo_curto(consulta: dict) -> str:
    """Título da recomendação: `titulo` do perfil ou as primeiras palavras do tema."""
    if consulta.get("titulo"):
        return consulta["titulo"].strip()
    palavras = (consulta.get("tema") or "Recomendação sem tema").split()
    curto = " ".join(palavras[:12])
    return curto.rstrip(".,;:") + ("…" if len(palavras) > 12 else "")


def caminho_no_site(consulta: dict, quando: str | None = None) -> Path:
    """Arquivo da recomendação na pasta que o site lê (um por tema e dia)."""
    import re
    import unicodedata

    from .config import RELATORIOS_DIR

    quando = quando or date.today().isoformat()
    base = unicodedata.normalize("NFKD", titulo_curto(consulta)).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:70].rstrip("-") or "recomendacao"
    RELATORIOS_DIR.mkdir(parents=True, exist_ok=True)
    return RELATORIOS_DIR / f"{slug}_{quando}.md"


def gravar_no_site(dados: dict, julgamento: dict | None = None) -> Path:
    """Toda recomendação fica no site (melhoria 5 da revisão de 07/12/2026).

    O `recommend` grava a versão sem julgamento; o `report` com julgamento
    sobrescreve o mesmo arquivo. Só grava no lugar do banco (a VPS).
    """
    destino = Path(dados.get("relatorio_site") or caminho_no_site(dados.get("consulta", {})))
    destino.write_text(montar_relatorio(dados, julgamento), encoding="utf-8")
    return destino


def gerar_relatorio(
    finalistas_path: Path,
    julgamento_path: Path | None,
    output: Path,
) -> int:
    dados = json.loads(finalistas_path.read_text(encoding="utf-8"))
    julgamento = (
        json.loads(julgamento_path.read_text(encoding="utf-8"))
        if julgamento_path else None
    )
    texto = montar_relatorio(dados, julgamento)
    output.write_text(texto, encoding="utf-8")
    print(f"Relatório: {output}")
    from .remoto import precisa_encaminhar
    if not precisa_encaminhar() and not __import__("os").environ.get("RADAR_QUALIS_DB"):
        print(f"No site: {gravar_no_site(dados, julgamento)}")
    return 0


def montar_relatorio(dados: dict, julgamento: dict | None) -> str:
    linhas: list[str] = []
    consulta = dados.get("consulta", {})
    quando = dados.get("gerado_em") or date.today().isoformat()

    linhas += [
        f"# {titulo_curto(consulta)} — periódicos sugeridos pelo Radar Qualis ({quando})",
        "",
        f"**Tema**: {consulta.get('tema', '—')}",
    ]
    if consulta.get("tipo_de_estudo"):
        linhas.append(f"**Tipo de estudo**: {consulta['tipo_de_estudo']}")
    linhas += ["", CAVEATS, ""]

    if julgamento:
        linhas += ["## Shortlist (julgamento de fit)", ""]
        aviso = julgamento.get("aviso") or (
            "Chance de aceite é estimativa qualitativa do modelo, "
            "não probabilidade."
        )
        linhas += [f"> {aviso}", ""]
        for i, item in enumerate(julgamento.get("shortlist", []), 1):
            linhas += [
                f"### {i}. {item['titulo']}",
                "",
                f"- **Chance estimada**: {item.get('chance_estimada', '—')} "
                f"(estimativa qualitativa)",
                f"- **Justificativa**: {item.get('justificativa', '—')}",
            ]
            if item.get("trade_offs"):
                linhas.append(f"- **Trade-offs**: {item['trade_offs']}")
            linhas.append("")

    linhas += ["## Finalistas (dados verificados)", ""]
    linhas += [
        "| # | Periódico | Área 22 (2025-2028) | Qualis 21-24 | Pontos no "
        "credenciamento | APC | OA | MEDLINE | Citações/2a |",
        "|---|-----------|---------------------|--------------|"
        "-----|-----|----|---------|-------------|",
    ]
    for i, f in enumerate(dados["finalistas"], 1):
        oa = {1: "sim", 0: "não"}.get(f["is_oa"], "n/d")
        med = {1: "sim", 0: "não"}.get(f["medline_indexado"], "n/d")
        cit = (f"{f['citedness_2yr']:.2f}"
               if f["citedness_2yr"] is not None else "n/d")
        qualis = f["qualis_estrato"] or "não classif."
        linhas.append(
            f"| {i} | {f['titulo']} | {_consol_curto(f)} | {qualis} "
            f"| {f.get('qualis_pontos') if f.get('qualis_pontos') is not None else '—'} "
            f"| {f['apc_display']} | {oa} | {med} | {cit} |"
        )
    linhas.append("")

    linhas += ["## Fichas com proveniência", ""]
    for f in dados["finalistas"]:
        linhas += _ficha(f)

    if dados.get("excluidos"):
        linhas += ["## Sem registro na base", ""]
        for e in dados["excluidos"]:
            linhas.append(f"- **{e['titulo']}** — {e['razao']}")
        linhas.append("")

    if not julgamento:
        linhas += ["> Sem julgamento do modelo: a ordem é a do pré-score (tema, "
                   "consolidação, taxa, acesso aberto, idioma). A escolha final "
                   "vem no relatório com julgamento, que substitui este.", ""]
    return "\n".join(linhas)


def _ficha(f: dict) -> list[str]:
    linhas = [f"### {f['titulo']}", ""]
    linhas.append(f"- ISSN-L: `{f['issn_l']}` · Editora: {f['editora'] or 'n/d'}")

    # Consolidação (critério vigente) — em primeiro lugar
    linhas.append(
        f"- Área 22 (2025-2028): **{rotulo_veredito(f.get('veredito'))}** "
        f"(confiança {f.get('veredito_confianca') or 'n/d'})"
    )
    if f.get("veredito_motivo"):
        linhas.append(f"    - Por quê: {f['veredito_motivo']}")
    for pend in f.get("veredito_pendencias") or []:
        if pend != f.get("veredito_motivo"):
            linhas.append(f"    - Em aberto: {pend}")
    scopus = {
        "ativa": "ativa", "inativa": "inativa", "descontinuada": "descontinuada",
        "fora": "fora da lista",
    }.get(f.get("scopus_status") or "", "não conferida")
    linhas.append(f"    - Scopus (lista de fontes): {scopus}")
    linhas.append(f"    - Scimago: {rotulo_status(f['porta_a_status'])}")
    if f["porta_a_categorias"]:
        cats = "; ".join(
            f"{c['categoria']} {c['quartil']}" for c in f["porta_a_categorias"][:6]
        )
        linhas.append(f"    - Categorias de saúde (Scimago): {cats}")
    colecoes = f.get("scielo_colecoes") or []
    if colecoes:
        nomes = {"spa": "Saúde Pública", "scl": "Brasil"}
        linhas.append(
            "    - SciELO: " + ", ".join(nomes.get(c, c) for c in colecoes)
            + (f"; h5 {f['h5']}" if f.get("h5") is not None else "; h5 não capturado")
        )
    if f["consolidacao_fonte"]:
        linhas.append(
            f"    - Fonte: {f['consolidacao_fonte']} "
            f"(verificado em {f['consolidacao_verificado_em']})"
        )

    # Qualis legado
    if f["qualis_estrato"]:
        linhas.append(
            f"- Qualis 2021-2024 (não vale mais para a CAPES; ainda pontua no "
            f"credenciamento do programa): **{f['qualis_estrato']}**"
            + (f", {f['qualis_pontos']} pontos" if f.get("qualis_pontos") is not None else "")
            + f" (fonte: {f['qualis_fonte']})"
        )
    else:
        linhas.append("- Qualis 2021-2024 (legado): não classificado")

    # APC
    if f["apc_fonte"]:
        linhas.append(
            f"- APC: {f['apc_display']}"
            + (" · waiver disponível" if f["apc_waiver"] else "")
            + f" (fonte: {f['apc_fonte']}; verificado em "
            + f"{f['apc_verificado_em'] or 'n/d'})"
        )
    else:
        linhas.append("- APC: não disponível — verificar na página da revista")
    oa = {1: "sim", 0: "não"}.get(f["is_oa"], "não disponível")
    doaj = {1: "sim", 0: "não"}.get(f["in_doaj"], "não disponível")
    linhas.append(
        f"- Open access: {oa} · DOAJ: {doaj} · Licença: {f['licenca'] or 'n/d'}"
        f" · Peer review: {f['peer_review'] or 'n/d'}"
    )
    med = {1: "sim", 0: "não"}.get(f["medline_indexado"], "não verificado")
    linhas.append(
        f"- MEDLINE: {med} (NLM Catalog, verificado em "
        f"{f['medline_verificado_em'] or 'n/d'})"
    )
    metricas = []
    if f["citedness_2yr"] is not None:
        metricas.append(f"citações/2 anos {f['citedness_2yr']:.2f}")
    if f["h_index"] is not None:
        metricas.append(f"h-index {f['h_index']}")
    if f["sjr_quartil"]:
        metricas.append(f"SJR geral {f['sjr_quartil']} ({f['sjr_ano']})")
    if metricas:
        linhas.append(
            f"- Métricas: {' · '.join(metricas)} (OpenAlex, verificado em "
            f"{f['metricas_verificado_em']}; SJR: Scimago)"
        )
    if f["tempo_1a_decisao_dias"]:
        linhas.append(
            f"- Tempo até 1ª decisão: {f['tempo_1a_decisao_dias']} dias "
            f"(fonte: {f['tempo_fonte']})"
        )
    else:
        linhas.append("- Tempo até 1ª decisão: não disponível")
    if f["taxa_aceite_pct"] is not None:
        linhas.append(
            f"- Taxa de aceite publicada: {f['taxa_aceite_pct']}% "
            f"(fonte: {f['taxa_fonte']})"
        )
    if f["tipos_artigo"]:
        linhas.append(f"- Tipos de artigo aceitos: {', '.join(f['tipos_artigo'])}")
    if f["flags"]:
        linhas.append(f"- ⚠ {'; '.join(f['flags'])}")
    if f["homepage_url"]:
        linhas.append(f"- Página: {f['homepage_url']}")
    linhas.append("")
    return linhas

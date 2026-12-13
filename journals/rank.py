"""Filtros duros + pré-score ponderado (pesos.yaml) para seleção de finalistas.

O pré-score existe só para não mandar centenas de candidatos ao modelo
forte; o ranking apresentado a Raphael é a narrativa de trade-offs do
julgamento (F3), nunca este número.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter
from pathlib import Path

import yaml

PESOS_PATH = Path(__file__).parent / "pesos.yaml"


def carregar_pesos(path: Path = PESOS_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


_STOPWORDS = {
    "the", "of", "in", "and", "for", "with", "a", "an", "to", "on", "by",
    "de", "da", "do", "em", "e", "para", "com", "um", "uma", "no", "na",
}


def _tokens(texto: str) -> set[str]:
    return {
        _raiz(t) for t in "".join(
            c.lower() if c.isalnum() else " " for c in texto
        ).split()
        if len(t) > 2 and t not in _STOPWORDS
    }


def _raiz(t: str) -> str:
    """Plural inglês simples: 'services' e 'service' contam igual."""
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def aderencia_topicos(consulta: dict, topicos_json: str | None) -> float:
    """Quanto os tópicos do OpenAlex da revista cobrem as palavras-chave (0-1).

    Para cada palavra-chave (em inglês), a melhor fração dos seus termos
    que um mesmo tópico da revista contém; a aderência é a média. Sem
    palavras-chave, usa os termos do tema. Sem tópicos, zero.
    """
    if not topicos_json:
        return 0.0
    topicos = [_tokens(t) for t in json.loads(topicos_json) if t]
    if not topicos:
        return 0.0
    chaves = [_tokens(k) for k in (consulta.get("keywords_en") or [])]
    chaves = [k for k in chaves if k]
    if not chaves:
        termos = _tokens(consulta.get("tema") or "")
        if not termos:
            return 0.0
        todos = set().union(*topicos)
        return len(termos & todos) / len(termos)
    soma = 0.0
    for k in chaves:
        soma += max(len(k & t) / len(k) for t in topicos)
    return soma / len(chaves)


IDIOMAS_PT = {"pt", "por", "pt-br", "portugues", "português", "portuguese"}


def manuscrito_em_portugues(consulta: dict) -> bool:
    return (consulta.get("idioma_manuscrito") or "").strip().lower() in IDIOMAS_PT


def publica_em_portugues(conn: sqlite3.Connection, row) -> bool:
    """Revista que aceita português: coleção SciELO Brasil ou idioma POR na Scopus.

    A coleção SciELO Saúde Pública sozinha não basta: tem revistas da
    Espanha, do Peru, do México e de Cuba, que publicam em espanhol.
    """
    if "scl" in json.loads(row["scielo_colecoes"] or "[]"):
        return True
    issns = json.loads(row["issns"] or "[]") or [row["issn_l"]]
    marcas = ",".join("?" * len(issns))
    return conn.execute(
        f"SELECT 1 FROM scopus_fontes WHERE (issn IN ({marcas}) OR par IN ({marcas}))"
        " AND idiomas LIKE '%POR%' LIMIT 1", [*issns, *issns],
    ).fetchone() is not None


def nao_e_revista(cfg: dict, issn_l: str) -> bool:
    """Repositório, servidor de preprint, anais ou série de relatórios."""
    return issn_l in set(cfg.get("nao_sao_revistas") or [])


def ranquear(
    conn: sqlite3.Connection,
    candidatos: list[str],
    frequencia: Counter,
    curados: set[str],
    consulta: dict,
    top: int = 12,
    pesos_path: Path = PESOS_PATH,
) -> dict:
    """Pré-score por consolidação Área 22 + fit. Retorna finalistas ordenados.

    Sem filtro duro: nada é excluído por não-consolidação (a rota do
    destaque qualitativo permanece); periódicos incertos ou não
    consolidados entram ranqueados e sinalizados. `excluidos` guarda só
    ISSNs sem registro.
    """
    cfg = carregar_pesos(pesos_path)
    pesos = cfg["pesos"]
    soma_pesos = sum(pesos.values())
    max_freq = max(frequencia.values()) if frequencia else 1
    em_pt = manuscrito_em_portugues(consulta)

    finalistas = []
    excluidos = []
    for issn_l in candidatos:
        row = conn.execute(
            "SELECT * FROM periodicos WHERE issn_l = ?", (issn_l,)
        ).fetchone()
        if row is None:
            excluidos.append(
                {"issn_l": issn_l, "titulo": issn_l,
                 "razao": "sem registro na base (não enriquecido)"}
            )
            continue

        if nao_e_revista(cfg, issn_l):
            excluidos.append(
                {"issn_l": issn_l, "titulo": row["titulo"] or issn_l,
                 "razao": "não é revista (repositório, preprint ou anais)"}
            )
            continue

        flags: list[str] = []
        comp: dict[str, float] = {}

        # Consolidação Área 22 (eixo dominante do critério vigente).
        # NÃO há filtro duro por estrato — o Qualis é retrospectivo. Nada é
        # excluído por não-consolidação: a rota do destaque qualitativo
        # permanece, então o periódico entra ranqueado e sinalizado.
        comp["consolidacao"] = _valor_consolidacao(row, cfg, flags)

        # Aderência ao tema (desde 13/12/2026, melhoria 1 da revisão de
        # 07/12/2026): metade pela frequência na busca deste tema (escala
        # logarítmica, para uma revista enorme não engolir as outras) e
        # metade pelos tópicos do OpenAlex que cobrem as palavras-chave.
        # Sem bônus fixo de lista de curadoria nem de categoria: antes eles
        # valiam mais que a busca e as mesmas revistas lideravam qualquer tema.
        freq = frequencia.get(issn_l, 0)
        freq_norm = math.log1p(freq) / math.log1p(max_freq) if max_freq else 0.0
        aderencia = aderencia_topicos(consulta, row["topicos"])
        comp["fit_tematico"] = round(0.5 * freq_norm + 0.5 * aderencia, 4)
        if issn_l in curados:
            flags.append("está numa lista de curadoria sua")

        # Idioma: manuscrito em português pesa a favor de quem publica em
        # português (sem custo de tradução). Manuscrito em outra língua: neutro.
        if em_pt:
            comp["idioma"] = 1.0 if publica_em_portugues(conn, row) else 0.4
        else:
            comp["idioma"] = 1.0

        # APC (acessibilidade)
        if row["apc_usd"] is not None:
            comp["apc"] = max(0.0, 1.0 - row["apc_usd"] / cfg["apc_teto_usd"])
        elif row["apc_valor"] is not None and row["apc_valor"] == 0:
            comp["apc"] = 1.0
        else:
            comp["apc"] = 0.5
            flags.append("APC não disponível")

        # Open access
        comp["oa"] = {1: 1.0, 0: 0.3}.get(row["is_oa"], 0.5)
        if row["is_oa"] is None:
            flags.append("status OA não disponível")

        # Seletividade proxy
        if row["citedness_2yr"] is not None:
            comp["seletividade"] = min(1.0, row["citedness_2yr"] / 10.0)
        else:
            comp["seletividade"] = 0.3
            flags.append("métricas não disponíveis")

        # Indexação
        comp["indexacao"] = {1: 1.0, 0: 0.0}.get(row["medline_indexado"], 0.4)
        if row["medline_indexado"] is None:
            flags.append("indexação MEDLINE não verificada")

        if row["area_interesse"] == 0:
            flags.append(
                "fora das suas áreas habituais; apareceu pela busca deste tema"
                + (f" ({row['area_motivo'].rstrip('.')})" if row["area_motivo"] else "")
            )

        score = sum(pesos[k] * comp[k] for k in pesos) / soma_pesos

        finalistas.append(_montar_finalista(row, score, comp, flags, frequencia))

    finalistas.sort(key=lambda f: f["pre_score"], reverse=True)
    return {"finalistas": finalistas[:top], "excluidos": excluidos}


def _valor_consolidacao(row, cfg: dict, flags: list) -> float:
    """Componente de consolidação Área 22 (0-1), pelo veredito, + flags."""
    vc = cfg["valor_consolidacao"]
    veredito = row["veredito"]
    if veredito == "consolidado":
        chave = "consolidado_alta" if row["veredito_confianca"] == "alta" else "consolidado_media"
    elif veredito in ("incerto", "nao_consolidado"):
        chave = veredito
    else:
        chave = "sem_veredito"
        flags.append("consolidação não calculada — rodar `recalcular`")
    if veredito in ("incerto", "nao_consolidado") and row["veredito_motivo"]:
        flags.append(f"{'incerta' if veredito == 'incerto' else 'não consolidada'}: "
                     f"{row['veredito_motivo']}")
    for pend in json.loads(row["veredito_pendencias"] or "[]"):
        if veredito == "consolidado":
            flags.append(pend)
    return vc[chave]


def _montar_finalista(
    row: sqlite3.Row, score: float, comp: dict, flags: list, freq: Counter
) -> dict:
    if row["apc_valor"] == 0:
        apc_display = "zero"
    elif row["apc_valor"] is not None:
        apc_display = f"{row['apc_moeda'] or ''} {row['apc_valor']:,.0f}".strip()
    elif row["apc_usd"] is not None:
        apc_display = f"USD {row['apc_usd']:,.0f} (OpenAlex)"
    else:
        apc_display = "não disponível"

    return {
        "issn_l": row["issn_l"],
        "titulo": row["titulo"],
        "editora": row["editora"],
        # Consolidação Área 22 (critério vigente): o que vale é o veredito
        "veredito": row["veredito"],
        "veredito_via": row["veredito_via"],
        "veredito_confianca": row["veredito_confianca"],
        "veredito_motivo": row["veredito_motivo"],
        "veredito_pendencias": json.loads(row["veredito_pendencias"] or "[]"),
        "scopus_status": row["scopus_status"],
        "scielo_colecoes": json.loads(row["scielo_colecoes"] or "[]"),
        "h5": row["h5"],
        "regras_versao": row["regras_versao"],
        "area_interesse": row["area_interesse"],
        "area_motivo": row["area_motivo"],
        "consolidado": row["consolidado"],
        "porta_a_status": row["porta_a_status"],
        "porta_a_categoria": row["porta_a_categoria"],
        "porta_a_quartil": row["porta_a_quartil"],
        "porta_a_categorias": json.loads(row["porta_a_categorias"] or "[]"),
        "porta_b_scielo_sp": row["porta_b_scielo_sp"],
        "consolidacao_fonte": row["consolidacao_fonte"],
        "consolidacao_verificado_em": row["consolidacao_verificado_em"],
        # Qualis 2021-2024 = legado retrospectivo
        "qualis_estrato": row["qualis_estrato"],
        "qualis_pontos": carregar_pesos().get("pontos_credenciamento", {}).get(
            row["qualis_estrato"] or ""
        ),
        "qualis_fonte": row["qualis_fonte"],
        "qualis_areas": json.loads(row["qualis_areas"] or "[]"),
        "apc_display": apc_display,
        "apc_valor": row["apc_valor"],
        "apc_moeda": row["apc_moeda"],
        "apc_usd": row["apc_usd"],
        "apc_waiver": row["apc_waiver"],
        "apc_fonte": row["apc_fonte"],
        "apc_verificado_em": row["apc_verificado_em"],
        "is_oa": row["is_oa"],
        "in_doaj": row["in_doaj"],
        "licenca": row["licenca"],
        "peer_review": row["peer_review"],
        "medline_indexado": row["medline_indexado"],
        "medline_verificado_em": row["medline_verificado_em"],
        "citedness_2yr": row["citedness_2yr"],
        "h_index": row["h_index"],
        "sjr": row["sjr"],
        "sjr_quartil": row["sjr_quartil"],
        "sjr_ano": row["sjr_ano"],
        "tempo_1a_decisao_dias": row["tempo_1a_decisao_dias"],
        "tempo_fonte": row["tempo_fonte"],
        "taxa_aceite_pct": row["taxa_aceite_pct"],
        "taxa_fonte": row["taxa_fonte"],
        "tipos_artigo": json.loads(row["tipos_artigo"] or "[]"),
        "topicos": json.loads(row["topicos"] or "[]"),
        "homepage_url": row["homepage_url"],
        "frequencia_busca": freq.get(row["issn_l"], 0),
        "pre_score": round(score, 4),
        "componentes": {k: round(v, 3) for k, v in comp.items()},
        "flags": flags,
        "metricas_verificado_em": row["metricas_verificado_em"],
        "doaj_verificado_em": row["doaj_verificado_em"],
    }

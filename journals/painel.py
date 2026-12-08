"""Painel da base: cada periódico nas duas réguas, lado a lado.

Régua 1 (CAPES, 2025-2028): veredito de consolidação da Área 22.
Régua 2 (credenciamento no programa): estrato do Qualis 2021-2024 e os
pontos da Resolução 02/2025 do PPG em Saúde Pública (pesos.yaml).

Responde à pergunta "em quais revistas vale a pena publicar", sem tema:
para ordenar por aderência a um manuscrito, use `recommend`. Por padrão só
entram as revistas das áreas de interesse (interesse.py).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

from .consolidacao import REGRAS_VERSAO, rotulo_veredito
from .rank import carregar_pesos

_ORDEM_VEREDITO = {"consolidado": 0, "incerto": 1, "nao_consolidado": 2}


def _apc(row: sqlite3.Row) -> str:
    if row["apc_valor"] == 0:
        return "sem taxa"
    if row["apc_valor"] is not None:
        return f"{row['apc_moeda'] or ''} {row['apc_valor']:,.0f}".strip()
    if row["apc_usd"] is not None:
        return f"cerca de USD {row['apc_usd']:,.0f}"
    return "não disponível"


def linhas_painel(conn: sqlite3.Connection, todas_as_areas: bool = False) -> list[dict]:
    """Uma entrada por periódico das áreas de interesse, com as duas réguas."""
    pontos = carregar_pesos().get("pontos_credenciamento", {})
    curados: dict[str, list[str]] = {}
    for c in conn.execute("SELECT origem, issn_l FROM curados WHERE issn_l IS NOT NULL"):
        curados.setdefault(c["issn_l"], []).append(c["origem"])
    saida = []
    for row in conn.execute("SELECT * FROM periodicos ORDER BY titulo"):
        if not todas_as_areas and row["area_interesse"] == 0:
            continue
        estrato = row["qualis_estrato"]
        saida.append({
            "issn_l": row["issn_l"],
            "titulo": row["titulo"],
            "veredito": row["veredito"],
            "veredito_rotulo": rotulo_veredito(row["veredito"]),
            "confianca": row["veredito_confianca"],
            "via": row["veredito_via"],
            "motivo": row["veredito_motivo"],
            "pendencias": json.loads(row["veredito_pendencias"] or "[]"),
            "scopus_status": row["scopus_status"],
            "categoria": row["porta_a_categoria"],
            "quartil": row["porta_a_quartil"],
            "h5": row["h5"],
            "scielo_colecoes": json.loads(row["scielo_colecoes"] or "[]"),
            "qualis": estrato,
            "pontos": pontos.get(estrato or ""),
            "qualis_a": estrato in ("A1", "A2", "A3", "A4"),
            "apc": _apc(row),
            "apc_verificado_em": row["apc_verificado_em"] or row["doaj_verificado_em"],
            "is_oa": row["is_oa"],
            "medline": row["medline_indexado"],
            "area_interesse": row["area_interesse"],
            "area_motivo": row["area_motivo"],
            "listas": sorted(curados.get(row["issn_l"], [])),
            "homepage_url": row["homepage_url"],
        })
    saida.sort(key=lambda d: (
        _ORDEM_VEREDITO.get(d["veredito"], 3),
        -(d["pontos"] or 0),
        d["titulo"].lower(),
    ))
    return saida


def gerar_painel(
    conn: sqlite3.Connection,
    output: Path | None = None,
    json_path: Path | None = None,
    todas_as_areas: bool = False,
) -> int:
    dados = linhas_painel(conn, todas_as_areas)
    if json_path:
        json_path.write_text(
            json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    linhas = [
        f"# Painel do Radar Qualis — {date.today().isoformat()}",
        "",
        f"Regras de consolidação: {REGRAS_VERSAO}. Pontos: Resolução 02/2025 do "
        "PPG em Saúde Pública (Qualis 2021-2024). "
        + ("Todas as áreas." if todas_as_areas else
           "Só revistas das suas áreas de interesse (`--todas-as-areas` mostra o resto)."),
        "",
    ]
    for chave in ("consolidado", "incerto", "nao_consolidado", None):
        grupo = [d for d in dados if d["veredito"] == chave]
        if not grupo:
            continue
        linhas += [f"## {rotulo_veredito(chave)} ({len(grupo)})", ""]
        linhas += [
            "| Revista | Por quê | Qualis 21-24 | Pontos | Taxa | Acesso aberto |",
            "|---|---|---|---|---|---|",
        ]
        for d in grupo:
            oa = {1: "sim", 0: "não"}.get(d["is_oa"], "n/d")
            linhas.append(
                f"| {d['titulo']} | {d['motivo'] or '—'} | {d['qualis'] or '—'} "
                f"| {d['pontos'] if d['pontos'] is not None else '—'} "
                f"| {d['apc']} | {oa} |"
            )
        linhas.append("")
    texto = "\n".join(linhas)
    if output:
        output.write_text(texto, encoding="utf-8")
        print(f"Painel: {output} ({len(dados)} periódicos)")
    else:
        print(texto)
    return 0

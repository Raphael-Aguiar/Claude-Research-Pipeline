"""Checagem do status de consolidação de QUALQUER periódico, por nome ou ISSN.

Pedido de Raphael (08/12/2026): o Radar deve ter, ele próprio, um recurso
para checar o status (consolidada, incerta, não consolidada) a partir do
nome ou do ISSN. A resposta não depende de a revista estar na base de
periódicos enriquecidos: sai das tabelas locais (Scimago, lista da Scopus,
coleções SciELO, h5, Qualis 2021-2024), sem rede.

- `reindexar_titulos` monta a tabela `titulos` (ISSN, título, título
  normalizado, fonte), usada na busca por nome.
- `irmaos` junta os ISSNs do mesmo periódico (impresso e eletrônico).
- `checar` resolve a consulta e devolve o veredito de cada periódico achado.
- `exportar_indice` grava um JSON com o veredito de todos os periódicos
  conhecidos, para a página de busca do site (radar.sus.wiki.br).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .consolidacao import REGRAS_VERSAO, avaliar, rotulo_veredito
from .db import hoje_iso, normalizar_issn
from .h5 import normalizar_titulo
from .interesse import _config as _config_interesse
from .interesse import avaliar_interesse
from .rank import carregar_pesos

# Ordem de preferência do título exibido (o mais limpo primeiro).
_ORDEM_FONTE = {"base": 0, "scopus": 1, "scielo": 2, "scimago": 3, "qualis": 4}

DDL_TITULOS = """
CREATE TABLE IF NOT EXISTS titulos (
  issn TEXT NOT NULL,
  titulo TEXT NOT NULL,
  titulo_norm TEXT NOT NULL,
  fonte TEXT NOT NULL,              -- base | scopus | scielo | scimago | qualis
  PRIMARY KEY (issn, fonte)
);
CREATE INDEX IF NOT EXISTS idx_titulos_norm ON titulos (titulo_norm);
"""


def reindexar_titulos(conn: sqlite3.Connection) -> int:
    """Remonta a tabela `titulos` a partir de todas as fontes locais."""
    conn.executescript(DDL_TITULOS)
    conn.execute("DELETE FROM titulos")
    linhas: list[tuple[str, str, str, str]] = []
    for r in conn.execute("SELECT issn_l, issns, titulo FROM periodicos"):
        for issn in {r["issn_l"], *json.loads(r["issns"] or "[]")}:
            norm = normalizar_issn(issn)
            if norm and r["titulo"]:
                linhas.append((norm, r["titulo"], normalizar_titulo(r["titulo"]), "base"))
    consultas = {
        "scopus": "SELECT issn, titulo FROM scopus_fontes WHERE titulo IS NOT NULL",
        "scielo": "SELECT issn, titulo FROM scielo_sp WHERE titulo IS NOT NULL "
                  "UNION SELECT issn, titulo FROM scielo_colecoes WHERE titulo IS NOT NULL",
        "scimago": "SELECT issn, titulo FROM scimago_raw WHERE titulo IS NOT NULL",
        "qualis": "SELECT issn, titulo FROM qualis_raw WHERE titulo IS NOT NULL",
    }
    for fonte, sql in consultas.items():
        for r in conn.execute(sql):
            linhas.append((r["issn"], r["titulo"], normalizar_titulo(r["titulo"]), fonte))
    conn.executemany(
        "INSERT OR REPLACE INTO titulos (issn, titulo, titulo_norm, fonte) VALUES (?,?,?,?)",
        linhas,
    )
    conn.commit()
    return conn.execute("SELECT COUNT(*) FROM titulos").fetchone()[0]


def _tem_titulos(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='titulos'"
    ).fetchone() is not None and conn.execute(
        "SELECT 1 FROM titulos LIMIT 1"
    ).fetchone() is not None


def irmaos(conn: sqlite3.Connection, issn: str) -> list[str]:
    """ISSNs do mesmo periódico (impresso, eletrônico), a partir das fontes locais."""
    grupo = {issn}
    for r in conn.execute(
        "SELECT issn_l, issns FROM periodicos WHERE issn_l = ? OR issns LIKE ?",
        (issn, f'%"{issn}"%'),
    ):
        grupo |= {r["issn_l"], *json.loads(r["issns"] or "[]")}
    r = conn.execute("SELECT par FROM scopus_fontes WHERE issn = ?", (issn,)).fetchone()
    if r and r["par"]:
        grupo.add(r["par"])
    for sql in (
        "SELECT o.issn FROM scielo_sp t JOIN scielo_sp o ON o.titulo = t.titulo "
        "WHERE t.issn = ?",
        "SELECT o.issn FROM scielo_colecoes t JOIN scielo_colecoes o "
        "ON o.titulo = t.titulo AND o.colecao = t.colecao WHERE t.issn = ?",
    ):
        for r in conn.execute(sql, (issn,)):
            grupo.add(r["issn"])
    r = conn.execute(
        "SELECT titulo, sjr, h_index, ano FROM scimago_raw WHERE issn = ? "
        "ORDER BY ano DESC LIMIT 1", (issn,),
    ).fetchone()
    if r and r["titulo"]:
        for o in conn.execute(
            "SELECT issn FROM scimago_raw WHERE titulo = ? AND ano = ? "
            "AND sjr IS ? AND h_index IS ?",
            (r["titulo"], r["ano"], r["sjr"], r["h_index"]),
        ):
            grupo.add(o["issn"])
    return sorted(i for i in grupo if normalizar_issn(i))


def _titulo_do_grupo(conn: sqlite3.Connection, issns: list[str]) -> str | None:
    marcas = ",".join("?" * len(issns))
    linhas = conn.execute(
        f"SELECT titulo, fonte FROM titulos WHERE issn IN ({marcas})", issns
    ).fetchall()
    if not linhas:
        return None
    return min(linhas, key=lambda r: _ORDEM_FONTE.get(r["fonte"], 9))["titulo"]


def avaliar_grupo(conn: sqlite3.Connection, issns: list[str], cfg_interesse=None,
                  pontos=None) -> dict:
    """Veredito, Qualis, pontos e área de interesse de um grupo de ISSNs."""
    pontos = pontos if pontos is not None else carregar_pesos().get("pontos_credenciamento", {})
    v = avaliar(conn, issns)
    base = conn.execute(
        f"SELECT issn_l, topicos FROM periodicos WHERE issn_l IN ({','.join('?' * len(issns))})",
        issns,
    ).fetchone()
    dentro, motivo_area = avaliar_interesse(
        conn, base["issn_l"] if base else issns[0], issns,
        json.loads(base["topicos"] or "[]") if base else None, cfg_interesse,
    )
    titulo = _titulo_do_grupo(conn, issns) if _tem_titulos(conn) else None
    return {
        "titulo": titulo or issns[0],
        "conhecido": titulo is not None,
        "issns": issns,
        "veredito": v["veredito"],
        "veredito_rotulo": rotulo_veredito(v["veredito"]),
        "confianca": v["veredito_confianca"],
        "motivo": v["veredito_motivo"],
        "pendencias": v["veredito_pendencias"],
        "scopus_status": v["scopus_status"],
        "qualis": v["qualis_estrato"],
        "pontos": pontos.get(v["qualis_estrato"] or ""),
        "area_interesse": dentro,
        "area_motivo": motivo_area,
        "na_base": base["issn_l"] if base else None,
    }


def resolver(conn: sqlite3.Connection, consulta: str, limite: int = 15) -> list[list[str]]:
    """Consulta (ISSN ou nome) → lista de grupos de ISSNs, o melhor casamento primeiro."""
    issn = normalizar_issn(consulta.strip())
    if issn:
        return [irmaos(conn, issn)]
    if not _tem_titulos(conn):
        reindexar_titulos(conn)
    alvo = normalizar_titulo(consulta)
    if not alvo:
        return []
    achados = conn.execute(
        "SELECT issn, titulo_norm FROM titulos WHERE titulo_norm LIKE ? LIMIT 4000",
        (f"%{alvo}%",),
    ).fetchall()

    def nota(norm: str) -> tuple:
        return (0 if norm == alvo else 1 if norm.startswith(alvo + " ") else 2, len(norm))

    grupos: list[list[str]] = []
    vistos: set[str] = set()
    for r in sorted(achados, key=lambda r: nota(r["titulo_norm"])):
        if r["issn"] in vistos:
            continue
        g = irmaos(conn, r["issn"])
        vistos |= set(g)
        grupos.append(g)
        if len(grupos) >= limite:
            break
    return grupos


def checar(conn: sqlite3.Connection, consulta: str, limite: int = 15) -> list[dict]:
    """Veredito de cada periódico que casa com a consulta (nome ou ISSN)."""
    cfg = _config_interesse()
    pontos = carregar_pesos().get("pontos_credenciamento", {})
    return [avaliar_grupo(conn, g, cfg, pontos) for g in resolver(conn, consulta, limite)]


def texto_checagem(consulta: str, resultados: list[dict]) -> str:
    """Saída para o terminal."""
    if not resultados:
        return (
            f"Nada encontrado para \"{consulta}\" nas bases do Radar (Scopus, Scimago, "
            "SciELO, Qualis 2021-2024). Confira o nome ou tente pelo ISSN."
        )
    marca = {"consolidado": "✅", "incerto": "❓", "nao_consolidado": "❌"}
    linhas = [f"Regras: {REGRAS_VERSAO}", ""]
    for r in resultados:
        qualis = (
            f"{r['qualis']} ({r['pontos']} pontos no credenciamento)"
            if r["qualis"] and r["pontos"] is not None else (r["qualis"] or "sem Qualis 2021-2024")
        )
        linhas += [
            f"{marca.get(r['veredito'], '·')} {r['titulo']}  [{', '.join(r['issns'])}]",
            f"   {r['veredito_rotulo']} (confiança {r['confianca']}): {r['motivo']}",
        ]
        if not r.get("conhecido", True):
            linhas.append(
                "   Este ISSN não aparece em nenhuma base do Radar (Scopus, Scimago, "
                "SciELO, Qualis 2021-2024): confira o número."
            )
        linhas += [f"   Em aberto: {p}" for p in r["pendencias"] if p != r["motivo"]]
        linhas += [
            f"   Qualis 2021-2024: {qualis}",
            f"   Das suas áreas: {'sim' if r['area_interesse'] else 'não'} ({r['area_motivo']})",
            "",
        ]
    return "\n".join(linhas)


def exportar_indice(conn: sqlite3.Connection, destino: Path) -> dict:
    """Grava o veredito de todos os periódicos conhecidos (para a busca do site).

    Formato compacto: {"regras", "gerado_em", "itens": [[titulo, [issns],
    veredito (c|i|n), confianca (a|m|b), motivo, [pendencias], qualis,
    area (1|0), issn_l na base ou ""], ...]}.
    """
    reindexar_titulos(conn)
    cfg = _config_interesse()
    pontos = carregar_pesos().get("pontos_credenciamento", {})
    vistos: set[str] = set()
    itens = []
    cod_v = {"consolidado": "c", "incerto": "i", "nao_consolidado": "n"}
    for r in conn.execute("SELECT DISTINCT issn FROM titulos ORDER BY issn").fetchall():
        if r["issn"] in vistos:
            continue
        grupo = irmaos(conn, r["issn"])
        vistos |= set(grupo)
        d = avaliar_grupo(conn, grupo, cfg, pontos)
        pend = [p for p in d["pendencias"] if p != d["motivo"]][:2]
        itens.append([
            d["titulo"], d["issns"], cod_v[d["veredito"]], d["confianca"][0],
            d["motivo"], pend, d["qualis"] or "", 1 if d["area_interesse"] else 0,
            d["na_base"] or "",
        ])
    destino.write_text(
        json.dumps(
            {"regras": REGRAS_VERSAO, "gerado_em": hoje_iso(), "itens": itens},
            ensure_ascii=False, separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    return {"periodicos": len(itens), "bytes": destino.stat().st_size}

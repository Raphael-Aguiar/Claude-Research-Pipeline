"""Filtro por área de interesse: quais periódicos dialogam com as áreas de Raphael.

Pedido de Raphael (07/12/2026): o Radar deve esconder, por padrão, revistas
de áreas sem diálogo com a dele (imunologia, microbiologia etc.); quando um
trabalho de fronteira menos óbvia pedir (ex.: aprendizado de máquina em
endocrinologia), a revista aparece naquele caso, pela busca do tema.

A definição das áreas fica em pesos.yaml (`areas_de_interesse`), para ser
ajustada sem mexer no código. Regra, na ordem:

1. ISSN em `nunca` → fora; ISSN em `sempre` → dentro.
2. Revista de lista de curadoria ou da coleção SciELO Saúde Pública → dentro.
3. Com categorias (as do Scimago; as da lista da Scopus só quando o Scimago
   não tem nenhuma): dentro se há uma categoria `decisiva` (ex.: Health
   Policy, Health Informatics, Education, Artificial Intelligence); dentro
   se há categoria de interesse e elas não são minoria diante das de fora
   (as `neutras`, como Medicine (miscellaneous), não contam); dentro também
   se só há neutras (revista médica geral ou multidisciplinar). Senão, fora.
   "General X" e "X (miscellaneous)" contam como uma categoria só.
4. Sem categoria nenhuma (revista fora da Scopus): dentro se um dos três
   primeiros tópicos do OpenAlex casa com `topicos`; senão, fora.

O filtro não apaga nada: `area_interesse` é só uma coluna. O `recommend`
traz de volta a revista de fora que apareceu na busca daquele tema.
"""

from __future__ import annotations

import json
import sqlite3

from .db import (categorias_para_issns, em_scielo_sp, scopus_para_issns,
                 upsert_periodico)
from .rank import carregar_pesos


def _norm(nome: str) -> str:
    """Nome de categoria comparável: minúsculas; "General X" = "X (miscellaneous)"."""
    n = " ".join((nome or "").lower().split())
    if n.startswith("general "):
        n = n[len("general "):]
    if n.endswith(" (miscellaneous)"):
        n = n[: -len(" (miscellaneous)")]
    return n


def _config() -> dict:
    cfg = carregar_pesos().get("areas_de_interesse", {})
    return {
        "decisivas": {_norm(c) for c in cfg.get("decisivas", [])},
        "categorias": {_norm(c) for c in cfg.get("categorias", [])}
        | {_norm(c) for c in cfg.get("decisivas", [])},
        "neutras": {_norm(c) for c in cfg.get("neutras", [])},
        "topicos": [_norm(t) for t in cfg.get("topicos", [])],
        "sempre": set(cfg.get("sempre", []) or []),
        "nunca": set(cfg.get("nunca", []) or []),
    }


def avaliar_interesse(
    conn: sqlite3.Connection, issn_l: str, issns: list[str],
    topicos: list[str] | None = None, cfg: dict | None = None,
) -> tuple[bool, str]:
    """(dentro, motivo) para um periódico. Não grava."""
    cfg = cfg or _config()
    todos = {issn_l, *issns}
    if todos & cfg["nunca"]:
        return False, "Marcada à mão como fora das suas áreas."
    if todos & cfg["sempre"]:
        return True, "Marcada à mão como das suas áreas."
    if conn.execute(
        "SELECT 1 FROM curados WHERE issn_l = ?", (issn_l,)
    ).fetchone():
        return True, "Está em lista de curadoria."
    if em_scielo_sp(conn, list(todos)) is not None:
        return True, "Coleção SciELO Saúde Pública."

    nomes: dict[str, str] = {}
    for r in categorias_para_issns(conn, list(todos)):
        nomes.setdefault(_norm(r["categoria"]), r["categoria"])
    linha = scopus_para_issns(conn, list(todos)) if not nomes else None
    if linha is not None:
        for _, nome in json.loads(linha["asjc"] or "[]"):
            if nome:
                nomes.setdefault(_norm(nome), nome)

    if nomes:
        interesse = sorted(v for k, v in nomes.items() if k in cfg["categorias"])
        fora = sorted(
            v for k, v in nomes.items()
            if k not in cfg["categorias"] and k not in cfg["neutras"]
        )
        decisivas = sorted(v for k, v in nomes.items() if k in cfg["decisivas"])
        if decisivas:
            return True, "Categoria de interesse: " + ", ".join(decisivas[:3]) + "."
        if interesse and len(interesse) >= len(fora):
            return True, "Categoria de interesse: " + ", ".join(interesse[:3]) + "."
        if not interesse and not fora:
            return True, "Revista geral: " + ", ".join(sorted(nomes.values())[:3]) + "."
        return False, "Categorias fora das suas áreas: " + ", ".join(fora[:4]) + "."

    for topico in (topicos or [])[:3]:
        t = _norm(topico)
        if any(chave in t for chave in cfg["topicos"]):
            return True, f"Tópico de interesse (OpenAlex): {topico}."
    if topicos:
        return False, "Sem categoria na Scopus; tópicos fora das suas áreas: " + ", ".join(topicos[:3]) + "."
    return False, "Sem categoria nem tópico para avaliar."


def aplicar_interesse(conn: sqlite3.Connection, issn_l: str, cfg: dict | None = None) -> bool:
    """Avalia e grava `area_interesse` e `area_motivo` de um periódico."""
    row = conn.execute(
        "SELECT issns, topicos FROM periodicos WHERE issn_l = ?", (issn_l,)
    ).fetchone()
    if row is None:
        return False
    dentro, motivo = avaliar_interesse(
        conn, issn_l, json.loads(row["issns"] or "[]"),
        json.loads(row["topicos"] or "[]"), cfg,
    )
    upsert_periodico(conn, issn_l, area_interesse=1 if dentro else 0, area_motivo=motivo)
    return dentro


def aplicar_todos(conn: sqlite3.Connection) -> dict:
    """Reavalia a área de interesse de toda a base, sem rede."""
    cfg = _config()
    dentro = fora = 0
    for r in conn.execute("SELECT issn_l FROM periodicos").fetchall():
        if aplicar_interesse(conn, r["issn_l"], cfg):
            dentro += 1
        else:
            fora += 1
    conn.commit()
    return {"dentro": dentro, "fora": fora}

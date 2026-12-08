"""Ingestão da coleção SciELO Saúde Pública (Porta B da Área 22).

Fonte: articlemeta (coleção 'spa'), lista estável de ~20 periódicos.
O JSON é gerado uma vez (data/journals/raw/scielo_saude_publica.json) e
ingerido aqui. Membership é necessária para a Porta B; o limiar de h5 >
percentil 60 (Google Scholar Metrics) permanece verificação MANUAL —
não há API para o h5.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .db import hoje_iso, normalizar_issn

FONTE = "Coleção SciELO Saúde Pública (articlemeta, coleção 'spa')"


def ingerir_scielo_sp(conn: sqlite3.Connection, arquivo: Path) -> dict:
    """Carrega o JSON da coleção SciELO Saúde Pública em scielo_sp."""
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    agora = hoje_iso()
    registros = []
    for j in dados:
        titulo = j.get("titulo")
        for issn in j.get("issns", [j.get("issn")]):
            norm = normalizar_issn(issn)
            if norm:
                registros.append((norm, titulo, FONTE, agora))
    conn.executemany(
        "INSERT OR REPLACE INTO scielo_sp (issn, titulo, fonte, ingerido_em) "
        "VALUES (?,?,?,?)",
        registros,
    )
    conn.commit()
    return {"issns": len(registros), "periodicos": len(dados)}


ARTICLEMETA = "http://articlemeta.scielo.org/api/v1/journal"
NOMES_COLECAO = {"scl": "SciELO Brasil", "spa": "SciELO Saúde Pública"}


def baixar_colecao(colecao: str, destino: Path, pausa: float = 0.15) -> dict:
    """Baixa do articlemeta a lista de periódicos de uma coleção SciELO.

    Grava um JSON [{issn, titulo, issns, situacao}] em `destino`. Uma
    chamada por periódico (a lista de identificadores não traz o título).
    """
    import time

    import requests

    r = requests.get(
        f"{ARTICLEMETA}/identifiers/", params={"collection": colecao, "limit": 2000},
        timeout=60,
    )
    r.raise_for_status()
    codigos = [o["code"] for o in r.json()["objects"]]
    saida = []
    for codigo in codigos:
        rj = requests.get(
            f"{ARTICLEMETA}/", params={"collection": colecao, "issn": codigo},
            timeout=60,
        )
        rj.raise_for_status()
        dados = rj.json()
        j = dados[0] if isinstance(dados, list) and dados else dados
        if not j:
            continue
        titulo = (j.get("v100") or [{}])[0].get("_")
        status = (j.get("v50") or [{}])[0].get("_")
        saida.append({
            "issn": codigo,
            "titulo": titulo,
            "issns": j.get("issns") or [codigo],
            "situacao": "corrente" if status == "C" else "encerrado",
        })
        time.sleep(pausa)
    destino.write_text(
        json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return {"colecao": colecao, "periodicos": len(saida)}


def ingerir_colecao(conn: sqlite3.Connection, arquivo: Path, colecao: str) -> dict:
    """Carrega o JSON de uma coleção SciELO em scielo_colecoes."""
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    agora = hoje_iso()
    fonte = f"Coleção {NOMES_COLECAO.get(colecao, colecao)} (articlemeta, coleção '{colecao}')"
    registros = []
    for j in dados:
        for issn in j.get("issns", [j.get("issn")]):
            norm = normalizar_issn(issn)
            if norm:
                registros.append(
                    (norm, j.get("titulo"), colecao, j.get("situacao"), fonte, agora)
                )
    conn.execute("DELETE FROM scielo_colecoes WHERE colecao = ?", (colecao,))
    conn.executemany(
        "INSERT OR REPLACE INTO scielo_colecoes (issn, titulo, colecao, situacao, "
        "fonte, ingerido_em) VALUES (?,?,?,?,?,?)",
        registros,
    )
    conn.commit()
    return {"issns": len(registros), "periodicos": len(dados)}


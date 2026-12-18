"""CiteScore oficial pela Serial Title API da Elsevier (melhoria 4 da revisão
de 07/12/2026, feita em 18/12/2026).

A planilha da Scopus com CiteScore não se baixa mais; a API devolve, por ISSN,
o CiteScore e o percentil em cada categoria (ASJC) da revista. O percentil de
cada categoria vai para `percentis_oficiais` (base 'scopus'), que vence a
aproximação pelo quartil do Scimago em `consolidacao.avaliar`; o resultado de
cada busca (inclusive "sem CiteScore") fica em `citescore_busca`.

Chave: variável ELSEVIER_API_KEY, lida de ~/.config/elsevier/api.env (VPS) ou do
ambiente. Nunca é impressa nem gravada. Limite da Elsevier: 20.000 chamadas por
semana nessa chave; aqui há pausa entre chamadas.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

import requests

from . import db as jdb

URL = "https://api.elsevier.com/content/serial/title/issn/{issn}"
ARQUIVO_CHAVE = Path.home() / ".config" / "elsevier" / "api.env"
PAUSA = 0.35
FONTE_PREFIXO = "API Serial Title da Elsevier"

SCHEMA = """
CREATE TABLE IF NOT EXISTS citescore_busca (
  issn_l TEXT PRIMARY KEY,
  issn_usado TEXT,
  resultado TEXT NOT NULL,          -- ok | sem_citescore | nao_encontrado
  ano INTEGER,
  citescore REAL,
  categorias TEXT,                  -- JSON: [{categoria, codigo, percentil, posicao}]
  fonte TEXT,
  buscado_em TEXT NOT NULL
);
"""


def ler_chave() -> str:
    chave = os.environ.get("ELSEVIER_API_KEY")
    if not chave and ARQUIVO_CHAVE.exists():
        for linha in ARQUIVO_CHAVE.read_text().splitlines():
            if linha.startswith("ELSEVIER_API_KEY="):
                chave = linha.split("=", 1)[1].strip().strip("\"'")
    if not chave:
        raise RuntimeError("ELSEVIER_API_KEY ausente (esperada em ~/.config/elsevier/api.env)")
    return chave


def _lista(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def interpretar(resposta: dict) -> dict | None:
    """Extrai o CiteScore e os percentis por categoria do JSON da API.

    Usa o ano mais recente com status "Complete" que traga percentil; o
    CiteScore parcial do ano corrente (In-Progress) não vale. Devolve None se
    a revista não está na resposta; `categorias` vazio se não há CiteScore.
    """
    entradas = _lista((resposta.get("serial-metadata-response") or {}).get("entry"))
    if not entradas or "error" in entradas[0]:
        return None
    e = entradas[0]
    nomes = {str(a.get("@code")): a.get("$") for a in _lista(e.get("subject-area"))}
    melhor = None
    infos = (e.get("citeScoreYearInfoList") or {})
    for ano_info in _lista(infos.get("citeScoreYearInfo")):
        if ano_info.get("@status") != "Complete":
            continue
        ano = int(ano_info["@year"])
        for lst in _lista(ano_info.get("citeScoreInformationList")):
            for ci in _lista(lst.get("citeScoreInfo")):
                if ci.get("docType", "all") != "all" or not ci.get("citeScore"):
                    continue
                cats = []
                for r in _lista(ci.get("citeScoreSubjectRank")):
                    cod = str(r.get("subjectCode"))
                    if r.get("percentile") in (None, ""):
                        continue
                    cats.append({"categoria": nomes.get(cod) or cod, "codigo": cod,
                                 "percentil": float(r["percentile"]),
                                 "posicao": r.get("rank")})
                if cats and (melhor is None or ano > melhor["ano"]):
                    melhor = {"ano": ano, "citescore": float(ci["citeScore"]), "categorias": cats}
    return {"titulo": e.get("dc:title"), "issn": e.get("prism:issn"),
            "ano": melhor["ano"] if melhor else None,
            "citescore": melhor["citescore"] if melhor else None,
            "categorias": melhor["categorias"] if melhor else []}


def consultar(issn: str, chave: str, sessao: requests.Session | None = None) -> dict | None:
    """Uma chamada à API. None = revista não encontrada. Erro de rede/limite levanta."""
    s = sessao or requests
    for tentativa in range(4):
        r = s.get(URL.format(issn=issn.replace("-", "")),
                  params={"view": "CITESCORE"},
                  headers={"X-ELS-APIKey": chave, "Accept": "application/json"},
                  timeout=60)
        if r.status_code == 404:
            return None
        if r.status_code in (429, 500, 502, 503):
            time.sleep(10 * (tentativa + 1))
            continue
        if r.status_code in (401, 403):
            raise RuntimeError(f"Elsevier recusou a chave (HTTP {r.status_code})")
        r.raise_for_status()
        return interpretar(r.json())
    raise RuntimeError("API da Elsevier indisponível depois de 4 tentativas")


def gravar(conn: sqlite3.Connection, issn_l: str, issn_usado: str | None,
           dado: dict | None) -> str:
    """Grava o resultado de uma busca e os percentis por categoria."""
    conn.execute("DELETE FROM percentis_oficiais WHERE issn = ? AND fonte LIKE ?",
                 (issn_l, FONTE_PREFIXO + "%"))
    if dado is None:
        resultado, ano, cs, cats = "nao_encontrado", None, None, []
    elif not dado["categorias"]:
        resultado, ano, cs, cats = "sem_citescore", None, None, []
    else:
        resultado, ano, cs, cats = "ok", dado["ano"], dado["citescore"], dado["categorias"]
    fonte = f"{FONTE_PREFIXO}, CiteScore {ano}" if ano else FONTE_PREFIXO
    for c in cats:
        conn.execute(
            "INSERT OR REPLACE INTO percentis_oficiais (issn, base, categoria, "
            "percentil, ano, fonte, verificado_em) VALUES (?,?,?,?,?,?,?)",
            (issn_l, "scopus", c["categoria"], c["percentil"], ano, fonte, jdb.hoje_iso()))
    conn.execute(
        "INSERT OR REPLACE INTO citescore_busca (issn_l, issn_usado, resultado, ano, "
        "citescore, categorias, fonte, buscado_em) VALUES (?,?,?,?,?,?,?,?)",
        (issn_l, issn_usado, resultado, ano, cs, json.dumps(cats, ensure_ascii=False),
         fonte, jdb.hoje_iso()))
    return resultado


def buscar_todos(conn: sqlite3.Connection, issn_l_lista: list[str] | None = None,
                 pausa: float = PAUSA, verboso: bool = True) -> dict:
    """Busca o CiteScore de cada revista do banco (ISSN-L e, se preciso, os demais)."""
    conn.executescript(SCHEMA)
    chave = ler_chave()
    sessao = requests.Session()
    linhas = conn.execute("SELECT issn_l, issns FROM periodicos ORDER BY issn_l").fetchall()
    if issn_l_lista:
        linhas = [r for r in linhas if r["issn_l"] in set(issn_l_lista)]
    cont = {"ok": 0, "sem_citescore": 0, "nao_encontrado": 0}
    for i, row in enumerate(linhas, 1):
        issns = json.loads(row["issns"] or "[]")
        candidatos = [row["issn_l"], *[x for x in issns if x != row["issn_l"]]]
        melhor, usado = None, None
        for issn in candidatos:
            dado = consultar(issn, chave, sessao)
            time.sleep(pausa)
            if dado is not None and dado["categorias"]:
                melhor, usado = dado, issn
                break
            if dado is not None and melhor is None:
                melhor, usado = dado, issn
        cont[gravar(conn, row["issn_l"], usado, melhor)] += 1
        if i % 50 == 0:
            conn.commit()
            if verboso:
                print(f"  CiteScore: {i}/{len(linhas)} revistas ({cont})", flush=True)
    conn.commit()
    return cont

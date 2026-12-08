"""Índice h5 do Google Scholar Metrics (via SciELO da regra da Área 22).

O Google Scholar não tem interface de programação. As listas públicas
"Principais publicações" por idioma (100 títulos cada) trazem o h5 e a
mediana h5; para as revistas brasileiras de saúde coletiva a lista em
português cobre todas as que passam do corte de 25. Revista que publica
em português e não aparece na lista tem h5 abaixo do 100º colocado.

Fluxo: `capturar_lista` lê a página → `resolver_issns` casa os títulos
com ISSN (coleções SciELO, depois Qualis) → CSV em data/journals/raw/,
revisável à mão → `ingerir_h5` carrega o CSV. A ingestão nunca adivinha:
linha sem ISSN no CSV é ignorada.
"""

from __future__ import annotations

import csv
import html
import re
import sqlite3
import unicodedata
from pathlib import Path

from .db import hoje_iso, normalizar_issn

URL_LISTA = "https://scholar.google.com/citations?view_op=top_venues&hl=pt-BR&vq={idioma}"
NOMES_LISTA = {"pt": "top 100 em português", "es": "top 100 em espanhol"}
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36"
)
_LINHA = re.compile(
    r'<td class="gsc_mvt_t">(.*?)</td><td class="gsc_mvt_n">.*?>(\d+)</a></td>'
    r'<td class="gsc_mvt_n">.*?>(\d+)<',
    re.S,
)


def analisar_pagina(pagina: str) -> list[dict]:
    """Extrai (titulo, h5, mediana) do HTML de uma lista do Scholar Metrics."""
    return [
        {
            "titulo": html.unescape(re.sub(r"<[^>]+>", "", t)).strip(),
            "h5": int(h5),
            "h5_mediana": int(med),
        }
        for t, h5, med in _LINHA.findall(pagina)
    ]


def capturar_lista(idioma: str) -> list[dict]:
    """Baixa e analisa a lista do idioma ('pt', 'es'). Falha se vier vazia."""
    import requests

    r = requests.get(
        URL_LISTA.format(idioma=idioma), headers={"User-Agent": _UA}, timeout=40
    )
    r.raise_for_status()
    itens = analisar_pagina(r.text)
    if not itens:
        raise RuntimeError(
            "Lista do Google Scholar Metrics veio vazia (bloqueio ou mudança de página)."
        )
    for i in itens:
        i["lista"] = NOMES_LISTA.get(idioma, idioma)
    return itens


def normalizar_titulo(titulo: str) -> str:
    """Minúsculas, sem acento, sem parênteses nem pontuação, '&' vira 'e'."""
    t = re.sub(r"\([^)]*\)", " ", titulo or "")
    t = t.replace("&", " e ")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _indice_titulos(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """[(titulo_normalizado, issn, origem)], SciELO primeiro, depois Qualis."""
    indice: list[tuple[str, str, str]] = []
    for r in conn.execute("SELECT issn, titulo FROM scielo_sp"):
        indice.append((normalizar_titulo(r["titulo"]), r["issn"], "scielo"))
    for r in conn.execute("SELECT issn, titulo FROM scielo_colecoes"):
        indice.append((normalizar_titulo(r["titulo"]), r["issn"], "scielo"))
    for r in conn.execute("SELECT issn, titulo FROM qualis_raw"):
        indice.append((normalizar_titulo(r["titulo"]), r["issn"], "qualis"))
    return indice


def resolver_issns(conn: sqlite3.Connection, itens: list[dict]) -> list[dict]:
    """Acrescenta 'issn' e 'casou_com' a cada item, quando o casamento é único.

    Ordem: título idêntico no SciELO; título idêntico no Qualis; prefixo
    único no SciELO (ex.: "Physis" ↔ "Physis: Revista de Saúde Coletiva").
    Sem casamento único, o ISSN fica vazio para revisão manual.
    """
    indice = _indice_titulos(conn)
    for item in itens:
        alvo = normalizar_titulo(item["titulo"])
        item.setdefault("issn", "")
        item.setdefault("casou_com", "")
        if not alvo:
            continue
        for origem in ("scielo", "qualis"):
            iguais = {i for t, i, o in indice if o == origem and t == alvo}
            if iguais:
                item["issn"] = sorted(iguais)[0]
                item["casou_com"] = f"título idêntico ({origem})"
                break
        if item["issn"]:
            continue
        prefixos = {
            (t, i) for t, i, o in indice
            if o == "scielo" and (t.startswith(alvo + " ") or alvo.startswith(t + " "))
        }
        titulos = {t for t, _ in prefixos}
        if len(titulos) == 1:
            item["issn"] = sorted(i for _, i in prefixos)[0]
            item["casou_com"] = f"prefixo único no SciELO ({titulos.pop()})"
    return itens


CAMPOS = ["titulo", "h5", "h5_mediana", "issn", "casou_com", "lista", "capturado_em"]


def salvar_csv(itens: list[dict], destino: Path) -> None:
    hoje = hoje_iso()
    with open(destino, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        for i in itens:
            w.writerow({**{c: i.get(c, "") for c in CAMPOS},
                        "capturado_em": i.get("capturado_em") or hoje})


def ingerir_h5(conn: sqlite3.Connection, arquivo: Path) -> dict:
    """Carrega um CSV de h5 (colunas CAMPOS). Linha sem ISSN é ignorada."""
    fonte = f"Google Scholar Metrics, lista pública ({arquivo.name})"
    lidos = gravados = 0
    with open(arquivo, encoding="utf-8", newline="") as f:
        for linha in csv.DictReader(f):
            lidos += 1
            issn = normalizar_issn(linha.get("issn"))
            if not issn or not (linha.get("h5") or "").isdigit():
                continue
            conn.execute(
                "INSERT OR REPLACE INTO h5_google (issn, titulo, h5, h5_mediana, "
                "lista, fonte, capturado_em) VALUES (?,?,?,?,?,?,?)",
                (issn, linha["titulo"], int(linha["h5"]),
                 int(linha["h5_mediana"]) if (linha.get("h5_mediana") or "").isdigit() else None,
                 linha.get("lista"), fonte, linha.get("capturado_em") or hoje_iso()),
            )
            gravados += 1
    conn.commit()
    return {"linhas": lidos, "gravados": gravados, "sem_issn": lidos - gravados}

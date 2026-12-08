"""Ingestão da lista pública de fontes da Scopus (Scopus Source List).

Fonte: planilha "ext_list_<mês>_<ano>.xlsx", publicada pela Elsevier em
https://www.elsevier.com/products/scopus/content (sem login). Ela diz se o
periódico está na Scopus (ativo, inativo ou descontinuado) e quais são as
categorias ASJC oficiais. NÃO traz o CiteScore nem o percentil: esses só
saem de scopus.com/sources, com acesso institucional.

Para a regra da Área 22, a lista responde a duas perguntas que o Scimago
não respondia: "a revista está mesmo na Scopus?" e "ela tem categoria de
saúde na classificação oficial?".
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .db import hoje_iso, normalizar_issn


def _issn(valor) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    if texto.isdigit() or (texto[:-1].isdigit() and texto[-1] in "Xx"):
        texto = texto.zfill(8)
    return normalizar_issn(texto)


def _nomes_asjc(wb) -> dict[str, str]:
    """Mapa código ASJC → nome, lido da aba de classificação."""
    nomes: dict[str, str] = {}
    for ws in wb.worksheets:
        if "ASJC" not in ws.title:
            continue
        for row in ws.iter_rows(values_only=True):
            celulas = [c for c in row if c is not None]
            if len(celulas) < 2:
                continue
            codigo = str(celulas[0]).strip().split(".")[0]
            if codigo.isdigit() and len(codigo) == 4:
                nomes[codigo] = str(celulas[1]).strip()
    return nomes


def ingerir_fontes(conn: sqlite3.Connection, xlsx: Path) -> dict:
    """Carrega a lista de fontes da Scopus em scopus_fontes (substitui tudo)."""
    import openpyxl

    wb = openpyxl.load_workbook(str(xlsx), read_only=True)
    nomes = _nomes_asjc(wb)
    ws = next(w for w in wb.worksheets if w.title.startswith("Scopus Sources"))
    fonte = f"Scopus Source List ({ws.title.replace('Scopus Sources', '').strip()}), {xlsx.name}"
    agora = hoje_iso()

    linhas = ws.iter_rows(values_only=True)
    cab = [str(c or "").strip() for c in next(linhas)]

    def col(prefixo: str) -> int:
        return next(i for i, c in enumerate(cab) if c.startswith(prefixo))

    c_tit, c_issn, c_eissn = col("Source Title"), col("ISSN"), col("EISSN")
    c_ativo, c_cob = col("Active or Inactive"), col("Coverage")
    c_desc, c_tipo = col("Titles Discontinued"), col("Source Type")
    c_asjc = col("All Science Journal Classification")
    c_lang, c_oa, c_pub = col("Article Language"), col("Open Access Status"), col("Publisher")

    registros = []
    fontes = 0
    for row in linhas:
        if not row or row[c_tit] is None:
            continue
        codigos = [
            c.strip() for c in str(row[c_asjc] or "").replace(",", ";").split(";")
            if c.strip()
        ]
        asjc = json.dumps(
            [[c, nomes.get(c, "")] for c in codigos], ensure_ascii=False
        )
        ativo = 1 if str(row[c_ativo] or "").strip().lower() == "active" else 0
        descont = 1 if str(row[c_desc] or "").strip() else 0
        fontes += 1
        par = [i for i in (_issn(row[c_issn]), _issn(row[c_eissn])) if i]
        for issn in par:
            outro = next((i for i in par if i != issn), None)
            registros.append((
                issn, str(row[c_tit]).strip(), ativo, descont,
                str(row[c_cob] or "").strip() or None,
                str(row[c_tipo] or "").strip() or None,
                asjc, fonte, agora, outro,
                str(row[c_lang] or "").strip() or None,
                str(row[c_oa] or "").strip() or None,
                str(row[c_pub] or "").strip() or None,
            ))

    conn.execute("DELETE FROM scopus_fontes")
    conn.executemany(
        "INSERT OR REPLACE INTO scopus_fontes (issn, titulo, ativo, descontinuado, "
        "cobertura, tipo, asjc, fonte, ingerido_em, par, idiomas, acesso_aberto, editora) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        registros,
    )
    conn.commit()
    return {"fontes": fontes, "issns": len(registros), "categorias_asjc": len(nomes)}

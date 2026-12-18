"""Rotina agendada do Radar Qualis (melhoria 6 da revisão de 07/12/2026).

Roda na VPS, onde mora o banco único, em 15/01 e 15/07 (crontab, com ping
ao Healthchecks pelo atlas-ping; aviso só se falhar):

1. Scimago: se o pacote sjrdata já publicou uma edição com ano de dados
   mais novo que o do banco, baixa o parquet, gera os CSVs de categorias
   e de SJR em data/journals/raw/ e os ingere (edição nova sai em junho).
2. Renova os dados vencidos de cada revista (OpenAlex, DOAJ, MEDLINE),
   pelo cache: só toca o que passou do prazo (TTL em config.py).
2b. CiteScore: percentil oficial por categoria de todas as revistas, pela API da
   Elsevier (citescore.py); vence o quartil do Scimago no veredito.
3. Reaplica as regras (vereditos, áreas de interesse, índice da checagem).

Última linha: ROTINA-RADAR-QUALIS: ok ... (o inventário de automações
confere essa linha no log).
"""

from __future__ import annotations

import csv
import re
import sqlite3
from datetime import date
from pathlib import Path

import requests

from .config import RAW_DIR

URL_PARQUET = ("https://raw.githubusercontent.com/ikashnitsky/sjrdata/main/"
               "data-raw/sjr-journal/sjr_journals-{edicao}.parquet")


def ano_scimago_no_banco(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COALESCE(MAX(ano), 0) FROM scimago_categorias").fetchone()[0]


def baixar_edicao(edicao: int, destino_dir: Path = RAW_DIR) -> Path | None:
    """Baixa o parquet da edição, se publicado. None se ainda não saiu."""
    url = URL_PARQUET.format(edicao=edicao)
    if requests.head(url, timeout=30, allow_redirects=True).status_code != 200:
        return None
    destino = destino_dir / f"sjr_journals-{edicao}.parquet"
    with requests.get(url, timeout=300, stream=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for bloco in r.iter_content(1 << 20):
                f.write(bloco)
    return destino


def parquet_para_csvs(parquet: Path, destino_dir: Path = RAW_DIR) -> tuple[int, Path, Path]:
    """Gera scimago_categorias_<ano>.csv e sjr_<ano>.csv do último ano de dados."""
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    t = pq.read_table(parquet, columns=["year", "issn", "title", "sjr",
                                         "sjr_best_quartile", "h_index", "categories"])
    ano = int(pc.max(t.column("year")).as_py())
    linhas = t.filter(pc.equal(t.column("year"), ano)).to_pylist()
    cats_csv = destino_dir / f"scimago_categorias_{ano}.csv"
    sjr_csv = destino_dir / f"sjr_{ano}.csv"
    with open(cats_csv, "w", newline="", encoding="utf-8") as fc, \
         open(sjr_csv, "w", newline="", encoding="utf-8") as fs:
        wc, ws = csv.writer(fc), csv.writer(fs)
        wc.writerow(["issn", "categoria", "quartil", "ano"])
        ws.writerow(["issn", "titulo", "sjr", "quartil", "h_index", "ano"])
        for r in linhas:
            issns = [i.strip() for i in (r["issn"] or "").split(",") if len(i.strip()) == 8]
            issns = [f"{i[:4]}-{i[4:]}" for i in issns]
            for issn in issns:
                ws.writerow([issn, r["title"] or "", r["sjr"] if r["sjr"] is not None else "",
                             r["sjr_best_quartile"] or "", int(r["h_index"]) if r["h_index"] else "", ano])
                for parte in (r["categories"] or "").split(";"):
                    m = re.match(r"\s*(.+?)\s*\((Q[1-4])\)\s*$", parte)
                    if m:
                        wc.writerow([issn, m.group(1), m.group(2), ano])
    return ano, cats_csv, sjr_csv


def rodar(conn: sqlite3.Connection, sem_rede: bool = False) -> dict:
    from .checar import exportar_indice
    from .config import DB_PATH
    from .consolidacao import recalcular_todos
    from .enrich import enriquecer
    from .interesse import aplicar_todos
    from .scimago import ingerir_categorias, ingerir_scimago

    res: dict = {"scimago": "sem edição nova"}
    if not sem_rede:
        no_banco = ano_scimago_no_banco(conn)
        for edicao in (date.today().year, date.today().year - 1):
            if edicao - 1 <= no_banco:  # a edição E traz dados de E-1
                continue
            parquet = baixar_edicao(edicao)
            if not parquet:
                continue
            ano, cats_csv, sjr_csv = parquet_para_csvs(parquet)
            parquet.unlink()           # 48 MB; os CSVs bastam e ficam em raw/
            if ano > no_banco:
                c = ingerir_categorias(conn, cats_csv)
                s = ingerir_scimago(conn, sjr_csv)
                res["scimago"] = (f"edição {edicao} (dados de {ano}): {c['linhas']} linhas de "
                                  f"categoria, {s['gravados']} de SJR")
            break
        print(f"Scimago: {res['scimago']}")
        from .citescore import buscar_todos
        print("CiteScore oficial pela API da Elsevier (todas as revistas)...")
        res["citescore"] = buscar_todos(conn)
        print(f"CiteScore: {res['citescore']}")
        print("Renovando dados vencidos das revistas (só o que passou do prazo)...")
        from . import enrich
        enrich.PAUSA_ENTRE_CHAMADAS = 1.0   # em lote, 0,15 s dá erro 429 no OpenAlex
        rc = enriquecer(conn, issns=[], todos=True, refresh=False)
        if rc:
            raise RuntimeError(f"enrich terminou com código {rc}")
    contagem = recalcular_todos(conn)
    area = aplicar_todos(conn)
    indice = exportar_indice(conn, DB_PATH.parent / "indice_checagem.json")
    res.update({k: contagem.get(k, 0) for k in ("consolidado", "incerto", "nao_consolidado")})
    res["areas"] = f"{area['dentro']} dentro, {area['fora']} fora"
    res["indice"] = indice["periodicos"]
    return res

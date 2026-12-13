"""Carrega na base as revistas do Qualis 2021-2024 de uma área (13/12/2026).

Melhoria 2 da revisão de 07/12/2026: a descoberta só achava revista que
publicou artigo parecido em inglês, e ficavam de fora revistas brasileiras
que Raphael acabou usando (RECIIS, Revista Brasileira de Enfermagem).
Seleção, reproduzível:

1. Qualis 2021-2024 nos estratos pedidos (padrão A1 a B1) e com produção na
   área pedida (padrão Saúde Coletiva), juntando ISSN impresso e eletrônico
   (`checar.irmaos`);
2. só as que ainda não estão em `periodicos`;
3. só as das áreas de interesse (`interesse.avaliar_interesse`): com
   categoria do Scimago ou da Scopus decide a categoria; sem categoria, os
   tópicos do OpenAlex (consulta individual, sem custo de cota).

As que passam são enriquecidas como qualquer revista (`enrich`). As de fora
das áreas continuam consultáveis pelo `checar` e não entram na base. Tudo
vai para um CSV de auditoria.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .apis import openalex_sources
from .checar import irmaos
from .config import DB_PATH
from .db import categorias_para_issns, connect, init_db, scopus_para_issns
from .interesse import _config, avaliar_interesse

ESTRATOS_PADRAO = ("A1", "A2", "A3", "A4", "B1")
AREA_PADRAO = "SAÚDE COLETIVA"


def selecionar(conn: sqlite3.Connection, estratos=ESTRATOS_PADRAO,
               area: str = AREA_PADRAO) -> tuple[list[dict], dict]:
    """Grupos de ISSN do Qualis na área e estratos pedidos; marca os que já estão na base."""
    na_base: set[str] = set()
    for r in conn.execute("SELECT issn_l, issns FROM periodicos"):
        na_base.add(r["issn_l"])
        na_base.update(json.loads(r["issns"] or "[]"))
    grupos, vistos = [], set()
    for r in conn.execute("SELECT issn, titulo, estrato, areas FROM qualis_raw ORDER BY issn"):
        try:
            areas = {a.upper() for a in json.loads(r["areas"] or "[]")}
        except ValueError:
            areas = set()
        if r["estrato"] not in estratos or area not in areas:
            continue
        if r["issn"] in vistos:
            continue
        irm = set(irmaos(conn, r["issn"])) | {r["issn"]}
        vistos |= irm
        grupos.append({"issn": r["issn"], "irmaos": sorted(irm), "titulo": r["titulo"],
                       "estrato": r["estrato"], "na_base": bool(irm & na_base)})
    resumo = {"grupos": len(grupos), "ja_na_base": sum(g["na_base"] for g in grupos)}
    return grupos, resumo


def ampliar(db_path: Path | str = DB_PATH, estratos=ESTRATOS_PADRAO, area: str = AREA_PADRAO,
            auditoria: Path | None = None, paralelo: int = 6, limite: int | None = None,
            email: str = "") -> dict:
    from .enrich import Contador, enriquecer_um, get_api_config

    conn = connect(db_path)
    init_db(conn)
    cfg = _config()
    grupos, resumo = selecionar(conn, estratos, area)
    faltam = [g for g in grupos if not g["na_base"]]
    if limite:
        faltam = faltam[:limite]

    # Área de interesse: com categoria, decide sem rede; sem categoria, tópicos do OpenAlex.
    def _decidir(g: dict) -> dict:
        c = connect(db_path)
        try:
            tem_cat = bool(categorias_para_issns(c, g["irmaos"])) or \
                scopus_para_issns(c, g["irmaos"]) is not None
            topicos: list[str] = []
            if not tem_cat:
                for issn in g["irmaos"]:
                    try:
                        src = openalex_sources.buscar_source_por_issn(issn, email=email)
                    except Exception:  # rede: fica sem tópico, decide "fora"
                        src = None
                    if src:
                        topicos = src.get("topicos") or []
                        break
            dentro, motivo = avaliar_interesse(c, g["issn"], g["irmaos"], topicos, cfg)
            return {**g, "tem_categoria": tem_cat, "dentro": dentro, "motivo": motivo}
        finally:
            c.close()

    with ThreadPoolExecutor(paralelo) as ex:
        decididos = list(ex.map(_decidir, faltam))
    entrar = [g for g in decididos if g["dentro"]]

    api_cfg = get_api_config()
    contador = Contador()
    trava = threading.Lock()
    resultado: dict[str, str] = {}

    def _enriquecer(g: dict) -> None:
        c = sqlite3.connect(str(db_path), timeout=120)
        c.row_factory = sqlite3.Row
        try:
            enriquecer_um(c, g["issn"], api_cfg, contador)
            c.commit()
            linha = c.execute(
                "SELECT issn_l FROM periodicos WHERE issn_l IN (%s) OR issns LIKE ?"
                % ",".join("?" * len(g["irmaos"])), (*g["irmaos"], f'%"{g["issn"]}"%'),
            ).fetchone()
            estado = linha["issn_l"] if linha else "não identificada"
        except Exception as e:  # noqa: BLE001 — registra e segue
            estado = f"erro: {e}"
        finally:
            c.close()
        with trava:
            resultado[g["issn"]] = estado

    with ThreadPoolExecutor(paralelo) as ex:
        list(ex.map(_enriquecer, entrar))

    if auditoria:
        with open(auditoria, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["issn", "irmaos", "titulo", "estrato_qualis", "tem_categoria",
                        "area_interesse", "motivo", "resultado"])
            for g in decididos:
                w.writerow([g["issn"], " ".join(g["irmaos"]), g["titulo"], g["estrato"],
                            int(g["tem_categoria"]), int(g["dentro"]), g["motivo"],
                            resultado.get(g["issn"], "fora das áreas: não entra")])
    entraram = sum(1 for v in resultado.values() if not v.startswith(("erro", "não")))
    resumo.update(faltavam=len(faltam), dentro_das_areas=len(entrar), entraram=entraram,
                  erros=sum(1 for v in resultado.values() if v.startswith("erro")),
                  nao_identificadas=sum(1 for v in resultado.values() if v == "não identificada"),
                  chamadas_http=contador.http)
    conn.close()
    return resumo

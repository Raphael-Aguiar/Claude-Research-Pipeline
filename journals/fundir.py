"""Funde outro banco do Radar Qualis neste, sem perder dado (13/12/2026).

Melhoria 5 da revisão de 07/12/2026: um banco só. Até então havia dois
(pc-casa e VPS), com junções aditivas feitas à mão. Regra, campo a campo:

- revista que só existe no outro banco entra inteira;
- campo vazio num lado e preenchido no outro: fica o preenchido;
- os dois preenchidos e diferentes: vence o da família verificada mais
  recentemente (`*_verificado_em`); sem data, vence o registro com
  `atualizado_em` mais novo; empate, fica o deste banco;
- listas de curadoria (`curados`): mesma regra, pela data `resolvido_em`;
- demais tabelas: linhas que faltam entram (INSERT OR IGNORE).

Os vereditos se recalculam depois (`recalcular`). Toda decisão vai para um
CSV de auditoria.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

# coluna -> coluna de data que diz quando a família foi verificada
FAMILIA = {}
for _col in ("titulo", "issns", "editora", "pais", "homepage_url", "openalex_id",
             "topicos", "is_oa", "citedness_2yr", "h_index", "works_count"):
    FAMILIA[_col] = "metricas_verificado_em"
for _col in ("in_doaj", "licenca", "peer_review", "apc_valor", "apc_moeda", "apc_usd",
             "apc_waiver", "apc_fonte"):
    FAMILIA[_col] = "doaj_verificado_em"
for _col in ("medline_indexado", "indexacoes"):
    FAMILIA[_col] = "medline_verificado_em"
for _col in ("qualis_estrato", "qualis_fonte", "qualis_areas"):
    FAMILIA[_col] = "qualis_verificado_em"
for _col in ("escopo_resumo", "escopo_fonte"):
    FAMILIA[_col] = "escopo_verificado_em"
for _col in ("instrucoes_status", "instrucoes_url"):
    FAMILIA[_col] = "instrucoes_verificado_em"
for _col in ("apc_pagina_valor", "apc_pagina_moeda", "apc_pagina_trecho", "apc_pagina_fonte"):
    FAMILIA[_col] = "apc_pagina_verificado_em"
for _col in ("tempo_1a_decisao_dias", "tempo_fonte", "tempo_trecho"):
    FAMILIA[_col] = "tempo_verificado_em"
for _col in ("taxa_aceite_pct", "taxa_fonte", "taxa_trecho"):
    FAMILIA[_col] = "taxa_verificado_em"
for _col in ("tipos_artigo", "tipos_fonte", "tipos_trecho"):
    FAMILIA[_col] = "tipos_verificado_em"


def _vazio(v) -> bool:
    return v is None or v == "" or v == "[]"


def _escolher(col, aqui, la, datas_aqui, datas_la):
    """Devolve (valor, motivo) para uma coluna em que os dois bancos diferem."""
    if _vazio(la):
        return aqui, "fica o deste banco (o outro está vazio)"
    if _vazio(aqui):
        return la, "vem do outro banco (este está vazio)"
    if col.endswith("_verificado_em") or col == "atualizado_em":
        return max(aqui, la), "data mais recente"
    fam = FAMILIA.get(col)
    da, dl = (datas_aqui.get(fam) or "", datas_la.get(fam) or "") if fam else ("", "")
    if not fam or da == dl:
        da, dl = datas_aqui.get("atualizado_em") or "", datas_la.get("atualizado_em") or ""
        fam = "atualizado_em"
    if dl > da:
        return la, f"vem do outro banco ({fam} {dl} > {da})"
    return aqui, f"fica o deste banco ({fam} {da} >= {dl})"


def fundir(destino: sqlite3.Connection, origem_path: Path, auditoria: Path) -> dict:
    destino.row_factory = sqlite3.Row
    destino.execute("ATTACH DATABASE ? AS outro", (f"file:{origem_path}?mode=ro",))
    stats = {"revistas_novas": 0, "campos_trocados": 0, "campos_mantidos": 0,
             "curados_novos": 0, "curados_campos_trocados": 0, "linhas_outras_tabelas": {}}
    linhas_aud: list[list] = []

    cols = [r[1] for r in destino.execute("PRAGMA table_info(periodicos)")]
    cols_outro = {r[1] for r in destino.execute("PRAGMA outro.table_info(periodicos)")}
    comuns = [c for c in cols if c in cols_outro]

    for r_la in destino.execute(f"SELECT {', '.join(comuns)} FROM outro.periodicos").fetchall():
        r_la = dict(zip(comuns, r_la))
        aqui = destino.execute("SELECT * FROM periodicos WHERE issn_l = ?",
                               (r_la["issn_l"],)).fetchone()
        if aqui is None:
            destino.execute(
                f"INSERT INTO periodicos ({', '.join(comuns)}) VALUES ({', '.join('?' * len(comuns))})",
                [r_la[c] for c in comuns])
            stats["revistas_novas"] += 1
            linhas_aud.append(["periodicos", r_la["issn_l"], r_la.get("titulo"), "*", "", "", "revista nova, entra inteira"])
            continue
        aqui = dict(aqui)
        datas_aqui = {c: aqui.get(c) for c in cols if c.endswith("_verificado_em") or c == "atualizado_em"}
        datas_la = {c: r_la.get(c) for c in comuns if c.endswith("_verificado_em") or c == "atualizado_em"}
        novos = {}
        for c in comuns:
            if c == "issn_l" or aqui.get(c) == r_la[c]:
                continue
            valor, motivo = _escolher(c, aqui.get(c), r_la[c], datas_aqui, datas_la)
            if valor != aqui.get(c):
                novos[c] = valor
                stats["campos_trocados"] += 1
            else:
                stats["campos_mantidos"] += 1
            if c != "atualizado_em":
                linhas_aud.append(["periodicos", aqui["issn_l"], aqui.get("titulo"), c,
                                   str(aqui.get(c))[:200], str(r_la[c])[:200], motivo])
        if novos:
            sets = ", ".join(f"{c} = ?" for c in novos)
            destino.execute(f"UPDATE periodicos SET {sets} WHERE issn_l = ?",
                            [*novos.values(), aqui["issn_l"]])

    # Listas de curadoria
    ccols = [r[1] for r in destino.execute("PRAGMA table_info(curados)")]
    for r_la in destino.execute(f"SELECT {', '.join(ccols)} FROM outro.curados").fetchall():
        r_la = dict(zip(ccols, r_la))
        aqui = destino.execute("SELECT * FROM curados WHERE origem = ? AND titulo = ?",
                               (r_la["origem"], r_la["titulo"])).fetchone()
        if aqui is None:
            destino.execute(f"INSERT INTO curados ({', '.join(ccols)}) VALUES ({', '.join('?' * len(ccols))})",
                            [r_la[c] for c in ccols])
            stats["curados_novos"] += 1
            linhas_aud.append(["curados", r_la["origem"], r_la["titulo"], "*", "", "", "linha nova"])
            continue
        aqui = dict(aqui)
        novos = {}
        for c in ccols:
            if c in ("origem", "titulo") or aqui[c] == r_la[c]:
                continue
            valor, motivo = _escolher(c, aqui[c], r_la[c],
                                      {"atualizado_em": aqui.get("resolvido_em")},
                                      {"atualizado_em": r_la.get("resolvido_em")})
            if valor != aqui[c]:
                novos[c] = valor
                stats["curados_campos_trocados"] += 1
            linhas_aud.append(["curados", aqui["origem"], aqui["titulo"], c,
                               str(aqui[c])[:200], str(r_la[c])[:200], motivo])
        if novos:
            sets = ", ".join(f"{c} = ?" for c in novos)
            destino.execute(f"UPDATE curados SET {sets} WHERE origem = ? AND titulo = ?",
                            [*novos.values(), aqui["origem"], aqui["titulo"]])

    # Demais tabelas: o que falta entra
    tabelas = [r[0] for r in destino.execute(
        "SELECT name FROM outro.sqlite_master WHERE type = 'table'")]
    for t in tabelas:
        if t in ("periodicos", "curados") or t.startswith("sqlite_"):
            continue
        if not destino.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
            continue
        tcols = [r[1] for r in destino.execute(f"PRAGMA main.table_info({t})")]
        ocols = {r[1] for r in destino.execute(f"PRAGMA outro.table_info({t})")}
        tc = [c for c in tcols if c in ocols]
        antes = destino.execute(f"SELECT count(*) FROM main.{t}").fetchone()[0]
        destino.execute(f"INSERT OR IGNORE INTO main.{t} ({', '.join(tc)}) SELECT {', '.join(tc)} FROM outro.{t}")
        depois = destino.execute(f"SELECT count(*) FROM main.{t}").fetchone()[0]
        if depois != antes:
            stats["linhas_outras_tabelas"][t] = depois - antes
    destino.commit()
    destino.execute("DETACH DATABASE outro")

    with open(auditoria, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tabela", "chave", "titulo", "campo", "valor_deste_banco", "valor_do_outro", "decisao"])
        w.writerows(linhas_aud)
    return stats

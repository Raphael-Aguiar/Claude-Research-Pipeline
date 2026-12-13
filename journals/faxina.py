"""Faxina de dados do Radar Qualis (melhoria 6 da revisão de 07/12/2026).

Idempotente: cada correção confere o estado antes e só grava se ainda
estiver errado. Devolve a tabela de antes e depois de cada mudança.
Raphael deu o sim, em 08/12/2026, para mexer nas listas de curadoria dele.

O que não é revista fica na lista `nao_sao_revistas` de pesos.yaml (nunca
entra numa recomendação; a linha continua no banco, nada se apaga).
"""

from __future__ import annotations

import json
import sqlite3

# Correções nas listas de curadoria: (origem, título na lista) -> ISSN certo
CORRECOES_CURADOS = [
    {
        "origem": "briefing-area22",
        "titulo": "International Journal of Public Health",
        "issn_l": "1661-8556",
        "issns": ["1661-8556", "1661-8564"],
        "motivo": ("estava com o ISSN da International Journal of Environmental Research "
                   "and Public Health (1660-4601, Qualis C), por colisão de título na "
                   "resolução automática; o certo é o da International Journal of Public "
                   "Health (1661-8556, Qualis A2), conferido na lista da Scopus e no Qualis"),
    },
]


def rodar(conn: sqlite3.Connection, aplicar: bool = True) -> list[dict]:
    from .rank import carregar_pesos

    mudancas: list[dict] = []
    for c in CORRECOES_CURADOS:
        r = conn.execute("SELECT issn_l, issns FROM curados WHERE origem = ? AND titulo = ?",
                         (c["origem"], c["titulo"])).fetchone()
        if r is None or r[0] == c["issn_l"]:
            continue
        mudancas.append({"onde": f"lista de curadoria {c['origem']}", "item": c["titulo"],
                         "antes": f"ISSN {r[0]}", "depois": f"ISSN {c['issn_l']}", "motivo": c["motivo"]})
        if aplicar:
            conn.execute(
                "UPDATE curados SET issn_l = ?, issns = ?, similaridade = 100, "
                "resolvido_via = 'manual (faxina de 13/12/2026)', resolvido_em = datetime('now') "
                "WHERE origem = ? AND titulo = ?",
                (c["issn_l"], json.dumps(c["issns"]), c["origem"], c["titulo"]))

    for issn in carregar_pesos().get("nao_sao_revistas") or []:
        r = conn.execute("SELECT titulo, area_interesse FROM periodicos WHERE issn_l = ?", (issn,)).fetchone()
        if r is None:
            continue
        mudancas.append({"onde": "base de revistas", "item": f"{r[0]} ({issn})",
                         "antes": "concorria nas recomendações" + (" (nas suas áreas)" if r[1] else ""),
                         "depois": "fora das recomendações (não é revista); a linha fica no banco",
                         "motivo": "repositório, servidor de preprint, anais ou série de relatórios"})
    if aplicar:
        conn.commit()
    return mudancas

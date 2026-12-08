"""Regeneração da Nota de Revistas do vault com dados verificados.

Gera o CONTEÚDO ATUALIZADO da Nota "Revistas para publicação — IA em
saúde": mesmos periódicos curados, reagrupados pela CONSOLIDAÇÃO da Área
22 (critério vigente, ciclo 2025-2028) — não mais pelo Qualis, que virou
retrospectivo — e com APC verificada (DOAJ) no lugar da APC de 2025.

Por padrão escreve um PREVIEW (arquivo separado) — a substituição da
Nota real é decisão de Raphael após ver o diff.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from .config import NOTA_REVISTAS
from .db import get_periodico


def exportar_nota(conn: sqlite3.Connection, output: Path | None = None) -> int:
    curados = conn.execute(
        "SELECT * FROM curados WHERE issn_l IS NOT NULL ORDER BY titulo"
    ).fetchall()
    if not curados:
        print("Tabela curados vazia — rode seed-from-vault primeiro.")
        return 1

    # Agrupa pela consolidação Área 22 (critério VIGENTE), não mais pelo
    # Qualis (retrospectivo). Ordem: consolidado > incerto > não consolidado.
    grupos: dict[str, list[str]] = {}
    for c in curados:
        row = get_periodico(conn, c["issn_l"])
        if row is None:
            continue
        grupos.setdefault(_grupo_consolidacao(row), []).append(_bullet(c, row))

    hoje = date.today().isoformat()
    linhas = [
        "---",
        'titulo: "Revistas para publicação — IA em saúde"',
        "criado: 2025-05-23",
        f"atualizado: {hoje}",
        "Objeto: Nota",
        "---",
        "",
        "# Revistas para publicação — IA em saúde",
        "",
        "Lista curada de periódicos com escopo de IA em saúde / informática "
        "médica / saúde pública digital. **Agrupados pela consolidação da Área "
        f"22 (ciclo CAPES 2025-2028), reavaliada em {hoje}** — critério vigente "
        "que substituiu o Qualis Periódicos (descontinuado). Consolidação via "
        "quartil SJR é *proxy* do CiteScore/Scopus — confirmar em "
        "scopus.com/sources antes de submeter. APCs verificadas no DOAJ na "
        "data indicada; \"não disponível\" = nenhuma fonte aberta confiável.",
        "",
    ]
    ordem_grupos = [
        ("consolidado", "Consolidadas (regras da Área 22 para 2025-2028)"),
        ("incerto", "Incertas (dependem de definição da área ou de dado que falta)"),
        ("nao_consolidado", "Não consolidadas (só pela rota do destaque qualitativo)"),
        ("sem_veredito", "Sem veredito (rodar `recalcular`)"),
    ]
    for chave, titulo_secao in ordem_grupos:
        if chave not in grupos:
            continue
        linhas += [f"## {titulo_secao}", ""]
        linhas += grupos[chave]
        linhas.append("")

    linhas += [
        "## Notas",
        "",
        "- Base completa (APC, OA, MEDLINE, categorias Scopus, consolidação): "
        "`~/bin/escrita-tooling/data/journals/periodicos.db` "
        "(`python -m tools journals status`).",
        "- Recomendações por manuscrito/semente: skill `radar-qualis`.",
        "- O Qualis 2021-2024 (mostrado como legado em cada item) só classifica "
        "artigos publicados até 2024 — a CAPES descontinuou o Qualis Periódicos.",
        "",
    ]

    conteudo = "\n".join(linhas)
    destino = output or NOTA_REVISTAS.with_suffix(".preview.md")
    destino.write_text(conteudo, encoding="utf-8")
    print(f"Preview gerado: {destino}")
    print("Revisar o diff com a Nota antes de substituir "
          f"({NOTA_REVISTAS}).")
    return 0


def _grupo_consolidacao(row: sqlite3.Row) -> str:
    """Chave de agrupamento pelo veredito da Área 22."""
    return row["veredito"] or "sem_veredito"


def _bullet(curado: sqlite3.Row, row: sqlite3.Row) -> str:
    partes = [f"- **{curado['titulo']}**"]
    if curado["escopo_texto"]:
        partes.append(f" — {curado['escopo_texto']}.")
    # Consolidação (evidência)
    if row["veredito_motivo"]:
        partes.append(f" {row['veredito_motivo'].rstrip('.')}.")
    # APC
    if row["apc_valor"] == 0:
        apc = "Taxa: zero"
    elif row["apc_valor"] is not None:
        apc = f"Taxa {row['apc_moeda']} {row['apc_valor']:,.0f}"
    elif row["apc_usd"] is not None:
        apc = f"Taxa ~US$ {row['apc_usd']:,.0f}"
    else:
        apc = "Taxa: não disponível"
    verificado = row["apc_verificado_em"] or row["doaj_verificado_em"]
    if verificado and "não disponível" not in apc:
        apc += f" (verificada em {verificado})"
    partes.append(f" {apc}.")
    # Qualis legado
    if row["qualis_estrato"]:
        partes.append(f" Qualis 2021-24 (legado): {row['qualis_estrato']}.")
    url = curado["url"] or row["homepage_url"]
    if url:
        partes.append(f" [Link]({url})")
    return "".join(partes)

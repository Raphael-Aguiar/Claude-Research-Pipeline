"""Importação validada das extrações LLM — barreira anti-alucinação.

Formato de entrada (JSON, produzido pelos subagentes baratos):

[
  {
    "issn_l": "1471-2458",
    "url": "https://bmcpublichealth.biomedcentral.com/",
    "tempo_1a_decisao_dias": 8,
    "tempo_trecho": "Submission to first decision (median): 8 days",
    "taxa_aceite_pct": null,
    "taxa_trecho": null,
    "tipos_artigo": ["research article", "systematic review"],
    "tipos_trecho": "Article types: Research, Systematic Review, ..."
  }, ...
]

Regras de aceitação (por campo):
1. O snapshot (issn_l, url) precisa existir na tabela snapshots.
2. O trecho citado precisa ser SUBSTRING do texto do snapshot
   (comparação com espaços normalizados). Sem trecho → campo rejeitado.
3. Valor null é sempre aceito (significa "não está na página").
Campo aceito grava valor + fonte (url) + verificado_em de hoje.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from .db import get_periodico, hoje_iso, upsert_periodico

CAMPOS = {
    "tempo_1a_decisao_dias": ("tempo_trecho", "tempo_1a_decisao_dias",
                              "tempo_fonte", "tempo_verificado_em"),
    "taxa_aceite_pct": ("taxa_trecho", "taxa_aceite_pct",
                        "taxa_fonte", "taxa_verificado_em"),
    "tipos_artigo": ("tipos_trecho", "tipos_artigo",
                     "tipos_fonte", "tipos_verificado_em"),
    # Taxa de publicação lida na página da revista (13/12/2026); a do DOAJ
    # continua em apc_valor. Moeda vai junto em apc_moeda_pagina.
    "apc_valor_pagina": ("apc_trecho", "apc_pagina_valor",
                         "apc_pagina_fonte", "apc_pagina_verificado_em"),
}
# Coluna onde o trecho literal fica guardado (desde 13/12/2026).
COLUNA_TRECHO = {"tempo_1a_decisao_dias": "tempo_trecho", "taxa_aceite_pct": "taxa_trecho",
                 "tipos_artigo": "tipos_trecho", "apc_valor_pagina": "apc_pagina_trecho"}


def _normalizar_espacos(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip().lower()


def importar(conn: sqlite3.Connection, arquivo: Path) -> int:
    registros = json.loads(arquivo.read_text(encoding="utf-8"))
    if isinstance(registros, dict):
        registros = registros.get("extracoes", [])

    aceitos = rejeitados = nulos = 0
    for reg in registros:
        issn_l = reg.get("issn_l")
        url = reg.get("url")
        row = get_periodico(conn, issn_l or "")
        if row is None:
            print(f"  ✗ {issn_l}: periódico não está na base — registro inteiro rejeitado")
            rejeitados += 1
            continue
        # Todas as páginas guardadas da revista; cada campo pode citar a sua
        # (`<campo>_url`), senão vale `url`.
        textos = {
            s["url"]: _normalizar_espacos(Path(s["texto_path"]).read_text(encoding="utf-8"))
            for s in conn.execute(
                "SELECT url, texto_path FROM snapshots WHERE issn_l = ?", (row["issn_l"],))
            if Path(s["texto_path"]).exists()
        }
        if not textos:
            print(f"  ✗ {issn_l}: sem snapshot — registro rejeitado")
            rejeitados += 1
            continue

        for campo, (chave_trecho, col_valor, col_fonte, col_data) in CAMPOS.items():
            valor = reg.get(campo)
            trecho = reg.get(chave_trecho)
            if valor is None or valor == []:
                nulos += 1
                continue
            url = reg.get(f"{campo}_url") or reg.get("url")
            if url not in textos:
                alvo = _normalizar_espacos(trecho or "")
                url = next((u for u, t in textos.items() if alvo and alvo in t), url)
            texto_snapshot = textos.get(url, "")
            if not trecho or _normalizar_espacos(trecho) not in texto_snapshot:
                print(
                    f"  ✗ {issn_l}.{campo}: trecho citado NÃO consta do "
                    f"snapshot — rejeitado (possível alucinação)"
                )
                rejeitados += 1
                continue
            if campo == "tipos_artigo":
                valor_gravar = json.dumps(valor, ensure_ascii=False)
            else:
                valor_gravar = valor
            extras = {COLUNA_TRECHO[campo]: " ".join(trecho.split())}
            if campo == "apc_valor_pagina":
                # taxa zero não tem moeda (evita guardar moeda suposta)
                extras["apc_pagina_moeda"] = reg.get("apc_moeda_pagina") if valor else None
            upsert_periodico(
                conn, row["issn_l"], **{
                    col_valor: valor_gravar,
                    col_fonte: url,
                    col_data: hoje_iso(),
                    **extras,
                },
            )
            print(f"  ✓ {issn_l}.{campo} = {valor!r} (fonte: {url})")
            aceitos += 1

    conn.commit()
    print(
        f"\nImportação: {aceitos} campos aceitos, {rejeitados} rejeitados, "
        f"{nulos} nulos (dado ausente na página — ok)"
    )
    return 0

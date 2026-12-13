"""OpenAlex /sources — identidade canônica, métricas e tópicos do periódico.

Campos usados: issn_l, issn[], display_name, host_organization_name,
country_code, homepage_url, is_oa, is_in_doaj, apc_usd (origem DOAJ),
summary_stats (2yr_mean_citedness, h_index), works_count, topics.

Sem API key (polite pool via mailto). Desde 2026 o OpenAlex cobra a cota
diária por chamada sem chave (US$ 0,10 por IP), mas a consulta individual
por ISSN usada aqui sai de graça (conferido em 13/12/2026).
"""

from __future__ import annotations

import requests

from ...config import DEFAULT_TIMEOUT

BASE = "https://api.openalex.org/sources"


def buscar_source_por_issn(issn: str, email: str = "") -> dict | None:
    """Busca o source pelo ISSN. Retorna dict normalizado ou None.

    Usa a consulta individual `/sources/issn:<ISSN>`, que não gasta a cota
    diária do OpenAlex (a consulta por filtro gasta; conferido em
    13/12/2026: custo 0 contra US$ 0,0001 por chamada). Espera e repete no
    erro 429.
    """
    import time

    params = {"mailto": email} if email else {}
    for _ in range(4):
        resp = requests.get(f"{BASE}/issn:{issn}", params=params, timeout=DEFAULT_TIMEOUT)
        if resp.status_code == 429:
            time.sleep(15)
            continue
        break
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    dados = resp.json()
    if not dados or not dados.get("id"):
        return None
    return _normalizar(dados)


def _normalizar(src: dict) -> dict:
    stats = src.get("summary_stats") or {}
    topics = [
        t.get("display_name")
        for t in (src.get("topics") or [])[:15]
        if t.get("display_name")
    ]
    return {
        "openalex_id": src.get("id"),
        "issn_l": src.get("issn_l"),
        "issns": src.get("issn") or [],
        "titulo": src.get("display_name"),
        "editora": src.get("host_organization_name"),
        "pais": src.get("country_code"),
        "homepage_url": src.get("homepage_url"),
        "is_oa": src.get("is_oa"),
        "in_doaj": src.get("is_in_doaj"),
        "apc_usd": src.get("apc_usd"),
        "citedness_2yr": stats.get("2yr_mean_citedness"),
        "h_index": stats.get("h_index"),
        "works_count": src.get("works_count"),
        "topicos": topics,
    }

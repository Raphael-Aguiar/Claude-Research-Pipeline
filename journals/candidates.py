"""Geração de candidatos e comando recommend (F2).

Candidatos = periódicos-fonte dos trabalhos mais similares ao tema no
OpenAlex /works (descoberta) ∪ lista curada da Wiki (curados) ∪ base
local das áreas de interesse (interesse.py; `--todas-as-areas` desliga
o filtro). Novos ISSNs são enriquecidos on-the-fly
(cache-first), depois o rank.py filtra e pré-pontua.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date
from collections import Counter
from itertools import combinations
from pathlib import Path

import requests

from ..config import DEFAULT_TIMEOUT, get_api_config
from .db import normalizar_issn
from .enrich import Contador, enriquecer_um

MAX_DESCOBERTA = 30   # máximo de periódicos novos enriquecidos por execução
POR_PAGINA = 200      # trabalhos por busca (máximo do OpenAlex)


def montar_consulta(
    tema: str | None, perfil_path: str | None, manuscrito: str | None
) -> dict:
    """Constrói o perfil de busca a partir de tema, perfil JSON ou manuscrito."""
    if perfil_path:
        perfil = json.loads(Path(perfil_path).read_text(encoding="utf-8"))
        if not perfil.get("keywords_en") and not perfil.get("tema"):
            raise ValueError("perfil JSON precisa de 'keywords_en' ou 'tema'")
        return perfil
    if tema:
        return {"tema": tema, "keywords_en": [], "tipo_de_estudo": None}
    if manuscrito:
        texto = Path(manuscrito).read_text(encoding="utf-8")
        titulo = next(
            (l.lstrip("# ").strip() for l in texto.splitlines()
             if l.startswith("#")),
            "",
        )
        corpo = re.sub(r"[#*\[\]`>-]", " ", texto)
        primeiras = " ".join(corpo.split()[:120])
        return {
            "tema": f"{titulo}. {primeiras}",
            "keywords_en": [],
            "tipo_de_estudo": None,
        }
    raise ValueError("informe --tema, --perfil ou --manuscrito")


LIMITE_BUSCA = 1400   # o OpenAlex recusa busca com mais de 1.500 caracteres
DESDE = "2016-01-01"  # trabalhos recentes dizem onde o tema se publica hoje


def _pares(termos: list[str]) -> list[str]:
    """Combinações duas a duas das palavras-chave, em sintaxe booleana.

    Antes (até 13/12/2026) todas as palavras iam juntas numa busca só, e o
    OpenAlex exige todas ao mesmo tempo: voltavam poucos trabalhos, quase
    nenhum do tema. Duas a duas, a busca acha o campo do artigo.
    """
    limpos = [t.replace('"', "").strip() for t in termos if t and t.strip()]
    if len(limpos) == 1:
        return [f'"{limpos[0]}"']
    return [f'("{a}" AND "{b}")' for a, b in combinations(limpos, 2)]


def _lotes(clausulas: list[str]) -> list[str]:
    """Junta as cláusulas com OR em buscas abaixo do limite de tamanho."""
    lotes, atual = [], []
    for c in clausulas:
        if atual and len(" OR ".join(atual + [c])) > LIMITE_BUSCA:
            lotes.append(" OR ".join(atual))
            atual = []
        atual.append(c)
    if atual:
        lotes.append(" OR ".join(atual))
    return lotes


def _get_openalex(params: dict, tentativas: int = 6) -> dict:
    """GET em /works respeitando o aviso de espera (erro 429) do OpenAlex."""
    for _ in range(tentativas):
        resp = requests.get(
            "https://api.openalex.org/works", params=params,
            timeout=DEFAULT_TIMEOUT * 2,
        )
        if resp.status_code == 429:
            try:
                espera = float(resp.json().get("retryAfter", 12))
            except ValueError:
                espera = 12.0
            if espera > 120:   # cota diária esgotada: não adianta esperar
                break
            time.sleep(espera + 1)
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return {}


def descobrir_fontes(consulta: dict, email: str, api_key: str = "") -> Counter:
    """OpenAlex /works: revistas (ISSN-L) dos trabalhos que tratam do tema.

    Busca as palavras-chave em pares (inglês e, se o perfil tiver,
    `keywords_pt`), só em revistas e só em trabalhos desde 2016. Conta cada
    trabalho uma vez, mesmo que apareça em mais de um lote.
    """
    termos = consulta.get("keywords_en") or []
    termos_pt = consulta.get("keywords_pt") or []
    buscas = _lotes(_pares(termos)) if termos else []
    if termos_pt:
        buscas += _lotes(_pares(termos_pt))
    if not buscas:
        tema = " ".join((consulta.get("tema") or "").split()[:12])
        buscas = [tema] if tema.strip() else []
    contagem: Counter = Counter()
    vistos: set[str] = set()
    for busca in buscas:
        params = {
            "search": busca, "per-page": POR_PAGINA,
            "filter": f"primary_location.source.type:journal,from_publication_date:{DESDE}",
            "select": "id,primary_location",
        }
        if email:
            params["mailto"] = email
        if api_key:
            params["api_key"] = api_key
        for w in _get_openalex(params).get("results", []):
            if w.get("id") in vistos:
                continue
            vistos.add(w.get("id"))
            src = ((w.get("primary_location") or {}).get("source") or {})
            issn_l = normalizar_issn(src.get("issn_l"))
            if issn_l:
                contagem[issn_l] += 1
    return contagem


def recomendar(
    conn: sqlite3.Connection,
    tema: str | None = None,
    perfil_path: str | None = None,
    manuscrito: str | None = None,
    top: int = 12,
    output: str | None = None,
    descoberta: bool = True,
    todas_as_areas: bool = False,
    gravar_site: bool = True,
) -> int:
    """Pipeline determinístico: candidatos → enriquecer → filtrar → pré-score."""
    from .rank import ranquear

    consulta = montar_consulta(tema, perfil_path, manuscrito)
    cfg = get_api_config()
    print(f"Tema: {consulta.get('tema', '')[:100]}")

    frequencia: Counter = Counter()
    if descoberta:
        print("Descobrindo periódicos via OpenAlex /works...")
        frequencia = descobrir_fontes(
            consulta, cfg.get("OPENALEX_EMAIL", ""), cfg.get("OPENALEX_API_KEY", "")
        )
        print(f"  {len(frequencia)} revistas distintas nos "
              f"{sum(frequencia.values())} trabalhos do tema")

    curados_issns = {
        r["issn_l"]
        for r in conn.execute(
            "SELECT issn_l FROM curados WHERE issn_l IS NOT NULL"
        )
    }
    ja_na_base = {
        r["issn_l"] for r in conn.execute("SELECT issn_l FROM periodicos")
    }

    novos = [
        issn for issn, _ in frequencia.most_common(MAX_DESCOBERTA * 3)
        if issn not in ja_na_base
    ][:MAX_DESCOBERTA]
    if novos:
        print(f"Enriquecendo {len(novos)} periódicos novos (cache-first)...")
        contador = Contador()
        for issn in novos:
            try:
                enriquecer_um(conn, issn, cfg, contador)
            except requests.RequestException as e:
                print(f"  {issn}: erro de rede ({e}) — pulando")
            time.sleep(0.1)

    # Concorrem só as revistas que tratam do tema (pedido de 08/12/2026,
    # melhoria 1 da revisão de 07/12/2026): as que a busca deste tema achou
    # e as da base cujos tópicos cobrem as palavras-chave. Lista de
    # curadoria não entra mais por estar na lista. Filtro por área de
    # interesse (interesse.py): da base só entram as das áreas de Raphael;
    # a de fora entra quando a busca DESTE tema a encontrou, e sai sinalizada.
    from .rank import aderencia_topicos, carregar_pesos

    cfg_pesos = carregar_pesos()
    corte = cfg_pesos.get("tema", {}).get("aderencia_minima", 0.4)
    if todas_as_areas:
        da_area = ja_na_base
    else:
        da_area = {
            r["issn_l"] for r in conn.execute(
                "SELECT issn_l FROM periodicos WHERE area_interesse = 1"
            )
        }
    por_topico = set()
    for r in conn.execute("SELECT issn_l, topicos FROM periodicos"):
        if r["issn_l"] in da_area and aderencia_topicos(consulta, r["topicos"]) >= corte:
            por_topico.add(r["issn_l"])
    from .rank import manuscrito_em_portugues, publica_em_portugues

    gerais_pt = set()
    if manuscrito_em_portugues(consulta) and cfg_pesos.get("tema", {}).get("revistas_gerais_pt", True):
        gerais_pt = {
            r["issn_l"] for r in conn.execute(
                "SELECT * FROM periodicos WHERE porta_b_scielo_sp = 1 "
                "OR scielo_colecoes LIKE '%\"spa\"%'"
            ) if publica_em_portugues(conn, r)
        } & da_area
    achados = set(frequencia) & (ja_na_base | set(novos))
    candidatos = sorted(por_topico | achados | gerais_pt)
    fora_trazidas = len(achados - da_area)
    print(f"Candidatos: {len(candidatos)} ({len(achados)} achadas pela busca, "
          f"{len(por_topico - achados)} pelos tópicos, "
          f"{len(gerais_pt - por_topico - achados)} gerais da Saúde Coletiva em português)"
          + ("" if todas_as_areas else
             f"; filtro por área ligado, {fora_trazidas} de fora trazidas pela busca"))

    resultado = ranquear(
        conn, candidatos,
        frequencia=frequencia,
        curados=curados_issns,
        consulta=consulta,
        top=top,
    )
    resultado["consulta"] = consulta
    resultado["gerado_em"] = date.today().isoformat()

    # Toda recomendação fica no site (melhoria 5): grava na pasta que o
    # radar.sus.wiki.br lê, quando roda no lugar do banco (a VPS).
    from .remoto import precisa_encaminhar
    from .report import caminho_no_site, gravar_no_site
    import os
    if gravar_site and not precisa_encaminhar() and not os.environ.get("RADAR_QUALIS_DB"):
        resultado["relatorio_site"] = str(caminho_no_site(consulta))

    destino = Path(output) if output else Path("finalistas.json")
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if resultado.get("relatorio_site"):
        print(f"No site: {gravar_no_site(resultado)}")
    print(f"\nFinalistas ({len(resultado['finalistas'])}) salvos em {destino}")
    print("  (consolidação Área 22 — critério vigente; Qualis é retrospectivo)")
    for f in resultado["finalistas"]:
        consol = {
            "consolidado": "✅ consolidada",
            "incerto": "❓ incerta",
            "nao_consolidado": "❌ não consol.",
        }.get(f.get("veredito"), "· s/veredito")
        print(
            f"  {f['pre_score']:.3f}  {consol:<9} APC {f['apc_display']:<14} "
            f"{f['titulo'][:50]}"
        )
    if resultado["excluidos"]:
        print(f"\nSem registro na base ({len(resultado['excluidos'])}):")
        for e in resultado["excluidos"][:10]:
            print(f"  - {e['titulo'][:55]} — {e['razao']}")
    return 0

"""Lê a página de instruções aos autores de cada revista (13/12/2026).

Melhoria 3 da revisão de 07/12/2026: a etapa antiga capturava só a página
inicial da revista, que raramente traz taxa, prazo ou tipos de artigo, e em
cinco meses gravou prazo de 3 revistas e nenhum tipo de artigo. Agora:

1. `localizar_e_capturar`: acha a página de instruções (SciELO pelo acrônimo;
   padrões de MDPI, Frontiers, PLOS e OJS; nas demais, o link "instruções aos
   autores", "taxas" ou "sobre" da página inicial) e guarda o texto em
   `snapshots`, como antes. Grava em `periodicos` o estado da leitura
   (`instrucoes_status`), o endereço e a data.
2. Bloqueio não se contorna: SAGE e Taylor & Francis nem são tentadas (recusam
   leitura automática); página que responde 403 ou desafio anti-robô fica
   "não lida" com o motivo.
3. `montar_trechos`: corta do texto só os trechos com palavras de taxa, prazo e
   tipos de artigo, para a extração por modelo de linguagem; o trecho citado
   pela extração continua conferido contra o texto inteiro
   (`import_extraction`, que agora guarda também o trecho literal).
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from ..config import DEFAULT_HEADERS
from .config import SNAPSHOTS_DIR, garantir_dirs
from .db import colecoes_scielo_para_issns, upsert_periodico
from .snapshot import html_para_texto

TIMEOUT = 25
PAUSA_POR_DOMINIO = 1.0

# Editoras que recusam leitura automática: não se tenta (roteiro de 13/12/2026).
NAO_TENTAR = {
    "sagepub.com": "não lida: a SAGE bloqueia leitura automática",
    "tandfonline.com": "não lida: a Taylor & Francis bloqueia leitura automática",
}
EDITORA_NAO_TENTAR = {
    "sage": "não lida: a SAGE bloqueia leitura automática",
    "taylor & francis": "não lida: a Taylor & Francis bloqueia leitura automática",
    "taylor and francis": "não lida: a Taylor & Francis bloqueia leitura automática",
    "routledge": "não lida: a Taylor & Francis (Routledge) bloqueia leitura automática",
}

LINK_INSTRUCOES = re.compile(
    r"(instructions?|guidelines?|guide) (for|to) authors|author (guidelines|instructions|"
    r"information|guide)|submission guidelines|information for authors|for authors|"
    r"instru[cç][oõ]es (aos|para (os )?)autores|diretrizes (para|aos) autores|normas (para|de) "
    r"(publica|autores|submiss)|instrucciones (a|para) (los )?autores|normas para autores|"
    r"submiss[oõ]es|envío de manuscritos|preparing your manuscript",
    re.I,
)
LINK_TAXAS = re.compile(
    r"article processing charge|publication (fee|charge)s?|\bAPCs?\b|open access fees?|"
    r"fees and funding|taxas?\b|tasa de publicaci|custos? de publica",
    re.I,
)
LINK_SOBRE = re.compile(r"^(about( the journal)?|sobre( a revista)?|acerca de)$|journal metrics|"
                        r"m[eé]tricas", re.I)

DESAFIO = re.compile(r"client challenge|just a moment|attention required|are you a robot|"
                     r"verify you are human|access denied|enable javascript and cookies", re.I)

PALAVRAS_TRECHO = re.compile(
    r"article processing|processing charge|publication (fee|charge)|\bAPC\b|\bfees?\b|"
    r"\bUS\$|USD|\bEUR\b|€|£|R\$|taxa|tasa|custo|cobran|gratuit|free of charge|no charge|"
    r"first decision|primeira decis|primera decisi|days|dias|días|weeks|semanas|months|meses|"
    r"median|mediana|tempo m[eé]dio|turnaround|time to|acceptance rate|taxa de (aceita|aprova|rejei|recusa)|"
    r"rejection rate|tasa de (acepta|rechazo)|article types?|types of (article|manuscript|paper|"
    r"submission)|tipos? de (artigo|manuscrit|contribui|texto)|categor(ias|ies) de|se[cç][oõ]es|"
    r"secciones|sections?\b|modalidades|original (article|research|paper)|artigos? originais?|"
    r"review|revis[aã]o|revisi[oó]n|experience report|relatos? de experi|relato de caso|"
    r"case report|brief|short communication|comunica[cç][aã]o breve|letter|carta|ensaio|essay|"
    r"debate|opini[aã]o|commentary|perspective|protocol|protocolo|editorial|resenha|"
    r"methodolog|metodol|nota t[eé]cnica|technical note|innovation|inova[cç]|word (limit|count)|"
    r"palavras|words",
    re.I,
)


def _dominio(url: str) -> str:
    net = urlparse(url).netloc.lower()
    return net[4:] if net.startswith("www.") else net


def _bloqueio_previo(row: sqlite3.Row) -> str | None:
    dom = _dominio(row["homepage_url"] or "")
    for chave, motivo in NAO_TENTAR.items():
        if dom.endswith(chave):
            return motivo
    editora = (row["editora"] or "").lower()
    for chave, motivo in EDITORA_NAO_TENTAR.items():
        if editora.startswith(chave) or f" {chave}" in editora:
            return motivo
    return None


class Leitor:
    """GET com pausa por domínio (cortesia) e detecção de bloqueio."""

    def __init__(self):
        self._ultimo: dict[str, float] = defaultdict(float)
        self._travas: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._global = threading.Lock()

    def get(self, url: str) -> tuple[str, str | None, str]:
        """(estado, html, url_final): estado = ok | bloqueio | falha | curto."""
        dom = _dominio(url)
        with self._global:
            trava = self._travas[dom]
        with trava:
            espera = PAUSA_POR_DOMINIO - (time.time() - self._ultimo[dom])
            if espera > 0:
                time.sleep(espera)
            try:
                r = requests.get(url, headers=DEFAULT_HEADERS, timeout=TIMEOUT,
                                 allow_redirects=True)
            except requests.RequestException as e:
                self._ultimo[dom] = time.time()
                return f"falha: {type(e).__name__}", None, url
            self._ultimo[dom] = time.time()
        titulo = ""
        m = re.search(r"<title[^>]*>(.*?)</title>", r.text[:20000], re.I | re.S)
        if m:
            titulo = m.group(1)
        if r.status_code in (401, 403, 429, 503) or DESAFIO.search(titulo):
            return f"bloqueio: HTTP {r.status_code}" + (f" ({titulo.strip()[:40]})" if titulo else ""), None, r.url
        if r.status_code >= 400:
            return f"falha: HTTP {r.status_code}", None, r.url
        return "ok", r.text, r.url


def _urls_por_padrao(url_final: str) -> list[str]:
    p = urlparse(url_final)
    base = f"{p.scheme}://{p.netloc}"
    dom = _dominio(url_final)
    caminho = p.path.rstrip("/")
    if dom == "mdpi.com" and caminho.startswith("/journal/"):
        j = caminho.split("/")[2]
        return [f"{base}/journal/{j}/instructions", f"{base}/journal/{j}/apc"]
    if dom == "frontiersin.org" and "/journals/" in caminho:
        j = caminho.split("/journals/")[1].split("/")[0]
        return [f"{base}/journals/{j}/for-authors/article-types",
                f"{base}/journals/{j}/for-authors/publishing-fees"]
    if dom == "journals.plos.org":
        j = caminho.strip("/").split("/")[0]
        return [f"{base}/{j}/s/submission-guidelines", f"{base}/{j}/s/article-types"]
    if "/index.php/" in caminho:  # Open Journal Systems
        partes = caminho.split("/index.php/")
        j = partes[1].split("/")[0] if len(partes) > 1 and partes[1] else ""
        raiz = f"{base}{partes[0]}/index.php/{j}" if j else f"{base}{partes[0]}/index.php"
        return [f"{raiz}/about/submissions", f"{raiz}/about"]
    return []


def _links_da_pagina(html: str, url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    achados: dict[str, int] = {}
    for a in soup.find_all("a", href=True):
        texto = " ".join(a.get_text(" ").split())[:80]
        href = urljoin(url, a["href"])
        if not href.startswith("http") or href.split("#")[0] == url.split("#")[0]:
            continue
        nota = 0
        if LINK_INSTRUCOES.search(texto) or LINK_INSTRUCOES.search(a["href"].replace("-", " ")):
            nota = 3
        elif LINK_TAXAS.search(texto):
            nota = 2
        elif LINK_SOBRE.search(texto):
            nota = 1
        if not nota:
            continue
        mesmo_site = _dominio(href) == _dominio(url)
        profundidade = len([x for x in urlparse(href).path.split("/") if x])
        if not mesmo_site and (nota < 3 or profundidade < 2):
            continue  # página geral da editora, não da revista
        nota += 1 if mesmo_site else 0
        if nota > achados.get(href, 0):
            achados[href] = nota
    return [h for h, _ in sorted(achados.items(), key=lambda x: -x[1])]


def _scielo(leitor: Leitor, issns: list[str]) -> tuple[list[str], str | None]:
    for issn in issns:
        for site in ("https://www.scielo.br", "https://www.scielosp.org"):
            estado, html, final = leitor.get(f"{site}/scielo.php?script=sci_serial&pid={issn}")
            m = re.search(r"/j/([a-z0-9]+)/?", final or "")
            if estado == "ok" and m:
                p = urlparse(final)
                return [f"{p.scheme}://{p.netloc}/journal/{m.group(1)}/about/"], None
    return [], "SciELO sem acrônimo pelo ISSN"


def _doaj_refs(issns: list[str]) -> dict:
    """Endereços que a própria revista declarou ao DOAJ (instruções, taxas, página)."""
    for issn in issns:
        try:
            r = requests.get(f"https://doaj.org/api/v4/search/journals/issn:%22{issn}%22",
                             timeout=TIMEOUT, headers={"Accept": "application/json"})
            if r.status_code == 429:
                time.sleep(3)
                continue
            res = r.json().get("results") or []
        except (requests.RequestException, ValueError):
            continue
        if res:
            b = res[0].get("bibjson", {})
            ref = b.get("ref") or {}
            return {"instrucoes": ref.get("author_instructions"), "pagina": ref.get("journal"),
                    "taxas": (b.get("apc") or {}).get("url")}
    return {}


def _sem_fragmento(u: str | None) -> str | None:
    return u.split("#")[0] if u else u


def legivel(status: str) -> str:
    """Motivo da não leitura em português claro (aparece no site)."""
    if status == "lida" or not status.startswith("não lida"):
        return status
    if "SAGE" in status or "Taylor" in status or "sem endereço" in status \
            or "não encontrada" in status or "acrônimo" in status:
        return status
    if "bloque" in status:
        if re.search(r"challenge|just a moment|attention|robot|human", status, re.I):
            return "não lida: a editora bloqueia leitura automática (desafio anti-robô)"
        return "não lida: a editora bloqueia leitura automática (acesso recusado)"
    if "HTTP 404" in status or "HTTP 410" in status:
        return "não lida: o endereço da revista não existe mais (erro 404)"
    if re.search(r"HTTP 5\d\d|HTTP 4\d\d", status):
        return "não lida: o site da revista respondeu com erro"
    return "não lida: o site da revista não respondeu"


def _gravar_snapshot(conn_lock, db_path, issn_l: str, url: str, texto: str) -> None:
    slug = re.sub(r"[^a-z0-9]+", "-", url.lower())[:90].strip("-")
    destino = SNAPSHOTS_DIR / f"{issn_l}__{slug}.txt"
    destino.write_text(texto, encoding="utf-8")
    with conn_lock:
        c = sqlite3.connect(str(db_path), timeout=120)
        c.execute("INSERT OR REPLACE INTO snapshots (issn_l, url, capturado_em, texto_path) "
                  "VALUES (?,?,?,?)", (issn_l, url, date.today().isoformat(), str(destino)))
        c.commit()
        c.close()


def ler_uma(leitor: Leitor, db_path, conn_lock, row: dict) -> dict:
    """Localiza e captura as páginas de uma revista; devolve o estado da leitura."""
    issn_l = row["issn_l"]
    previo = _bloqueio_previo(row)
    if previo:
        return {"issn_l": issn_l, "status": previo, "urls": []}
    issns = [issn_l, *[i for i in json.loads(row["issns"] or "[]") if i != issn_l]]
    alvos: list[str] = []
    motivo = None
    if row["scielo"] or "scielo" in _dominio(row["homepage_url"] or ""):
        alvos, motivo = _scielo(leitor, issns)
    if not alvos:
        doaj = _doaj_refs(issns)
        for chave in ("instrucoes", "taxas"):
            u = _sem_fragmento(doaj.get(chave))
            if u and u not in alvos:
                alvos.append(u)
        inicial = row["homepage_url"] or doaj.get("pagina")
        if alvos:
            pass  # o endereço declarado ao DOAJ basta
        elif not inicial:
            return {"issn_l": issn_l, "status": motivo and f"não lida: {motivo}"
                    or "não lida: sem endereço da revista nas bases abertas", "urls": []}
    if not alvos:
        estado, html, final = leitor.get(inicial)
        if estado != "ok":
            return {"issn_l": issn_l, "status": f"não lida: página inicial — {estado}", "urls": []}
        alvos = _urls_por_padrao(final) or []
        alvos += [u for u in _links_da_pagina(html, final) if u not in alvos]
        alvos = alvos[:3]
        if not alvos:
            alvos = [final]  # a própria página inicial: melhor que nada, dito no estado
    lidas, falhas = [], []
    for url in alvos[:3]:
        estado, html, final = leitor.get(url)
        if estado != "ok":
            falhas.append(f"{url} ({estado})")
            continue
        texto = html_para_texto(html)
        if len(texto) < 400:
            falhas.append(f"{url} (texto curto: página dinâmica)")
            continue
        _gravar_snapshot(conn_lock, db_path, issn_l, final, texto)
        lidas.append(final)
    if lidas:
        status = "lida"
    elif any("bloqueio" in f for f in falhas):
        status = "não lida: a editora bloqueia leitura automática (" + falhas[0].split("(", 1)[1]
    else:
        status = "não lida: página de instruções não encontrada ou dinâmica"
    return {"issn_l": issn_l, "status": status, "urls": lidas, "falhas": falhas}


def localizar_e_capturar(db_path: Path, issns: list[str] | None = None,
                         so_interesse: bool = True, paralelo: int = 16,
                         refazer: bool = False, refazer_nao_lidas: bool = False) -> list[dict]:
    garantir_dirs()
    conn = sqlite3.connect(str(db_path), timeout=120)
    conn.row_factory = sqlite3.Row
    sql = "SELECT issn_l, issns, titulo, editora, homepage_url, instrucoes_status FROM periodicos"
    filtros = []
    if so_interesse and not issns:
        filtros.append("area_interesse = 1")
    if refazer_nao_lidas and not issns:
        filtros.append("(instrucoes_status IS NULL OR (instrucoes_status <> 'lida' "
                       "AND instrucoes_status NOT LIKE '%SAGE%' AND instrucoes_status NOT LIKE '%Taylor%'))")
    elif not refazer and not issns:
        filtros.append("instrucoes_status IS NULL")
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    linhas = [dict(r) for r in conn.execute(sql)]
    if issns:
        linhas = [r for r in linhas if r["issn_l"] in set(issns)]
    for r in linhas:
        r["scielo"] = bool(set(colecoes_scielo_para_issns(
            conn, [r["issn_l"], *json.loads(r["issns"] or "[]")])) & {"scl", "spa"})
    conn.close()

    leitor, conn_lock = Leitor(), threading.Lock()
    por_dominio: dict[str, list[dict]] = defaultdict(list)
    for r in linhas:
        por_dominio[_dominio(r["homepage_url"] or "") or "sem"].append(r)

    resultados: list[dict] = []
    trava = threading.Lock()

    def _lote(rows):
        for r in rows:
            res = ler_uma(leitor, db_path, conn_lock, r)
            with trava:
                resultados.append(res)
            with conn_lock:
                c = sqlite3.connect(str(db_path), timeout=120)
                c.row_factory = sqlite3.Row
                upsert_periodico(c, r["issn_l"], instrucoes_status=legivel(res["status"]),
                                 instrucoes_url=" ".join(res["urls"]) or None,
                                 instrucoes_verificado_em=date.today().isoformat())
                c.commit()
                c.close()

    # SciELO concentra muitas revistas num domínio: divide em fatias paralelas.
    tarefas = []
    for dom, rows in por_dominio.items():
        fatia = 15 if dom in ("sem", "scielo.br") else len(rows)
        for i in range(0, len(rows), fatia):
            tarefas.append(rows[i:i + fatia])
    with ThreadPoolExecutor(paralelo) as ex:
        list(ex.map(_lote, tarefas))
    return resultados


def montar_trechos(db_path: Path, destino: Path, limite: int = 14000,
                   issns: list[str] | None = None) -> int:
    """Um arquivo por revista com os trechos relevantes de cada página lida.

    Cada trecho é um bloco contíguo de linhas do texto guardado, para que a
    citação copiada dele seja substring do snapshot.
    """
    destino.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    n = 0
    por_revista: dict[str, list] = defaultdict(list)
    for s in conn.execute("SELECT s.issn_l, s.url, s.texto_path, p.titulo FROM snapshots s "
                          "JOIN periodicos p USING (issn_l) WHERE p.instrucoes_status = 'lida'"):
        if issns and s["issn_l"] not in issns:
            continue
        por_revista[s["issn_l"]].append(s)
    for issn_l, snaps in por_revista.items():
        partes = [f"REVISTA: {snaps[0]['titulo']} (ISSN {issn_l})\n"]
        tamanho = 0
        for s in snaps:
            p = Path(s["texto_path"])
            if not p.exists():
                continue
            linhas = p.read_text(encoding="utf-8").splitlines()
            marcar = [i for i, l in enumerate(linhas) if PALAVRAS_TRECHO.search(l)]
            blocos: list[list[int]] = []
            for i in marcar:
                ini, fim = max(0, i - 2), min(len(linhas), i + 3)
                if blocos and ini <= blocos[-1][1]:
                    blocos[-1][1] = max(blocos[-1][1], fim)
                else:
                    blocos.append([ini, fim])
            partes.append(f"\n=== PÁGINA: {s['url']} ===\n")
            for ini, fim in blocos:
                bloco = "\n".join(linhas[ini:fim])
                # bloco grande (parágrafo longo) não pode barrar os seguintes,
                # onde costuma estar a lista de seções
                if len(bloco) > 4000 or tamanho + len(bloco) > limite:
                    continue
                partes.append(f"--- trecho ---\n{bloco}\n")
                tamanho += len(bloco)
        (destino / f"{issn_l}.txt").write_text("".join(partes), encoding="utf-8")
        n += 1
    conn.close()
    return n

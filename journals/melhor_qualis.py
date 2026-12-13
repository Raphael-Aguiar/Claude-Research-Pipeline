"""Consulta "melhor Qualis que aceita este tipo de artigo" (13/12/2026).

Melhoria 2 da revisão de 07/12/2026. Raphael fez a mesma pergunta duas
vezes: "Pesquise qual a revista com o melhor Qualis possível que aceitaria
esse tipo de trabalho" (24/11/2026) e "Me dê os índices de impacto de cada
um, bem como o último Qualis" (01/12/2026). A consulta responde sem trabalho
manual: filtra as revistas cujos tipos de artigo, lidos na página de
instruções aos autores (instrucoes.py), incluem o tipo pedido; opcionalmente
filtra pelo tema (tópicos do OpenAlex); ordena pelo Qualis 2021-2024 e,
dentro do estrato, pelo veredito de consolidação e pelo SJR; e põe lado a
lado Qualis, pontos no credenciamento, veredito, quartil, SJR, h5, taxa,
prazo e o trecho literal da página que mostra o tipo aceito.

Revista sem tipos lidos não entra na lista principal; a consulta diz
quantas ficaram de fora por isso (`sem_tipos`), para não esconder lacuna.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata

from .rank import aderencia_topicos, carregar_pesos

# Tipo pedido -> expressão que o reconhece no nome do tipo dado pela revista.
TIPOS: dict[str, tuple[str, str]] = {
    "original": ("Artigo original",
                 r"original|research (article|paper)|artigos? de pesquisa|full (paper|article)|"
                 r"art[ií]culos? de investigaci|investiga[cç][aã]o|pesquisa original|empirical"),
    "revisao": ("Revisão", r"review|revis[aã]o|revisi[oó]n"),
    "revisao-sistematica": ("Revisão sistemática ou de escopo",
                            r"systematic|sistem[aá]tic|meta.?an[aá]lis|scoping|escopo|umbrella"),
    "relato-de-experiencia": ("Relato de experiência ou inovação",
                              r"experience|experi[eê]ncia|experiencia|innovation|inova[cç]|"
                              r"practice (report|article)|field report|implementation|"
                              r"program(me)? (report|description)|case stud|estudo de caso|"
                              r"inova[cç][aã]o tecnol[oó]gica|technological innovation"),
    "relato-de-caso": ("Relato de caso", r"case report|relatos? de caso|caso cl[ií]nico|reporte de caso"),
    "comunicacao-breve": ("Comunicação breve",
                          r"short (communication|report|paper|article)|brief (report|communication)|"
                          r"comunica[cç](ão|ao|[oõ]es) breve|nota (breve|pr[eé]via)|research letter|"
                          r"rapid communication|comunicaci[oó]n breve"),
    "ensaio-debate": ("Ensaio, debate ou opinião",
                      r"essay|ensaio|ensayo|debate|opinion|opini[aã]o|commentary|coment[aá]rio|"
                      r"perspective|perspectiva|viewpoint|ponto de vista|position paper|analysis|"
                      r"an[aá]lise|reflex"),
    "protocolo": ("Protocolo de estudo", r"protocol|protocolo"),
    "metodologico": ("Artigo metodológico ou técnico",
                     r"method|metodol|tutorial|technical|t[eé]cnic|software|data (note|paper|descriptor)"),
    "carta": ("Carta", r"letter|carta"),
    "resenha": ("Resenha", r"book review|resenha|rese[ñn]a"),
}

ORDEM_QUALIS = {"A1": 0, "A2": 1, "A3": 2, "A4": 3, "B1": 4, "B2": 5, "B3": 6, "B4": 7, "C": 8}
ORDEM_VEREDITO = {"consolidado": 0, "incerto": 1, "nao_consolidado": 2}


def _sem_acento(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def normalizar_tipo(pedido: str) -> str:
    """Aceita a chave ('relato-de-experiencia') ou o nome ('relato de experiência')."""
    p = _sem_acento(pedido).strip().replace(" ", "-")
    if p in TIPOS:
        return p
    for chave, (rotulo, _) in TIPOS.items():
        if _sem_acento(rotulo).replace(" ", "-").startswith(p):
            return chave
    raise ValueError(f"Tipo desconhecido: {pedido!r}. Use um de: {', '.join(TIPOS)}")


def tipos_que_casam(tipos_revista: list[str], chave: str) -> list[str]:
    expr = re.compile(TIPOS[chave][1], re.I)
    return [t for t in tipos_revista if expr.search(t) or expr.search(_sem_acento(t))]


def _apc(row) -> tuple[str, str | None]:
    """(texto, fonte): a taxa lida na página vence a do DOAJ."""
    if row["apc_pagina_valor"] is not None:
        if row["apc_pagina_valor"] == 0:
            return "sem taxa", row["apc_pagina_fonte"]
        return (f"{row['apc_pagina_moeda'] or ''} {row['apc_pagina_valor']:,.0f}".strip(),
                row["apc_pagina_fonte"])
    if row["apc_valor"] == 0:
        return "sem taxa (DOAJ)", row["apc_fonte"]
    if row["apc_valor"] is not None:
        return f"{row['apc_moeda'] or ''} {row['apc_valor']:,.0f} (DOAJ)".strip(), row["apc_fonte"]
    return "não disponível", None


def consultar(conn: sqlite3.Connection, tipo: str, palavras: list[str] | None = None,
              todas_as_areas: bool = False, so_consolidadas: bool = False,
              estrato_minimo: str = "B1", top: int = 25) -> dict:
    chave = normalizar_tipo(tipo)
    pontos = carregar_pesos().get("pontos_credenciamento", {})
    minimo = ORDEM_QUALIS.get(estrato_minimo, 4)
    consulta = {"keywords_en": palavras or []}
    aderencia_min = carregar_pesos().get("tema", {}).get("aderencia_minima", 0.4)
    achadas, sem_tipos, tipos_sem_casar = [], 0, 0
    for row in conn.execute("SELECT * FROM periodicos"):
        estrato = row["qualis_estrato"]
        if estrato not in ORDEM_QUALIS or ORDEM_QUALIS[estrato] > minimo:
            continue
        if not todas_as_areas and row["area_interesse"] == 0:
            continue
        if so_consolidadas and row["veredito"] != "consolidado":
            continue
        ader = aderencia_topicos(consulta, row["topicos"]) if palavras else None
        if palavras and ader < aderencia_min:
            continue
        tipos = json.loads(row["tipos_artigo"] or "[]")
        if not tipos:
            sem_tipos += 1
            continue
        casam = tipos_que_casam(tipos, chave)
        if not casam:
            tipos_sem_casar += 1
            continue
        apc, apc_fonte = _apc(row)
        achadas.append({
            "issn_l": row["issn_l"], "titulo": row["titulo"],
            "qualis": estrato, "pontos": pontos.get(estrato),
            "veredito": row["veredito"], "veredito_motivo": row["veredito_motivo"],
            "quartil": row["porta_a_quartil"], "categoria": row["porta_a_categoria"],
            "sjr": row["sjr"], "h5": row["h5"], "citedness_2yr": row["citedness_2yr"],
            "aderencia_tema": round(ader, 2) if ader is not None else None,
            "tipos_aceitos": casam, "tipos_trecho": row["tipos_trecho"],
            "tipos_fonte": row["tipos_fonte"],
            "apc": apc, "apc_fonte": apc_fonte, "apc_trecho": row["apc_pagina_trecho"],
            "prazo_dias": row["tempo_1a_decisao_dias"], "prazo_trecho": row["tempo_trecho"],
            "taxa_aceite_pct": row["taxa_aceite_pct"], "taxa_trecho": row["taxa_trecho"],
        })
    achadas.sort(key=lambda d: (ORDEM_QUALIS[d["qualis"]], ORDEM_VEREDITO.get(d["veredito"], 3),
                                -(d["aderencia_tema"] or 0), -(d["sjr"] or 0), d["titulo"].lower()))
    return {"tipo": chave, "tipo_rotulo": TIPOS[chave][0], "palavras": palavras or [],
            "estrato_minimo": estrato_minimo, "so_consolidadas": so_consolidadas,
            "total": len(achadas), "sem_tipos_lidos": sem_tipos,
            "tipos_lidos_sem_este": tipos_sem_casar, "revistas": achadas[:top]}


def em_markdown(r: dict) -> str:
    rot = {"consolidado": "consolidada", "incerto": "incerta", "nao_consolidado": "não consolidada"}
    linhas = [
        f"# Melhor Qualis que aceita: {r['tipo_rotulo']}",
        "",
        f"Revistas das suas áreas, do A1 ao {r['estrato_minimo']} no Qualis 2021-2024"
        + (", só consolidadas" if r["so_consolidadas"] else "")
        + (f", com tópicos que cobrem: {', '.join(r['palavras'])}" if r["palavras"] else "")
        + f". {r['total']} aceitam o tipo; {r['tipos_lidos_sem_este']} têm os tipos lidos e não o"
          f" aceitam; {r['sem_tipos_lidos']} ainda não têm os tipos lidos (página bloqueada ou"
          " sem lista de tipos) e não entram na conta.",
        "",
        "| # | Revista | Qualis (pontos) | Critério novo da CAPES | Quartil (categoria) | SJR | h5 | Taxa | Prazo até a 1ª decisão |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, d in enumerate(r["revistas"], 1):
        cat = f" ({d['categoria']})" if d["categoria"] else ""
        linhas.append(
            f"| {i} | {d['titulo']} | {d['qualis']} ({d['pontos']}) | {rot.get(d['veredito'], 'sem dado')} | "
            f"{d['quartil'] or '—'}{cat} | "
            f"{d['sjr'] if d['sjr'] is not None else '—'} | {d['h5'] or '—'} | {d['apc']} | "
            f"{str(d['prazo_dias']) + ' dias' if d['prazo_dias'] else '—'} |")
    linhas += ["", "## O que cada revista diz na página", ""]
    for i, d in enumerate(r["revistas"], 1):
        linhas.append(f"{i}. **{d['titulo']}**: aceita {', '.join(d['tipos_aceitos'])}. "
                      f"Trecho: \"{d['tipos_trecho']}\" ([página]({d['tipos_fonte']}))"
                      + (f"; taxa: \"{d['apc_trecho']}\"" if d["apc_trecho"] else "")
                      + (f"; prazo: \"{d['prazo_trecho']}\"" if d["prazo_trecho"] else "")
                      + (f"; taxa de aceite: \"{d['taxa_trecho']}\"" if d["taxa_trecho"] else ""))
    return "\n".join(linhas) + "\n"

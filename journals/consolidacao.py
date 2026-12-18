"""Motor de consolidação — regras da Área 22 (Saúde Coletiva), ciclo 2025-2028.

Versão das regras: REGRAS_VERSAO, relida nos documentos oficiais em
07/12/2026. A CAPES descontinuou o Qualis Periódicos e não publica lista
de revistas; a área define "periódico consolidado" por duas vias.

  Via Scopus/Web of Science (Documento de Área, seção 2.2): revista
    indexada em uma das bases, com indicador de impacto igual ou maior que
    o percentil 50 em pelo menos uma área de indexação relacionada à
    Saúde Coletiva.
  Via SciELO: o Documento de Área (02/05/2025) pede coleção SciELO Saúde
    Pública e h5 do Google Scholar acima do percentil 60 do universo da
    área, sem publicar esse universo. O Documento Orientador de APCN
    (19/06/2026) escreve "h5 maior do que 25" e "base SciELO". Aqui, revista
    da coleção Saúde Pública com h5 > H5_CORTE é consolidada (cumpre as duas
    redações); revista de outra coleção SciELO com h5 > H5_CORTE fica
    "incerta" (só cumpre a redação de 2026).

O veredito tem três estados, porque a área deixou pontos em aberto:
  consolidado      cumpre uma das vias, em categoria de saúde;
  incerto          depende de definição que a área não deu, ou de dado
                   que não temos (ver veredito_pendencias);
  nao_consolidado  não cumpre nenhuma via pelo que foi possível conferir.

O QUE CONTINUA APROXIMADO (sempre dito no relatório):
1. Percentil. O critério oficial é o percentil do CiteScore (Scopus) ou do
   Fator de Impacto (Web of Science). Sem esses dados, usa-se o quartil
   SJR do Scimago: Q1 e Q2 valem como percentil 50 ou mais. Percentil
   oficial registrado em `percentis_oficiais` vence o Scimago.
2. Categoria de saúde. Nenhum documento da área nomeia as categorias
   "relacionadas à Saúde Coletiva". HEALTH_CATEGORIES é escolha de
   curadoria deste programa. Revista com percentil 50 só fora dessa lista
   (Educação, Comunicação, Computação) sai como "incerto", não como "não".
3. Web of Science. Não há dado da Web of Science aqui: revista fora da
   Scopus pode, em tese, cumprir a via pelo Fator de Impacto.
"""

from __future__ import annotations

import json
import sqlite3

from .db import (categorias_para_issns, colecoes_scielo_para_issns,
                 em_scielo_sp, h5_para_issns, hoje_iso,
                 percentis_oficiais_para_issns, qualis_para_issns,
                 scopus_ingerida, scopus_para_issns, upsert_periodico)

FONTE_CITESCORE = "API Serial Title da Elsevier"  # prefixo da fonte em percentis_oficiais
REGRAS_VERSAO = "Área 22, Documento de Área de 02/05/2025 e APCN de 19/06/2026"
H5_CORTE = 25          # "índice H5 maior do que 25" (APCN da área, 19/06/2026)
PERCENTIL_CORTE = 50   # "igual ou maior que o Percentil 50" (Documento de Área)
ESTRATOS_A = {"A1", "A2", "A3", "A4"}

# Categorias Scopus/Scimago tratadas como "relacionadas à Saúde Coletiva".
# ESCOLHA DE CURADORIA: o Documento de Área, a ficha e o APCN não nomeiam
# nenhuma categoria (conferido em 07/12/2026). A lista reúne saúde pública,
# medicina, enfermagem, odontologia, farmácia e nutrição, e deixa de fora
# TI pura, gestão, Educação e Comunicação. A categoria que valeu é sempre
# mostrada, e revista boa só fora desta lista sai como "incerto".
HEALTH_CATEGORIES = {
    # Saúde pública / coletiva — núcleo
    "Public Health, Environmental and Occupational Health",
    "Epidemiology",
    "Health Policy",
    "Health Informatics",
    "Health Information Management",
    "Health (social science)",
    "Health Professions (miscellaneous)",
    "Health, Toxicology and Mutagenesis",
    "Community and Home Care",
    "Chemical Health and Safety",
    # Infecto / microbiologia médica
    "Infectious Diseases",
    "Microbiology (medical)",
    # Medicina (guarda-chuva e especialidades)
    "Medicine (miscellaneous)",
    "Internal Medicine",
    "Emergency Medicine",
    "Emergency Medical Services",
    "Critical Care and Intensive Care Medicine",
    "Complementary and Alternative Medicine",
    "Family Practice",
    "Primary Care",
    "Anesthesiology and Pain Medicine",
    "Cardiology and Cardiovascular Medicine",
    "Pulmonary and Respiratory Medicine",
    "Reproductive Medicine",
    "Physiology (medical)",
    "Pathology and Forensic Medicine",
    "Molecular Medicine",
    "Radiology, Nuclear Medicine and Imaging",
    "Orthopedics and Sports Medicine",
    "Pediatrics, Perinatology and Child Health",
    "Psychiatry and Mental Health",
    "Pharmacology (medical)",
    "Biochemistry (medical)",
    "Medical Laboratory Technology",
    "Biomedical Engineering",
    "Reviews and References (medical)",
    "Geriatrics and Gerontology",
    "Obstetrics and Gynecology",
    "Dermatology",
    "Endocrinology, Diabetes and Metabolism",
    "Gastroenterology",
    "Nephrology",
    "Neurology (clinical)",
    "Oncology",
    "Ophthalmology",
    "Otorhinolaryngology",
    "Rehabilitation",
    "Surgery",
    "Urology",
    "Immunology and Allergy",
    "Hematology",
    "Rheumatology",
    "Transplantation",
    "Public Health",  # rótulo curto que aparece em algumas edições
    # Enfermagem
    "Nursing (miscellaneous)",
    "Advanced and Specialized Nursing",
    "Critical Care Nursing",
    "Emergency Nursing",
    "Medical and Surgical Nursing",
    "Oncology (nursing)",
    "Pharmacology (nursing)",
    "Nurse Assisting",
    "Gerontology",
    "Maternity and Midwifery",
    "Pediatrics",
    "Issues, Ethics and Legal Aspects",
    "LPN and LVN",
    "Fundamentals and Skills",
    "Assessment and Diagnosis",
    "Care Planning",
    "Leadership and Management",
    "Research and Theory",
    "Review and Exam Preparation",
    # Odontologia / farmácia / nutrição
    "Dentistry (miscellaneous)",
    "Dental Hygiene",
    "Pharmaceutical Science",
    "Pharmacy",
    "Nutrition and Dietetics",
    "Food Science",
    "Speech and Hearing",
}

# Nomes que só existem na classificação ASJC da Scopus (o Scimago os funde
# em "(miscellaneous)"): os "General" das grandes áreas de saúde.
ASJC_GERAIS_SAUDE = {"2700", "2900", "3500", "3600"}
NOMES_GERAIS_SAUDE = {
    "General Medicine", "General Nursing", "General Dentistry",
    "General Health Professions",
    # nome que a API da Elsevier dá aos mesmos códigos 2700, 2900, 3500 e 3600
    "Medicine (all)", "Nursing (all)", "Dentistry (all)", "Health Professions (all)",
}

_ORDEM_Q = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


def categoria_e_de_saude(nome: str, codigo: str | None = None) -> bool:
    """True se a categoria conta como saúde na curadoria deste programa."""
    return (
        nome in HEALTH_CATEGORIES
        or nome in NOMES_GERAIS_SAUDE
        or (codigo or "") in ASJC_GERAIS_SAUDE
    )


def _status_scopus(conn: sqlite3.Connection, issns: list[str], no_scimago: bool):
    """(status, asjc): ativa | inativa | descontinuada | fora | None (sem lista)."""
    linha = scopus_para_issns(conn, issns)
    if linha is not None:
        asjc = json.loads(linha["asjc"] or "[]")
        if linha["descontinuado"]:
            return "descontinuada", asjc
        return ("ativa" if linha["ativo"] else "inativa"), asjc
    if not scopus_ingerida(conn):
        return (None, [])
    # Lista carregada e ISSN ausente. Se o Scimago a conhece, o desencontro
    # é de ISSN: não afirmar que está fora.
    return ((None if no_scimago else "fora"), [])


def avaliar(conn: sqlite3.Connection, issns: list[str]) -> dict:
    """Calcula o veredito de consolidação da Área 22 para um conjunto de ISSNs.

    Não grava — quem persiste é `aplicar()`. Os campos `porta_a_*`,
    `porta_b_scielo_sp` e `consolidado` são mantidos para os leitores
    antigos (site e relatórios); o resultado que vale é `veredito`.
    """
    categorias = categorias_para_issns(conn, issns)
    saude = sorted(
        ({"categoria": r["categoria"], "quartil": r["quartil"]}
         for r in categorias if categoria_e_de_saude(r["categoria"])),
        key=lambda c: _ORDEM_Q.get(c["quartil"], 9),
    )
    outras = sorted(
        ({"categoria": r["categoria"], "quartil": r["quartil"]}
         for r in categorias if not categoria_e_de_saude(r["categoria"])),
        key=lambda c: _ORDEM_Q.get(c["quartil"], 9),
    )
    scopus_status, asjc = _status_scopus(conn, issns, bool(categorias))
    asjc_saude = [n or c for c, n in asjc if categoria_e_de_saude(n, c)]

    oficiais = percentis_oficiais_para_issns(conn, issns)
    of_saude = [o for o in oficiais if categoria_e_de_saude(o["categoria"])]
    of_outras = [o for o in oficiais if not categoria_e_de_saude(o["categoria"])]

    colecoes = colecoes_scielo_para_issns(conn, issns)
    sp = em_scielo_sp(conn, issns)
    h5_linha = h5_para_issns(conn, issns)
    h5 = h5_linha["h5"] if h5_linha else None
    qualis = qualis_para_issns(conn, issns)
    estrato = qualis["estrato"] if qualis else None

    # CiteScore oficial (API da Elsevier) vence o Scimago; sem ele vale a regra antiga.
    of_cs = [o for o in oficiais if (o["fonte"] or "").startswith(FONTE_CITESCORE)]
    tem_cs = bool(of_cs)
    aprox = " Sem CiteScore oficial desta revista: vale a aproximação pelo Scimago."

    melhor = saude[0] if saude else None
    if tem_cs:
        status_a = "oficial"
    elif not categorias:
        status_a = "sem_dado"
    elif not saude:
        status_a = "sem_categoria_saude"
    elif melhor["quartil"] in ("Q1", "Q2"):
        status_a = "consolidado"
    else:
        status_a = "nao_por_scimago"

    veredito = via = None
    confianca = "media"
    motivo = ""
    pendencias: list[str] = []

    # --- Via Scopus / Web of Science -------------------------------------
    if of_saude and of_saude[0]["percentil"] >= PERCENTIL_CORTE:
        o = of_saude[0]
        veredito, via, confianca = "consolidado", "scopus_wos", "alta"
        motivo = (
            f"Percentil oficial {o['percentil']:g} em {o['categoria']} "
            f"({'Scopus' if o['base'] == 'scopus' else 'Web of Science'})."
        )
    elif status_a == "consolidado":
        veredito, via = "consolidado", "scopus_wos"
        confianca = "alta" if melhor["quartil"] == "Q1" else "media"
        motivo = (
            f"{melhor['categoria']} no {melhor['quartil'][1]}º quartil do Scimago "
            "(aproximação do percentil 50 ou mais na Scopus)." + aprox
        )
        if sp is not None and h5 is not None and h5 > H5_CORTE:
            # as duas vias ao mesmo tempo: o 2º quartil deixa de ser dúvida
            confianca = "alta"
            motivo += f" Também na coleção SciELO Saúde Pública, com h5 de {h5}."
        elif melhor["quartil"] == "Q2":
            pendencias.append(
                "Confirmar o percentil do CiteScore na Scopus: o 2º quartil do "
                "Scimago fica perto do corte."
            )

    # --- Via SciELO ------------------------------------------------------
    if veredito is None and sp is not None:
        if h5 is not None and h5 > H5_CORTE:
            veredito, via = "consolidado", "scielo_sp"
            confianca = "alta" if estrato in ESTRATOS_A else "media"
            motivo = (
                f"Coleção SciELO Saúde Pública com h5 de {h5} no Google Scholar "
                f"(corte de {H5_CORTE})."
            )
        elif h5 is None and estrato in ESTRATOS_A:
            pendencias.append(
                "Está na coleção SciELO Saúde Pública, mas o h5 não foi capturado; "
                f"o Qualis 2021-2024 ({estrato}) indica h5 acima do percentil 60 "
                "na conta que a área fez."
            )
        elif h5 is None:
            pendencias.append(
                "Está na coleção SciELO Saúde Pública, mas o h5 não foi capturado."
            )

    # --- Alerta de boas práticas ----------------------------------------
    # A CAPES elimina da produção o artigo em revista sem boas práticas
    # editoriais. O estrato C do Qualis 2021-2024 é o único sinal disso que
    # temos: revista bem colocada nas bases, mas C, não sai como consolidada.
    if veredito == "consolidado" and estrato == "C":
        pendencias.insert(0, (
            "Qualis 2021-2024 C: a área de origem a tratou como inadequada ou "
            "sem boas práticas editoriais, e artigo em revista assim é "
            "eliminado da produção do programa. " + motivo
        ))
        veredito, via, confianca = None, None, "baixa"

    # --- Incertezas ------------------------------------------------------
    if veredito is None:
        if h5 is not None and h5 > H5_CORTE and colecoes and sp is None:
            pendencias.append(
                f"Está no SciELO (fora da coleção Saúde Pública) com h5 de {h5}: "
                "cumpre a redação de 19/06/2026 (base SciELO, h5 maior que 25) e "
                "não a de 2025 (coleção Saúde Pública)."
            )
        of_boa = next((o for o in of_outras if o["percentil"] >= PERCENTIL_CORTE), None)
        outra_boa = next((c for c in outras if c["quartil"] in ("Q1", "Q2")), None)
        if of_boa is not None:
            pendencias.append(
                f"Percentil oficial {of_boa['percentil']:g} em {of_boa['categoria']}, "
                "que não é categoria de saúde: a área não disse quais categorias contam."
            )
        elif outra_boa is not None:
            pendencias.append(
                f"{outra_boa['categoria']} no {outra_boa['quartil'][1]}º quartil, mas "
                "não é categoria de saúde: a área não disse quais categorias contam."
            )
        if scopus_status == "ativa" and asjc_saude and not saude and not of_saude:
            pendencias.append(
                "A Scopus a classifica em categoria de saúde ("
                + ", ".join(asjc_saude[:3])
                + "), mas falta o percentil dessa categoria."
            )
        if pendencias:
            veredito, confianca = "incerto", "baixa"
            motivo = pendencias[0]

    # --- Não consolidado -------------------------------------------------
    if veredito is None:
        veredito = "nao_consolidado"
        if status_a == "oficial":
            confianca = "alta"
            if of_saude:
                motivo = (
                    f"CiteScore {of_saude[0]['ano']}: melhor percentil em categoria de "
                    f"saúde {of_saude[0]['percentil']:g} ({of_saude[0]['categoria']}), "
                    f"abaixo de {PERCENTIL_CORTE}"
                )
            else:
                motivo = "CiteScore sem categoria de saúde e abaixo do percentil 50 nas demais"
        elif status_a == "nao_por_scimago":
            confianca = "media"
            motivo = (
                f"Categorias de saúde só até o {melhor['quartil'][1]}º quartil do "
                f"Scimago ({melhor['categoria']})" + aprox.rstrip(".")
            )
        elif scopus_status in ("fora", "inativa", "descontinuada"):
            confianca = "alta"
            motivo = {
                "fora": "Fora da Scopus",
                "inativa": "Inativa na Scopus",
                "descontinuada": "Descontinuada pela Scopus",
            }[scopus_status]
        elif status_a == "sem_categoria_saude":
            confianca = "media"
            motivo = "Na Scopus, sem categoria de saúde e abaixo do percentil 50 nas demais"
        else:
            confianca = "baixa"
            motivo = "Sem dado de indexação na Scopus nem no Scimago"
        if sp is not None and h5 is not None:
            motivo += f"; na coleção SciELO Saúde Pública, h5 de {h5} não passa de {H5_CORTE}"
        elif colecoes and h5 is not None:
            motivo += f"; no SciELO, h5 de {h5} não passa de {H5_CORTE}"
        elif colecoes:
            motivo += "; no SciELO, sem h5 acima do corte nas listas capturadas"
        else:
            motivo += " e fora do SciELO"
        motivo += ". A Web of Science não foi conferida."

    return {
        "veredito": veredito,
        "veredito_via": via,
        "veredito_confianca": confianca,
        "veredito_motivo": motivo,
        "veredito_pendencias": pendencias,
        "scopus_status": scopus_status,
        "scopus_asjc": asjc,
        "scielo_colecoes": colecoes,
        "h5": h5,
        "h5_fonte": h5_linha["fonte"] if h5_linha else None,
        "qualis_estrato": estrato,
        "outras_categorias": outras,
        # campos antigos, mantidos para os leitores existentes
        "porta_a_status": status_a,
        "porta_a_categoria": melhor["categoria"] if melhor else None,
        "porta_a_quartil": melhor["quartil"] if melhor else None,
        "porta_a_categorias": saude,
        "porta_b_scielo_sp": sp is not None,
        "porta_b_titulo": sp["titulo"] if sp else None,
        "consolidado": veredito == "consolidado",
    }


def aplicar(conn: sqlite3.Connection, issn_l: str, issns: list[str]) -> dict:
    """Avalia e grava o veredito de consolidação no periódico."""
    v = avaliar(conn, issns)
    fonte = (
        f"{REGRAS_VERSAO}. Percentil: CiteScore oficial (API da Elsevier) ou registrado à mão; "
        "sem ele, quartil SJR do Scimago; indexação e categorias: lista de fontes da Scopus; "
        "via SciELO: articlemeta e h5 do Google Scholar Metrics"
    )
    upsert_periodico(
        conn, issn_l,
        veredito=v["veredito"],
        veredito_via=v["veredito_via"],
        veredito_confianca=v["veredito_confianca"],
        veredito_motivo=v["veredito_motivo"],
        veredito_pendencias=json.dumps(v["veredito_pendencias"], ensure_ascii=False),
        scopus_status=v["scopus_status"],
        scopus_asjc=json.dumps(v["scopus_asjc"], ensure_ascii=False),
        scielo_colecoes=json.dumps(v["scielo_colecoes"], ensure_ascii=False),
        h5=v["h5"],
        h5_fonte=v["h5_fonte"],
        regras_versao=REGRAS_VERSAO,
        porta_a_status=v["porta_a_status"],
        porta_a_categoria=v["porta_a_categoria"],
        porta_a_quartil=v["porta_a_quartil"],
        porta_a_categorias=json.dumps(v["porta_a_categorias"], ensure_ascii=False),
        porta_b_scielo_sp=1 if v["porta_b_scielo_sp"] else 0,
        consolidado=1 if v["consolidado"] else 0,
        consolidacao_fonte=fonte,
        consolidacao_verificado_em=hoje_iso(),
    )
    return v


def recalcular_todos(conn: sqlite3.Connection) -> dict:
    """Reaplica as regras a todos os periódicos da base, sem rede."""
    contagem: dict[str, int] = {}
    for row in conn.execute("SELECT issn_l, issns FROM periodicos").fetchall():
        issns = json.loads(row["issns"] or "[]") or [row["issn_l"]]
        if row["issn_l"] not in issns:
            issns = [row["issn_l"], *issns]
        v = aplicar(conn, row["issn_l"], issns)
        contagem[v["veredito"]] = contagem.get(v["veredito"], 0) + 1
    conn.commit()
    return contagem


ROTULOS_VEREDITO = {
    "consolidado": "Consolidada",
    "incerto": "Incerta",
    "nao_consolidado": "Não consolidada",
}


def rotulo_veredito(veredito: str | None) -> str:
    return ROTULOS_VEREDITO.get(veredito or "", "Sem veredito")


def rotulo_status(status: str) -> str:
    """Frase curta para cada status antigo da via Scopus (campo porta_a_status)."""
    return {
        "consolidado": "categoria de saúde no 1º ou 2º quartil do Scimago",
        "nao_por_scimago": "categorias de saúde só no 3º ou 4º quartil do Scimago",
        "sem_categoria_saude": "sem categoria de saúde no Scimago",
        "sem_dado": "fora do Scimago",
    }.get(status, status)

"""
Filtragem, amostra e critérios de transparência – anúncios políticos das eleições de 2026
TCC – Consentimento e publicidade direcionada nas eleições de 2026

Rode depois de coleta_anuncios.py:
  python filtra_amostra.py

Etapas (cada uma registrada em dados/resumo_filtragem.txt, para a metodologia):
  1. lê todos os anúncios coletados (dados/anuncios.csv), sem repetidos;
  2. classifica o anunciante pelo campo "Pago por" (bylines):
       - campanha: traz "ELEIÇÃO 2026", um CNPJ, ou menciona candidato, partido, federação ou coligação
         (a Resolução TSE nº 23.610/2019 exige que o impulsionamento seja contratado por candidatos,
          partidos, federações ou coligações, identificados por CNPJ);
       - outro: pessoa, empresa ou organização sem identificação de campanha;
       - sem identificação: campo "Pago por" vazio;
  3. seleciona os 100 anúncios de campanha com maior alcance no Brasil (br_total_reach),
     com no máximo 5 anúncios por anunciante, para a amostra não ficar concentrada em poucas campanhas;
  4. busca na API todos os campos desses 100 anúncios (público-alvo, idade, gênero, locais);
  5. aplica os critérios de transparência a cada anúncio e gera a planilha e o resumo.

A classificação automática é conferida manualmente na planilha (coluna "conferido").
"""
import csv, json, os, re, sys
from collections import Counter

import coleta_anuncios as c   # reaproveita token, chamadas à API e pastas

TAMANHO_AMOSTRA = 100
MAX_POR_ANUNCIANTE = 5     # limite de anúncios de um mesmo anunciante na amostra
csv.field_size_limit(10**8)

CNPJ = re.compile(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}")
CAMPANHA = re.compile(r"ELEI[CÇ][AÃ]O\s*2026|CANDIDAT|PARTIDO|DIRET[OÓ]RIO|FEDERA[CÇ][AÃ]O|COLIGA[CÇ][AÃ]O", re.I)


def classificar(pago_por):
    b = (pago_por or "").strip()
    if not b:
        return "sem identificação"
    if CAMPANHA.search(b) or CNPJ.search(b):
        return "campanha"
    return "outro"


def lista(v):
    if v in (None, "", "null"):
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return [v]
    return v if isinstance(v, list) else [v]


def criterios(ad):
    """Critérios de transparência: o que o eleitor consegue saber na Biblioteca de Anúncios."""
    idades = lista(ad.get("target_ages"))
    locais = lista(ad.get("target_locations"))
    genero = ad.get("target_gender") or ""
    tipos_local = sorted({(l.get("type") or "?") for l in locais if isinstance(l, dict)})
    excluidos = [l for l in locais if isinstance(l, dict) and l.get("excluded")]
    def num(x):
        try:
            return int(str(x).rstrip("+"))
        except ValueError:
            return None
    lo, hi = (num(idades[0]), num(idades[-1])) if idades else (None, None)
    # faixa ampla = do mínimo permitido (até 18 anos) até 65+ : não há segmentação por idade
    faixa_ampla = (not idades) or (lo is not None and hi is not None and lo <= 18 and hi >= 65)
    # público efetivamente atingido (distribuição informada pela Meta)
    g, ag = Counter(), Counter()
    for d in lista(ad.get("demographic_distribution")):
        if isinstance(d, dict):
            p = float(d.get("percentage") or 0)
            g[d.get("gender")] += p
            ag[d.get("age")] += p
    tot = sum(g.values()) or 1
    mulheres, homens = g.get("female", 0) / tot, g.get("male", 0) / tot
    jovens = (ag.get("18-24", 0) + ag.get("25-34", 0)) / (sum(ag.values()) or 1)
    regioes = [float(r.get("percentage") or 0) for r in lista(ad.get("delivery_by_region")) if isinstance(r, dict)]
    return {
        "informa_pago_por": "sim" if ad.get("bylines") else "não",
        "identifica_campanha": "sim" if (CAMPANHA.search(ad.get("bylines") or "") or CNPJ.search(ad.get("bylines") or "")) else "não",
        "cnpj_visivel_no_pago_por": "sim" if CNPJ.search(ad.get("bylines") or "") else "não",
        "informa_gasto": "sim" if ad.get("spend") else "não",
        "informa_impressoes": "sim" if ad.get("impressions") else "não",
        "informa_alcance": "sim" if ad.get("br_total_reach") else "não",
        "mostra_publico_atingido": "sim" if ad.get("demographic_distribution") else "não",
        "mostra_publico_alvo": "sim" if (idades or locais or genero) else "não",
        "segmenta_idade": "não" if faixa_ampla else "sim",
        "faixa_idade_alvo": f"{idades[0]}–{idades[-1]}" if idades else "",
        "segmenta_genero": "sim" if genero and genero.lower() not in ("all", "todos") else "não",
        "genero_alvo": genero,
        "segmenta_local": "sim" if locais else "não",
        "tipo_local": ";".join(tipos_local),
        "exclui_locais": "sim" if excluidos else "não",
        "publico_estimado": json.dumps(ad.get("estimated_audience_size"), ensure_ascii=False),
        "atingido_mulheres_pct": round(100 * mulheres, 1),
        "atingido_homens_pct": round(100 * homens, 1),
        "atingido_18a34_pct": round(100 * jovens, 1),
        "atingido_regiao_principal_pct": round(100 * max(regioes), 1) if regioes else "",
        "entrega_concentrada_genero": "sim" if (not genero or genero.lower() == "all") and max(mulheres, homens) > 0.6 else "não",
    }


def intervalo(mn, mx, unidade=""):
    """A Meta informa faixas. Na faixa mais alta só existe o piso (ex.: mais de 1 milhão de impressões)."""
    fmt = lambda v: f"{int(float(v)):,}".replace(",", ".")
    u = f" {unidade}" if unidade else ""
    if mn not in ("", None) and mx not in ("", None):
        return f"{fmt(mn)} a {fmt(mx)}{u}"
    if mn not in ("", None):
        return f"mais de {fmt(mn)}{u}"
    return "não informado"


def main():
    arq = os.path.join(c.SAIDA, "anuncios.csv")
    if not os.path.exists(arq):
        sys.exit("Rode primeiro: python coleta_anuncios.py")
    todos = list(csv.DictReader(open(arq, encoding="utf-8-sig"), delimiter=";"))
    for l in todos:
        l["tipo_anunciante"] = classificar(l.get("pago_por"))
    cont = Counter(l["tipo_anunciante"] for l in todos)

    def alcance(l):
        try:
            return int(float(l.get("alcance_br") or 0))
        except ValueError:
            return 0

    campanha = [l for l in todos if l["tipo_anunciante"] == "campanha"]
    amostra, por_anunciante = [], Counter()
    for l in sorted(campanha, key=alcance, reverse=True):
        if por_anunciante[l["pagina"]] >= MAX_POR_ANUNCIANTE:
            continue
        por_anunciante[l["pagina"]] += 1
        amostra.append(l)
        if len(amostra) == TAMANHO_AMOSTRA:
            break
    codigo = {}
    for l in amostra:
        codigo.setdefault(l["pagina"], f"A{len(codigo) + 1:02d}")
    ids = [l["id"] for l in amostra]

    # detalhes completos só dos 100
    c.detalhar(c.ler_token(), ids)
    det = {}
    if os.path.exists(c.DETALHES):
        for linha in open(c.DETALHES, encoding="utf-8"):
            ad = json.loads(linha)
            det[ad["id"]] = ad

    saida = []
    for pos, l in enumerate(amostra, 1):
        ad = det.get(l["id"], {})
        ad.setdefault("bylines", l.get("pago_por"))
        linha = {
            "posicao": pos, "codigo_anunciante": codigo[l["pagina"]], "id": l["id"],
            "pagina": l["pagina"], "pago_por": l["pago_por"],
            "inicio": l["inicio"], "fim": l["fim"], "alcance_br": alcance(l),
            "impressoes": intervalo(l["impressoes_min"], l["impressoes_max"]),
            "gasto": intervalo(l["gasto_min"], l["gasto_max"], l["moeda"]),
            "link_biblioteca": l["link_biblioteca"],
        }
        linha.update(criterios(ad))
        linha["conferido"] = ""
        saida.append(linha)

    with open(os.path.join(c.SAIDA, "amostra_top100.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(saida[0].keys()), delimiter=";")
        w.writeheader(); w.writerows(saida)

    # versão anonimizada (para o apêndice): sem nome de página, "Pago por" e link
    anon = [{k: v for k, v in x.items() if k not in ("pagina", "pago_por", "link_biblioteca", "id")} for x in saida]
    with open(os.path.join(c.SAIDA, "amostra_top100_anonimizada.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(anon[0].keys()), delimiter=";")
        w.writeheader(); w.writerows(anon)

    chaves = ["informa_pago_por", "identifica_campanha", "cnpj_visivel_no_pago_por", "informa_gasto", "informa_impressoes", "informa_alcance",
              "mostra_publico_atingido", "mostra_publico_alvo", "segmenta_idade", "segmenta_genero",
              "segmenta_local", "exclui_locais", "entrega_concentrada_genero"]
    with open(os.path.join(c.SAIDA, "resumo_filtragem.txt"), "w", encoding="utf-8") as f:
        f.write("ETAPAS DA FILTRAGEM\n")
        f.write(f"1. Anúncios coletados (únicos): {len(todos)}\n")
        f.write("2. Classificação pelo campo 'Pago por':\n")
        for k in ("campanha", "outro", "sem identificação"):
            f.write(f"     {k}: {cont.get(k, 0)}\n")
        f.write(f"3. Amostra: {len(amostra)} anúncios de campanha com maior alcance no Brasil, "
                f"no máximo {MAX_POR_ANUNCIANTE} por anunciante ({len(codigo)} anunciantes)\n")
        f.write(f"4. Anúncios da amostra com detalhes completos: {sum(1 for i in ids if i in det)}\n\n")
        f.write("CRITÉRIOS DE TRANSPARÊNCIA (amostra)\n")
        for k in chaves:
            sim = sum(1 for s in saida if s[k] == "sim")
            f.write(f"  {k}: {sim} de {len(saida)} ({100 * sim / len(saida):.0f}%)\n")
        def media(k):
            v = [float(x[k]) for x in saida if x[k] not in ("", None)]
            return sum(v) / len(v) if v else 0
        f.write("\nPÚBLICO EFETIVAMENTE ATINGIDO (média da amostra, distribuição informada pela Meta)\n")
        f.write(f"  mulheres: {media('atingido_mulheres_pct'):.1f}% | homens: {media('atingido_homens_pct'):.1f}%\n")
        f.write(f"  pessoas de 18 a 34 anos: {media('atingido_18a34_pct'):.1f}%\n")
        f.write(f"  participação da região principal no alcance: {media('atingido_regiao_principal_pct'):.1f}%\n")
        f.write(f"  anunciantes distintos na amostra: {len(set(x['pagina'] for x in saida))}\n")
        f.write("\nTipos de local usados na segmentação: "
                + str(Counter(t for s in saida for t in s["tipo_local"].split(";") if t)) + "\n")
    print(open(os.path.join(c.SAIDA, "resumo_filtragem.txt"), encoding="utf-8").read())
    print("Planilha da amostra: dados/amostra_top100.csv")


if __name__ == "__main__":
    main()

"""
Coleta de anúncios políticos na Biblioteca de Anúncios da Meta (Ad Library API)
TCC – Consentimento e publicidade direcionada nas eleições de 2026

Uso (no terminal, dentro desta pasta):
  python coleta_anuncios.py            -> coleta (retoma de onde parou) e gera dados/anuncios.csv
  python coleta_anuncios.py processar  -> só gera as planilhas a partir do que já foi coletado

O token fica em token.txt, nesta pasta (ou na variável de ambiente META_TOKEN).
Nunca cole o token no texto do TCC nem em prints.

Como funciona:
  - fase 1: uma consulta para a semana inteira (27/09 a 03/10/2026), só com campos leves;
  - se a API reclamar (erro 1 / 500), reduz o tamanho da página e tenta de novo;
  - salva o progresso em dados/progresso.json: se parar, é só rodar de novo que ele continua;
  - anúncios repetidos (de coletas anteriores) são contados uma vez só;
  - a escolha da amostra e os critérios de transparência ficam em filtra_amostra.py.

Saídas (pasta "dados"):
  anuncios_brutos.jsonl  – respostas da API, sem alteração (pode ter repetidos)
  anuncios.csv           – um anúncio por linha (sem repetidos), campos usados na análise
  coleta_log.txt         – parâmetros, datas e contagens (para a metodologia)

Só usa a biblioteca padrão do Python (3.9 ou mais recente).
"""
import csv, json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import date, datetime, timedelta, timezone

# ---------------- parâmetros da coleta (descritos na metodologia) ----------------
VERSAO_API = "v27.0"
PAIS = "BR"
DATA_INICIO = date(2026, 9, 27)   # semana anterior ao 1º turno
DATA_FIM = date(2026, 10, 3)
TAMANHO_AMOSTRA = 100
LIMITE_INICIAL = 500               # anúncios por página; cai sozinho se a API reclamar
LIMITE_MINIMO = 25
# Fase 1 (todos os anúncios): só os campos necessários para escolher a amostra -> respostas leves e rápidas
CAMPOS_LEVES = ["id", "page_id", "page_name", "bylines", "ad_delivery_start_time",
                "ad_delivery_stop_time", "impressions", "spend", "currency", "br_total_reach"]
# Fase 2 (só os 100 da amostra): todos os campos da análise
CAMPOS = [
    "id", "page_id", "page_name", "bylines", "ad_creation_time",
    "ad_delivery_start_time", "ad_delivery_stop_time", "ad_snapshot_url",
    "publisher_platforms", "languages", "currency", "spend", "impressions",
    "br_total_reach", "estimated_audience_size",
    "target_ages", "target_gender", "target_locations",
    "demographic_distribution", "delivery_by_region",
]
# ----------------------------------------------------------------------------------

PASTA = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(PASTA, "dados")
BRUTOS = os.path.join(SAIDA, "anuncios_brutos.jsonl")
PROGRESSO = os.path.join(SAIDA, "progresso.json")


class ErroAPI(Exception):
    pass


def ler_token():
    t = os.environ.get("META_TOKEN", "").strip()
    arq = os.path.join(PASTA, "token.txt")
    if not t and os.path.exists(arq):
        t = open(arq, encoding="utf-8").read().strip()
    if not t:
        sys.exit("Token não encontrado: crie token.txt ao lado do script ou defina META_TOKEN.")
    return t


def sem_token(url):
    """Remove o token de uma URL antes de salvar no arquivo de progresso."""
    p = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if k != "access_token"]
    return urllib.parse.urlunsplit(p._replace(query=urllib.parse.urlencode(q)))


def com_token(url, token, limite=None):
    p = urllib.parse.urlsplit(url)
    q = dict(urllib.parse.parse_qsl(p.query, keep_blank_values=True))
    q["access_token"] = token
    if limite:
        q["limit"] = str(limite)
    return urllib.parse.urlunsplit(p._replace(query=urllib.parse.urlencode(q)))


def chamar(url):
    """Uma chamada. Devolve o JSON ou levanta ErroAPI(codigo_http, codigo_meta, mensagem)."""
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        corpo = e.read().decode("utf-8", "replace")
        try:
            erro = json.loads(corpo).get("error", {})
        except ValueError:
            erro = {"message": corpo[:300]}
        raise ErroAPI(e.code, erro.get("code"), erro.get("message", ""))
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErroAPI(0, None, f"falha de rede: {e}")


def url_inicial():
    params = {
        "ad_type": "POLITICAL_AND_ISSUE_ADS",
        "ad_reached_countries": json.dumps([PAIS]),
        "ad_delivery_date_min": DATA_INICIO.isoformat(),
        "ad_delivery_date_max": DATA_FIM.isoformat(),
        "ad_active_status": "ALL",
        "search_terms": "''",
        "fields": ",".join(CAMPOS_LEVES),
        "limit": LIMITE_INICIAL,
    }
    return f"https://graph.facebook.com/{VERSAO_API}/ads_archive?" + urllib.parse.urlencode(params)


def coletar(token):
    """Fase 1: varre todos os anúncios políticos veiculados no Brasil na semana, com campos leves."""
    os.makedirs(SAIDA, exist_ok=True)
    prog = json.load(open(PROGRESSO, encoding="utf-8")) if os.path.exists(PROGRESSO) else {}
    chave = "semana"
    estado = prog.get(chave, {})
    if estado.get("concluido"):
        print(f"Coleta já concluída ({estado.get('anuncios', 0)} anúncios).")
        return True
    url = estado.get("proxima") or url_inicial()
    limite = estado.get("limite", LIMITE_INICIAL)
    n = estado.get("anuncios", 0)
    falhas = 0
    print(f"Coletando anúncios veiculados de {DATA_INICIO} a {DATA_FIM}...")
    while url:
        try:
            dados = chamar(com_token(url, token, limite))
        except ErroAPI as e:
            http, codigo, msg = e.args
            if codigo == 190:
                sys.exit("Token inválido ou expirado. Gere outro token, salve em token.txt e rode de novo.")
            if codigo in (4, 17, 32, 613) or http == 429:
                print(f"  limite de uso da API (código {codigo}); aguardando 5 minutos...")
                time.sleep(300)
                continue
            if (codigo == 1 or http >= 500) and limite > LIMITE_MINIMO:
                limite = max(LIMITE_MINIMO, limite // 2)
                print(f"  a API não aguentou a página (código {codigo}); reduzindo para {limite} por página")
                time.sleep(10)
                continue
            falhas += 1
            if falhas > 4:
                prog[chave] = {"proxima": sem_token(url), "limite": limite, "anuncios": n}
                json.dump(prog, open(PROGRESSO, "w", encoding="utf-8"), indent=1)
                print(f"  erro persistente (HTTP {http}, código {codigo}): {msg}")
                print("  Progresso salvo. Rode o script de novo mais tarde para continuar.")
                return False
            espera = 60 * falhas
            print(f"  erro temporário (HTTP {http}, código {codigo}); aguardando {espera}s...")
            time.sleep(espera)
            continue
        falhas = 0
        with open(BRUTOS, "a", encoding="utf-8") as f:
            for ad in dados.get("data", []):
                f.write(json.dumps(ad, ensure_ascii=False) + "\n")
                n += 1
        nxt = (dados.get("paging") or {}).get("next")
        url = sem_token(nxt) if nxt else None
        prog[chave] = {"proxima": url, "limite": limite, "anuncios": n, "concluido": url is None}
        json.dump(prog, open(PROGRESSO, "w", encoding="utf-8"), indent=1)
        print(f"  {n} anúncios")
        time.sleep(0.5)
    return True


DETALHES = os.path.join(SAIDA, "amostra_detalhes.jsonl")


def detalhar(token, ids):
    """Fase 2: busca todos os campos da análise só para os anúncios da amostra.
    A API não aceita consultar um anúncio pelo número; por isso a busca é feita
    pelas páginas (perfis) que veicularam os anúncios da amostra, 10 por vez,
    no mesmo período, guardando só os anúncios que estão na amostra."""
    feitos = set()
    if os.path.exists(DETALHES):
        feitos = {json.loads(l)["id"] for l in open(DETALHES, encoding="utf-8")}
    falta = set(i for i in ids if i not in feitos)
    if not falta:
        print("Amostra já detalhada.")
        return
    pagina_de = {}
    for linha in open(BRUTOS, encoding="utf-8"):
        if '"id"' not in linha:
            continue
        ad = json.loads(linha)
        if ad.get("id") in falta and ad.get("page_id"):
            pagina_de[ad["id"]] = ad["page_id"]
    paginas = sorted(set(pagina_de.values()))
    print(f"\nDetalhando a amostra: {len(falta)} anúncios de {len(paginas)} páginas")
    for k in range(0, len(paginas), 10):
        grupo = paginas[k:k + 10]
        alvo = {i for i, p in pagina_de.items() if p in grupo and i in falta}
        params = {
            "ad_type": "POLITICAL_AND_ISSUE_ADS",
            "ad_reached_countries": json.dumps([PAIS]),
            "ad_delivery_date_min": DATA_INICIO.isoformat(),
            "ad_delivery_date_max": DATA_FIM.isoformat(),
            "ad_active_status": "ALL",
            "search_page_ids": json.dumps(grupo),
            "fields": ",".join(CAMPOS),
            "limit": 100,
        }
        url = f"https://graph.facebook.com/{VERSAO_API}/ads_archive?" + urllib.parse.urlencode(params)
        limite = 100
        while url and alvo:
            try:
                dados = chamar(com_token(url, token, limite))
            except ErroAPI as e:
                http, codigo, msg = e.args
                if codigo == 190:
                    sys.exit("Token inválido ou expirado. Gere outro, salve em token.txt e rode de novo.")
                if (codigo == 1 or http >= 500) and limite > LIMITE_MINIMO:
                    limite = max(LIMITE_MINIMO, limite // 2)
                    time.sleep(10)
                    continue
                if codigo in (4, 17, 32, 613) or http == 429:
                    print("  limite de uso da API; aguardando 5 minutos...")
                    time.sleep(300)
                    continue
                print(f"  erro ao detalhar páginas {grupo}: HTTP {http}, código {codigo}: {msg}")
                break
            with open(DETALHES, "a", encoding="utf-8") as f:
                for ad in dados.get("data", []):
                    if ad.get("id") in alvo:
                        f.write(json.dumps(ad, ensure_ascii=False) + "\n")
                        alvo.discard(ad["id"]); falta.discard(ad["id"])
            nxt = (dados.get("paging") or {}).get("next")
            url = sem_token(nxt) if nxt else None
            time.sleep(0.5)
        print(f"  páginas {k + 1}–{min(k + 10, len(paginas))} de {len(paginas)}: faltam {len(falta)} anúncios")
    if falta:
        print(f"  {len(falta)} anúncios não foram encontrados nos detalhes: " + ", ".join(sorted(falta)))


def faixa(ad, chave):
    v = ad.get(chave) or {}
    lo, hi = v.get("lower_bound"), v.get("upper_bound")
    return (int(lo) if lo not in (None, "") else None, int(hi) if hi not in (None, "") else None)


def processar():
    if not os.path.exists(BRUTOS):
        sys.exit("Ainda não há dados coletados.")
    unicos, linhas_lidas = {}, 0
    for linha in open(BRUTOS, encoding="utf-8"):
        linhas_lidas += 1
        ad = json.loads(linha)
        unicos[ad["id"]] = ad          # se repetido, fica a versão mais recente
    if os.path.exists(DETALHES):
        for linha in open(DETALHES, encoding="utf-8"):
            ad = json.loads(linha)
            unicos[ad["id"]] = {**unicos.get(ad["id"], {}), **ad}
    linhas = []
    for ad in unicos.values():
        imp, gasto = faixa(ad, "impressions"), faixa(ad, "spend")
        linhas.append({
            "id": ad.get("id"),
            "pagina": ad.get("page_name"),
            "pago_por": ad.get("bylines"),
            "inicio": ad.get("ad_delivery_start_time"),
            "fim": ad.get("ad_delivery_stop_time"),
            "plataformas": ";".join(ad.get("publisher_platforms") or []),
            "impressoes_min": imp[0], "impressoes_max": imp[1],
            "gasto_min": gasto[0], "gasto_max": gasto[1], "moeda": ad.get("currency"),
            "alcance_br": ad.get("br_total_reach"),
            "publico_estimado": json.dumps(ad.get("estimated_audience_size"), ensure_ascii=False),
            "alvo_idades": json.dumps(ad.get("target_ages"), ensure_ascii=False),
            "alvo_genero": ad.get("target_gender"),
            "alvo_locais": json.dumps(ad.get("target_locations"), ensure_ascii=False),
            "distribuicao_demografica": json.dumps(ad.get("demographic_distribution"), ensure_ascii=False),
            "distribuicao_regional": json.dumps(ad.get("delivery_by_region"), ensure_ascii=False),
            "link_biblioteca": f"https://www.facebook.com/ads/library/?id={ad.get('id')}",
        })
    campos = list(linhas[0].keys())
    with open(os.path.join(SAIDA, "anuncios.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";"); w.writeheader(); w.writerows(linhas)
    prog = json.load(open(PROGRESSO, encoding="utf-8")) if os.path.exists(PROGRESSO) else {}
    with open(os.path.join(SAIDA, "coleta_log.txt"), "w", encoding="utf-8") as f:
        f.write(f"Planilhas geradas em (UTC): {datetime.now(timezone.utc).isoformat()}\n")
        f.write(f"Endpoint: graph.facebook.com/{VERSAO_API}/ads_archive\n")
        f.write(f"Parâmetros: ad_type=POLITICAL_AND_ISSUE_ADS, ad_reached_countries={PAIS}, "
                f"ad_active_status=ALL, ad_delivery_date_min={DATA_INICIO}, ad_delivery_date_max={DATA_FIM}\n")
        for k in sorted(prog):
            f.write(f"  {k}: {prog[k].get('anuncios', 0)} registros, concluído={prog[k].get('concluido', False)}\n")
        f.write(f"Registros brutos: {linhas_lidas}; anúncios únicos: {len(linhas)}\n")
    print(f"\nPlanilhas geradas: {len(linhas)} anúncios únicos ({linhas_lidas} registros). Pasta: {SAIDA}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "processar":
        processar()
    else:
        ok = coletar(ler_token())
        processar()
        if ok:
            print("\nColeta concluída. Próximo passo: python filtra_amostra.py")
        else:
            print("\nA coleta ainda não terminou: rode o script de novo para continuar.")

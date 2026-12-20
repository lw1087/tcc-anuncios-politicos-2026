"""
Sorteia 30 anúncios pagos por anunciantes sem identificação de campanha
(categoria "outro") para conferência manual na Biblioteca de Anúncios.

Uso:  python sorteia_outros.py
Saída: dados/conferencia_outros30.csv (contém nomes; não publicar)

A semente fixa (SEMENTE) permite repetir o mesmo sorteio.
"""
import csv, os, random, sys
import filtra_amostra as f

SEMENTE = 2026
TAMANHO = 30
PASTA = os.path.dirname(os.path.abspath(__file__))
ENTRADA = os.path.join(PASTA, "dados", "anuncios.csv")
SAIDA = os.path.join(PASTA, "dados", "conferencia_outros30.csv")

csv.field_size_limit(sys.maxsize)
with open(ENTRADA, encoding="utf-8-sig", newline="") as fh:
    outros = [r for r in csv.DictReader(fh, delimiter=";") if f.classificar(r["pago_por"]) == "outro"]

random.seed(SEMENTE)
sorteados = random.sample(outros, TAMANHO)

with open(SAIDA, "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["n", "link_biblioteca", "pagina", "pago_por", "inicio", "fim", "alcance_br",
                "gasto", "classificacao", "observacao"])
    for i, r in enumerate(sorteados, 1):
        gasto = f"{r['gasto_min']} a {r['gasto_max']} {r['moeda']}" if r["gasto_max"] else f"mais de {r['gasto_min']} {r['moeda']}"
        w.writerow([i, r["link_biblioteca"], r["pagina"], r["pago_por"], r["inicio"], r["fim"],
                    r["alcance_br"], gasto, "", ""])

print(f"{len(outros)} anúncios na categoria 'outro'; {TAMANHO} sorteados (semente {SEMENTE}).")
print("Arquivo:", SAIDA)

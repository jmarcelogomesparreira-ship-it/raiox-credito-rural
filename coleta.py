"""
Raio-X do Crédito Rural — coleta de dados do Banco Central (SICOR, API Olinda).

Fase 1 (baixar): busca custeio e investimento por município e produto, estado por estado,
ano por ano, e guarda em cache/ (só baixa o que ainda não tem; o ano corrente é sempre rebaixado).
Fase 2 (resumir): monta os arquivos que o site usa:
    dados/brasil.js      resumo do país (estados e municípios, por ano)
    dados/uf/XX.js       detalhe de cada estado (municípios × ano × produto/programa/mês)

Uso:  python coleta.py            (baixa o que falta e resume)
      python coleta.py --resumir  (só resume o cache)
"""
import gzip
import json
import os
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timezone

BASE = "https://olinda.bcb.gov.br/olinda/servico/SICOR/versao/v2/odata"
ANO_INI = 2019
ANO_FIM = date.today().year
CACHE = "cache"

UFS = {  # código do SICOR -> (sigla, região)
    "1": ("AC", "Norte"), "2": ("AL", "Nordeste"), "3": ("AM", "Norte"), "4": ("AP", "Norte"),
    "5": ("BA", "Nordeste"), "6": ("CE", "Nordeste"), "7": ("DF", "Centro-Oeste"), "8": ("ES", "Sudeste"),
    "10": ("GO", "Centro-Oeste"), "11": ("MA", "Nordeste"), "12": ("MG", "Sudeste"), "13": ("MS", "Centro-Oeste"),
    "14": ("MT", "Centro-Oeste"), "15": ("PA", "Norte"), "16": ("PB", "Nordeste"), "17": ("PE", "Nordeste"),
    "18": ("PI", "Nordeste"), "19": ("PR", "Sul"), "20": ("RJ", "Sudeste"), "21": ("RN", "Nordeste"),
    "22": ("RO", "Norte"), "23": ("RR", "Norte"), "24": ("RS", "Sul"), "25": ("SC", "Sul"),
    "26": ("SE", "Nordeste"), "27": ("SP", "Sudeste"), "28": ("TO", "Norte"),
}

CAMPOS = {
    "CusteioMunicipioProduto": "Municipio,nomeProduto,MesEmissao,cdPrograma,VlCusteio,AreaCusteio,codCadMu,codIbge,Atividade",
    "InvestMunicipioProduto": "Municipio,nomeProduto,MesEmissao,cdPrograma,VlInvest,AreaInvest,cdMunicipio,Atividade",
}

# programas -> porte do produtor
PORTE = {"0001": "Pronaf", "0050": "Pronamp"}  # o resto: "Demais"


def get_json(url, tentativas=2, timeout=180):
    erro = None
    for k in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "raiox-credito-rural/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                txt = r.read().decode("utf-8")
            if txt.lstrip().startswith("/*"):  # a API devolve erro dentro de comentário
                raise RuntimeError(txt.strip()[:120])
            return json.loads(txt)["value"]
        except Exception as e:
            erro = e
            time.sleep(3 * (k + 1))
    raise erro


def consulta(recurso, filtro, tentativas=2):
    q = urllib.parse.urlencode({"$format": "json", "$top": "1000000", "$select": CAMPOS[recurso], "$filter": filtro},
                               quote_via=urllib.parse.quote, safe="$',")
    return get_json(f"{BASE}/{recurso}?{q}", tentativas)


def baixar(recurso, cd, ano):
    os.makedirs(CACHE, exist_ok=True)
    caminho = f"{CACHE}/{recurso}_{UFS[cd][0]}_{ano}.json.gz"
    if os.path.exists(caminho) and (ano < ANO_FIM or time.time() - os.path.getmtime(caminho) < 86400):
        return caminho
    filtro = f"AnoEmissao eq '{ano}' and cdEstado eq '{cd}'"
    try:
        linhas = consulta(recurso, filtro)
    except Exception:  # ano muito grande para uma consulta: vai mês a mês
        linhas = []
        for m in range(1, 13):
            if ano == ANO_FIM and m > date.today().month:
                break
            linhas += consulta(recurso, f"{filtro} and MesEmissao eq '{m:02d}'", 4)
    with gzip.open(caminho, "wt", encoding="utf-8") as f:
        json.dump(linhas, f, ensure_ascii=False, separators=(",", ":"))
    return caminho


def fase_baixar(paralelo=4):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    t0 = time.time()
    tarefas = [(r, cd, a) for a in range(ANO_FIM, ANO_INI - 1, -1) for cd in UFS for r in CAMPOS]
    erros = []

    def uma(tarefa):
        r, cd, a = tarefa
        t = time.time()
        baixar(r, cd, a)
        return time.time() - t

    with ThreadPoolExecutor(paralelo) as ex:
        futuros = {ex.submit(uma, t): t for t in tarefas}
        for i, f in enumerate(as_completed(futuros), 1):
            r, cd, a = futuros[f]
            try:
                print(f"[{i}/{len(tarefas)}] {r[:7]} {UFS[cd][0]} {a} ok ({f.result():.0f}s, total {(time.time()-t0)/60:.0f}min)", flush=True)
            except Exception as e:
                erros.append(futuros[f])
                print(f"[{i}/{len(tarefas)}] {r[:7]} {UFS[cd][0]} {a} ERRO {e}", flush=True)
    for r, cd, a in erros:  # segunda chance, uma de cada vez
        try:
            baixar(r, cd, a)
            print(f"retry {r[:7]} {UFS[cd][0]} {a} ok", flush=True)
        except Exception as e:
            print(f"retry {r[:7]} {UFS[cd][0]} {a} ERRO {e}", flush=True)


def limpa_produto(p):
    p = (p or "").strip().strip('"').strip()
    return p[:1] + p[1:].lower() if p else "Não informado"


def titulo(nome):
    pequenas = {"de", "da", "do", "das", "dos", "e", "d'"}
    partes = nome.lower().split()
    return " ".join(w if (w in pequenas and i) else w[:1].upper() + w[1:] for i, w in enumerate(partes))


def fase_resumir():
    anos = list(range(ANO_INI, ANO_FIM + 1))
    ia = {a: i for i, a in enumerate(anos)}
    NA = len(anos)
    cad2ibge, nomes = {}, {}
    brasil_uf = {}
    mun_resumo = {}  # ibge -> {"n","uf","c":[...],"i":[...]}
    meses_ultimo = set()
    os.makedirs("dados/uf", exist_ok=True)

    # 1ª passada: mapa de códigos (custeio tem o código do BC e o do IBGE)
    for cd, (uf, reg) in UFS.items():
        for a in anos:
            p = f"{CACHE}/CusteioMunicipioProduto_{uf}_{a}.json.gz"
            if not os.path.exists(p):
                continue
            for r in json.load(gzip.open(p, "rt", encoding="utf-8")):
                if r.get("codIbge"):
                    cad2ibge[r["codCadMu"]] = r["codIbge"]
                    nomes[r["codIbge"]] = (titulo(r["Municipio"]), uf)

    for cd, (uf, reg) in UFS.items():
        # mun -> estruturas
        tot = defaultdict(lambda: {"c": [0.0] * NA, "i": [0.0] * NA, "ac": [0.0] * NA, "nc": [0] * NA, "ni": [0] * NA})
        prod_c = defaultdict(lambda: defaultdict(lambda: [0.0] * NA))   # mun -> produto -> valor custeio/ano
        area_c = defaultdict(lambda: defaultdict(lambda: [0.0] * NA))
        prod_i = defaultdict(lambda: defaultdict(lambda: [0.0] * NA))
        porte = defaultdict(lambda: defaultdict(lambda: [0.0] * NA))    # mun -> porte -> valor (c+i)
        ativ = defaultdict(lambda: {"Agrícola": [0.0] * NA, "Pecuária": [0.0] * NA})
        mes = defaultdict(lambda: [[0.0] * 12 for _ in range(NA)])     # mun -> ano -> mês (c+i)
        tem = False
        for a in anos:
            k = ia[a]
            for rec, campo_v, campo_a, kind in (("CusteioMunicipioProduto", "VlCusteio", "AreaCusteio", "c"),
                                                ("InvestMunicipioProduto", "VlInvest", "AreaInvest", "i")):
                p = f"{CACHE}/{rec}_{uf}_{a}.json.gz"
                if not os.path.exists(p):
                    continue
                tem = True
                for r in json.load(gzip.open(p, "rt", encoding="utf-8")):
                    v = float(r[campo_v] or 0)
                    if v <= 0:
                        continue
                    ib = r.get("codIbge") or cad2ibge.get(r.get("cdMunicipio") or r.get("codCadMu"))
                    if not ib:
                        continue
                    if ib not in nomes:
                        nomes[ib] = (titulo(r["Municipio"]), uf)
                    t = tot[ib]
                    t[kind][k] += v
                    t["n" + kind][k] += 1
                    if kind == "c":
                        t["ac"][k] += float(r[campo_a] or 0)
                    pr = limpa_produto(r["nomeProduto"])
                    (prod_c if kind == "c" else prod_i)[ib][pr][k] += v
                    if kind == "c":
                        area_c[ib][pr][k] += float(r[campo_a] or 0)
                    porte[ib][PORTE.get(r["cdPrograma"], "Demais")][k] += v
                    ativ[ib]["Agrícola" if r.get("Atividade") == "1" else "Pecuária"][k] += v
                    m = int(r["MesEmissao"]) - 1
                    if 0 <= m < 12:
                        mes[ib][k][m] += v
                        if a == ANO_FIM:
                            meses_ultimo.add(m + 1)
        if not tem:
            continue

        r2 = lambda xs: [round(x) for x in xs]
        muns = {}
        for ib in tot:
            def top(d, n=12):
                itens = sorted(d.items(), key=lambda kv: -sum(kv[1]))
                out = {p: r2(v) for p, v in itens[:n]}
                resto = [sum(v[k] for _, v in itens[n:]) for k in range(NA)]
                if any(resto):
                    out["Outros"] = r2(resto)
                return out
            pc = top(prod_c[ib])
            muns[ib] = {
                "n": nomes[ib][0],
                "c": r2(tot[ib]["c"]), "i": r2(tot[ib]["i"]),
                "ac": r2(tot[ib]["ac"]),
                "pc": pc,
                "pa": {p: r2(area_c[ib][p]) for p in pc if p != "Outros"},
                "pi": top(prod_i[ib], 8),
                "po": {k: r2(v) for k, v in porte[ib].items()},
                "at": {k: r2(v) for k, v in ativ[ib].items()},
                "me": [r2(x) for x in mes[ib]],
            }
            mun_resumo[ib] = {"n": nomes[ib][0], "uf": uf, "c": r2(tot[ib]["c"]), "i": r2(tot[ib]["i"])}
        # totais do estado
        def soma(chave):
            return [round(sum(m[chave][k] for m in muns.values())) for k in range(NA)]
        prods_uf = defaultdict(lambda: [0] * NA)
        for m in muns.values():
            for p, v in m["pc"].items():
                if p != "Outros":
                    for k in range(NA):
                        prods_uf[p][k] += v[k]
        brasil_uf[uf] = {"r": reg, "c": soma("c"), "i": soma("i"),
                         "pc": dict(sorted(((p, v) for p, v in prods_uf.items()), key=lambda kv: -sum(kv[1]))[:10])}
        with open(f"dados/uf/{uf}.js", "w", encoding="utf-8") as f:
            f.write(f"window.UF_DADOS=window.UF_DADOS||{{}};window.UF_DADOS['{uf}']=" +
                    json.dumps({"anos": anos, "muns": muns}, ensure_ascii=False, separators=(",", ":")) + ";")
        print(f"{uf}: {len(muns)} municípios, {os.path.getsize(f'dados/uf/{uf}.js')/1e6:.1f} MB")

    resumo = {
        "atualizado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "anos": anos,
        "ultimoMes": max(meses_ultimo) if meses_ultimo else 12,
        "fonte": "Banco Central do Brasil — SICOR (API Olinda): custeio e investimento por município e produto",
        "ufs": brasil_uf,
        "muns": mun_resumo,
    }
    with open("dados/brasil.js", "w", encoding="utf-8") as f:
        f.write("window.BR=" + json.dumps(resumo, ensure_ascii=False, separators=(",", ":")) + ";")
    print(f"brasil.js: {len(mun_resumo)} municípios, {os.path.getsize('dados/brasil.js')/1e6:.1f} MB")


if __name__ == "__main__":
    if "--resumir" not in sys.argv:
        fase_baixar()
    fase_resumir()

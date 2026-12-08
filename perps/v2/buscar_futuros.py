"""Traders de Hyperliquid que operan equivalentes de futuros (Nasdaq, S&P, oro, plata, petróleo, gas, cobre)
con buena consistencia. Parte de los 158 consistentes de buscar.py.
Por trader: cierres, acierto (WR), profit factor, días y meses positivos, duración mediana y ritmo de cierres,
y copia simulada solo de esos mercados ($10K, 3x máx., sin reglas de fondeo)."""
import json, os, sys, time, statistics as st, urllib.request as U, datetime as D, collections
sys.path.insert(0, ".."); import simular_copia as S
MERC = {"xyz:XYZ100", "xyz:SP500", "xyz:GOLD", "xyz:SILVER", "xyz:COPPER", "xyz:BRENTOIL", "xyz:NATGAS",
        "xyz:ALUMINIUM", "xyz:PLATINUM", "xyz:PALLADIUM", "xyz:CL"}
def post(b):
    for i in range(6):
        try: return json.load(U.urlopen(U.Request("https://api.hyperliquid.xyz/info", data=json.dumps(b).encode(), headers={"Content-Type": "application/json"}), timeout=40))
        except Exception: time.sleep(4 * (i + 1))
h = [json.loads(l) for l in open("consistencia.jsonl")]
cands = [r for r in h if r.get("meses", 0) >= 6 and r["meses_pos"] / r["meses"] >= 0.7 and r.get("peor_caida", 1) <= 0.4 and r.get("pnl_90d", 0) > 0]
ahora = time.time(); t90 = int((ahora - 90 * 86400) * 1000)
res = {}
for r in cands:
    d = r["dir"]
    f = []; t = t90
    for _ in range(15):
        p = post({"type": "userFillsByTime", "user": d, "startTime": t, "aggregateByTime": True}) or []
        if not p: break
        f += p; t = p[-1]["time"] + 1
        if len(p) < 2000: break
    fm = sorted([x for x in f if x["coin"] in MERC], key=lambda x: x["time"])
    cierres = [x for x in fm if float(x["closedPnl"]) != 0]
    out = {"dir": d, "fills_mercados": len(fm), "cierres": len(cierres)}
    if len(cierres) >= 30:
        g = [float(x["closedPnl"]) - float(x.get("fee", 0)) for x in cierres]
        wins = [v for v in g if v > 0]; losses = [-v for v in g if v < 0]
        out["wr"] = round(len(wins) / len(g), 3)
        out["pf"] = round(sum(wins) / sum(losses), 2) if losses else None
        dias = collections.defaultdict(float); mes = collections.defaultdict(float)
        for x, v in zip(cierres, g):
            dd = D.datetime.fromtimestamp(x["time"] / 1000, D.timezone.utc)
            dias[dd.strftime("%Y-%m-%d")] += v; mes[dd.strftime("%Y-%m")] += v
        out["dias_act"] = len(dias); out["dias_pos"] = round(sum(v > 0 for v in dias.values()) / len(dias), 3)
        out["meses_act"] = len(mes); out["meses_pos_mkt"] = round(sum(v > 0 for v in mes.values()) / len(mes), 3)
        out["cierres_dia"] = round(len(cierres) / max(len(dias), 1), 1)
        # duración mediana por moneda (abre -> cierra)
        abre, dur = {}, []
        for x in fm:
            c = x["coin"]; a = float(x["startPosition"]); s = float(x["sz"]) * (1 if x["side"] == "B" else -1); b = a + s
            if abs(a) < 1e-12 and abs(b) > 0: abre[c] = x["time"]
            if abs(b) < 1e-9 * max(abs(a), 1) or a * b < 0:
                if c in abre: dur.append((x["time"] - abre.pop(c)) / 3.6e6)
                if a * b < 0: abre[c] = x["time"]
        out["dur_h"] = round(st.median(dur), 2) if dur else None
        try:
            s = S.simular(d, fm, reglas=False)
            if s: out["copia_ret"] = round(s["ret"], 3); out["copia_dd"] = round(s["peor_dd"], 3)
        except Exception as e: out["copia_err"] = str(e)[:80]
    res[d] = out
    json.dump(res, open("futuros/resultados.json", "w"), indent=1)
    print(d[:10], out.get("cierres"), out.get("wr"), out.get("pf"), out.get("copia_ret"), flush=True)
print("fin", flush=True)

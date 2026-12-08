"""Backtest corregido de la ventana del bot en vivo (16-nov 23:49 → 8-dic 00:14 UTC):
- fills completos hasta el 8-dic (traders.json), no los del 4-dic;
- posiciones previas detectadas como el bot (primer fill de cada moneda con posición inicial distinta de 0);
- 3x desde la primera tanda con x3 (20-nov 01:34);
- capital del trader con la serie fina (semana + mes, ~2 h) en lugar de la de 'allTime' (~1 semana)."""
import json, sys, bisect, collections, datetime as D
sys.path.insert(0, "../.."); import simular_copia as S
UTC = D.timezone.utc
def ms(s): return int(D.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp() * 1000)
INI, CAM, FIN = ms("2026-11-16 23:49:26"), ms("2026-11-20 01:34:14"), ms("2026-12-08 00:14:00")
TR = json.load(open("../../bot/config.json"))["traders"]; datos = json.load(open("traders.json"))
def capital_fino(P):
    s = sorted(set((t, float(v)) for k in ("week", "month") for t, v in P.get(k, {}).get("accountValueHistory", [])))
    ts = [t for t, _ in s]
    return lambda t: max(s[max(bisect.bisect_right(ts, t) - 1, 0)][1], 1.0)
def ventana(d, fills, cap_suyo):
    fills = sorted([f for f in fills if "/" not in f["coin"] and not f["coin"].startswith("@") and INI <= f["time"] <= FIN], key=lambda f: (f["time"], f["tid"]))
    S._velas.clear()
    for c in {f["coin"] for f in fills}: S.velas(c, INI - 3600_000, FIN + 3600_000)
    primera = {}
    for f in fills: primera.setdefault(f["coin"], f)
    ignorar = {c for c, f in primera.items() if abs(float(f["startPosition"])) > 1e-12}
    suya = collections.defaultdict(float); mia = collections.defaultdict(float); entrada = {}; ultimo = {}; caja = 1000.0; n = 0
    def equity(t): return caja + sum(q * (S.precio(c, t, ultimo.get(c, entrada.get(c, 0))) - entrada[c]) for c, q in mia.items() if q)
    for f in fills:
        c, px, t = f["coin"], float(f["px"]), f["time"]; ultimo[c] = px
        suya[c] = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1)
        if c in ignorar:
            if abs(suya[c]) < 1e-12: ignorar.discard(c)
            continue
        mult = 1 if t < CAM else 3
        eq = equity(t); k = eq / cap_suyo(t)
        obj = {cc: q * k * mult for cc, q in suya.items() if cc not in ignorar}
        noc = sum(abs(q) * S.precio(cc, t, ultimo.get(cc, px)) for cc, q in obj.items())
        s = min(1.0, S.APALANCAMIENTO_MAX * mult * eq / noc) if noc else 1.0
        q = mia[c]; nueva = obj.get(c, 0) * s
        if abs(nueva - q) * px < 5 and nueva != 0: continue          # mismo mínimo de 5 $ que el bot
        if abs(nueva - q) < 1e-15: continue
        caja -= abs(nueva - q) * px * (S.COMISION + S.DESLIZ["hip3" if ":" in c else "normal"]); n += 1
        if q and (nueva * q <= 0 or abs(nueva) < abs(q)):
            cerrar = q if nueva * q <= 0 else q - nueva; caja += cerrar * (px - entrada[c])
        if nueva and q * nueva <= 0: entrada[c] = px
        elif nueva and abs(nueva) > abs(q): entrada[c] = (entrada[c] * q + px * (nueva - q)) / nueva
        mia[c] = nueva
    return equity(FIN) / 1000 - 1, n
import csv
vivo = list(csv.DictReader(open("resumen.csv")))[-1]
ops = collections.Counter(o["trader"] for o in csv.DictReader(open("operaciones.csv")))
out = {}
print(f"{'trader':7}{'en vivo':>9}{'backtest':>10}{'dif':>8}{'ops vivo':>10}{'ops bt':>8}")
for d, info in TR.items():
    n = info["nombre"]; r, nops = ventana(d, datos[d]["fills"], capital_fino(datos[d]["portfolio"]))
    v = float(vivo[n]) / 1000 - 1; out[n] = {"vivo": round(v, 4), "backtest": round(r, 4), "ops_vivo": ops[n], "ops_bt": nops}
    print(f"{n:7}{v:>+9.1%}{r:>+10.1%}{(v-r)*100:>+7.1f}{ops[n]:>10}{nops:>8}", flush=True)
tv = float(vivo["total"]) / 10000 - 1; tb = sum(x["backtest"] for x in out.values()) / 10
print(f"{'TOTAL':7}{tv:>+9.1%}{tb:>+10.1%}")
json.dump(out, open("ventana2.json", "w"), indent=1)

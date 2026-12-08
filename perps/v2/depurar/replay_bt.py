"""Repite ventana_8dic.py para un trader, imprimiendo cada operación del backtest."""
import json, sys, time, collections, datetime as D
sys.path.insert(0, ".."); sys.path.insert(0, "."); import simular_copia as S
UTC = D.timezone.utc
TR = json.load(open("../bot/config.json"))["traders"]; dir_ = {v["nombre"]: k for k, v in TR.items()}
quien = sys.argv[1]; d = dir_[quien]
ini = int(D.datetime(2026, 11, 16, 22, 57, tzinfo=UTC).timestamp() * 1000)
cam = int(D.datetime(2026, 11, 19, 23, 0, tzinfo=UTC).timestamp() * 1000)
fin = int(D.datetime(2026, 12, 8, 0, 14, tzinfo=UTC).timestamp() * 1000)
fills = json.load(open(f"fills/{d}.json"))
fills = sorted([f for f in fills if "/" not in f["coin"] and not f["coin"].startswith("@")], key=lambda f: f["time"])
print("fills en archivo:", len(fills), "último:", D.datetime.fromtimestamp(fills[-1]["time"] / 1000, UTC))
for c in {f["coin"] for f in fills}: S.velas(c, ini - 3600_000, fin + 3600_000)
cap_suyo = S.capital_suyo(d)
suya = collections.defaultdict(float)
for f in fills:
    if f["time"] < ini: suya[f["coin"]] = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1)
ignorar = {c for c, q in suya.items() if abs(q) > 1e-12}
mia = collections.defaultdict(float); entrada = {}; ultimo = {}; caja = 1000.0
def equity(t): return caja + sum(q * (S.precio(c, t, ultimo.get(c, entrada.get(c, 0))) - entrada[c]) for c, q in mia.items() if q)
for f in fills:
    c, px, t = f["coin"], float(f["px"]), f["time"]; ultimo[c] = px
    suya[c] = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1)
    if t < ini: continue
    if c in ignorar:
        if abs(suya[c]) < 1e-12: ignorar.discard(c)
        continue
    if t > fin: break
    mult = 1 if t < cam else 3
    eq = equity(t); k = eq / cap_suyo(t)
    obj = {cc: q * k * mult for cc, q in suya.items() if cc not in ignorar}
    noc = sum(abs(q) * S.precio(cc, t, ultimo.get(cc, px)) for cc, q in obj.items())
    s = min(1.0, S.APALANCAMIENTO_MAX * mult * eq / noc) if noc else 1.0
    q = mia[c]; nueva = obj.get(c, 0) * s
    if abs(nueva - q) < 1e-15: continue
    caja -= abs(nueva - q) * px * (S.COMISION + S.DESLIZ["hip3" if ":" in c else "normal"]); real = 0
    if q and (nueva * q <= 0 or abs(nueva) < abs(q)):
        cerrar = q if nueva * q <= 0 else q - nueva; real = cerrar * (px - entrada[c]); caja += real
    if nueva and q * nueva <= 0: entrada[c] = px
    elif nueva and abs(nueva) > abs(q): entrada[c] = (entrada[c] * q + px * (nueva - q)) / nueva
    mia[c] = nueva
    print(f"{D.datetime.fromtimestamp(t/1000, UTC):%m-%d %H:%M} {c:10} él {suya[c]:>11.4g} | bt {q:>11.5g}→{nueva:<11.5g} @ {px:<10.6g} realiz {real:>8.1f} | eq {eq:>7.0f} k {k:.2e} escala {s:.2f} | ignorando {sorted(ignorar)}")
print("final", round(equity(fin)), "| posiciones abiertas bt:", {c: q for c, q in mia.items() if q})

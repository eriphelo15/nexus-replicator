"""Backtest de la misma ventana que el bot en vivo (desde 16-nov 22:57 UTC hasta 4-dic 01:56 UTC),
con la misma lógica: no copia las posiciones ya abiertas al arrancar, 1x hasta el 19-nov 23:00 y 3x después."""
import json, sys, time, collections, datetime as D
sys.path.insert(0, ".."); import simular_copia as S
TR = json.load(open("../bot/config.json"))["traders"]
ini = int(D.datetime(2026, 11, 16, 22, 57, tzinfo=D.timezone.utc).timestamp() * 1000)
cam = int(D.datetime(2026, 11, 19, 23, 0, tzinfo=D.timezone.utc).timestamp() * 1000)
fin = int(D.datetime(2026, 12, 4, 1, 56, tzinfo=D.timezone.utc).timestamp() * 1000)
def ventana(dir_, fills):
    fills = sorted([f for f in fills if "/" not in f["coin"] and not f["coin"].startswith("@")], key=lambda f: f["time"])
    S._velas.clear()
    for c in {f["coin"] for f in fills}: S.velas(c, ini - 3600_000, fin + 3600_000)
    cap_suyo = S.capital_suyo(dir_)
    suya = collections.defaultdict(float)
    for f in fills:
        if f["time"] < ini: suya[f["coin"]] = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1)
    ignorar = {c for c, q in suya.items() if abs(q) > 1e-12}
    mia = collections.defaultdict(float); entrada = {}; ultimo = {}; caja = 1000.0
    def equity(t): return caja + sum(q * (S.precio(c, t, ultimo.get(c, entrada.get(c, 0))) - entrada[c]) for c, q in mia.items() if q)
    def operar(c, nueva, px):
        nonlocal caja
        q = mia[c]
        if abs(nueva - q) < 1e-15: return
        caja -= abs(nueva - q) * px * (S.COMISION + S.DESLIZ["hip3" if ":" in c else "normal"])
        if q and (nueva * q <= 0 or abs(nueva) < abs(q)):
            cerrar = q if nueva * q <= 0 else q - nueva; caja += cerrar * (px - entrada[c])
        if nueva and q * nueva <= 0: entrada[c] = px
        elif nueva and abs(nueva) > abs(q): entrada[c] = (entrada[c] * q + px * (nueva - q)) / nueva
        mia[c] = nueva
    for f in fills:
        c, px, t = f["coin"], float(f["px"]), f["time"]; ultimo[c] = px
        suya[c] = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1)
        if t < ini: continue
        if c in ignorar:
            if abs(suya[c]) < 1e-12: ignorar.discard(c)
            continue
        if t > fin: break
        mult = 1 if t < cam else 3
        k = equity(t) / cap_suyo(t)
        obj = {cc: q * k * mult for cc, q in suya.items() if cc not in ignorar}
        noc = sum(abs(q) * S.precio(cc, t, ultimo.get(cc, px)) for cc, q in obj.items())
        s = min(1.0, S.APALANCAMIENTO_MAX * mult * equity(t) / noc) if noc else 1.0
        operar(c, obj.get(c, 0) * s, px)
    return equity(fin) / 1000 - 1
out = {}
for d, info in TR.items():
    fills = json.load(open(f"fills/{d}.json"))
    out[info["nombre"]] = round(ventana(d, fills), 4); print(info["nombre"], f"{out[info['nombre']]:+.1%}", flush=True)
json.dump(out, open("ventana.json", "w"), indent=1)

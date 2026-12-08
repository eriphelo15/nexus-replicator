"""Para cada operación copiada: tamaño que puso el bot frente al tamaño 'correcto' según el capital real del trader."""
import json, csv, bisect, sys, collections, datetime as D
UTC = D.timezone.utc
def ts(s): return D.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp()
tr = json.load(open("../../bot/config.json"))["traders"]; nom = {d: v["nombre"] for d, v in tr.items()}; dir_ = {v: k for k, v in nom.items()}
datos = json.load(open("traders.json"))
quien = sys.argv[1]
d = dir_[quien]; P = datos[d]["portfolio"]
def serie(k): return sorted((t / 1000, float(v)) for t, v in P.get(k, {}).get("accountValueHistory", []))
fina = sorted(set(serie("week") + serie("month")))           # la más fina disponible
gruesa = serie("allTime")                                      # la que usa el backtest (simular_copia.capital_suyo)
def cap(s, t):
    ts_ = [a for a, _ in s]; i = max(bisect.bisect_right(ts_, t) - 1, 0); return s[i][1]
print("puntos allTime (backtest):", len(gruesa), "| espaciado mediano últimos 30:", round(sorted(b[0]-a[0] for a, b in zip(gruesa[-31:], gruesa[-30:]))[15] / 3600, 1), "h")
print("puntos semana+mes:", len(fina), "| espaciado mediano:", round(sorted(b[0]-a[0] for a, b in zip(fina, fina[1:]))[len(fina)//2] / 3600, 2), "h")
fills = {(round(x["time"] / 1000, 1), x["coin"]): x for x in datos[d]["fills"]}
ops = [o for o in csv.DictReader(open("operaciones.csv")) if o["trader"] == quien]
print(f"\n{'hora':15}{'moneda':10}{'él: pos nueva':>14}{'bot: antes→después':>24}{'k bot':>10}{'k real':>10}{'k backtest':>11}{'cap él real':>12}{'cap bt':>10}{'porción':>9}{'realiz.':>9}")
for o in ops:
    t = ts(o["ts"]); r = float(o["retraso_s"]) if o["retraso_s"] not in ("", "None") else 0; tf = t - r
    mult = 3 if t >= ts("2026-11-20 01:34:14") else 1
    x = min((v for (tt, c), v in fills.items() if c == o["moneda"] and abs(tt - tf) < 2), key=lambda v: abs(v["time"]/1000 - tf), default=None)
    suya = float(x["startPosition"]) + float(x["sz"]) * (1 if x["side"] == "B" else -1) if x else None
    desp = float(o["despues"]); porc = float(o["capital_porcion"])
    kb = desp / (suya * mult) if suya else None
    cr, cg = cap(fina, tf), cap(gruesa, tf)
    print(f"{D.datetime.fromtimestamp(tf, UTC):%m-%d %H:%M}    {o['moneda']:10}{(suya if suya is not None else float('nan')):>14.4g}{o['antes']:>12}→{o['despues']:<11}"
          f"{(kb if kb else 0):>10.2e}{porc/cr:>10.2e}{porc/cg:>11.2e}{cr:>12,.0f}{cg:>10,.0f}{porc:>9,.0f}{float(o['realizado_usd']):>9.1f}  {o['motivo'][:12]}")

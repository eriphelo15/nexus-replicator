"""Cruza cada fill real de los 10 traders con lo que hizo el bot (operaciones.csv) y busca la causa de cada diferencia."""
import json, csv, re, bisect, collections, datetime as D
UTC = D.timezone.utc
def ts(s): return D.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp()
tr = json.load(open("../../bot/config.json"))["traders"]; nom = {d: v["nombre"] for d, v in tr.items()}
datos = json.load(open("traders.json"))
INI, FIN = ts("2026-11-16 23:49:26"), ts("2026-12-08 00:14:00")
# --- huecos de escucha: reconexiones y reinicios
huecos, inicios = [], []
lineas = [l.rstrip("\n") for l in open("bot.log")]
ult = None
for l in lineas:
    m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)", l)
    if not m: continue
    t, txt = ts(m.group(1)), m.group(2)
    if txt.startswith("posiciones previas") or txt.startswith("modo simulado"):
        if txt.startswith("modo simulado"): inicios.append(t)
    if txt.startswith("conexión perdida"): perdida = t
    if txt.startswith("escuchando"):
        if 'perdida' in dir() and perdida: huecos.append((perdida - 1, t, "reconexión")); perdida = None
# reinicios: la tanda termina a los 340 min (timeout) y la siguiente arranca en 'inicios'
for a, b in zip(inicios, inicios[1:]):
    fin_tanda = a + 340 * 60
    huecos.append((min(fin_tanda, b) - 5, b + 2, "reinicio"))
huecos.sort()
def en_hueco(t):
    for a, b, k in huecos:
        if a <= t <= b: return k
    return None
print("tandas", len(inicios), "| huecos", len(huecos), "| tiempo total sin escuchar",
      round(sum(b - a for a, b, _ in huecos) / 60, 1), "min")
dur_r = [b - a for a, b, k in huecos if k == "reinicio"]; print("hueco por reinicio: mediana", sorted(dur_r)[len(dur_r)//2], "s, máx", max(dur_r), "s")
# --- operaciones del bot
ops = list(csv.DictReader(open("operaciones.csv")))
por = collections.defaultdict(list)
for o in ops:
    t = ts(o["ts"]); r = float(o["retraso_s"]) if o["retraso_s"] not in ("", "None") else None
    o["t"] = t; o["tfill"] = t - r if r is not None else None; por[(o["trader"], o["moneda"])].append(o)
# --- cruce
res = {}
for d, info in datos.items():
    n = nom[d]
    f = sorted([x for x in info["fills"] if "/" not in x["coin"] and not x["coin"].startswith("@")], key=lambda x: (x["time"], x["tid"]))
    f = [x for x in f if INI <= x["time"] / 1000 <= FIN]
    primera = {}
    for x in f: primera.setdefault(x["coin"], x)
    ignorar = {c for c, x in primera.items() if abs(float(x["startPosition"])) > 1e-12}
    usados = set(); c = collections.Counter(); faltan = []
    for x in f:
        coin = x["coin"]; suya = float(x["startPosition"]) + float(x["sz"]) * (1 if x["side"] == "B" else -1)
        if coin in ignorar:
            if abs(suya) < 1e-12: ignorar.discard(coin)
            c["ignorado (posición previa)"] += 1; continue
        tf = x["time"] / 1000
        cand = [o for o in por.get((n, coin), []) if o["tfill"] is not None and abs(o["tfill"] - tf) < 2 and id(o) not in usados]
        if cand:
            usados.add(id(cand[0])); c["copiado"] += 1; continue
        h = en_hueco(tf)
        if h: c[f"perdido en {h}"] += 1; faltan.append((tf, coin, h, x))
        else: c["no copiado (otro motivo)"] += 1; faltan.append((tf, coin, "otro", x))
    extra = [o for k, v in por.items() if k[0] == n for o in v if id(o) not in usados]
    c["ops del bot sin fill"] = len(extra)
    res[n] = {"conteo": dict(c), "faltan": [(D.datetime.fromtimestamp(t, UTC).strftime("%m-%d %H:%M:%S"), coin, h,
               round(float(x["sz"]) * float(x["px"])), round(float(x["startPosition"]) + float(x["sz"]) * (1 if x["side"] == "B" else -1), 4)) for t, coin, h, x in faltan],
              "extra_motivos": collections.Counter(o["motivo"] for o in extra)}
    print(f"{n}: {dict(c)}")
json.dump(res, open("cruce.json", "w"), indent=1, default=str)

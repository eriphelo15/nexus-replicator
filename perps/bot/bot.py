"""Copybot SIMULADO de perpetuos de Hyperliquid (no envía órdenes; no necesita claves).

Uso: python bot.py config.json <carpeta_datos>
- Escucha los fills de cada trader por WebSocket (userFills) y, tras cada fill, ajusta nuestra posición en esa
  moneda a: su posición x (capital de su porción / capital del trader) x multiplicador. Cada trader tiene una porción del capital
  (peso) que gana o pierde por separado. Apalancamiento máximo por porción: apalancamiento_max x su capital.
- Las posiciones que el trader ya tenía al arrancar el bot no se copian (se espera a que las cierre).
- Precio simulado: el del fill del trader con deslizamiento + comisión de taker. Si él fue maker (orden límite) o el
  aviso llegó con más de 5 s de retraso, el peor entre su precio y el lado contrario del libro en ese momento.
- Nunca opera en sentido contrario al fill del trader (con el tope de apalancamiento activo podía comprar mientras él vendía).
- Guarda la hora del último fill procesado de cada trader: tras un reinicio o una reconexión, los fills que llegaron
  mientras no escuchaba se recuperan (solo el último de cada moneda, porque el tamaño se calcula sobre su posición).
- Cada 5 min comprueba que el trader sigue teniendo lo que copiamos (por si se perdió un fill); cada minuto
  valora con precios medios. Avisos por ntfy si existe NTFY_TOPIC.
"""
import asyncio, csv, json, os, sys, time
import aiohttp, websockets

INFO, WS = "https://api.hyperliquid.xyz/info", "wss://api.hyperliquid.xyz/ws"
CFG = json.load(open(sys.argv[1])); DATOS = sys.argv[2]; os.makedirs(DATOS, exist_ok=True)
EST = os.path.join(DATOS, "estado.json"); OPS = os.path.join(DATOS, "operaciones.csv"); RES = os.path.join(DATOS, "resumen.csv")
NTFY = os.environ.get("NTFY_TOPIC", "")
T = {k.lower(): v for k, v in CFG["traders"].items()}

def log(m): print(time.strftime("%Y-%m-%d %H:%M:%S ", time.gmtime()) + m, flush=True)
def dex_de(c): return c.split(":")[0] if ":" in c else ""

class Bot:
    def __init__(self, s):
        self.s = s; self.precios = {}; self.capital_suyo = {}; self.vistos = set()
        if os.path.exists(EST):
            e = json.load(open(EST)); self.porc = e["porciones"]; self.ignorar = e["ignorar"]; self.dia = e.get("dia")
            self.retirados = e.get("retirados", {}); self.ultimo = e.get("ultimo", {})
        else:
            self.porc = {t: {"caja": CFG["capital_usd"] * v["peso"], "pos": {}} for t, v in T.items()}
            self.ignorar = None; self.dia = None; self.retirados = {}; self.ultimo = {}
        for t, v in T.items():
            self.porc.setdefault(t, {"caja": CFG["capital_usd"] * v["peso"], "pos": {}})

    async def info(self, body):
        for i in range(4):
            try:
                async with self.s.post(INFO, json=body, timeout=20) as r:
                    if r.status == 200: return await r.json()
            except Exception: pass
            await asyncio.sleep(1 + 2 * i)

    async def libro(self, c):
        """Mejor compra y mejor venta ahora (una sola consulta rápida: no debe frenar la escucha), o None."""
        try:
            async with self.s.post(INFO, json={"type": "l2Book", "coin": c}, timeout=5) as r:
                if r.status == 200:
                    niveles = (await r.json())["levels"]
                    return float(niveles[0][0]["px"]), float(niveles[1][0]["px"])
        except Exception: pass

    async def aviso(self, titulo, texto):
        if not NTFY: return
        try: await self.s.post("https://ntfy.sh/", json={"topic": NTFY, "title": titulo, "message": texto, "tags": ["chart_with_upwards_trend"]}, timeout=10)
        except Exception: pass

    def guardar(self):
        json.dump({"porciones": self.porc, "ignorar": self.ignorar, "dia": self.dia, "retirados": self.retirados, "ultimo": self.ultimo}, open(EST + ".tmp", "w"), indent=1)
        os.replace(EST + ".tmp", EST)

    def capital(self, t, px=None):
        p = self.porc[t]; v = p["caja"]
        for c, (q, ent) in p["pos"].items(): v += q * ((px or self.precios).get(c, ent) - ent)
        return v

    async def posiciones_trader(self, t, dexes):
        """Posiciones del trader en esos dexes, o None si alguna consulta falla (nunca 'sin posiciones' por error)."""
        out = {}
        for d in dexes:
            r = await self.info({"type": "clearinghouseState", "user": t, **({"dex": d} if d else {})})
            if not isinstance(r, dict) or "assetPositions" not in r: return None
            for a in r["assetPositions"]:
                q = float(a["position"]["szi"])
                if q: out[a["position"]["coin"]] = q
        return out

    async def refrescar_capitales(self):
        for t in T:
            p = await self.info({"type": "portfolio", "user": t})
            try: self.capital_suyo[t] = max(float(dict(p)["day"]["accountValueHistory"][-1][1]), 1.0)
            except Exception: pass

    async def refrescar_precios(self):
        dexes = {""} | {dex_de(c) for p in self.porc.values() for c in p["pos"]}
        for d in dexes:
            r = await self.info({"type": "allMids", **({"dex": d} if d else {})}) or {}
            self.precios.update({k: float(v) for k, v in r.items()})

    def operar(self, t, c, objetivo, px, motivo, retraso=None, px_ejec=None):
        p = self.porc[t]; q, ent = p["pos"].get(c, [0.0, 0.0])
        if abs(objetivo - q) * px < CFG["min_operacion_usd"] and objetivo != 0: return
        if objetivo == 0 and q == 0: return
        lado = 1 if objetivo > q else -1
        pe = (px_ejec or px) * (1 + lado * CFG["desliz"]["hip3" if ":" in c else "normal"])
        nocional = abs(objetivo - q) * pe; p["caja"] -= nocional * CFG["comision"]; realizado = 0.0
        if q and (objetivo * q <= 0 or abs(objetivo) < abs(q)):
            cerrar = q if objetivo * q <= 0 else q - objetivo
            realizado = cerrar * (pe - ent); p["caja"] += realizado
        if objetivo and q * objetivo <= 0: ent = pe
        elif objetivo and abs(objetivo) > abs(q): ent = (ent * q + pe * (objetivo - q)) / objetivo
        if objetivo: p["pos"][c] = [objetivo, ent]
        else: p["pos"].pop(c, None)
        nuevo = not os.path.exists(OPS)
        with open(OPS, "a", newline="") as f:
            w = csv.writer(f)
            if nuevo: w.writerow(["ts", "trader", "moneda", "antes", "despues", "precio", "nocional_usd", "realizado_usd", "capital_porcion", "motivo", "retraso_s"])
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), T[t]["nombre"], c, round(q, 6), round(objetivo, 6), pe,
                        round(nocional, 2), round(realizado, 2), round(self.capital(t), 2), motivo, retraso])
        accion = "abre" if q == 0 else "cierra" if objetivo == 0 else "invierte" if q * objetivo < 0 else "ajusta"
        log(f"{T[t]['nombre']} {accion} {c} {q:+.4g} -> {objetivo:+.4g} @ {pe:.6g} ({nocional:,.0f} $) realizado {realizado:+.2f} $ [{motivo}]")
        self.guardar()
        if accion != "ajusta":
            asyncio.create_task(self.aviso(f"Perps {T[t]['nombre']} {accion} {c}", f"{'LARGO' if objetivo > 0 else 'CORTO' if objetivo < 0 else ''} "
                                           f"{nocional:,.0f} $ @ {pe:.6g} · realizado {realizado:+.2f} $ · porción {self.capital(t):,.0f} $"))

    def marcar(self, t, f):
        """Anota el fill como visto y como el último procesado de ese trader."""
        self.vistos.add(f["tid"]); u = self.ultimo.get(t)
        if u is None or f["time"] > u[0]: self.ultimo[t] = [f["time"], [f["tid"]]]
        elif f["time"] == u[0] and f["tid"] not in u[1]: u[1].append(f["tid"])

    def perdido(self, t, f):
        """Fill del snapshot que llegó después del último procesado (mientras el bot no escuchaba)."""
        u = self.ultimo.get(t)
        if u is None or f["tid"] in self.vistos: return False
        return f["time"] > u[0] or (f["time"] == u[0] and f["tid"] not in u[1])

    async def al_fill(self, t, f, motivo="fill", su_lado=None):
        """su_lado: sentido de su cambio de posición (por defecto el de este fill; en los recuperados, el neto del hueco)."""
        c = f["coin"]
        if f["tid"] in self.vistos: return
        self.marcar(t, f)
        if c.startswith("@") or "/" in c: return               # spot: no se copia
        suya = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1)
        ign = self.ignorar.setdefault(t, [])
        if c in ign:
            if abs(suya) < 1e-12: ign.remove(c)
            self.guardar(); return
        px = float(f["px"]); self.precios[c] = px          # precio fresco: los medios se refrescan cada 60 s
        cap = self.capital(t); k = cap / self.capital_suyo.get(t, 1e18)
        objetivo = suya * k * CFG.get("multiplicador", 1)
        # tope de apalancamiento de la porción
        otras = sum(abs(q) * self.precios.get(cc, e) for cc, (q, e) in self.porc[t]["pos"].items() if cc != c)
        libre = max(CFG["apalancamiento_max"] * cap - otras, 0)
        if abs(objetivo) * px > libre: objetivo = (libre / px) * (1 if objetivo > 0 else -1)
        # nunca en sentido contrario a su fill: si él vende, nosotros no compramos (y al revés)
        q = self.porc[t]["pos"].get(c, [0.0, 0.0])[0]
        if su_lado is None: su_lado = 1 if f["side"] == "B" else -1
        if (objetivo - q) * su_lado < 0:
            if abs(objetivo - q) * px >= CFG["min_operacion_usd"]:
                log(f"{T[t]['nombre']} {c}: no se opera en contra de su fill ({q:+.4g} -> {objetivo:+.4g} evitado)")
            objetivo = q
        retraso = round(time.time() - f["time"] / 1000, 1)
        if (objetivo == q) or (abs(objetivo - q) * px < CFG["min_operacion_usd"] and objetivo != 0):
            self.guardar(); return
        px_ejec = None
        if not f.get("crossed", True) or retraso > 5:        # él fue maker, o lo vemos tarde: precio del libro ahora
            b = await self.libro(c); lado = 1 if objetivo > q else -1
            if b: px_ejec = max(px, b[1]) if lado > 0 else min(px, b[0]); motivo += " libro"
            else: motivo += " sin libro"
        self.operar(t, c, objetivo, px, motivo, retraso, px_ejec)

    async def escuchar(self):
        espera = 1
        while True:
            try:
                async with websockets.connect(WS, ping_interval=None, max_size=None) as ws:
                    for t in T:
                        await ws.send(json.dumps({"method": "subscribe", "subscription": {"type": "userFills", "user": t, "aggregateByTime": True}}))
                    log(f"escuchando {len(T)} traders"); espera = 1
                    async def ping():
                        while True: await asyncio.sleep(30); await ws.send(json.dumps({"method": "ping"}))
                    pt = asyncio.create_task(ping())
                    try:
                        async for msg in ws:
                            d = json.loads(msg)
                            if d.get("channel") != "userFills": continue
                            data = d["data"]; t = data.get("user", "").lower()
                            if t not in T: continue
                            fills = sorted(data.get("fills", []), key=lambda f: (f["time"], f["tid"]))
                            if data.get("isSnapshot"):
                                # fills que llegaron mientras no escuchaba: solo el último de cada moneda cuenta
                                perdidos = [f for f in fills if self.perdido(t, f)]
                                ultimos = {f["coin"]: f for f in perdidos}
                                for f in fills:
                                    if f not in ultimos.values(): self.marcar(t, f)
                                if perdidos: log(f"{T[t]['nombre']}: {len(perdidos)} fills mientras no escuchaba; se copian {len(ultimos)}")
                                primeros = {}
                                for f in perdidos: primeros.setdefault(f["coin"], f)
                                for c, f in ultimos.items():
                                    neto = float(f["startPosition"]) + float(f["sz"]) * (1 if f["side"] == "B" else -1) - float(primeros[c]["startPosition"])
                                    await self.al_fill(t, f, "fill recuperado", (neto > 0) - (neto < 0))
                                self.guardar(); continue
                            for f in fills: await self.al_fill(t, f)
                    finally: pt.cancel()
            except Exception as e:
                log(f"conexión perdida ({type(e).__name__}); reconecto en {espera} s")
                await asyncio.sleep(espera); espera = min(espera * 2, 30)

    async def revisar(self):
        """Cada 5 min: si el trader ya no tiene la posición que copiamos (fill perdido), la cerramos.
        Solo con respuesta válida de la API y si se confirma en dos revisiones seguidas (antes, un fallo de la
        API se leía como 'sin posiciones' y cerraba posiciones que el trader seguía teniendo)."""
        sospechas = set()
        while True:
            await asyncio.sleep(300)
            for t, p in self.porc.items():
                if not p["pos"]: continue
                suyas = await self.posiciones_trader(t, {dex_de(c) for c in p["pos"]})
                if suyas is None:
                    log(f"revisión de {T[t]['nombre']} omitida: la API no respondió bien"); continue
                for c, (q, _) in list(p["pos"].items()):
                    s = suyas.get(c, 0.0)
                    if s == 0 or s * q < 0:
                        if (t, c) in sospechas:
                            sospechas.discard((t, c))
                            self.operar(t, c, 0.0, self.precios.get(c, p["pos"][c][1]), "revisión: él ya no la tiene")
                        else:
                            sospechas.add((t, c))
                    else:
                        sospechas.discard((t, c))

    async def periodico(self):
        n = 0
        while True:
            await self.refrescar_precios()
            if n % 30 == 0: await self.refrescar_capitales()
            if n % 10 == 0:
                fila = {T[t]["nombre"]: round(self.capital(t), 2) for t in T}
                total = round(sum(fila.values()) + sum(r["capital"] for r in self.retirados.values()), 2)
                # capital aportado: el de los traders activos más el que tuvieron los retirados
                aportado = CFG["capital_usd"] * sum(v["peso"] for v in T.values()) + sum(r.get("aportado", 0) for r in self.retirados.values())
                cab = ["ts", "total", "aportado"] + list(fila)
                if os.path.exists(RES):
                    with open(RES) as f: actual = f.readline().strip().split(",")
                    if actual != cab:     # cambió la lista de traders: se archiva el resumen anterior
                        os.replace(RES, RES.replace(".csv", time.strftime("_hasta_%Y%m%d_%H%M.csv", time.gmtime())))
                nuevo = not os.path.exists(RES)
                with open(RES, "a", newline="") as f:
                    w = csv.writer(f)
                    if nuevo: w.writerow(cab)
                    w.writerow([time.strftime("%Y-%m-%d %H:%M", time.gmtime()), total, round(aportado, 2)] + list(fila.values()))
                hoy = time.strftime("%Y-%m-%d", time.gmtime())
                if self.dia and self.dia != hoy:
                    mejor = sorted(fila.items(), key=lambda x: -x[1])
                    await self.aviso("Perps: resumen diario", f"Total {total:,.0f} $ ({total / aportado - 1:+.1%}) · "
                                     + " · ".join(f"{k} {v:,.0f}" for k, v in mejor))
                self.dia = hoy; self.guardar()
            n += 1; await asyncio.sleep(60)

    async def correr(self):
        await self.refrescar_capitales(); await self.refrescar_precios()
        if self.ignorar is None:
            dexes = [""] + [d["name"] for d in (await self.info({"type": "perpDexs"}) or []) if d]
            self.ignorar = {}
            for t in T:
                pos = None
                while pos is None:
                    pos = await self.posiciones_trader(t, dexes)
                    if pos is None: log(f"posiciones previas de {T[t]['nombre']}: la API falló, reintento"); await asyncio.sleep(5)
                self.ignorar[t] = list(pos.keys())
            log("posiciones previas (no se copian): " + ", ".join(f"{T[t]['nombre']}={len(v)}" for t, v in self.ignorar.items()))
            self.guardar()
        # traders retirados de la configuración: su porción se valora a precio de mercado y queda fija en el total
        for t in [t for t in self.porc if t not in T]:
            valor = self.capital(t)
            self.retirados[t] = {"nombre": t[2:6], "capital": round(valor, 2), "aportado": CFG["capital_usd"] * 0.1, "fecha": time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
                                 "posiciones_cerradas": {c: q for c, (q, _) in self.porc[t]["pos"].items()}}
            del self.porc[t]; self.ignorar.pop(t, None)
            log(f"retirado {t[2:6]}: porción cerrada a precio de mercado con {valor:,.2f} $")
        # traders nuevos: sus posiciones abiertas al entrar no se copian
        nuevos = [t for t in T if t not in self.ignorar]
        if nuevos:
            dexes = [""] + [d["name"] for d in (await self.info({"type": "perpDexs"}) or []) if d]
            for t in nuevos:
                pos = None
                while pos is None:
                    pos = await self.posiciones_trader(t, dexes)
                    if pos is None: await asyncio.sleep(5)
                self.ignorar[t] = list(pos.keys()); log(f"nuevo trader {T[t]['nombre']}: {len(pos)} posiciones previas (no se copian)")
        self.guardar()
        log(f"modo simulado · capital {CFG['capital_usd']} $ · {len(T)} traders · tamaño x{CFG.get('multiplicador', 1)}")
        await asyncio.gather(self.escuchar(), self.revisar(), self.periodico())

async def main():
    async with aiohttp.ClientSession() as s: await Bot(s).correr()

if __name__ == "__main__": asyncio.run(main())

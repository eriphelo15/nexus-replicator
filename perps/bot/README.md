# Copybot simulado de perpetuos (Hyperliquid)

Copia en simulado a los 10 traders de `perps/v2/INFORME.md` (5 conservadores y 5 agresivos, 10% del capital cada uno), a 3x su tamaño proporcional; el 8-dic se sustituyó 838d por JadeCap (0xab18…5ddc): la porción de 838d quedó fija con su valor y `resumen.csv` lleva la columna `aportado` desde el 19-nov (apalancamiento máx. 9x por porción).
Corre en GitHub Actions (`.github/workflows/perps-sim.yml`) hasta el 8-ene-2027 (extendido el 8-dic con las correcciones de DEPURACION.md); los datos van a la rama
`perps-datos`, carpeta `v1/`:
- `operaciones.csv`: cada operación copiada (precio con deslizamiento, ganancia realizada, retraso).
- `resumen.csv`: capital total y de cada trader cada 10 min.
- `estado.json`: posiciones abiertas por trader.
Avisos al móvil por ntfy (mismo tema que el otro bot) al abrir/cerrar posiciones y un resumen diario.
Las posiciones que cada trader ya tenía al arrancar no se copian. No incluye funding.

Correcciones del 17-dic (revisión de la sesión FOMO):
- Nunca opera en sentido contrario al fill del trader. Con el tope de 9x activo, cuando él reducía el bot podía comprar.
- Si el trader fue maker (orden límite) o el aviso llega con más de 5 s de retraso, el precio es el peor entre el suyo y el
  lado contrario del libro en ese momento (antes, siempre su precio + 0.05%). En `operaciones.csv`, `motivo` lo indica:
  `fill libro`, o `fill sin libro` si la consulta del libro falló y se usó su precio.
- `estado.json` guarda el último fill procesado de cada trader; tras un reinicio o una reconexión se recuperan los fills
  perdidos (solo el último de cada moneda) con `motivo` = `fill recuperado`.

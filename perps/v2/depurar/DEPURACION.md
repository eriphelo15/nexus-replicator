# Depuración del bot de perps frente al backtest (8-dic-2026)

Ventana en vivo: 16-nov 23:49 → 8-dic 00:14 UTC, 10 traders, $1,000 cada uno, 1x hasta el 20-nov 01:34 y 3x después.

## 1. La gran diferencia de d469 era un fallo del backtest, no del bot
`ventana.py` usaba fills descargados el 4-dic: no veía nada de d469 después del 3-dic (su largo en BTC del 4–5 dic).
Por eso daba +163% cuando en vivo fue −58%. Con fills completos (`ventana2.py`) el backtest da −56%.

| | En vivo | Backtest corregido |
|---|---|---|
| Total | −0.3% | 0.0% |
| d469 | −58.0% | −55.8% |
| 69b0 | +70.7% | +58.0% |
| f838 | +55.2% | +62.5% |
| f53c | −10.7% | −4.0% |
| resto | ±3 pp | |

## 2. Qué hizo bien el bot
- Copió 2,300 de ~2,310 fills que tocaba copiar. Perdidos por reconexión o reinicio: 2 (de 838d).
  89 reinicios (cada ~5 h 40 min, hueco mediano 29 s) y 48 reconexiones: 45 min sin escuchar en 21 días.
- Retraso mediano de 0.3 s; solo 4 operaciones con más de 60 s.
- Tamaño correcto (±20% del proporcional) en 2,036 de 2,059 operaciones. Los fills no copiados son ajustes de menos de $5 (regla del bot, igual en el backtest).

## 3. Fallos encontrados y corregidos
1. **Cierres erróneos por "revisión" (bot.py).** Si la consulta de posiciones a la API fallaba, el bot lo leía como
   "el trader no tiene posiciones" y cerraba las nuestras. 7 de los 8 cierres por revisión fueron erróneos
   (21-nov 09:32 y 28-nov 08:11). Coste: d469 HYPE −$99 frente al backtest, f53c NVDA −$80, más ca7c (plata y Brent) y 69b0 (BTC).
   Corrección: una respuesta fallida ya no cuenta como "sin posiciones", y solo se cierra si se confirma en dos revisiones seguidas.
   También se reintenta la lectura de posiciones previas al arrancar.
2. **Precio desfasado al calcular el tamaño (bot.py).** Los precios medios se refrescaban cada 60 s; en caídas rápidas
   el bot sobredimensionaba hasta un 35% (23 operaciones, sobre todo d469 BTC el 4-dic). Corrección: se usa el precio del fill.
3. **Backtest que veía el futuro (simular_copia.py).** `precio()` usaba el cierre de la vela horaria en curso.
   Corrección: cierre de la última vela terminada. Efecto pequeño: estudio de 90 días a 1x +42% → +43%, a 3x +155% → +163%.

## 4. Conclusión
El bot reproduce el backtest. La diferencia entre el estudio (+163% en 90 días a 3x) y el vivo (−0.3% en 3 semanas)
es el rendimiento real de los traders fuera del periodo en que se eligieron (con la caída de cripto de diciembre), no el
3x ni la ejecución. Ejemplo: ca7c daba +184% a 3x en el estudio y en vivo −28%.

"""
Genera datos/catalogo_antenas.csv: catálogo LOCAL y SINTÉTICO de antenas.
Reemplaza la consulta a OpenStreetMap del Proyecto 4: la zona se asigna por
cercanía a centroides aproximados de alcaldías/municipios, sin usar internet.
"""
import math
from pathlib import Path
import pandas as pd

AQUI = Path(__file__).parent
CENTROIDES = {
    "Iztapalapa, CDMX": (19.355, -99.060), "Nezahualcóyotl, Edo. Méx.": (19.400, -99.020),
    "Venustiano Carranza, CDMX": (19.430, -99.100), "Iztacalco, CDMX": (19.395, -99.100),
    "Benito Juárez, CDMX": (19.370, -99.160), "Coyoacán, CDMX": (19.330, -99.160),
    "Cuauhtémoc, CDMX": (19.430, -99.150), "Tlalpan, CDMX": (19.290, -99.170),
    "Álvaro Obregón, CDMX": (19.360, -99.200), "Miguel Hidalgo, CDMX": (19.430, -99.200),
    "Gustavo A. Madero, CDMX": (19.480, -99.110), "Tláhuac, CDMX": (19.280, -99.000),
    "Xochimilco, CDMX": (19.260, -99.100), "La Paz, Edo. Méx.": (19.360, -98.980),
    "Chimalhuacán, Edo. Méx.": (19.420, -98.950),
}

def a_decimal(v):
    import re
    m = re.search(r"(\d+)°\s*(\d+)'\s*([\d.]+)\s*([NSEW])", str(v).upper())
    g, mi, s, h = m.groups()
    d = int(g) + int(mi) / 60 + float(s) / 3600
    return -d if h in "SW" else d

def dist_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

df = pd.read_excel(AQUI / "sabana_sintetica_5500001234.xlsx").dropna(subset=["LATITUD", "LONGITUD"])
ant = df.groupby(["LATITUD", "LONGITUD"])["Azimuth"].first().reset_index()
filas = []
for i, r in ant.iterrows():
    p = (a_decimal(r["LATITUD"]), a_decimal(r["LONGITUD"]))
    zona = min(CENTROIDES, key=lambda z: dist_km(p, CENTROIDES[z]))
    filas.append({"id_antena": f"ANT-{i+1:03d}", "latitud_dms": r["LATITUD"], "longitud_dms": r["LONGITUD"],
                  "latitud": round(p[0], 6), "longitud": round(p[1], 6),
                  "azimuth": int(r["Azimuth"]), "zona_aproximada": zona})
pd.DataFrame(filas).to_csv(AQUI / "catalogo_antenas.csv", index=False)
print(f"{len(filas)} antenas en catalogo_antenas.csv")

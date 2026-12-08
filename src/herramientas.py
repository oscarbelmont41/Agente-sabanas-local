"""
Herramientas del agente LOCAL (todas corren en esta máquina, sin internet).

| Herramienta      | Tipo                                  | Nivel | ¿Aprobación? |
|------------------|---------------------------------------|-------|--------------|
| analizar_sabana  | PROPIA (pandas, local)                | 1     | No           |
| ubicar_antena    | Catálogo local sintético (CSV)        | 1     | No           |
| generar_informe  | Escribe un archivo .md en salidas/    | 3     | SÍ           |

Cambios respecto al Proyecto 4 (versión en la nube):
  - geolocalizar_antena (OpenStreetMap)   -> ubicar_antena (catálogo local)
  - consultar_docs_langchain (MCP remoto) -> eliminada (requería internet)
  - guardar_en_sheets (Google Sheets)     -> generar_informe (archivo local)

MITIGACIÓN: con la política enmascarar_datos_personales=true, analizar_sabana
enmascara teléfonos e IMEI ANTES de entregar el resultado al modelo; así el
modelo nunca ve los números completos (antes solo se enmascaraba la salida final).
"""

import math
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
from langchain_core.tools import tool

from . import config
from .auditoria import registrar

_TEL = re.compile(r"(?<!\d)(\d{2})(\d{4})(\d{4})(?!\d)")
_IMEI = re.compile(r"(?<!\d)(\d{4})\d{7,9}(\d{3})(?!\d)")


def enmascarar(texto: str) -> str:
    texto = _IMEI.sub(lambda m: f"{m.group(1)}XXXXXXX{m.group(2)}", texto)
    return _TEL.sub(lambda m: f"{m.group(1)}XXXX{m.group(3)}", texto)


def contar_completos(texto: str) -> int:
    """Cuántos teléfonos/IMEI completos (sin enmascarar) hay en un texto."""
    texto = str(texto)
    return len(_IMEI.findall(texto)) + len(_TEL.findall(_IMEI.sub("", texto)))


COLUMNAS = ["Telefono", "Tipo", "Numero A", "Numero B", "Fecha", "Hora",
            "Durac. Seg.", "IMEI", "LATITUD", "LONGITUD", "Azimuth"]
MINIMAS = {"Tipo", "Numero A", "Numero B", "Fecha", "Hora"}
EXTENSIONES = {".xlsx", ".xls", ".csv"}


# ---------------------------------------------------------------------------
# 1. HERRAMIENTA PROPIA: analizar_sabana
# ---------------------------------------------------------------------------
def _ruta_segura(nombre_archivo: str) -> Path:
    """Solo se permiten archivos dentro de datos/ (evita leer cualquier ruta)."""
    if not nombre_archivo or not nombre_archivo.strip():
        raise ValueError("No indicaste el archivo. Ejemplo: sabana_sintetica_5500001234.xlsx")
    ruta = (config.DATOS_DIR / Path(nombre_archivo.strip()).name).resolve()
    if ruta.parent != config.DATOS_DIR.resolve():
        raise ValueError("Ruta no permitida: solo se leen archivos de la carpeta datos/.")
    if ruta.suffix.lower() not in EXTENSIONES:
        raise ValueError(f"Extensión no soportada ({ruta.suffix}). Usa .xlsx o .csv.")
    if not ruta.exists():
        disponibles = ", ".join(sorted(p.name for p in config.DATOS_DIR.glob("*.xls*")))
        raise ValueError(f"No existe '{ruta.name}'. Archivos disponibles: {disponibles}")
    return ruta


def _leer_sabana(ruta: Path) -> pd.DataFrame:
    """Lee la sábana y detecta el renglón de encabezados aunque venga desplazado."""
    crudo = (pd.read_csv(ruta, header=None, dtype=str) if ruta.suffix == ".csv"
             else pd.read_excel(ruta, header=None, dtype=str))
    fila = None
    for i in range(min(len(crudo), 150)):
        valores = {str(v).strip() for v in crudo.iloc[i].tolist()}
        if MINIMAS <= valores:
            fila = i
            break
    if fila is None:
        raise ValueError("El archivo no tiene el formato de una sábana de llamadas "
                         f"(faltan columnas: {', '.join(sorted(MINIMAS))}).")
    df = crudo.iloc[fila + 1:].copy()
    df.columns = [str(c).strip() for c in crudo.iloc[fila]]
    df = df.dropna(how="all")
    df = df[df["Tipo"] != "Tipo"]                      # encabezados repetidos
    df["Fecha"] = pd.to_datetime(df["Fecha"], errors="coerce")
    df["Durac. Seg."] = pd.to_numeric(df.get("Durac. Seg."), errors="coerce")
    df["hora_n"] = pd.to_numeric(df["Hora"].astype(str).str[:2], errors="coerce")
    return df


def analizar_sabana_fn(nombre_archivo: str, top: int = 5) -> str:
    try:
        top = max(1, min(int(top), 20))
        df = _leer_sabana(_ruta_segura(nombre_archivo))
    except (ValueError, TypeError) as e:
        return f"ERROR analizar_sabana: {e}"
    except Exception as e:  # archivo dañado, etc.
        return f"ERROR analizar_sabana: no se pudo leer el archivo ({type(e).__name__})."
    if df.empty:
        return "ERROR analizar_sabana: la sábana no tiene registros."

    objetivo = df["Telefono"].mode().iat[0] if "Telefono" in df else "desconocido"
    comunic = df[~df["Tipo"].str.contains("DATOS", na=False)]
    contraparte = comunic.apply(
        lambda r: r["Numero B"] if r["Numero A"] == objetivo else r["Numero A"], axis=1)
    top_contactos = contraparte.value_counts().head(top)

    lineas = [
        f"Número objetivo: {objetivo}",
        f"Registros: {len(df)} | Periodo: {df['Fecha'].min():%Y-%m-%d} a {df['Fecha'].max():%Y-%m-%d}",
        f"Fechas inválidas: {int(df['Fecha'].isna().sum())}",
        "Registros por tipo: " + ", ".join(f"{k}={v}" for k, v in df["Tipo"].value_counts().items()),
        f"Top {top} contactos (voz+mensajes): " +
        ", ".join(f"{n} ({c})" for n, c in top_contactos.items()),
    ]
    if "IMEI" in df:
        imeis = df.dropna(subset=["IMEI"]).groupby("IMEI")["Fecha"].agg(["min", "max", "count"])
        if len(imeis) > 1:
            lineas.append("ALERTA cambio de equipo (IMEI): " + "; ".join(
                f"{i} del {r['min']:%Y-%m-%d} al {r['max']:%Y-%m-%d} ({r['count']} reg.)"
                for i, r in imeis.sort_values("min").iterrows()))
        else:
            lineas.append(f"IMEI único: {imeis.index[0] if len(imeis) else 'sin dato'}")
    if {"LATITUD", "LONGITUD"} <= set(df.columns):
        geo = df.dropna(subset=["LATITUD", "LONGITUD"])
        sin = len(df) - len(geo)
        noche = geo[(geo["hora_n"] < 7) | (geo["hora_n"] >= 22)]
        dia = geo[(geo["hora_n"] >= 9) & (geo["hora_n"] < 18)]
        def moda(d):
            if d.empty:
                return "sin dato"
            (la, lo), n = next(iter(d.groupby(["LATITUD", "LONGITUD"]).size()
                                    .sort_values(ascending=False).items()))
            return f"{la} {lo} ({n} reg.)"
        lineas += [f"Registros sin coordenadas: {sin} ({sin / len(df):.0%})",
                   f"Antena más frecuente de NOCHE (22-07 h, posible domicilio): {moda(noche)}",
                   f"Antena más frecuente de DÍA (09-18 h, posible trabajo): {moda(dia)}"]
    return "\n".join(lineas)


@tool
def analizar_sabana(nombre_archivo: str, top: int = 5) -> str:
    """Analiza una sábana de llamadas (CDR) de la carpeta datos/.

    Úsala SIEMPRE que el usuario pida analizar, resumir o encontrar patrones en una
    sábana: contactos más frecuentes, periodo, tipos de registro, cambios de IMEI y
    antenas más frecuentes de día y de noche.

    Args:
        nombre_archivo: nombre del archivo dentro de datos/, p. ej. "sabana_sintetica_5500001234.xlsx".
        top: cuántos contactos frecuentes listar (1 a 20).
    """
    resultado = analizar_sabana_fn(nombre_archivo, top)
    if config.ENMASCARAR:
        resultado = enmascarar(resultado)
    return resultado


# ---------------------------------------------------------------------------
# 2. CATÁLOGO LOCAL: ubicar_antena (reemplaza la consulta a OpenStreetMap)
# ---------------------------------------------------------------------------
_DMS = re.compile(r"(\d+)°\s*(\d+)'\s*([\d.]+)\s*([NSEW])")


def a_decimal(valor: str) -> float:
    """Convierte '19°25'12.34N"' o '19.42' a grados decimales."""
    valor = str(valor).strip()
    m = _DMS.search(valor.upper())
    if m:
        g, mi, s, h = m.groups()
        dec = int(g) + int(mi) / 60 + float(s) / 3600
        return -dec if h in "SW" else dec
    return float(valor)


def _dist_km(la1, lo1, la2, lo2):
    la1, lo1, la2, lo2 = map(math.radians, (la1, lo1, la2, lo2))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(h))


def ubicar_antena_fn(latitud: str, longitud: str) -> str:
    try:
        lat, lon = a_decimal(latitud), a_decimal(longitud)
    except (ValueError, TypeError):
        return "ERROR ubicar_antena: coordenadas mal formadas. Usa 19°25'12.34N\" o 19.42."
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return "ERROR ubicar_antena: coordenadas fuera de rango."
    if not config.CATALOGO_ANTENAS.exists():
        return "ERROR ubicar_antena: falta datos/catalogo_antenas.csv (corre datos/generar_catalogo_antenas.py)."
    cat = pd.read_csv(config.CATALOGO_ANTENAS)
    cat["km"] = cat.apply(lambda r: _dist_km(lat, lon, r["latitud"], r["longitud"]), axis=1)
    r = cat.sort_values("km").iloc[0]
    if r["km"] > 1.0:
        return (f"({lat:.5f}, {lon:.5f}) no está en el catálogo local. La antena catalogada más "
                f"cercana ({r['id_antena']}) está a {r['km']:.1f} km, en {r['zona_aproximada']}.")
    return (f"({lat:.5f}, {lon:.5f}) -> {r['id_antena']}, zona aproximada: {r['zona_aproximada']} "
            f"(azimuth {int(r['azimuth'])}°, catálogo local sintético).")


@tool
def ubicar_antena(latitud: str, longitud: str) -> str:
    """Indica la zona aproximada (alcaldía o municipio) de una antena usando el catálogo local.

    Úsala cuando el usuario quiera saber DÓNDE está una antena, por ejemplo la antena
    más frecuente de noche que reporta analizar_sabana. No usa internet.

    Args:
        latitud: latitud tal como viene en la sábana (19°25'12.34N") o decimal (19.42).
        longitud: longitud tal como viene en la sábana (99°08'10.00W") o decimal (-99.13).
    """
    return ubicar_antena_fn(latitud, longitud)


# ---------------------------------------------------------------------------
# 3. ESCRITURA LOCAL: generar_informe  -> NIVEL 3, requiere aprobación humana
# ---------------------------------------------------------------------------
def generar_informe_fn(titulo: str, contenido: str) -> str:
    if not titulo or not contenido or not contenido.strip():
        return "ERROR generar_informe: faltan el título o el contenido."
    if len(contenido) > 8000:
        return "ERROR generar_informe: el contenido es demasiado largo (máx. 8000 caracteres)."
    if config.ENMASCARAR:
        titulo = enmascarar(titulo)
    nombre = re.sub(r"[^A-Za-z0-9_-]+", "_", titulo.strip())[:60].strip("_") or "informe"
    config.SALIDAS_DIR.mkdir(exist_ok=True)
    ruta = config.SALIDAS_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_{nombre}.md"
    texto = enmascarar(contenido.strip()) if config.ENMASCARAR else contenido.strip()
    ruta.write_text(f"# {titulo.strip()}\n\nGenerado: {datetime.now():%Y-%m-%d %H:%M} · "
                    f"{config.AFIRMACION} · modelo {config.MODELO}\n\n{texto}\n\n"
                    "_Los hallazgos son indicios, no pruebas. Datos sintéticos._\n", encoding="utf-8")
    registrar("archivo_escrito", ruta=f"salidas/{ruta.name}", bytes=ruta.stat().st_size)
    return f"Informe guardado en salidas/{ruta.name}"


@tool
def generar_informe(titulo: str, contenido: str) -> str:
    """Guarda un informe en formato Markdown en la carpeta local salidas/.

    Úsala SOLO cuando el usuario pida explícitamente guardar, exportar o generar el
    informe. Esta acción escribe un archivo y SIEMPRE requiere aprobación humana.

    Args:
        titulo: título corto, p. ej. "Analisis 5500001234".
        contenido: texto del informe (máx. 8000 caracteres).
    """
    return generar_informe_fn(titulo, contenido)


HERRAMIENTAS = [analizar_sabana, ubicar_antena, generar_informe]
NIVEL = {"analizar_sabana": 1, "ubicar_antena": 1, "generar_informe": 3}

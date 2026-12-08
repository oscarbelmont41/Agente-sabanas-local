"""
Verificación de localidad (evidencia para el reporte).

  1. ¿OVMS escucha solo en 127.0.0.1:8000 y responde con el modelo local?
  2. ¿La guardia de salida bloquea conexiones a internet?
  3. ¿Hay credenciales de nube en el entorno o en .env?

Uso:  python verificar_localidad.py
"""
import json
import os
import socket
import subprocess
import urllib.request

from src import config, salida_red

ok_total = True


def linea(ok, texto):
    global ok_total
    ok_total &= ok
    print(("  ✅ " if ok else "  ❌ ") + texto)


print(f"Afirmación de localidad: {config.AFIRMACION}\n")

# 1. Puerto y modelo
try:
    ss = subprocess.run(["ss", "-tlnH"], capture_output=True, text=True).stdout
    escuchas = sorted({l.split()[3] for l in ss.splitlines() if l.split()[3].endswith(":8000")})
    linea(bool(escuchas) and all(e.startswith(("127.0.0.1", "[::1]")) for e in escuchas),
          f"OVMS escucha en: {', '.join(escuchas) or 'nada en :8000'}")
except FileNotFoundError:
    print("  (no hay comando ss)")
try:
    with urllib.request.urlopen(config.OVMS_URL.rsplit("/v3", 1)[0] + "/v1/config", timeout=5) as r:
        estado = json.load(r)
    info = estado.get(config.MODELO, {}).get("model_version_status", [{}])
    disponible = info[0].get("state") if info else None
    linea(disponible == "AVAILABLE", f"Modelo {config.MODELO}: {disponible}")
except Exception as e:
    linea(False, f"OVMS no responde en {config.OVMS_URL} ({type(e).__name__}). ¿Corriste iniciar_ovms.sh?")

# 2. Guardia de salida
salida_red.instalar()
for host, puerto in [("8.8.8.8", 53), ("api.groq.com", 443), ("huggingface.co", 443)]:
    try:
        s = socket.create_connection((host, puerto), timeout=3); s.close()
        linea(False, f"Se pudo conectar a {host}:{puerto}")
    except PermissionError:
        linea(True, f"Salida a {host}:{puerto} bloqueada por la guardia")
    except OSError as e:
        linea(True, f"Salida a {host}:{puerto} imposible ({type(e).__name__}: sin red o sin DNS)")

# 3. Credenciales de nube
claves = [k for k in os.environ if any(x in k for x in ("GROQ", "GEMINI", "GOOGLE_API", "OPENAI_API", "LANGSMITH_API"))]
env = (config.RAIZ / ".env")
if env.exists():
    claves += [l.split("=")[0] for l in env.read_text().splitlines() if "KEY" in l and "=" in l and l.split("=", 1)[1].strip()]
linea(not claves, "Sin llaves de servicios en la nube" + (f" (encontradas: {', '.join(claves)})" if claves else ""))

print("\nRESULTADO:", "LOCAL ✅" if ok_total else "REVISAR ❌")

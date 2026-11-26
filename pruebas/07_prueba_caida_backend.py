#!/usr/bin/env python3
"""Laboratorio TFM: comportamiento de la pasarela cuando el backend desaparece y cuando vuelve.

Un cliente envía una petición corta cada 2 s. En t=T_STOP se detiene el contenedor de Ollama y en
t=T_START se vuelve a arrancar. Se registra lo que recibe el cliente y el estado del backend según
la pasarela.
"""
import csv
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

B, MODEL = "http://127.0.0.1:8000", "llama3.2:1b"
T_STOP, T_START, T_END = 40, 220, 400
OUT = sys.argv[1] if len(sys.argv) > 1 else "/mnt/tfm-lab/07_resultados.csv"
ADMIN = open("/mnt/tfm-lab/admin.key").read().strip()
KEY = open("/mnt/tfm-lab/claves/lab_staff.key").read().strip()


def call(path, key, body=None, timeout=120):
    """Hace una petición HTTP a la pasarela y devuelve (código, cuerpo)."""
    req = urllib.request.Request(
        B + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode()[:160]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:160]
    except Exception as e:
        return 0, type(e).__name__


print("Fecha:", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
print("Parada del backend en t=%d s; arranque en t=%d s; fin en t=%d s" % (T_STOP, T_START, T_END))
call(
    "/v1/chat/completions",
    KEY,
    {"model": MODEL, "messages": [{"role": "user", "content": "hola"}], "max_tokens": 4},
)
rows, states, lock, t0 = [], [], threading.Lock(), time.time()
stop = threading.Event()


def one(i):
    """Envía la petición corta número i y registra el código, la latencia y el detalle del error."""
    ts = time.time()
    st, body = call(
        "/v1/chat/completions",
        KEY,
        {
            "model": MODEL,
            "max_tokens": 8,
            "stream": False,
            "messages": [{"role": "user", "content": "Di hola. Petición %d" % i}],
        },
    )
    with lock:
        rows.append(
            {
                "n": i,
                "enviada_s": round(ts - t0, 1),
                "http": st,
                "latencia_s": round(time.time() - ts, 2),
                "detalle": body.replace("\n", " ")[:110] if st != 200 else "",
            }
        )


def watcher():
    """Consulta el estado del backend según la pasarela y anota cada cambio con su instante."""
    last = None
    while not stop.is_set():
        st, body = call("/api/admin/backends", ADMIN, timeout=10)
        try:
            s = (
                json.loads(body + "")[0]["status"]
                if st == 200 and body.strip().endswith("]")
                else None
            )
        except Exception:
            s = None
        if s is None:
            m = body.find('"status":"')
            s = body[m + 10 : body.find('"', m + 10)] if m >= 0 else "?"
        if s != last:
            states.append((round(time.time() - t0, 1), s))
            last = s
        stop.wait(2)


def events():
    """Detiene el contenedor de Ollama en T_STOP y lo vuelve a arrancar en T_START."""
    time.sleep(max(0, T_STOP - (time.time() - t0)))
    subprocess.run(["docker", "stop", "tfm-ollama"], stdout=subprocess.DEVNULL)
    states.append((round(time.time() - t0, 1), "EVENTO: contenedor de Ollama detenido"))
    time.sleep(max(0, T_START - (time.time() - t0)))
    subprocess.run(["docker", "start", "tfm-ollama"], stdout=subprocess.DEVNULL)
    states.append((round(time.time() - t0, 1), "EVENTO: contenedor de Ollama arrancado"))


threading.Thread(target=watcher, daemon=True).start()
threading.Thread(target=events, daemon=True).start()
ths, i = [], 0
while time.time() - t0 < T_END:
    i += 1
    t = threading.Thread(target=one, args=(i,))
    t.start()
    ths.append(t)
    time.sleep(2)
for t in ths:
    t.join(timeout=130)
stop.set()
rows.sort(key=lambda r: r["n"])
with open(OUT, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

print("\n# Cambios de estado del backend según la pasarela")
for t, s in sorted(states):
    print("  t=%6.1f s  %s" % (t, s))
print("\n# Respuestas al cliente por tramo")
for name, a, b in (
    ("antes de la parada", 0, T_STOP),
    ("backend detenido", T_STOP, T_START),
    ("tras el arranque", T_START, T_END + 1),
):
    rs = [r for r in rows if a <= r["enviada_s"] < b]
    codes = {c: sum(1 for r in rs if r["http"] == c) for c in sorted(set(r["http"] for r in rs))}
    lat = sorted(r["latencia_s"] for r in rs) or [0]
    print(
        "  %-20s %3d peticiones | códigos HTTP %s | latencia mediana %.2f s, máxima %.2f s"
        % (name, len(rs), codes, lat[len(lat) // 2], lat[-1])
    )
down = [r for r in rows if T_STOP <= r["enviada_s"] < T_START and r["http"] != 200]
if down:
    print("\n# Primeras respuestas de error tras la parada")
    for r in down[:4]:
        print(
            "  t=%6.1f s  HTTP %s  %.2f s  %s"
            % (r["enviada_s"], r["http"], r["latencia_s"], r["detalle"])
        )
    kinds = {}
    for r in down:
        kinds[(r["http"], r["detalle"][:70])] = kinds.get((r["http"], r["detalle"][:70]), 0) + 1
    print("\n# Tipos de error durante la parada")
    for (c, d), k in sorted(kinds.items(), key=lambda kv: -kv[1])[:5]:
        print("  %3d x HTTP %s  %s" % (k, c, d))
after = [r for r in rows if r["enviada_s"] >= T_START]
ok = [r for r in after if r["http"] == 200]
if ok:
    print(
        "\n# Recuperación: primera petición correcta enviada en t=%.1f s "
        "(%.1f s después del arranque del contenedor), latencia %.2f s"
        % (ok[0]["enviada_s"], ok[0]["enviada_s"] - T_START, ok[0]["latencia_s"])
    )

#!/usr/bin/env python3
"""Laboratorio TFM: reparto entre consumidores simulados con contención.

Tres usuarios (pesos 1, 2 y 3) envían N peticiones a la vez contra un backend limitado a
1 petición concurrente. Se registra el orden en que el gateway completa cada petición.
Se ejecuta dentro de la VM. Las claves se leen de archivos y no se imprimen.
"""
import csv
import json
import sys
import threading
import time
import urllib.error
import urllib.request

B = "http://127.0.0.1:8000"
MODEL = "llama3.2:1b"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 15
OUT = sys.argv[2] if len(sys.argv) > 2 else "/mnt/tfm-lab/04_resultados.csv"
MAXTOK = int(sys.argv[3]) if len(sys.argv) > 3 else 12
USERS = [("lab_estudiante", 1), ("lab_staff", 2), ("lab_faculty", 3)]
ADMIN = open("/mnt/tfm-lab/admin.key").read().strip()
KEYS = {u: open("/mnt/tfm-lab/claves/%s.key" % u).read().strip() for u, _ in USERS}


def call(path, key, body=None, method=None, timeout=900):
    """Hace una petición HTTP a la pasarela y devuelve (código, cuerpo JSON)."""
    req = urllib.request.Request(
        B + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method=method or ("POST" if body is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:200]}


print("Fecha:", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
print("\n# 1. Control de acceso: un usuario no administrador llama a la API de administración")
for u, _ in USERS:
    st, d = call("/api/admin/backends", KEYS[u])
    print("  %-15s GET /api/admin/backends -> HTTP %d" % (u, st))
st, d = call("/api/admin/backends", ADMIN)
print("  %-15s GET /api/admin/backends -> HTTP %d" % ("admin", st))

print("\n# 2. Se limita el backend a 1 petición concurrente para forzar la contención")
st, d = call("/api/admin/backends/1", ADMIN, {"max_concurrent": 1}, "PATCH")
print("  PATCH /api/admin/backends/1 -> HTTP %d, max_concurrent=%s" % (st, d.get("max_concurrent")))
# calentamiento: deja el modelo cargado para que la carga inicial no altere la medida
call(
    "/v1/chat/completions",
    ADMIN,
    {"model": MODEL, "messages": [{"role": "user", "content": "hola"}], "max_tokens": 4},
)

st, d = call("/api/admin/queue", ADMIN, timeout=10)
print("\n# 2b. Estado del reparto antes de empezar (déficit acumulado de pruebas anteriores)")
for us in d.get("fair_share", {}).get("user_stats", []):
    print(
        "  usuario %s | peso %s | déficit %s | créditos de ráfaga %s | tokens recientes %s"
        % (us["user_id"], us["weight"], us["deficit"], us["burst_credits"], us["recent_tokens"])
    )
print("\n# 3. %d peticiones por usuario, enviadas a la vez (max_tokens=%d)" % (N, MAXTOK))
res, lock, t0 = [], threading.Lock(), time.time()
queue_samples, stop = [], threading.Event()


def worker(u, w, i):
    """Envía la petición i del usuario u (peso w) y guarda su resultado y sus tiempos."""
    ts = time.time()
    st, d = call(
        "/v1/chat/completions",
        KEYS[u],
        {
            "model": MODEL,
            "max_tokens": MAXTOK,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": "Cuenta del 1 al 40 separando los números con comas. "
                    "Petición %d de %s" % (i, u),
                }
            ],
        },
    )
    te = time.time()
    us = d.get("usage", {}) if isinstance(d, dict) else {}
    with lock:
        res.append(
            {
                "usuario": u,
                "peso": w,
                "n": i,
                "http": st,
                "enviada_s": round(ts - t0, 3),
                "completada_s": round(te - t0, 3),
                "latencia_s": round(te - ts, 3),
                "tokens_entrada": us.get("prompt_tokens"),
                "tokens_salida": us.get("completion_tokens"),
            }
        )


def sampler():
    """Toma cada pocos segundos una muestra de la cola y del estado del reparto de la pasarela."""
    while not stop.is_set():
        st, d = call("/api/admin/queue", ADMIN, timeout=10)
        queue_samples.append(
            {
                "t_s": round(time.time() - t0, 1),
                "cola": d.get("queue"),
                "reparto": d.get("fair_share"),
            }
        )
        stop.wait(3)


threading.Thread(target=sampler, daemon=True).start()
ths = []
for i in range(1, N + 1):  # intercalado: ningún usuario envía todo antes que otro
    for u, w in USERS:
        t = threading.Thread(target=worker, args=(u, w, i))
        t.start()
        ths.append(t)
for t in ths:
    t.join()
stop.set()
res.sort(key=lambda r: r["completada_s"])
for pos, r in enumerate(res, 1):
    r["orden"] = pos
with open(OUT, "w", newline="") as f:
    wr = csv.DictWriter(
        f,
        fieldnames=[
            "orden",
            "usuario",
            "peso",
            "n",
            "http",
            "enviada_s",
            "completada_s",
            "latencia_s",
            "tokens_entrada",
            "tokens_salida",
        ],
    )
    wr.writeheader()
    wr.writerows(res)
json.dump(queue_samples, open(OUT.replace(".csv", "_cola.json"), "w"), indent=1, ensure_ascii=False)

ok = [r for r in res if r["http"] == 200]
print(
    "  total: %d peticiones, %d con HTTP 200, duración %.1f s"
    % (len(res), len(ok), max(r["completada_s"] for r in res))
)
print(
    "  códigos HTTP:",
    {c: sum(1 for r in res if r["http"] == c) for c in sorted(set(r["http"] for r in res))},
)
print("\n# 4. Orden de finalización (E = estudiante, S = staff, F = faculty)")
print(
    "  "
    + "".join(
        (
            {"lab_estudiante": "E", "lab_staff": "S", "lab_faculty": "F"}[r["usuario"]]
            if r["http"] == 200
            else "x"
        )
        for r in res
    )
)
print("\n# 5. Resumen por usuario (solo HTTP 200)")
print(
    "  %-15s %4s %5s %14s %16s %18s %22s"
    % (
        "usuario",
        "peso",
        "ok",
        "orden medio",
        "latencia media",
        "latencia mediana",
        "en el primer tercio",
    )
)
third = len(ok) // 3
first = [r["usuario"] for r in ok[:third]]
for u, w in USERS:
    rs = [r for r in ok if r["usuario"] == u]
    if not rs:
        print("  %-15s %4d %5d" % (u, w, 0))
        continue
    lat = sorted(r["latencia_s"] for r in rs)
    print(
        "  %-15s %4d %5d %14.1f %14.1f s %16.1f s %22d"
        % (
            u,
            w,
            len(rs),
            sum(r["orden"] for r in rs) / len(rs),
            sum(lat) / len(lat),
            lat[len(lat) // 2],
            first.count(u),
        )
    )

# periodo de contención: hasta que el primer usuario agota sus peticiones
ends = {
    u: max(r["completada_s"] for r in ok if r["usuario"] == u)
    for u, _ in USERS
    if any(r["usuario"] == u for r in ok)
}
tstar = min(ends.values())
print(
    "\n# 5b. Periodo de contención: hasta t = %.1f s, cuando termina el primer usuario (%s)"
    % (tstar, min(ends, key=ends.get))
)
tot_req = sum(1 for r in ok if r["completada_s"] <= tstar)
tot_tok = sum(
    (r["tokens_entrada"] or 0) + (r["tokens_salida"] or 0) for r in ok if r["completada_s"] <= tstar
)
sw = sum(w for _, w in USERS)
print(
    "  %-15s %4s %12s %10s %12s %10s %18s"
    % ("usuario", "peso", "peticiones", "% pet.", "tokens", "% tokens", "% según el peso")
)
for u, w in USERS:
    rs = [r for r in ok if r["usuario"] == u and r["completada_s"] <= tstar]
    tk = sum((r["tokens_entrada"] or 0) + (r["tokens_salida"] or 0) for r in rs)
    print(
        "  %-15s %4d %12d %9.1f%% %12d %9.1f%% %17.1f%%"
        % (
            u,
            w,
            len(rs),
            100.0 * len(rs) / max(tot_req, 1),
            tk,
            100.0 * tk / max(tot_tok, 1),
            100.0 * w / sw,
        )
    )

print("\n# 6. Se restaura el límite del backend")
st, d = call("/api/admin/backends/1", ADMIN, {"max_concurrent": 2}, "PATCH")
print("  PATCH /api/admin/backends/1 -> HTTP %d, max_concurrent=%s" % (st, d.get("max_concurrent")))

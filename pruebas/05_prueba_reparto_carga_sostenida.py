#!/usr/bin/env python3
"""Laboratorio TFM: reparto con carga sostenida (bucle cerrado).

Cada usuario mantiene C clientes que envían una petición tras otra durante D segundos, de modo que
siempre hay peticiones pendientes de los tres usuarios. El backend admite 1 petición concurrente.
Se mide qué parte del servicio (peticiones y tokens) recibe cada usuario y se compara con su peso.
"""
import csv
import json
import sys
import threading
import time
import urllib.error
import urllib.request

B, MODEL = "http://127.0.0.1:8000", "llama3.2:1b"
D = int(sys.argv[1]) if len(sys.argv) > 1 else 150
C = int(sys.argv[2]) if len(sys.argv) > 2 else 5
OUT = sys.argv[3] if len(sys.argv) > 3 else "/mnt/tfm-lab/05_resultados.csv"
MAXTOK = 60
USERS = [("lab_estudiante", 1), ("lab_staff", 2), ("lab_faculty", 3)]
ADMIN = open("/mnt/tfm-lab/admin.key").read().strip()
KEYS = {u: open("/mnt/tfm-lab/claves/%s.key" % u).read().strip() for u, _ in USERS}


def call(path, key, body=None, method=None, timeout=600):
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


def fair():
    """Devuelve el estado del reparto por usuario y el de la cola según la API de administración."""
    st, d = call("/api/admin/queue", ADMIN, timeout=10)
    return d.get("fair_share", {}).get("user_stats", []), d.get("queue", {})


print("Fecha:", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
print(
    "Parámetros: duración %d s, %d clientes por usuario, max_tokens=%d, modelo %s"
    % (D, C, MAXTOK, MODEL)
)
st, d = call("/api/admin/backends/1", ADMIN, {"max_concurrent": 1}, "PATCH")
print("Backend limitado: HTTP %d, max_concurrent=%s" % (st, d.get("max_concurrent")))
call(
    "/v1/chat/completions",
    ADMIN,
    {"model": MODEL, "messages": [{"role": "user", "content": "hola"}], "max_tokens": 4},
)
print("\n# Estado del reparto antes de empezar")
for us in fair()[0]:
    print(
        "  usuario %s | peso %s | déficit %s | créditos de ráfaga %s | tokens recientes %s"
        % (us["user_id"], us["weight"], us["deficit"], us["burst_credits"], us["recent_tokens"])
    )

res, lock, t0 = [], threading.Lock(), time.time()
samples, stop = [], threading.Event()


def client(u, w, c):
    """Cliente c del usuario u (peso w): envía peticiones seguidas hasta que acaba la prueba."""
    i = 0
    while time.time() - t0 < D:
        i += 1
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
                        "Cliente %d, petición %d de %s" % (c, i, u),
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
                    "cliente": c,
                    "http": st,
                    "enviada_s": round(ts - t0, 3),
                    "completada_s": round(te - t0, 3),
                    "latencia_s": round(te - ts, 3),
                    "tokens_entrada": us.get("prompt_tokens"),
                    "tokens_salida": us.get("completion_tokens"),
                }
            )
        if st != 200:
            time.sleep(2)


def sampler():
    """Toma cada 10 s una muestra de la cola y del estado del reparto de la pasarela."""
    while not stop.is_set():
        f, q = fair()
        samples.append({"t_s": round(time.time() - t0, 1), "cola": q, "reparto": f})
        stop.wait(10)


threading.Thread(target=sampler, daemon=True).start()
ths = [threading.Thread(target=client, args=(u, w, c)) for c in range(1, C + 1) for u, w in USERS]
for t in ths:
    t.start()
for t in ths:
    t.join()
stop.set()
res.sort(key=lambda r: r["completada_s"])
with open(OUT, "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(res[0].keys()))
    wr.writeheader()
    wr.writerows(res)
json.dump(samples, open(OUT.replace(".csv", "_cola.json"), "w"), indent=1, ensure_ascii=False)

print("\n# Resultado")
print(
    "  total: %d peticiones; códigos HTTP: %s"
    % (
        len(res),
        {c: sum(1 for r in res if r["http"] == c) for c in sorted(set(r["http"] for r in res))},
    )
)
# ventana estable: se descartan los primeros 20 s y lo completado después de D
win = [r for r in res if r["http"] == 200 and 20 <= r["completada_s"] <= D]
tr = len(win)
tt = sum((r["tokens_entrada"] or 0) + (r["tokens_salida"] or 0) for r in win)
sw = sum(w for _, w in USERS)
print("  ventana analizada: de 20 s a %d s (%d peticiones, %d tokens)" % (D, tr, tt))
print(
    "  %-15s %4s %11s %8s %9s %9s %16s %15s %17s"
    % (
        "usuario",
        "peso",
        "peticiones",
        "% pet.",
        "tokens",
        "% tokens",
        "% según el peso",
        "latencia media",
        "latencia mediana",
    )
)
for u, w in USERS:
    rs = [r for r in win if r["usuario"] == u]
    tk = sum((r["tokens_entrada"] or 0) + (r["tokens_salida"] or 0) for r in rs)
    lat = sorted(r["latencia_s"] for r in rs) or [0]
    print(
        "  %-15s %4d %11d %7.1f%% %9d %8.1f%% %15.1f%% %13.1f s %15.1f s"
        % (
            u,
            w,
            len(rs),
            100.0 * len(rs) / max(tr, 1),
            tk,
            100.0 * tk / max(tt, 1),
            100.0 * w / sw,
            sum(lat) / len(lat),
            lat[len(lat) // 2],
        )
    )
print("\n# Estado del reparto al terminar")
for us in fair()[0]:
    print(
        "  usuario %s | peso %s | déficit %s | créditos de ráfaga %s | tokens recientes %s"
        % (us["user_id"], us["weight"], us["deficit"], us["burst_credits"], us["recent_tokens"])
    )
st, d = call("/api/admin/backends/1", ADMIN, {"max_concurrent": 2}, "PATCH")
print("\nBackend restaurado: HTTP %d, max_concurrent=%s" % (st, d.get("max_concurrent")))

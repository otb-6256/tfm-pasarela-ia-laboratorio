# -*- coding: utf-8 -*-
"""Laboratorio TFM (2026-11-26): prueba de las cuotas de tokens (requisito RF-06).

Crea un grupo con un presupuesto de 400 tokens y un usuario con su clave, envía una
petición cada 5 s hasta que la pasarela la rechaza (o hasta 40 peticiones), sube el
presupuesto y comprueba que vuelve a aceptarlas. Registra el momento de cada petición y
los tokens usados según la base de datos, porque MindRouter acumula el consumo en Redis
y lo copia a la base de datos cada 60 s. Las claves y contraseñas se guardan solo en
/mnt/tfm-lab/claves.
Uso: python3 09_prueba_cuotas.py [nombre]   (nombre del grupo y del usuario; lab_cuota por defecto)
"""
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
ADMIN = open("/mnt/tfm-lab/admin.key").read().strip()
MODELO = "llama3.2:1b"
PRESUPUESTO = 400
NOMBRE = sys.argv[1] if len(sys.argv) > 1 else "lab_cuota"
CLAVES = "/mnt/tfm-lab/claves"


def llamar(ruta, clave, cuerpo=None, metodo=None):
    """Hace una petición HTTP y devuelve (código, JSON o texto)."""
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    peticion = urllib.request.Request(
        BASE + ruta,
        data=datos,
        method=metodo or ("POST" if datos else "GET"),
        headers={"Authorization": "Bearer " + clave, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(peticion, timeout=120) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        texto = e.read().decode()
        try:
            return e.code, json.loads(texto)
        except ValueError:
            return e.code, texto


def grupo_cuota():
    """Devuelve el id del grupo de la prueba, creándolo si no existe."""
    _, d = llamar("/api/admin/groups", ADMIN)
    for g in d["groups"]:
        if g["name"] == NOMBRE:
            return g["id"]
    st, g = llamar(
        "/api/admin/groups",
        ADMIN,
        {
            "name": NOMBRE,
            "display_name": "Laboratorio: cuota",
            "token_budget": PRESUPUESTO,
            "rpm_limit": 120,
            "scheduler_weight": 1,
        },
    )
    print("grupo creado:", st, {k: g.get(k) for k in ("id", "name")} if isinstance(g, dict) else g)
    return g["id"]


def usuario_cuota(gid):
    """Devuelve (id, clave) del usuario de la prueba, creándolo si no existe."""
    ruta = os.path.join(CLAVES, NOMBRE + ".key")
    if os.path.exists(ruta):
        _, d = llamar("/api/admin/users", ADMIN)
        uid = [u["id"] for u in d["users"] if u["username"] == NOMBRE][0]
        return uid, open(ruta).read().strip()
    os.umask(0o077)
    clave_web = secrets.token_hex(10)
    open(os.path.join(CLAVES, NOMBRE + ".password"), "w").write(clave_web)
    st, u = llamar(
        "/api/admin/users",
        ADMIN,
        {
            "username": NOMBRE,
            "email": NOMBRE + "@lab.test",
            "password": clave_web,
            "group_id": gid,
            "full_name": "Usuario de prueba (cuota)",
            "intended_use": "Laboratorio TFM",
        },
    )
    st2, k = llamar("/api/admin/users/%d/api-keys" % u["id"], ADMIN, {"name": "clave-laboratorio"})
    open(ruta, "w").write(k["full_key"])
    print("usuario creado:", st, u["username"], "| clave creada:", st2)
    return u["id"], k["full_key"]


def consumo(uid):
    """Tokens usados y presupuesto del usuario según la API de administración."""
    _, d = llamar("/api/admin/users/%d" % uid, ADMIN)
    q = d.get("quota") or {}
    return {
        "tokens_usados": q.get("tokens_used"),
        "presupuesto": d.get("token_budget", q.get("token_budget")),
    }


def main():
    """Ejecuta la prueba: agota el presupuesto, comprueba el rechazo y lo amplía."""
    print("Fecha:", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    gid = grupo_cuota()
    llamar("/api/admin/groups/%d" % gid, ADMIN, {"token_budget": PRESUPUESTO}, "PATCH")
    uid, clave = usuario_cuota(gid)
    print("Presupuesto del grupo: %d tokens; estado inicial: %s" % (PRESUPUESTO, consumo(uid)))
    print("\n# 1. Una petición cada 5 s hasta que la pasarela la rechace (max_tokens=60)")
    t0 = time.time()
    for n in range(1, 41):
        if n > 1:
            time.sleep(5)
        st, d = llamar(
            "/v1/chat/completions",
            clave,
            {
                "model": MODELO,
                "max_tokens": 60,
                "stream": False,
                "messages": [{"role": "user", "content": "Describe una GPU."}],
            },
        )
        tokens = (
            d.get("usage", {}).get("total_tokens") if isinstance(d, dict) and st == 200 else None
        )
        detalle = (
            "" if st == 200 else " | " + (d.get("detail") if isinstance(d, dict) else str(d))[:80]
        )
        print(
            "  t=%5.1f s | petición %2d: HTTP %d | tokens %s | %s%s"
            % (time.time() - t0, n, st, tokens, consumo(uid), detalle)
        )
        if st != 200:
            break
    print("\n# 2. Se sube el presupuesto del grupo a 5000 tokens")
    st, _ = llamar("/api/admin/groups/%d" % gid, ADMIN, {"token_budget": 5000}, "PATCH")
    print("  PATCH del grupo: HTTP", st)
    st, d = llamar(
        "/v1/chat/completions",
        clave,
        {
            "model": MODELO,
            "max_tokens": 20,
            "stream": False,
            "messages": [{"role": "user", "content": "Hola"}],
        },
    )
    print("  nueva petición: HTTP %d | %s" % (st, consumo(uid)))


if __name__ == "__main__":
    main()

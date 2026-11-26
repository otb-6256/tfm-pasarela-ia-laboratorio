"""Laboratorio TFM: capturas del panel web de MindRouter con un navegador automatizado.

Se ejecuta dentro de la VM, en un contenedor de Playwright. La contraseña llega por variable de
entorno.
"""

import os
import sys
from playwright.sync_api import sync_playwright

B = "http://127.0.0.1:8000"
PAGES = [
    ("00_portada", "/"),
    ("01_admin_inicio", "/admin"),
    ("02_admin_backends", "/admin/backends"),
    ("03_admin_modelos", "/admin/models"),
    ("04_admin_grupos", "/admin/groups"),
    ("05_admin_usuarios", "/admin/users"),
    ("06_admin_claves_api", "/admin/api-keys"),
    ("07_admin_peticiones", "/admin/requests"),
    ("08_admin_auditoria", "/admin/audit"),
    ("09_admin_cola", "/admin/queue"),
    ("10_admin_metricas", "/admin/metrics"),
    ("11_admin_dlp", "/admin/dlp"),
    ("12_admin_energia", "/admin/energy"),
    ("13_panel_usuario", "/dashboard"),
]
only = sys.argv[1:]
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(
        viewport={"width": 1440, "height": 900}, device_scale_factor=1.5, locale="es-ES"
    )
    pg = ctx.new_page()
    pg.goto(B + "/login")
    pg.fill("#username", "admin")
    pg.fill("#password", os.environ["ADMIN_PASSWORD"])
    pg.click("form[action='/login'] button[type=submit]")
    pg.wait_for_load_state("networkidle")
    print("tras el login:", pg.url)
    if "/dashboard/agreement" in pg.url:
        # Acuerdo de uso de la propia instancia de laboratorio (usuario de prueba)
        pg.screenshot(path="/out/00b_acuerdo_de_uso.png", full_page=True)
        pg.check("#acceptCheck")
        pg.click("#acceptBtn")
        pg.wait_for_load_state("networkidle")
        print("tras el acuerdo de uso:", pg.url)
    for name, path in PAGES:
        if only and name not in only:
            continue
        try:
            r = pg.goto(B + path, wait_until="networkidle", timeout=30000)
            pg.wait_for_timeout(1200)
            pg.screenshot(path="/out/%s.png" % name, full_page=True)
            print(name, path, r.status if r else None, pg.title())
        except Exception as e:
            print(name, path, "ERROR", str(e)[:120])
    b.close()

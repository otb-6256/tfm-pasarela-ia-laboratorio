# Laboratorio del TFM: pasarela de peticiones de IA con MindRouter

Código, configuración y resultados del laboratorio del Trabajo Final de Máster *Diseño e implementación de una capa de gestión de peticiones de IA sobre infraestructura GPU local en el Hospital del Mar* (Máster en Bioinformática y Bioestadística, UOC-UB).

El laboratorio despliega la pasarela de código abierto [MindRouter](https://github.com/ui-insight/MindRouter) (versión 2.9.91, commit `13c310e`) con un backend Ollama en una máquina virtual sin GPU y prueba, con consumidores simulados, la traducción de protocolos, el control de acceso, las cuotas de tokens, el reparto entre usuarios, la contabilización y la caída del backend. La memoria del TFM explica el diseño de las pruebas (apartado 4.7) y sus resultados (capítulo 5).

> Los resultados proceden de un entorno de laboratorio sin GPU y **no representan el rendimiento de la infraestructura del hospital**. Ninguna prueba usa datos de pacientes: todas las peticiones son textos sintéticos.

## Alcance y confidencialidad

El TFM se plantea para el escenario del Hospital del Mar, pero **este repositorio solo contiene un laboratorio local**, montado en una máquina virtual en un equipo personal. Como el repositorio es público, de forma deliberada:

- No incluye información de la infraestructura del hospital (servidores, direcciones, configuración de red, sistemas de identidad ni aplicaciones), ni datos de pacientes o de personal.
- Los datos del hospital que utiliza la memoria son supuestos del escenario y se tratan solo en ella, de forma general.
- Las pruebas usan textos sintéticos y usuarios ficticios creados para el laboratorio (`lab_estudiante`, `lab_staff`, `lab_faculty`, `lab_cuota`, `lab_cuota2`).
- Ninguna cifra de este repositorio describe la infraestructura del hospital ni su rendimiento.

## Estructura

| Ruta | Contenido |
|---|---|
| `despliegue/docker-compose.override.yml` | Adaptaciones del laboratorio al despliegue de MindRouter (DNS y puerto de MariaDB), sin modificar su código |
| `despliegue/experimento/` | Parche del planificador (`08_parche_planificador.diff`) y archivo de despliegue usados **solo** en el diagnóstico del reparto |
| `pruebas/` | Guiones numerados (ver la tabla siguiente) |
| `resultados/2026-11-10/`, `2026-11-11/`, `2026-11-26/` | Salidas y datos en bruto (CSV y JSON) de cada día de pruebas |
| `capturas/` | Capturas del panel de administración |

| Guion | Prueba | Resultados |
|---|---|---|
| `01_pruebas_protocolos.sh` | Dialectos de API (OpenAI, Anthropic y Ollama), petición sin clave y modelo inexistente | `2026-11-10/01_*` |
| `02_capturas_panel.py` | Capturas del panel con un navegador automatizado (Playwright) | `capturas/` |
| `03_crear_usuarios_prueba.sh` | Usuarios de prueba en los grupos Students, Staff y Faculty | `2026-11-10/03_*` |
| `04_prueba_reparto_wdrr.py` | Control de acceso (API de administración) y primera prueba de reparto por ráfagas | `2026-11-10/04_*` |
| `05_prueba_reparto_carga_sostenida.py` | Reparto con carga sostenida: cinco clientes por usuario durante 180 s | `2026-11-10/05_*`, `2026-11-11/05_*` |
| `06_lanzar_repeticiones.sh` | Tres repeticiones de la prueba 05, una variante con dos clientes y la prueba 07 | `2026-11-11/` |
| `07_prueba_caida_backend.py` | Parada y arranque del backend durante una carga ligera | `2026-11-11/07_*` |
| `08_parche_planificador.diff` (en `despliegue/experimento/`) | Dos parámetros añadidos al planificador para el diagnóstico | — |
| `09_prueba_cuotas.py` | Cuotas de tokens: presupuesto de 400 tokens, rechazo y ampliación | `2026-11-26/09_cuotas_*` |
| `10_lanzar_experimentos.sh` | Diagnóstico del reparto (original, sin bonificación por espera y sin reajuste de déficits), consumo de recursos con `docker stats` y contabilización final | `2026-11-26/09_*`, `11_*`, `12_*` |

La contabilización por usuario del 10 de noviembre está en `resultados/2026-11-10/06_contabilizacion_y_metricas.txt`.

## Requisitos

- Una máquina Linux (en el TFM, Ubuntu 25.10 aarch64 en VirtualBox, con 4 núcleos y 8 GB de RAM).
- Docker y Docker Compose.
- Python 3 (solo biblioteca estándar; `02_capturas_panel.py` necesita Playwright).

## Cómo reproducir las pruebas

1. Clonar MindRouter en la versión usada y añadir el archivo de configuración del laboratorio:
   ```bash
   git clone https://github.com/ui-insight/MindRouter.git /mnt/tfm-lab/mindrouter
   cd /mnt/tfm-lab/mindrouter && git checkout 13c310e
   cp <este repositorio>/despliegue/docker-compose.override.yml .
   ```
2. Seguir la guía de inicio de MindRouter (archivo `.env`, `docker compose up -d`, migraciones y administrador inicial). Guardar la clave de API del administrador en `/mnt/tfm-lab/admin.key`.
3. Arrancar Ollama en un contenedor llamado `tfm-ollama`, descargar `llama3.2:1b` y registrarlo como backend desde la API de administración.
4. Copiar los guiones de `pruebas/` a `/mnt/tfm-lab/` y ejecutarlos por orden. El guion 03 crea los usuarios y guarda sus claves en `/mnt/tfm-lab/claves/`, que los demás guiones leen.

Los guiones escriben sus resultados en la ruta que se les indica como argumento (ver la cabecera de cada uno). La prueba de cuotas se ejecutó dos veces el 26 de noviembre: la primera (`09_cuotas_intento1_salida.txt`) enviaba las peticiones demasiado seguidas para observar el rechazo; la segunda, con el nombre `lab_cuota2` como argumento, es la que se analiza en la memoria.

## Seguridad y datos

- El repositorio **no contiene claves, contraseñas ni información del hospital**. Los guiones leen las claves de archivos que solo existen dentro de la máquina virtual, y las salidas las sustituyen por `<CLAVE_DE_API>`. Las capturas muestran solo el prefijo de las claves del laboratorio, que no dan acceso a nada fuera de esa máquina.
- La máquina virtual solo es accesible desde el propio equipo, por SSH con clave; ningún servicio se expone a otra red.

## Licencia

El código propio de este repositorio se publica con licencia [Apache-2.0](LICENSE), la misma que MindRouter. El archivo `despliegue/experimento/08_parche_planificador.diff` contiene fragmentos del código de MindRouter (Apache-2.0, sus autores), modificados solo para el diagnóstico descrito en la memoria. Los guiones se formatearon con `black` y cumplen PEP 8 con líneas de hasta 100 caracteres; las docstrings se añadieron después de ejecutar las pruebas, sin cambiar su comportamiento.

#!/bin/bash
# Laboratorio TFM (2026-11-11): tres repeticiones del reparto con carga sostenida, una variante y la prueba de caída del backend.
cd /mnt/tfm-lab && mkdir -p r1111
for i in 1 2 3; do python3 05_prueba_reparto_carga_sostenida.py 180 5 r1111/05_rep${i}.csv > r1111/05_rep${i}_salida.txt 2>&1; sleep 45; done
python3 05_prueba_reparto_carga_sostenida.py 180 2 r1111/05_var2clientes.csv > r1111/05_var2clientes_salida.txt 2>&1; sleep 45
python3 07_prueba_caida_backend.py r1111/07_resultados.csv > r1111/07_salida.txt 2>&1
echo FIN > r1111/FIN

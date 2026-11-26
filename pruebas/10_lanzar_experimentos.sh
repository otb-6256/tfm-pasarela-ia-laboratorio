#!/bin/bash
# Laboratorio TFM (2026-11-26): diagnóstico del reparto, cuotas, consumo de recursos y contabilización final.
# Tres ejecuciones de la prueba de reparto (05) tras reiniciar la pasarela, para partir del mismo estado:
#   control (código original), sin bonificación por espera y sin reajuste de déficits.
set -u
L=/mnt/tfm-lab; R=$L/r1126; M=$L/mindrouter; mkdir -p $R
cd $M
BASE="-f docker-compose.yml -f docker-compose.override.yml"
EXP="$BASE -f $L/experimento/docker-compose.experimento.yml"
# Consumo de CPU y memoria de los contenedores cada 5 s durante todo el experimento
( while [ ! -f $R/FIN ]; do docker stats --no-stream --format "$(date +%s),{{.Name}},{{.CPUPerc}},{{.MemUsage}}" >> $R/11_docker_stats.csv; sleep 5; done ) &
espera_sana() { for i in $(seq 1 60); do curl -sf http://127.0.0.1:8000/healthz >/dev/null && return; sleep 2; done; }
ejecuta() {  # $1 nombre, $2 ficheros compose, $3 factor, $4 reajuste
  echo "$(date +%s) inicio $1" >> $R/marcas.txt
  TFM_FACTOR_BONIFICACION_ESPERA=$3 TFM_REAJUSTE_DEFICITS=$4 docker compose $2 up -d --force-recreate app >> $R/compose.log 2>&1
  espera_sana; sleep 20
  docker exec mindrouter-app-1 printenv | grep TFM_ >> $R/09_$1_entorno.txt 2>/dev/null || echo "sin variables TFM (código original)" > $R/09_$1_entorno.txt
  cd $L && python3 05_prueba_reparto_carga_sostenida.py 180 5 $R/09_$1.csv > $R/09_$1_salida.txt 2>&1; cd $M
  echo "$(date +%s) fin $1" >> $R/marcas.txt; sleep 30
}
ejecuta control "$BASE" 0.1 1
ejecuta sin_bonificacion "$EXP" 0 1
ejecuta sin_reajuste "$EXP" 0.1 0
# Vuelta a la configuración original
docker compose $BASE up -d --force-recreate app >> $R/compose.log 2>&1; espera_sana; sleep 10
cd $L && python3 experimento/09_prueba_cuotas.py > $R/09_cuotas_salida.txt 2>&1
# Contabilización final por usuario (todas las pruebas)
docker exec mindrouter-mariadb-1 sh -c 'mariadb -P3316 -h127.0.0.1 -umindrouter -p$MYSQL_PASSWORD mindrouter -t -e "
SELECT u.username AS usuario, g.name AS grupo, COUNT(*) AS peticiones,
       SUM(r.status=\"completed\") AS completadas, SUM(r.status<>\"completed\") AS no_completadas,
       SUM(COALESCE(r.prompt_tokens,0)) AS tokens_entrada, SUM(COALESCE(r.completion_tokens,0)) AS tokens_salida,
       SUM(COALESCE(r.total_tokens,0)) AS tokens_totales, MIN(r.created_at) AS primera, MAX(r.created_at) AS ultima
FROM requests r JOIN users u ON u.id=r.user_id JOIN groups g ON g.id=u.group_id
GROUP BY u.username, g.name ORDER BY u.id;
SELECT DATE(r.created_at) AS dia, r.status AS estado, COUNT(*) AS peticiones, SUM(COALESCE(r.total_tokens,0)) AS tokens
FROM requests r GROUP BY DATE(r.created_at), r.status ORDER BY dia, estado;"' > $R/12_contabilizacion_final.txt 2>&1
touch $R/FIN

#!/bin/bash
# Laboratorio TFM - prueba de los tres dialectos de API a través de MindRouter.
# Se ejecuta dentro de la VM. La clave de API se lee de un archivo y no se imprime.
K=$(cat /mnt/tfm-lab/admin.key); B=http://127.0.0.1:8000; M=llama3.2:1b
run() { # titulo, luego argumentos de curl
  echo; echo "### $1"; shift
  echo "\$ curl $(printf '%s ' "$@" | sed "s/$K/<CLAVE_DE_API>/g")"
  curl -s -m 180 -w '\n[HTTP %{http_code} | %{time_total} s]\n' "$@"
}
echo "Fecha: $(date -Is)"; echo "Host: $(hostname) | $(uname -m) | $(nproc) CPU | $(free -h | awk '/Mem/{print $2}') RAM"
echo "MindRouter: commit $(git -C /mnt/tfm-lab/mindrouter rev-parse HEAD)"
echo "Ollama: $(curl -s http://127.0.0.1:11434/api/version)"
run "1. Salud del gateway" $B/healthz
run "2. Petición sin clave (debe rechazarse)" -X POST $B/v1/chat/completions -H "Content-Type: application/json" -d "{\"model\":\"$M\",\"messages\":[{\"role\":\"user\",\"content\":\"Hola\"}]}"
run "3. Modelos visibles (dialecto OpenAI)" $B/v1/models -H "Authorization: Bearer $K"
run "4. Chat, dialecto OpenAI" -X POST $B/v1/chat/completions -H "Authorization: Bearer $K" -H "Content-Type: application/json" -d "{\"model\":\"$M\",\"messages\":[{\"role\":\"user\",\"content\":\"Responde solo con la palabra: correcto\"}],\"stream\":false,\"max_tokens\":20}"
run "5. Chat, dialecto Anthropic" -X POST $B/anthropic/v1/messages -H "Authorization: Bearer $K" -H "Content-Type: application/json" -d "{\"model\":\"$M\",\"max_tokens\":20,\"messages\":[{\"role\":\"user\",\"content\":\"Responde solo con la palabra: correcto\"}]}"
run "6. Chat, dialecto Ollama" -X POST $B/api/chat -H "Authorization: Bearer $K" -H "Content-Type: application/json" -d "{\"model\":\"$M\",\"messages\":[{\"role\":\"user\",\"content\":\"Responde solo con la palabra: correcto\"}],\"stream\":false}"
run "7. Generate, dialecto Ollama" -X POST $B/api/generate -H "Authorization: Bearer $K" -H "Content-Type: application/json" -d "{\"model\":\"$M\",\"prompt\":\"Responde solo con la palabra: correcto\",\"stream\":false}"
run "8. Modelo inexistente (debe dar 404)" -X POST $B/v1/chat/completions -H "Authorization: Bearer $K" -H "Content-Type: application/json" -d "{\"model\":\"no-existe\",\"messages\":[{\"role\":\"user\",\"content\":\"Hola\"}]}"

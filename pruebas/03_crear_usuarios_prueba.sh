#!/bin/bash
# Laboratorio TFM - crea tres usuarios de prueba (uno por grupo) y una clave de API para cada uno.
# Las contraseñas y las claves se guardan solo dentro de la VM (/mnt/tfm-lab/claves) y no se imprimen.
K=$(cat /mnt/tfm-lab/admin.key); B=http://127.0.0.1:8000; H="Authorization: Bearer $K"
mkdir -p /mnt/tfm-lab/claves; chmod 700 /mnt/tfm-lab/claves; umask 077
gid() { curl -s $B/api/admin/groups -H "$H" | python3 -c "import sys,json;print([g['id'] for g in json.load(sys.stdin)['groups'] if g['name']=='$1'][0])"; }
for par in lab_estudiante:students lab_staff:staff lab_faculty:faculty; do
  u=${par%%:*}; g=${par##*:}; G=$(gid $g)
  [ -f /mnt/tfm-lab/claves/$u.key ] && { echo "$u ya existe"; continue; }
  P=$(openssl rand -hex 10); echo "$P" > /mnt/tfm-lab/claves/$u.password
  R=$(curl -s -X POST $B/api/admin/users -H "$H" -H "Content-Type: application/json" -d "{\"username\":\"$u\",\"email\":\"$u@lab.test\",\"password\":\"$P\",\"group_id\":$G,\"full_name\":\"Usuario de prueba ($g)\",\"intended_use\":\"Laboratorio TFM\"}")
  echo "usuario: $(echo "$R" | python3 -c "import sys,json;d=json.load(sys.stdin);print({k:d.get(k) for k in ('id','username','group_name','is_active')} if 'id' in d else d)")"
  ID=$(echo "$R" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
  curl -s -X POST $B/api/admin/users/$ID/api-keys -H "$H" -H "Content-Type: application/json" -d '{"name":"clave-laboratorio"}' | python3 -c "import sys,json;d=json.load(sys.stdin);open('/mnt/tfm-lab/claves/$u.key','w').write(d['full_key']);print('clave creada:',d['key_prefix'][:8]+'…', d['name'])"
done
echo; echo "Grupos y pesos:"; curl -s $B/api/admin/groups -H "$H" | python3 -c "import sys,json;[print(' ',g['name'],'| peso',g['scheduler_weight'],'| presupuesto de tokens',g['token_budget'],'| rpm',g['rpm_limit'],'| usuarios',g['user_count']) for g in json.load(sys.stdin)['groups']]"

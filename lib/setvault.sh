#!/bin/sh
# setvault.sh <key> <value> — положить значение в vault
set -e
KEY="$1"
VAL="$2"
python3 - "$VAL" > /tmp/vault_body.json <<'PY'
import json, sys
print(json.dumps({"value": sys.argv[1]}))
PY
docker run --rm -i --network vm_vm_box_net curlimages/curl:latest -s -X POST \
  -H 'internal-auth: on' -H 'service: ispsystem' -H 'Content-Type: application/json' \
  --data-binary @- "http://vault:1500/vault/v4/value/$KEY" < /tmp/vault_body.json
echo

#!/bin/sh
set -e
LIC=$(cat /opt/ispsystem/license/license)
SIG=$(cat /opt/ispsystem/license/sign_hash)
python3 - "$LIC" <<'PY' > /tmp/lic_body.json
import json, sys
print(json.dumps({"value": sys.argv[1]}))
PY
python3 - "$SIG" <<'PY' > /tmp/sig_body.json
import json, sys
print(json.dumps({"value": sys.argv[1]}))
PY

run() {
  docker run --rm -i --network vm_vm_box_net curlimages/curl:latest -s -X POST \
    -H 'internal-auth: on' -H 'service: ispsystem' -H 'Content-Type: application/json' \
    --data-binary @- "$2" -w ' <- %{http_code}\n' < "$1"
}

run /tmp/lic_body.json http://vault:1500/vault/v4/value/license
run /tmp/sig_body.json http://vault:1500/vault/v4/value/sign_hash

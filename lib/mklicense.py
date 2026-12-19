#!/usr/bin/env python3
"""
Р“РµРЅРµСЂР°С‚РѕСЂ Р»РѕРєР°Р»СЊРЅРѕР№ В«РІРµС‡РЅРѕР№В» Р»РёС†РµРЅР·РёРё VMmanager 6.

РџРёС€РµС‚ РґРІР° С„Р°Р№Р»Р° РІ РєР°С‚Р°Р»РѕРі Р»РёС†РµРЅР·РёРё:

    license    вЂ” {"content": "<base64(JSON)>"}
    sign_hash  вЂ” СЃР»СѓС‡Р°Р№РЅС‹Р№ Р±Р»РѕР± (РїРѕРґРїРёСЃСЊ РЅРµ РїСЂРѕРІРµСЂСЏРµС‚СЃСЏ РїРѕСЃР»Рµ РїР°С‚С‡Р°)

Р—РЅР°С‡РµРЅРёСЏ Р»РёРјРёС‚РѕРІ СЃРѕРІРїР°РґР°СЋС‚ СЃ С‚РµРјРё, С‡С‚Рѕ РѕС‚РґР°С‘С‚ РїСЂРѕРїР°С‚С‡РµРЅРЅС‹Р№ Р±РёРЅР°СЂСЊ.
"""

import argparse
import base64
import json
import os
import secrets
import time

BIG = 1_048_576
FOREVER = 4102444800          # 2100-01-01T00:00:00Z


def build():
    now = int(time.time())
    inner = {
        "license_id": "VMM6-UNLIMITED",
        "start_time": now - 86400,
        "expire_time": FOREVER,
        "expire": FOREVER,
        "limits": {
            "node": BIG,
            "host": BIG,
            "container_lxd": BIG,
            "cpu_core": BIG,
        },
        "type": "infrastructure",
        "dist_type": "ispsystem",
        "update_period": "annually",
        "region": "ru",
        "max_version": "999.0.0",
        "packets": [],
        "ssh": {},
        "email_server": "",
        "email_name": "",
        "email_password": "",
        "port": 25,
    }
    payload = json.dumps(inner, separators=(",", ":")).encode()
    return json.dumps({"content": base64.b64encode(payload).decode()}).encode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/opt/ispsystem/license")
    ap.add_argument("--stdout", action="store_true")
    a = ap.parse_args()

    blob = build()
    if a.stdout:
        print(blob.decode())
        return

    os.makedirs(a.dir, exist_ok=True)
    with open(os.path.join(a.dir, "license"), "wb") as f:
        f.write(blob)
    with open(os.path.join(a.dir, "sign_hash"), "wb") as f:
        f.write(base64.b64encode(secrets.token_bytes(256)))
    os.chmod(os.path.join(a.dir, "license"), 0o644)
    print("license written to %s/license" % a.dir)


if __name__ == "__main__":
    main()

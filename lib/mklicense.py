#!/usr/bin/env python3
"""
Генератор локальной «вечной» лицензии VMmanager 6.

Пишет в каталог лицензии файл лицензии:

    <uuid>-<unixtime>   — {"content": "<base64(JSON)>", "sign_hash": "<base64>"}

а также кладёт рядом sign_hash для совместимости.

Поля внутреннего JSON повторяют схему, которую разбирает сервис
license (File::FromContext): dist_type, limits, update_expiredate, fstek,
license_type, online, license_id, update_key, update_period, expire_time,
start_time, license_time, max_version.

После патча бинаря подпись не проверяется, поэтому sign_hash случайный.
"""

import argparse
import base64
import json
import os
import secrets
import time
import uuid

BIG = 1_048_576
FOREVER = 4102444800          # 2100-01-01T00:00:00Z


def build_inner():
    now = int(time.time())
    return {
        "license_id": "VMM6-UNLIMITED",
        "license_type": "infrastructure",
        "type": "infrastructure",
        "dist_type": "ispsystem",
        "start_time": now - 86400,
        "license_time": now - 86400,
        "expire_time": FOREVER,
        "expire": FOREVER,
        "update_expiredate": FOREVER,
        "update_period": "annually",
        "update_key": base64.b64encode(secrets.token_bytes(32)).decode(),
        "online": 1,
        "fstek": 0,
        "region": "ru",
        "max_version": "999.0.0",
        "limits": {
            "node": BIG,
            "host": BIG,
            "container_lxd": BIG,
            "cpu_core": BIG,
        },
        "packets": [],
        "ssh": {},
        "email_server": "",
        "email_name": "",
        "email_password": "",
        "port": 25,
    }


def build():
    inner = json.dumps(build_inner(), separators=(",", ":")).encode()
    return json.dumps({
        "content": base64.b64encode(inner).decode(),
        "sign_hash": base64.b64encode(secrets.token_bytes(256)).decode(),
    }).encode()


def write_to(dirname):
    os.makedirs(dirname, exist_ok=True)
    blob = build()
    name = "%s-%d" % (uuid.uuid4(), int(time.time()))
    path = os.path.join(dirname, name)
    with open(path, "wb") as f:
        f.write(blob)
    os.chmod(path, 0o644)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/opt/ispsystem/license/tmp")
    ap.add_argument("--stdout", action="store_true")
    a = ap.parse_args()

    if a.stdout:
        print(build().decode())
        return
    print("license written to %s" % write_to(a.dir))


if __name__ == "__main__":
    main()

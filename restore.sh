#!/usr/bin/env bash
# Откат патча: возвращает оригинальный бинарь, убирает локальную лицензию,
# поднимает сервис лицензий.
set -Eeuo pipefail

cd "$(dirname "$0")"
# shellcheck source=lib/platform.sh
. lib/platform.sh

need_root

cid="$(require_platform)"
compose="$(compose_file "$cid")"
mount="$(host_path "$cid" /opt/ispsystem/vm)"

if [ -n "$mount" ] && [ "${mount##* }" = "bind" ] && [ -f "${mount% *}/bin/vm.vmm6-unlimited.orig" ]; then
    python3 lib/patch.py --bin "${mount% *}/bin/vm" --restore
else
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT
    docker cp "$cid:/opt/ispsystem/vm/bin/vm" "$work/vm"
    docker cp "$cid:/opt/ispsystem/vm/bin/vm.vmm6-unlimited.orig" "$work/vm.vmm6-unlimited.orig" 2>/dev/null \
        || die "бэкап бинаря не найден — откат невозможен"
    python3 lib/patch.py --bin "$work/vm" --restore
    docker cp "$work/vm" "$cid:/opt/ispsystem/vm/bin/vm"
fi

lic_mount="$(host_path "$cid" /opt/ispsystem/license)"
if [ -n "$lic_mount" ] && [ "${lic_mount##* }" = "bind" ]; then
    rm -f "${lic_mount% *}/license" "${lic_mount% *}/sign_hash"
else
    docker exec "$cid" rm -f /opt/ispsystem/license/license /opt/ispsystem/license/sign_hash || true
fi

info "поднимаю сервис лицензий"
if [ -n "$compose" ] && [ -f "$compose" ]; then
    docker compose -f "$compose" start license >/dev/null 2>&1 || true
    docker compose -f "$compose" restart back >/dev/null 2>&1 || docker restart "$cid" >/dev/null
else
    docker restart "$cid" >/dev/null
fi

info "откат выполнен"

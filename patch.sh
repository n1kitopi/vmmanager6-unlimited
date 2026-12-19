#!/usr/bin/env bash
# Патч уже установленной платформы: бинарь + локальная лицензия + перезапуск.
set -Eeuo pipefail

cd "$(dirname "$0")"
# shellcheck source=lib/platform.sh
. lib/platform.sh

need_root
command -v python3 >/dev/null || die "нужен python3"

cid="$(require_platform)"
compose="$(compose_file "$cid")"
mount="$(host_path "$cid" /opt/ispsystem/vm)"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -n "$mount" ] && [ "${mount##* }" = "bind" ] \
   && [ -f "${mount% *}/bin/vm" ]; then
    target="${mount% *}/bin/vm"
    info "патчу $target"
    python3 lib/patch.py --bin "$target" --apply
else
    info "бинарь внутри контейнера — копирую наружу"
    docker cp "$cid:/opt/ispsystem/vm/bin/vm" "$work/vm"
    python3 lib/patch.py --bin "$work/vm" --apply
    docker cp "$work/vm" "$cid:/opt/ispsystem/vm/bin/vm"
fi

lic_mount="$(host_path "$cid" /opt/ispsystem/license)"
if [ -n "$lic_mount" ] && [ "${lic_mount##* }" = "bind" ]; then
    info "пишу лицензию в ${lic_mount% *}"
    python3 lib/mklicense.py --dir "${lic_mount% *}"
else
    info "пишу лицензию внутрь контейнера"
    python3 lib/mklicense.py --dir "$work/license"
    docker exec "$cid" mkdir -p /opt/ispsystem/license
    docker cp "$work/license/license" "$cid:/opt/ispsystem/license/license"
    docker cp "$work/license/sign_hash" "$cid:/opt/ispsystem/license/sign_hash"
fi

lic="$(license_container || true)"
if [ -n "$lic" ]; then
    info "останавливаю сервис лицензий, чтобы не перезаписал файл"
    docker stop "$lic" >/dev/null
fi

info "перезапускаю платформу"
if [ -n "$compose" ] && [ -f "$compose" ]; then
    docker compose -f "$compose" restart back >/dev/null 2>&1 || docker restart "$cid" >/dev/null
else
    docker restart "$cid" >/dev/null
fi

sleep 5
if [ -z "$(docker ps -q --filter "id=$cid")" ]; then
    info "back не поднялся без сервиса лицензий — возвращаю его и перезапускаю снова"
    [ -n "$lic" ] && docker start "$lic" >/dev/null
    sleep 3
    if [ -n "$compose" ] && [ -f "$compose" ]; then
        docker compose -f "$compose" restart back >/dev/null 2>&1 || docker restart "$cid" >/dev/null
    else
        docker restart "$cid" >/dev/null
    fi
fi

info "жду подъёма API"
for _ in $(seq 1 60); do
    if docker exec "$cid" sh -c 'command -v vm >/dev/null && vm license' >"$work/lic" 2>&1; then
        break
    fi
    sleep 2
done

echo
if grep -qiE 'license|cpu|expire' "$work/lic" 2>/dev/null; then
    echo "----- vm license -----"
    cat "$work/lic"
    echo "----------------------"
fi

echo
info "готово. Проверьте «Обзор системы» в панели: лимиты ~1048576, срок до 2100 г."

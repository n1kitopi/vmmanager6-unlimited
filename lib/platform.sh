#!/usr/bin/env bash
# Общие функции поиска контейнеров/путей платформы VMmanager 6.

die() { echo "[-] $*" >&2; exit 1; }
info() { echo "[*] $*"; }

need_root() {
    [ "$(id -u)" = "0" ] || die "запускать нужно от root"
}

service_of() {
    docker inspect -f '{{ index .Config.Labels "com.docker.compose.service" }}' "$1" 2>/dev/null
}

compose_file() {
    docker inspect -f '{{ index .Config.Labels "com.docker.compose.project.config_files" }}' "$1" 2>/dev/null
}

container_by_service() {
    local want="$1" id svc
    for id in $(docker ps -q 2>/dev/null); do
        svc="$(service_of "$id")"
        if [ "$svc" = "$want" ]; then
            echo "$id"
            return 0
        fi
    done
    return 1
}

back_container() {
    local id svc
    # актуальная раскладка: сервис vm_back (бинар vm), реже back/back_v4
    for svc in vm_back back; do
        id="$(container_by_service "$svc" || true)"
        [ -n "$id" ] && { echo "$id"; return 0; }
    done
    id="$(container_by_service back_v4 || true)"
    if [ -z "$id" ]; then
        for id in $(docker ps -q 2>/dev/null); do
            svc="$(service_of "$id")"
            case "$svc" in
                *back*|*vm*) echo "$id"; return 0 ;;
            esac
        done
    fi
    [ -n "$id" ] && echo "$id"
}

license_container() {
    container_by_service license || true
}

# host_path <container> <destination> -> печатает "<source> <type>"
host_path() {
    local cid="$1" dest="$2"
    docker inspect -f '{{range .Mounts}}{{.Destination}}|{{.Source}}|{{.Type}}{{"\n"}}{{end}}' "$cid" 2>/dev/null \
        | awk -F'|' -v d="$dest" '$1==d {print $2" "$3; exit}'
}

require_platform() {
    command -v docker >/dev/null || die "docker не найден — платформа не установлена"
    local cid
    cid="$(back_container)"
    [ -n "$cid" ] || die "контейнер платформы (back) не найден"
    echo "$cid"
}

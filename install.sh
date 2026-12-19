#!/usr/bin/env bash
# Полная установка VMmanager 6 с локальной безлимитной лицензией.
set -Eeuo pipefail

cd "$(dirname "$0")"
# shellcheck source=lib/platform.sh
. lib/platform.sh

need_root
[ "$(uname -m)" = "x86_64" ] || die "нужен x86_64"
command -v curl >/dev/null || die "нужен curl"

. /etc/os-release
die_os() { die "ОС не поддерживается: $PRETTY_NAME"; }
case "${ID:-}" in
    almalinux|rhel|centos|rocky) : ;;
    debian|ubuntu|astra) : ;;
    *) die_os ;;
esac

if [ ! -d /opt/ispsystem/vm ]; then
    info "устанавливаю официальный VMmanager 6 (stable)"
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT
    curl -fsSL https://download.ispsystem.com/6/installer/vm/vm -o "$work/vm"
    chmod +x "$work/vm"
    ( cd "$work" && ./vm install --stage=stable -f ) || die "установщик завершился с ошибкой"
    info "установка завершена"
else
    info "платформа уже установлена, пропускаю установку"
fi

info "включаю безлимитную локальную лицензию"
./patch.sh

ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
[ -n "$ip" ] || ip="<ip-сервера>"
cat <<EOF

================================================================
Готово. Панель доступна по адресу https://$ip/

Если первый пользователь ещё не создан, ссылку на регистрацию
можно получить так:

    vm install

(или повторите её из вывода установщика)

Лицензия: локальная, без лимита ядер и без срока действия.
После обновления панели запустите ./patch.sh заново.
================================================================

EOF

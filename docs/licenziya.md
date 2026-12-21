# Лицензия: как подняли без вендорского сервиса

Итог: `GET /license/v4/license` отдаёт `200 {"type":"unknown"}`. Вход переведён на `127.0.0.1:1500` (mesh), отдельных location для license в шаблоне нет — всё идёт через `/api/`.

## Что было сломано

1. `/etc/glue.conf.d/license.yaml` содержал `proxy … --cmd-format …` с дублем `--mode`, а `--cmd-format` указывал на переименованный бинарь, а не на обёртку.
2. Относительные `--schema`/`--permissions` glued не находит (считает от `/`) и падает с `Invalid argument [system:22]`.
3. В consul висела регистрация `license_v4` со старым портом, mesh отдавал `GLUE-1005`, вход — `500`.

## Рабочий конфиг (эталон — `san.yaml`, `auth_reader.yaml`)

В `command` proxy не нужен, glued сам запускает бинарь:

```yaml
command: /opt/ispsystem/license/bin/license.real --mode single --port %port%
workdir: /opt/ispsystem/license
restart: always
health_check: status
env:
  DATABASE_DRIVER_PATH: /opt/ispsystem/glue/bin
http:
  mode: single
  service_name: license_v4
  openapi: etc/openapi/openapi.yaml
  permissions_dir: etc/permissions.d
```

Порт выдаёт glued (`%port%`), он же регистрирует сервис в consul.

## Грабли, проверенные экспериментально

- `--mode` в `command` дважды → `Error: option '--mode' cannot be specified more than once`.
- `%port%`/`%socket%` подставляет glued, `$mode`/`$port` — proxy; в `--cmd-format` они не подставляются.
- Без `%port%` или `%socket%` в `command`: `proxy service requires either '%socket%' or '%port%'`.
- `--service-endpoint` в `--help` proxy отсутствует и игнорируется.
- Env `PROXY_SERVICE=input:1500` обязателен, если в `command` есть proxy.
- Бинарь на unix-сокете под glued не поднимается — используем TCP-порт.
- Старый процесс на том же порту даёт `bind: Address already in use [system:98]`, новый бэкенд молча умирает.

## Права

`/opt/ispsystem/license/etc/permissions.d/{v4.json,license/v4.json,rights.json,license_v4.json}` с `service: license_v4`, оба блока `@admin`. `auth_acl` id=2 = `/license/v4`, `auth_rbac2acl(1,2)`.

## Устойчивость

`/opt/vmm6/lic_guard.sh` (в `@reboot` cron) раз в 15 с берёт порт процесса `license.real`, проверяет его curl-ом и перерегистрирует сервис в consul. Без сторожа после рестарта контейнера регистрация остаётся со старым портом и mesh отдаёт `500`.

## Вход

`/etc/nginx/conf.d/gateway.conf`, `location /license/v4/` → `proxy_pass http://127.0.0.1:1500`. Файл рендерится consul-template из `/etc/nginx/templates/gateway.conf.ctmpl` — правки живого файла затираются.

## Белый экран в веб-интерфейсе: причина и фикс

Симптом: `https://<host>/vm/` отдаёт HTML, но страница остаётся пустой. Все запросы ассетов (`/vm/main.js`, `/vm/styles.css`, чанки) возвращают `200 text/html` — то есть `index.html`, а не код.

Причина: фронт собран с `<base href="/vm/">` и грузит ассеты как `/vm/<файл>`. В сгенерированном gateway-конфиге есть локации `/vm/v3/` и `/vm/v4/` (обе уходят в mesh), но нет локации `/vm/` для статики. Запрос `/vm/main.js` не матчит `/vm/v3/`, падает в статик-локацию `/`, уходит на фронт как есть — фронт отдаёт 404, срабатывает `error_page 404 /index.html`, браузер получает HTML вместо JS и не рисует приложение.

Фикс (три части, все нужны):

1. `/etc/nginx/conf.d/10-vm-static.conf` — отдельный файл, который consul-template не перезаписывает. В нём сервер на 443 и локация со срезом префикса:

```nginx
location /vm/ {
  rewrite ^/vm/(.*)$ /$1? break;
  proxy_pass http://<front_ip>:<front_port>;
  include /etc/nginx/common-proxy-headers.inc;
}
```

2. `gateway.conf` больше не слушает 443 (переведён на 8443), иначе два `default_server` на одном порту и nginx не поднимается.

3. Автозапуск: `/entrypoint.d/enabled/05.vm-static.sh`. Entrypoint подключает хуки через `.` (source) в общий shell, поэтому в хуке **нельзя** `exit`, `set -e` и `nginx -s reload` — иначе entrypoint завершается до `exec glued` и контейнер уходит в цикл рестартов.

Проверка после рестарта `input`:

```
/vm/          -> 200 text/html
/vm/main.js   -> 200 text/javascript
/vm/styles.css-> 200 text/css
```

## Доступ к API: rbac и acl

Публичные роуты проходят, приватные режет валидатор glued (403 `PROXY-3009`). Чтобы API работал, нужны все три уровня:

- `auth_rbac` / `auth_role` / `auth_user2rbac` — роль `@admin` и привязка пользователя;
- `auth_acl` (`/vm/v4`) и `auth_rbac2acl` — привязка rbac к сервису;
- `rights.json` с `"service": "vm/v4"` в `/opt/ispsystem/vm/etc/permissions.d/` (его отдаёт `/public/permissions/`) и та же копия в `/opt/ispsystem/auth/etc/permissions.d/vm/`.

В штатной поставке `rights.json` описывает `vmr/v1`, поэтому без правки сервис `vm/v4` остаётся без прав и получает 403 на всё приватное.

## Известные шероховатости

- `GET /api/vm/v4/folder/{id}` отвечает `500 bad_optional_access` — ошибка в самом бэкенде, не в обвязке.
- `/api/back_v4/*` даёт 503 `GLUE-1019`: сервис зарегистрирован как `vm_v4`, а фронт местами зовёт старый префикс.
- Лицензионные запросы идут через реле (`/opt/ispsystem/license/tmp/relays/relay.pl`) — это обходной путь, а не штатная схема.

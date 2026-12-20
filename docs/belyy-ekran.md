## Белый экран в веб-интерфейсе: причина и фикс

Симптом: `https://<host>/vm/` отдаёт HTML, но страница остаётся пустой или мигает перезагрузкой. Запросы ассетов (`/vm/main.js`, `/vm/styles.css`, чанки) возвращают `200 text/html` — то есть `index.html`, а не код.

Причина: фронт собран с `<base href="/vm/">` и грузит ассеты как `/vm/<файл>`. В сгенерированном gateway-конфиге есть локации `/vm/v3/` и `/vm/v4/` (обе уходят в mesh), но нет локации `/vm/` для статики. Запрос `/vm/main.js` не матчит `/vm/v3/`, уходит на фронт как есть — фронт отдаёт 404, срабатывает `error_page 404 /index.html`, браузер получает HTML вместо JS и не рисует приложение.

### Схема, которая работает

```
браузер -> 443 (gateway.conf, владеет ctmpl)
            -> 127.0.0.1:1402 (10-vm-static.conf)
                 /vm/*  -> срез префикса -> статика фронта
                 /*     -> gateway 127.0.0.1:1401 (mesh)
```

Три части, все обязательны:

1. `/etc/nginx/conf.d/10-vm-static.conf` — отдельный файл, который consul-template не перезаписывает. Слушает **только 127.0.0.1:1402** и содержит локацию со срезом префикса:

```nginx
server {
  listen 127.0.0.1:1402;
  location /vm/ {
    rewrite ^/vm/(.*)$ /$1? break;
    proxy_pass http://<front_ip>:<front_port>;
    include /etc/nginx/common-proxy-headers.inc;
  }
  location / { proxy_pass http://127.0.0.1:1401; ... }
}
```

2. В `gateway.conf` единственный `proxy_pass` на входе переключён с `127.0.0.1:1401` на `127.0.0.1:1402`. Сам gateway продолжает слушать 443.

3. `/entrypoint.d/enabled/05.vm-static.sh` возвращает файл и правку upstream, а `/entrypoint.d/enabled/files/guard.sh` раз в секунду проверяет `gateway.conf` и откатывает её, если ctmpl перерендерил upstream обратно на 1401. Сторож запускается из хука через `nohup`.

### Грабли, на которые легко наступить

- **Не отдавать 443 нашему файлу.** Если и `gateway.conf`, и `10-vm-static.conf` слушают `443 ssl default_server`, nginx падает с `a duplicate default server for 0.0.0.0:443`. `nginx -t` не проходит, `reload` молча не применяется, а мастер со временем остаётся без забинженных портов — сайт висит на старом конфиге и мигает. Разносить порты обязательно.
- **Entrypoint подключает хуки через `.` (source)** в общий shell. Поэтому в хуке нельзя `exit`, `set -e` и `nginx -s reload` — с ними entrypoint завершается до `exec glued` и контейнер уходит в цикл рестартов.
- **`docker cp` не ставит бит `+x`.** Хук без `+x` тоже ломает entrypoint.
- Правки `gateway.conf` вручную живут до ближайшего рендера ctmpl — без сторожа фикс откатывается через десятки секунд.

### Проверка

```
/vm/          -> 200 text/html
/vm/main.js   -> 200 text/javascript   (тело начинается с JS, не с <!doctype)
/vm/styles.css-> 200 text/css
nginx -t      -> successful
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

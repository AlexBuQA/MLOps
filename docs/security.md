# Безопасность

## Реализовано

- Non-root контейнеры, read-only root filesystem, dropped capabilities, no-new-privileges в Compose.
- Kubernetes restricted namespace labels, NetworkPolicy default deny, security groups и Calico.
- Доменная валидация, запрет неизвестных полей, batch limit, `X-API-Key` для prediction/reload.
- Nginx envsubst передает ключ только server-side; browser его не получает. CI использует отдельные environment secrets.
- Секреты исключены из Git; Kubernetes Secret создается отдельно, `secret.example.yaml` не применяется.
- Redis/candidate/backend/frontend используют restricted security contexts; registry/CD работают с imagePullSecrets.
- CI: pip-audit, Trivy filesystem/image через актуальный `trivy-action@v0.36.0`, immutable SHA-теги, отдельные environment approvals. Filesystem scan проверяет исходники на секреты; image scan использует `scanners: vuln`, чтобы не считать сигнатуры в стороннем байткоде внедренными секретами.
- Во всех Python runtime-образах `setuptools` обновлен до 84.2.1, а `wheel` — до 0.46.3: vendored `jaraco.context 6.1.0` и `wheel 0.46.3` закрывают `CVE-2026-23949` и `CVE-2026-24049`.
- Object Storage buckets приватные и versioned; remote state не содержит credentials в HCL.
- Frontend security headers, отсутствие browser persistence и внешних трекеров; шрифты хранятся локально.
- Пароль Grafana обязателен при включенном Terraform monitoring и должен содержать минимум 16 символов; небезопасный production default удален.

## Dependency audit на 2026-12-27

Backend requirements проходят `pip-audit` без известных уязвимостей. FastAPI обновлен до 0.168.3, Starlette — до 1.11.2, Uvicorn — до 0.58.0, PyTorch — до 2.13.0, NumPy закреплен на совместимой с Evidently/OpenCV версии 2.2.6.

Training requirements транзитивно устанавливают Pillow 13.0.0 через Matplotlib. Для `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`) уязвимы все версии до 13.0.0 включительно; на дату проверки официальный PyPI предлагает только 13.0.0, а исправленного релиза ещё нет. Несуществующая версия 13.1.0 не закрепляется. Добавлен отдельный временный exception в `pip-audit` и `.trivyignore` **только до 2027-01-31**. Проект не вызывает `PIL.ImageMath`, не обрабатывает пользовательские TIFF и не выполняет уязвимые операции целочисленного деления/остатка; Pillow остается только в training/batch-контуре, production backend image его не содержит. При появлении исправленного релиза необходимо обновить зависимость и удалить exception досрочно.

MLflow закреплен на версии 3.19.0 без optional extra `mcp`: FastMCP не устанавливается, поскольку проект использует только tracking/registry. Это устраняет связанные с FastMCP уязвимости без security exceptions.

Airflow обновлен до 2.11.1 на официальном slim-образе; Debian packages обновляются через `apt-get dist-upgrade` в неинтерактивном режиме. Для уже входящего в базовый образ `msodbcsql18` переменная `ACCEPT_EULA=Y` задается только на время системного обновления, чтобы pre-install script не прерывал сборку; новый ODBC-компонент в проект не добавляется. Неиспользуемый `/usr/bin/docker` удален. Для двух findings ядра, исправленных только в 3.3.x, действуют отдельные exceptions **только до 2027-01-31**: `CVE-2026-33264` затрагивает deserialization от DAG author, `CVE-2026-68968` — Backfill API. Разрешены только reviewed/trusted DAGs; standalone/API предназначен для isolated admin-only контура, публичный multi-user доступ и непроверенные DAG authors запрещены. Миграция на Airflow 3.3.x выполняется отдельно после совместимости resolver и runtime.

`requirements/airflow.txt` содержит только Airflow-specific security overrides: Mako 1.3.12, PyJWT 2.15.0, AnyIO 4.14.2, FTP provider 3.15.1, HTTP provider 6.0.0, dnspython 2.9.2, python-multipart 0.0.31, sqlparse 0.6.1, urllib3 2.8.0 и uv 0.13.4. `fsspec` и `s3fs` синхронно закреплены на 2026.6.0, поскольку S3FS требует совпадающий release FSSpec. Полное разрешение с Airflow 2.11.1, DVC/S3 и training requirements проверено; финальный `pip check` остается обязательным шагом сборки. Устаревшие системные копии setuptools/wheel и их dist-info явно удаляются из `/usr/local/lib/python3.11/site-packages`, включая vendored `jaraco.context 5.3.0` и `wheel 0.45.1`; пользовательское окружение `/home/airflow/.local` этим удалением не затрагивается. В него устанавливаются setuptools 84.2.1 и wheel 0.46.3 с исправленными vendored packages.

Во frontend runtime после закрепленного Nginx/Alpine base image выполняется `apk upgrade --no-cache`: исправленные Alpine-пакеты подтягиваются из репозитория release 3.24, после чего образ снова переключается на UID 101. Это закрывает findings базового слоя без добавления CVE-exceptions; обязательный image scan остается blocking и должен подтвердить фактический результат после каждой сборки.

Kubectl обновлен до 1.36.8, Terraform cluster target — до поддерживаемой Yandex Cloud версии 1.35 (допустимый version skew +1). До выхода сборки с Go 1.26.12+/x/net 0.64+ остаются четыре upstream findings: `CVE-2026-97044/97048/97049/97053`. Их exceptions действуют **только до 2027-01-31**. Kubectl обращается только к явно заданному trusted Kubernetes API endpoint из approved kubeconfig, не обрабатывает пользовательские URL или untrusted API responses; HTTPS proxy не используется. Любые другие findings остаются blocking.

DVC через `dvc-data` использует orjson 3.13.0, для которого зарегистрированы `PYSEC-2026-4403/4404/4405/4406`. На дату проверки в официальном PyPI исправленного релиза нет. Это не скрывается: четыре ID внесены в `.trivyignore` и в отдельный `pip-audit` exception **только до 2027-01-31**. DVC выполняется лишь в controlled batch/Airflow-контуре с approved artifacts и не exposed как сетевой API; production backend image не содержит DVC/orjson. До истечения exception необходимо установить fixed upstream release либо пересмотреть риск и отключить DVC remote processing. Все остальные findings остаются blocking.

## Перед реальным production

- Включить TLS и проверить политику сертификатов, SSO/OIDC и RBAC.
- Заменить локальный Redis на managed/HA-конфигурацию с авторизацией, PVC для stateful monitoring и резервное копирование.
- Настроить External Secrets/Vault, ротацию Object Storage keys и короткоживущие cloud credentials вместо долгоживущих kubeconfig.
- Выполнить DPIA, модельный риск-ревью, fairness/explainability, политику хранения логов и аудит доступа.
- Добавить rate limiting на уровне API gateway/WAF и централизованные notification channels Alertmanager.

Учебные пароли admin/admin и локальный Fernet key Airflow предназначены только для isolated demo и должны быть заменены.

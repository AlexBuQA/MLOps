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

Backend requirements проходят `pip-audit` без известных уязвимостей. FastAPI обновлен до 0.168.3, Starlette — до 1.11.2, Uvicorn — до совместимого с FastMCP 0.58.0, PyTorch — до 2.13.0, NumPy закреплен на совместимой с Evidently/OpenCV версии 2.2.6.

Training requirements транзитивно устанавливают Pillow 13.0.0 через Matplotlib. Для `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`) уязвимы все версии до 13.0.0 включительно; на дату проверки официальный PyPI предлагает только 13.0.0, а исправленного релиза ещё нет. Несуществующая версия 13.1.0 не закрепляется. Добавлен отдельный временный exception в `pip-audit` и `.trivyignore` **только до 2027-01-31**. Проект не вызывает `PIL.ImageMath`, не обрабатывает пользовательские TIFF и не выполняет уязвимые операции целочисленного деления/остатка; Pillow остается только в training/batch-контуре, production backend image его не содержит. При появлении исправленного релиза необходимо обновить зависимость и удалить exception досрочно.

MLflow 3.19.0 требует `fastmcp<3`; закреплена совместимая версия 2.14.6. Исправленные релизы FastMCP 3.2.0+ пока несовместимы с этим ограничением MLflow. Для `PYSEC-2026-2475` (`CVE-2025-64340`, Windows-only command injection в `fastmcp install claude-code/gemini-cli`) и `PYSEC-2026-2476` (`CVE-2026-27124`, OAuth Proxy callback) добавлены отдельные exceptions **только до 2027-01-31**. Контейнеры Linux не выполняют уязвимые Windows CLI install-команды; FastMCP OAuth Proxy и GitHubProvider в проекте не настраиваются, MLflow используется только для tracking/registry. При появлении совместимого MLflow/FastMCP стека необходимо обновить зависимости и удалить exceptions досрочно.

DVC через `dvc-data` использует orjson 3.13.0, для которого зарегистрированы `PYSEC-2026-4403/4404/4405/4406`. На дату проверки в официальном PyPI исправленного релиза нет. Это не скрывается: четыре ID внесены в `.trivyignore` и в отдельный `pip-audit` exception **только до 2027-01-31**. DVC выполняется лишь в controlled batch/Airflow-контуре с approved artifacts и не exposed как сетевой API; production backend image не содержит DVC/orjson. До истечения exception необходимо установить fixed upstream release либо пересмотреть риск и отключить DVC remote processing. Все остальные findings остаются blocking.

## Перед реальным production

- Включить TLS и проверить политику сертификатов, SSO/OIDC и RBAC.
- Заменить локальный Redis на managed/HA-конфигурацию с авторизацией, PVC для stateful monitoring и резервное копирование.
- Настроить External Secrets/Vault, ротацию Object Storage keys и короткоживущие cloud credentials вместо долгоживущих kubeconfig.
- Выполнить DPIA, модельный риск-ревью, fairness/explainability, политику хранения логов и аудит доступа.
- Добавить rate limiting на уровне API gateway/WAF и централизованные notification channels Alertmanager.

Учебные пароли admin/admin и локальный Fernet key Airflow предназначены только для isolated demo и должны быть заменены.

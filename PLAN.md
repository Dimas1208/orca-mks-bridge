# Плагин Orca (Pages) для принтера MKS

Цель: вкладка в Orca с панелью принтера, без отдельного процесса и автозапуска.

Архитектура
- `bridge.py`: логика вынесена в класс `Service` (status/files/history/command → (код, dict)). HTTP-обработчик остаётся тонкой обёрткой (мостик работает как раньше).
- Плагин = ровно один .py (требование Orca). `build_plugin.py` собирает его из `bridge.py` + `page.html` + `plugin_glue.py`.
- Страница в плагине: в `page.html` подменяется `fetch`, запросы идут через `orca.postMessage` → `on_message` → `Service` в рабочем потоке → `post_message`. Порты, iframe и CSRF не нужны.
- Права: `network_socket` (принтер:8080), `fs_readwrite` (history.jsonl), `threading`.

Этапы: 1) рефакторинг + тесты; 2) glue и сборка; 3) установка пользователем через «Install local plugin»; 4) правки по результатам.

Риски (не проверены без GUI Orca): поведение page.html в песочнице; post_message из потока; формат строки разрешения сокета; путь data_dir.

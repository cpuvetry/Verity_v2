# Verity v3

Нова версія Verity. Поки що: персонаж на робочому столі та чат з одним AI-провайдером. Характер: етап A (режими, емоції, привітання) і «Пише першим» (меню, типово вимкнено).

## AI

Тимчасово через змінні середовища: `VERITY_API_KEY` (для Groq підійде й `GROQ_API_KEY`), за потреби `VERITY_API_BASE` і `VERITY_MODEL`.
Типово: Groq, `openai/gpt-oss-20b`. Для Ollama: `VERITY_API_BASE=http://localhost:11434/v1`, `VERITY_MODEL=<назва моделі>`, ключ не потрібен.

## Запуск із коду

Потрібен Python 3.12+.

```
pip install -e .[dev]
python -m verity
pytest
pyinstaller --noconfirm packaging/verity.spec
```

Зібрана програма: `dist/Verity/Verity.exe`. Логи: `%LOCALAPPDATA%\Verity\logs`. Режим і позиція: `%APPDATA%\Verity\settings.json`, час розмов: `state.json`.

## Папки

- `src/verity/` новий код.
- `docs/` стан проєкту (`HANDOFF.md`), план і специфікація характеру.
- `legacy/` стара версія без змін, як джерело функцій.
- `docs/map/` карта старого коду (graphify): відкрий `graph.html` у браузері.

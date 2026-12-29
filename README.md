# Verity v3

Нова версія Verity. Поки що: персонаж на робочому столі та чат з одним AI-провайдером.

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

Зібрана програма: `dist/Verity/Verity.exe`. Логи: `%LOCALAPPDATA%\Verity\logs`.

## Папки

- `src/verity/` новий код.
- `legacy/` стара версія без змін, як джерело функцій.
- `docs/map/` карта старого коду (graphify): відкрий `graph.html` у браузері.

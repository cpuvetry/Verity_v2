# Verity v3

Нова версія Verity. Поки що: персонаж на робочому столі, трей, логи, збірка для Windows.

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

# Архів: що вирізано з активної програми

Нічого не видалено: усе тут. Повернути функцію = перенести модуль назад у `verity/` і підключити (див. `modules/orb_FULL_before_cut.py`, там усі старі методи орба).

| Що | Де лежить |
|---|---|
| Повний старий `orb.py` (2458 рядків) | modules/orb_FULL_before_cut.py |
| Старі router / tools / lines | modules/*_before_cut.py |
| Музика (yt-dlp), колискова, звуки | modules/music.py, modules/sound.py |
| Едіт на весь екран | modules/edit_player.py |
| Очі: скриншот і опис екрана | modules/eyes.py, modules/agent_vision.py |
| Офлайн-сценарії й ігри | modules/scenarios.py |
| Події-«дивності» (шепіт, моргання, «знаю про тебе»), сон, «увага» (підходить до вікна, записки), гнів, капості, Minecraft-перевірка | усередині modules/orb_FULL_before_cut.py і tools_before_cut.py |
| Тести цього всього | tests/ |

## Що лишилося в програмі

Чат (кілька чатів), голос (виклик, Whisper, Piper, підтвердження голосом), команди без ШІ (router), агент
(файли, PowerShell, код, пошук, система, пам'ять), ШІ за бажанням (Groq/Gemini/Ollama), стадії й ревнощі
як проміт характеру, трей, інсталер.

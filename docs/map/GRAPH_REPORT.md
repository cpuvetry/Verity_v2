# Graph Report - map  (2026-12-29)

## Corpus Check
- 37 files · ~29,056 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 761 nodes · 1655 edges · 35 communities (20 shown, 15 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 97 edges (avg confidence: 0.88)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- orb.py
- ToolRunner
- commands.py
- SettingsDialog
- core.py
- backends.py
- providers.py
- VerityOrb
- mic.py
- files.py
- web.py
- VerityChatWindow
- extra.py
- setup.py
- re
- VoiceService
- app.py
- .say
- ._save_settings
- service.py
- chat_ui.py
- ChatView
- .__init__
- .__init__
- VoiceLoop
- apps.py
- safety.py
- AgentError
- Memory
- Hotkeys
- Speaker
- ChatModel
- ._compute_stage

## God Nodes (most connected - your core abstractions)
1. `VerityOrb` - 116 edges
2. `AgentError` - 44 edges
3. `ToolRunner` - 33 edges
4. `VerityChatWindow` - 29 edges
5. `VoiceService` - 29 edges
6. `SettingsDialog` - 23 edges
7. `ToolError` - 20 edges
8. `Agent` - 17 edges
9. `CommandsPage` - 17 edges
10. `AgentTool` - 16 edges

## Surprising Connections (you probably didn't know these)
- `Agent` --uses--> `AgentTool`  [INFERRED]
  verity/agent/core.py → verity/agent/registry.py
- `Agent` --uses--> `Ctx`  [INFERRED]
  verity/agent/core.py → verity/agent/registry.py
- `Agent` --uses--> `AgentError`  [INFERRED]
  verity/agent/core.py → verity/agent/safety.py
- `Agent` --uses--> `ToolError`  [INFERRED]
  verity/agent/core.py → verity/tools.py
- `_resolve_src()` --uses--> `ToolError`  [INFERRED]
  verity/agent/files.py → verity/tools.py

## Import Cycles
- 2-file cycle: `verity/agent/__init__.py -> verity/agent/core.py -> verity/agent/__init__.py`

## Communities (35 total, 15 thin omitted)

### Community 0 - "orb.py"
Cohesion: 0.07
Nodes (20): build_system_prompt(), _decode(), friendly_ai_error(), looks_like_refusal(), _read_key(), strip_think(), _valid_chat_item(), worker() (+12 more)

### Community 1 - "ToolRunner"
Cohesion: 0.07
Nodes (6): DarkOverlay, known_folder(), safe_path(), Tool, ToolError, ToolRunner

### Community 2 - "commands.py"
Cohesion: 0.07
Nodes (8): _norm(), clean(), CommandEngine, load(), save(), _text(), CommandsPage, step_text()

### Community 3 - "SettingsDialog"
Cohesion: 0.11
Nodes (7): _qss(), SettingsDialog, list_input_devices(), apply_profile_values(), ProfileForm, run_wizard_if_needed(), Wizard

### Community 4 - "core.py"
Cohesion: 0.08
Nodes (5): GuiBridge, _Job, Agent, AgentLoop, Registry

### Community 5 - "backends.py"
Cohesion: 0.07
Nodes (5): AutoSTT, GroqSTT, PiperTTS, SapiTTS, WhisperSTT

### Community 6 - "providers.py"
Cohesion: 0.08
Nodes (9): build_chain(), Chain, fallbackable(), GroqSDK, _msg_obj(), ollama_alive(), OpenAICompat, _plain_ollama() (+1 more)

### Community 8 - "mic.py"
Cohesion: 0.10
Nodes (6): MicStream, cb(), normalize_pcm(), rms(), Segmenter, work()

### Community 9 - "files.py"
Cohesion: 0.16
Nodes (17): _copy(), default_roots(), _dest_allowed(), _download(), find(), find_files_or_folders(), game_libraries(), _mb() (+9 more)

### Community 11 - "web.py"
Cohesion: 0.14
Nodes (12): register(), read_clipboard(), AgentTool, open_url(), untrusted(), _ddg_html(), html_to_text(), read_webpage() (+4 more)

### Community 13 - "extra.py"
Cohesion: 0.15
Nodes (10): check_code(), find_python(), calculate(), run_python(), run_code(), safe_eval(), ev(), ps_check() (+2 more)

### Community 14 - "setup.py"
Cohesion: 0.15
Nodes (7): work(), download_catalog_voice(), download_voices(), _fetch(), main(), missing_packages(), missing_voices()

### Community 15 - "re"
Cohesion: 0.20
Nodes (6): match(), _is_name(), norm(), parse_yes_no(), short_confirm_question(), split_wake()

### Community 17 - "app.py"
Cohesion: 0.16
Nodes (6): boot_line(), build_tray(), cleanup_old_notes(), install_crash_log(), main(), start_sequence()

### Community 20 - "service.py"
Cohesion: 0.14
Nodes (3): _Pending, speakable(), spoken_math()

### Community 21 - "chat_ui.py"
Cohesion: 0.17
Nodes (5): BubbleDelegate, has_markup(), is_dark(), mix(), to_html()

### Community 26 - "VoiceLoop"
Cohesion: 0.22
Nodes (3): Reply, VoiceLoop, detect_lang()

### Community 27 - "apps.py"
Cohesion: 0.26
Nodes (7): best(), collect(), make_launcher(), smart_launch_app(), _norm(), register(), score()

### Community 29 - "AgentError"
Cohesion: 0.21
Nodes (6): remember_fact(), write_text_file(), Ctx, AgentError, register(), system_control()

### Community 31 - "Hotkeys"
Cohesion: 0.27
Nodes (3): Hotkeys, normalize_combo(), parse_combo()

## Knowledge Gaps
- **15 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `VerityOrb` connect `VerityOrb` to `orb.py`, `ToolRunner`, `commands.py`, `SettingsDialog`, `.post`, `setup.py`, `VoiceService`, `app.py`, `.say`, `._save_settings`, `._refresh_frame`, `.__init__`, `Memory`, `Hotkeys`, `._compute_stage`?**
  _High betweenness centrality (0.302) - this node is a cross-community bridge._
- **Are the 7 inferred relationships involving `VerityOrb` (e.g. with `main()` and `CommandEngine`) actually correct?**
  _`VerityOrb` has 7 INFERRED edges - model-reasoned connections that need verification._
- **Should `orb.py` be split into smaller, more focused modules?**
  _Cohesion score 0.06802721088435375 - nodes in this community are weakly interconnected._
- **Why does `VoiceService` connect `VoiceService` to `orb.py`, `backends.py`, `VerityOrb`, `mic.py`, `setup.py`, `._save_settings`, `service.py`, `VoiceLoop`, `Speaker`?**
  _High betweenness centrality (0.112) - this node is a cross-community bridge._
- **Are the 4 inferred relationships involving `AgentError` (e.g. with `Agent` and `Ctx`) actually correct?**
  _`AgentError` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Should `ToolRunner` be split into smaller, more focused modules?**
  _Cohesion score 0.0726950354609929 - nodes in this community are weakly interconnected._
- **Why does `ToolRunner` connect `ToolRunner` to `orb.py`, `VerityOrb`, `._save_settings`?**
  _High betweenness centrality (0.076) - this node is a cross-community bridge._
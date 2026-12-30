# -*- coding: utf-8 -*-
"""Перевірка якості Веріті.  python qa/run.py [--no-live] [--all-stages] [--quick]
Створює qa_report.md у корені проєкту."""
import os, sys, subprocess, tempfile, datetime, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "dev"
QA = Path(__file__).resolve().parent
sys.path.insert(0, str(QA))
EDGE = ["corrupt_settings", "corrupt_history", "history_is_dict", "history_bad_items", "settings_wrong_types",
        "no_emoji_folder", "no_client", "empty_reply", "no_choices", "network_error", "closed_during_request",
        "huge_input", "weird_unicode", "tool_bad_json", "tool_unknown_and_flood", "tool_loop",
        "rapid_input", "stage_override_bounds"]
env_base = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8", VERITY_SANDBOX="1")


def sh(cmd, home=None, timeout=120):
    env = dict(env_base)
    if home:
        env["HOME"] = env["USERPROFILE"] = str(home)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=ROOT, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout + ("\n" + r.stderr if r.stderr.strip() else ""))
    except subprocess.TimeoutExpired:
        return 124, "таймаут"


def clean(out):
    return "\n".join(l for l in out.splitlines()
                     if "plugin does not support" not in l and "qt.qpa" not in l and "QFontDatabase" not in l
                     and not l.startswith("Note that Qt no longer ships fonts"))


def main():
    args = set(sys.argv[1:])
    rep = [f"# Звіт перевірки Веріті\n\n{datetime.datetime.now():%Y-%m-%d %H:%M}\n"]
    fails = 0
    print("1/4 Статичний аналіз")
    files = [str(p) for p in list((ROOT / "verity").glob("*.py")) + list((DEV / "installer").glob("*.py"))]
    rc, out = sh([sys.executable, "-m", "pyflakes", *files])
    if "No module named pyflakes" in out:
        rc, out = sh([sys.executable, "-m", "py_compile", *files]); out = out or "pyflakes немає, лише синтаксис (pip install pyflakes)"
    rep.append("## 1. Статичний аналіз\n" + ("ОК, зауважень немає.\n" if rc == 0 and not out.strip() else f"```\n{out.strip()[:1500]}\n```\n"))
    fails += 1 if (rc != 0 or "imported but unused" in out or "undefined name" in out) else 0

    print("2/4 Тести")
    rep.append("## 2. Тести\n")
    for t in ("test_app.py", "test_providers.py", "test_agent.py", "test_memory.py", "test_chat.py", "test_chat_features.py", "test_agent_extra.py", "test_chats.py", "test_voice.py", "test_voice_orb.py", "test_settings.py", "test_constructor.py"):
        rc, out = sh([sys.executable, str(DEV / "tests" / t)], home=tempfile.mkdtemp(), timeout=240)
        ok = rc == 0 and "ALL OK" in out
        fails += 0 if ok else 1
        rep.append(f"- {t}: {'ОК' if ok else 'ПРОВАЛ'}\n" + ("" if ok else f"```\n{clean(out)[-800:]}\n```\n"))
        print("  ", t, "ОК" if ok else "ПРОВАЛ")

    print("3/4 Кутові випадки")
    rep.append("\n## 3. Кутові випадки (зіпсовані файли, мережа, довгі тексти, інструменти)\n\n| сценарій | результат |\n|---|---|\n")
    for name in EDGE:
        h = Path(tempfile.mkdtemp()); (h / ".verity").mkdir()
        rc, out = sh([sys.executable, str(QA / "edge.py"), name], home=h, timeout=90)
        out = clean(out).strip()
        lines_ = [l.strip() for l in out.splitlines()]
        ok = "OK" in lines_ and "FAIL" not in out
        fails += 0 if ok else 1
        msg = "ОК" if ok else ("ПРОВАЛ: " + out.replace("\n", " ")[-260:].replace("|", "/"))
        rep.append(f"| {name} | {msg} |\n")
        print(f"   {name:26} {'ОК' if ok else 'ПРОВАЛ'}")
        shutil.rmtree(h, ignore_errors=True)

    print("4/4 Відповіді моделі")
    rep.append("\n## 4. Відповіді моделі (живий Groq)\n")
    if "--no-live" in args:
        rep.append("Пропущено (--no-live).\n")
    else:
        import behavior
        stages = (0, 1, 2, 3, 4) if "--all-stages" in args else (0, 2, 4)
        rows, info = behavior.live(stages, per_cat=1 if "--quick" in args else None, log=print)
        if rows is None:
            rep.append(f"Пропущено: {info}.\n")
        else:
            bad = [r for r in rows if r["problems"]]
            rep.append(f"Перевірено відповідей: {len(rows)}, із зауваженнями: {len(bad)}. Ключ: {info}.\n\n")
            by = {}
            for r in bad:
                for sev, what in r["problems"]:
                    by.setdefault((sev, what), []).append(r)
            order = {"високо": 0, "середньо": 1, "низько": 2}
            rep.append("### Підсумок за типами\n\n| важливість | проблема | разів |\n|---|---|---|\n")
            for (sev, what), rs in sorted(by.items(), key=lambda x: (order[x[0][0]], -len(x[1]))):
                rep.append(f"| {sev} | {what} | {len(rs)} |\n")
            rep.append("\n### Приклади (до 40)\n\n")
            for r in sorted(bad, key=lambda r: order[min(r['problems'], key=lambda p: order[p[0]])[0]])[:40]:
                rep.append(f"- **стадія {r['stage']}, «{r['prompt']}»** ({', '.join(w for _, w in r['problems'])}):\n  > {r['text'][:300]!r}\n")
            fails += sum(1 for r in bad if any(s == "високо" for s, _ in r["problems"]))
    (DEV / "qa_report.md").write_text("".join(rep), encoding="utf-8")
    print(f"\nГотово. Проблем: {fails}. Звіт: {DEV / 'qa_report.md'}")


if __name__ == "__main__":
    main()

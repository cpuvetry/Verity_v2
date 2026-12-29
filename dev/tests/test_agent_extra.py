import os, sys, tempfile
from pathlib import Path
HOME = Path(tempfile.mkdtemp())
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME); os.environ["VERITY_SANDBOX"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shim import v  # noqa: E402
from verity.agent import extra  # noqa: E402
from verity.agent.registry import Ctx  # noqa: E402
from verity.agent.safety import AgentError  # noqa: E402

def raises(f, *a):
    try:
        f(*a)
    except AgentError:
        return True
    return False

assert extra.safe_eval("(12.5+3)*4") == 62.0 and extra.safe_eval("2^10") == 1024 and extra.safe_eval("7//2") == 3
for bad in ("__import__('os')", "2**9999", "1/0", "abs(1)", "a+1"):
    assert raises(extra.safe_eval, bad), bad
extra.check_code("import math\nprint(math.sqrt(16))")
for bad in ("import os", "import subprocess", "open('x')", "print(().__class__)", "from os import path", "eval('1')", "x=getattr(1,'a')"):
    assert raises(extra.check_code, bad), bad
assert extra.run_code("import math\nprint(math.sqrt(16))").startswith("4.0")
try:
    extra.run_code("while True: pass", timeout=2); assert False
except AgentError as e:
    assert "зупинено" in str(e)

# запис файлів
ctx = Ctx(confirm_fn=lambda t: True, known_dirs=[], undo_fn=lambda f: undos.append(f))
undos = []
class FakeMem:
    def __init__(s): s.n = []
    def add(s, *a): s.n.append(a)
from types import SimpleNamespace as NS
class Reg:
    def __init__(s): s.tools = {}
    def add(s, t): s.tools[t.name] = t
ag = NS(orb=NS(memory=FakeMem()), registry=Reg())
extra.register(ag)
T = ag.registry.tools
w = T["write_text_file"].func
p = HOME / "Documents" / "a.txt"
assert "Записано" in w(ctx, str(p), "привіт")
assert p.read_text(encoding="utf-8") == "привіт"
assert "резерв" not in w(ctx, str(p), "нове") and p.read_text(encoding="utf-8") == "нове"
w(ctx, str(p), "+", True); assert p.read_text(encoding="utf-8") == "нове+"
undos[-1](); assert p.read_text(encoding="utf-8") == "нове"
for bad in (str(HOME / "x.exe"), str(HOME / "x.bat"), str(HOME / "x"), str(HOME / ".ssh" / "a.txt"), str(HOME / "AppData" / "a.txt")):
    assert raises(w, ctx, bad, "x"), bad
assert raises(w, ctx, str(p), "x" * 200000)
ctx_no = Ctx(confirm_fn=lambda t: False)
assert "відмов" in w(ctx_no, str(HOME / "n.txt"), "x") and not (HOME / "n.txt").exists()
assert "відмов" in T["run_python"].func(ctx_no, "print(1)")
assert T["run_python"].func(ctx, "print(2+3)").startswith("5")
assert "= 8" in T["calculate"].func(ctx, "2*4")
T["remember_fact"].func(ctx, "люблю каву"); assert ag.orb.memory.n
assert raises(T["remember_fact"].func, ctx, "x" * 400)
print("ALL OK")

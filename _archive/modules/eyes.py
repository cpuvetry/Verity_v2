"""Очі Веріті: знімок екрана → модель, що бачить зображення (Gemini або Ollama). Знімок ніде не зберігається."""
import base64
import re

MODES = ("off", "ask", "auto")
MODE_LABELS = {"off": "вимкнені", "ask": "питати щоразу", "auto": "іноді сам (раз на кілька хвилин)"}
AUTO_MIN_S, AUTO_MAX_S = 420, 900

PRIVACY = ("Знімок екрана піде до {who}. Не показуй йому паролі, банк і особисте листування. "
           "Знімок не зберігається на диск.")

LOOK_PROMPT = ("Ти Веріті, жовтий смайлик-помічник. Це знімок екрана користувача. {q} "
               "Не переписуй і не переказуй паролі, номери карток, ключі, особисті листування й імена. "
               "Відповідай українською, коротко: 1-2 речення{extra}.")
AUTO_Q = "Скажи одне коротке речення в ролі Веріті про те, що користувач зараз робить, ніби ти просто глянув."
LOW_VISION = re.compile(r"(?i)(gemma3:(4b|12b|27b)|llava|minicpm|moondream|qwen\d*.?vl|vision)")


def capture_b64(max_w=1024, quality=65):
    """Зняти головний екран. Викликати лише з потоку інтерфейсу Qt."""
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        raise RuntimeError("екран недоступний")
    return image_to_b64(screen.grabWindow(0).toImage(), max_w, quality)


def image_to_b64(img, max_w=1024, quality=65):
    """QImage → JPEG у base64 (стиснутий до max_w). Викликати з потоку інтерфейсу."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    if img is None or img.isNull():
        raise RuntimeError("не вдалося зняти екран")
    if img.width() > max_w:
        img = img.scaledToWidth(max_w, Qt.SmoothTransformation)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPEG", quality)
    return base64.b64encode(bytes(ba)).decode("ascii")


def describe(client, b64, question, persona_hint="", short=True):
    """Запит до моделі із зображенням (викликати з робочого потоку)."""
    if not client or not hasattr(client, "look"):
        raise RuntimeError("ШІ не налаштовано")
    q = question.strip() or "Коротко опиши, що на екрані."
    extra = "" if short else "; якщо питають про помилку, поясни її й що робити"
    msgs = [{"role": "system", "content": persona_hint or "Ти Веріті, помічник."},
            {"role": "user", "content": [
                {"type": "text", "text": LOOK_PROMPT.format(q=q, extra=extra)},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]
    m = client.look(msgs, max_tokens=500 if not short else 200, temperature=0.7)
    return (m.content or "").strip()

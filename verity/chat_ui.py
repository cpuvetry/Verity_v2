"""Портрет, бульбашки й вікно чату."""
import datetime
import html as _html
import re
from .config import FONT_TITLE, FONT_UI, THEMES


from PySide6.QtWidgets import (QApplication, QWidget, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
                               QListView, QMenu, QStyledItemDelegate, QAbstractItemView, QToolTip)
from PySide6.QtCore import (Qt, QTimer, QRectF, QPointF, QPropertyAnimation, Signal, QAbstractListModel, QModelIndex, QSize)
from PySide6.QtGui import (QPainter, QColor, QPen, QFont, QPainterPath, QTextDocument, QTextOption, QAbstractTextDocumentLayout,
                           QPalette, QGuiApplication, QKeySequence)


# ============================================================
#  Портрет Веріті в шапці чату (завжди синхронний з кулькою)
# ============================================================
class FaceWidget(QWidget):
    def __init__(self, size=60):
        super().__init__()
        self.setFixedSize(size, size)
        self._pix = None
        self._ring = "#141414"

    def set_pixmap(self, pix):
        self._pix = pix
        self.update()

    def set_ring(self, color):
        self._ring = color
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        if self._pix is not None and not self._pix.isNull():
            p.drawPixmap(r.toRect(), self._pix)
        else:
            p.setBrush(QColor("#F2CC05"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(self._ring), 3))
        p.drawEllipse(r)


# ============================================================
#  Чат: віртуалізований список (витримує тисячі повідомлень), скляний стиль
# ============================================================
MAX_ITEMS = 400
ROLE = Qt.ItemDataRole.UserRole


def is_dark(color):
    c = QColor(color)
    return (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) < 120


def with_alpha(color, a):
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(a))))
    return c


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


FENCE = re.compile(r"```[\w+#.-]*[ \t]*\n?(.*?)```", re.S)
def has_markup(text):
    return "```" in text or "`" in text or "**" in text


def to_html(text, fg, code_bg):
    """Мінімальна розмітка: блоки коду ```…``` з кнопкою «копіювати», `код` і **жирний**. Повертає (html, [коди])."""
    codes = []

    def inline(chunk):
        h = _html.escape(chunk).replace("\n", "<br>")
        h = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", h)
        h = re.sub(r"`([^`\n]+)`", lambda m: f'<span style="font-family:Consolas,monospace;background-color:{code_bg}">&nbsp;{m.group(1)}&nbsp;</span>', h)
        return h

    out, pos = [], 0
    for m in FENCE.finditer(text):
        out.append(inline(text[pos:m.start()]))
        code = m.group(1).strip("\n")
        codes.append(code)
        out.append(f'<table width="100%" cellspacing="0" cellpadding="6"><tr><td bgcolor="{code_bg}">'
                   f'<a href="copy:{len(codes) - 1}" style="color:{fg};text-decoration:underline">копіювати</a>'
                   f'<pre style="margin:3px 0 0 0;white-space:pre-wrap;font-family:Consolas,monospace;font-size:9pt">{_html.escape(code)}</pre>'
                   f'</td></tr></table>')
        pos = m.end()
    out.append(inline(text[pos:]))
    body = "".join(out)
    body = re.sub(r"^(<br>)+|(<br>)+$", "", body)
    return body, codes


class PasteLine(QLineEdit):
    """Поле вводу: Ctrl+V із зображенням у буфері передає картинку, а не текст."""
    image_pasted = Signal(object)

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.StandardKey.Paste):
            md = QGuiApplication.clipboard().mimeData()
            if md is not None and md.hasImage() and not md.hasText():
                img = QGuiApplication.clipboard().image()
                if not img.isNull():
                    self.image_pasted.emit(img)
                    return
        super().keyPressEvent(e)


class ChatModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.items = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.items):
            return None
        it = self.items[index.row()]
        if role == ROLE:
            return it
        if role == Qt.ItemDataRole.DisplayRole:
            return it.get("text", "")
        return None

    def add(self, item):
        n = len(self.items)
        self.beginInsertRows(QModelIndex(), n, n)
        self.items.append(item)
        self.endInsertRows()
        extra = len(self.items) - MAX_ITEMS
        if extra > 0:
            self.beginRemoveRows(QModelIndex(), 0, extra - 1)
            del self.items[:extra]
            self.endRemoveRows()

    def remove_typing(self):
        for i in range(len(self.items) - 1, -1, -1):
            if self.items[i].get("typing"):
                self.beginRemoveRows(QModelIndex(), i, i)
                del self.items[i]
                self.endRemoveRows()

    def has_typing(self):
        return any(i.get("typing") for i in self.items)

    def clear(self):
        self.beginResetModel()
        self.items = []
        self.endResetModel()


class BubbleDelegate(QStyledItemDelegate):
    PAD_X, PAD_TOP, PAD_BOTTOM, STAMP_H = 13, 8, 7, 13

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.t = THEMES[0]
        self.font = QFont(FONT_UI, 10)
        self.stamp_font = QFont(FONT_UI, 7)
        self._cache = {}
        self.dots = 0

    def clear_cache(self):
        self._cache.clear()

    def _layout(self, item, width):
        text = "•  •  •" if item.get("typing") else str(item.get("text", ""))
        key = (text, width, bool(item.get("stamp")), bool(item.get("user")))
        hit = self._cache.get(key)
        if hit:
            return hit
        maxw = max(160, int(width * 0.82))
        doc = QTextDocument()
        doc.setDefaultFont(self.font)
        doc.setDocumentMargin(0)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(opt)
        codes = []
        if not item.get("typing") and has_markup(text):
            t = self.t
            user = bool(item.get("user"))
            base = QColor(t["user_bg"] if user else t["bot_bg"])
            fg = QColor(t["user_text"] if user else t["bot_text"])
            code_bg = mix(base, QColor(255, 255, 255) if is_dark(base) else QColor(0, 0, 0), 0.13).name()
            html, codes = to_html(text, fg.name(), code_bg)
            doc.setHtml(f'<div style="color:{fg.name()}">{html}</div>')
        else:
            doc.setPlainText(text)
        doc.setTextWidth(maxw - 2 * self.PAD_X)
        bw = min(maxw, int(doc.idealWidth()) + 2 * self.PAD_X + 2)
        bw = max(bw, 64 if item.get("stamp") else 52)
        doc.setTextWidth(bw - 2 * self.PAD_X)
        bh = int(doc.size().height()) + self.PAD_TOP + self.PAD_BOTTOM + (self.STAMP_H if item.get("stamp") else 2)
        if len(self._cache) > 600:
            self._cache.clear()
        self._cache[key] = (bw, bh, doc, codes)
        return self._cache[key]

    def sizeHint(self, option, index):
        item = index.data(ROLE) or {}
        w = self.view.viewport().width()
        _bw, bh, _d, _c = self._layout(item, w)
        return QSize(w, bh + 8)

    def paint(self, p, option, index):
        item = index.data(ROLE) or {}
        t = self.t
        user = bool(item.get("user"))
        width = option.rect.width()
        bw, bh, doc, _codes = self._layout(item, width)
        x = option.rect.right() - bw - 6 if user else option.rect.left() + 3
        r = QRectF(x, option.rect.top() + 4, bw, bh)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base = QColor(t["user_bg"] if user else t["bot_bg"])
        fg = QColor(t["user_text"] if user else t["bot_text"])
        tl, tr, bl, br = 14, 14, (14 if user else 3), (3 if user else 14)
        rr = r.adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.moveTo(rr.left() + tl, rr.top())
        path.lineTo(rr.right() - tr, rr.top()); path.quadTo(rr.right(), rr.top(), rr.right(), rr.top() + tr)
        path.lineTo(rr.right(), rr.bottom() - br); path.quadTo(rr.right(), rr.bottom(), rr.right() - br, rr.bottom())
        path.lineTo(rr.left() + bl, rr.bottom()); path.quadTo(rr.left(), rr.bottom(), rr.left(), rr.bottom() - bl)
        path.lineTo(rr.left(), rr.top() + tl); path.quadTo(rr.left(), rr.top(), rr.left() + tl, rr.top())
        p.setBrush(base)
        p.setPen(QPen(QColor(t["user_border"] if user else t["bot_border"]), 2))
        p.drawPath(path)
        if item.get("typing"):
            cy = r.center().y()
            for i in range(3):
                on = i == self.dots
                c = QColor(fg)
                c.setAlpha(255 if on else 110)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                rad = 3.6 if on else 2.8
                p.drawEllipse(QPointF(r.left() + bw / 2 + (i - 1) * 13, cy), rad, rad)
        else:
            ctx = QAbstractTextDocumentLayout.PaintContext()
            ctx.palette.setColor(QPalette.ColorRole.Text, fg)
            p.translate(r.left() + self.PAD_X, r.top() + self.PAD_TOP)
            doc.documentLayout().draw(p, ctx)
            p.translate(-(r.left() + self.PAD_X), -(r.top() + self.PAD_TOP))
            if item.get("stamp"):
                p.setFont(self.stamp_font)
                sc = QColor(fg)
                sc.setAlpha(140)
                p.setPen(sc)
                p.drawText(QRectF(r.left(), r.bottom() - self.STAMP_H - 2, bw - self.PAD_X, self.STAMP_H),
                           int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), str(item["stamp"]))
        p.restore()


class ChatView(QListView):
    def __init__(self):
        super().__init__()
        self.model_ = ChatModel()
        self.setModel(self.model_)
        self.delegate = BubbleDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(False)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setLayoutMode(QListView.LayoutMode.SinglePass)
        self.setStyleSheet("QListView { background: transparent; border: none; outline: none; }")
        self.viewport().setStyleSheet("background: transparent;")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.doubleClicked.connect(lambda i: self._copy(i, True))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.verticalScrollBar().setSingleStep(24)

    def _tick(self):
        if not self.model_.has_typing():
            self._timer.stop()
            return
        self.delegate.dots = (self.delegate.dots + 1) % 3
        self.viewport().update()

    def add(self, item):
        sb = self.verticalScrollBar()
        stick = sb.maximum() - sb.value() < 80 or item.get("user")      # якщо читаєш старе, не смикаємо вниз
        self.model_.add(item)
        if item.get("typing") and not self._timer.isActive():
            self._timer.start(380)
        if stick:
            self.scroll_bottom()

    def scroll_bottom(self):
        self.doItemsLayout()
        self.scrollToBottom()
        QTimer.singleShot(30, self.scrollToBottom)

    def resizeEvent(self, e):
        self.delegate.clear_cache()
        super().resizeEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pt = e.position().toPoint()
        idx = self.indexAt(pt)
        item = idx.data(ROLE) if idx.isValid() else None
        if not item or item.get("typing"):
            return
        rect = self.visualRect(idx)
        bw, bh, doc, codes = self.delegate._layout(item, rect.width())
        if not codes:
            return
        d = self.delegate
        x = rect.right() - bw - 6 if item.get("user") else rect.left() + 3
        a = doc.documentLayout().anchorAt(QPointF(pt.x() - (x + d.PAD_X), pt.y() - (rect.top() + 4 + d.PAD_TOP)))
        if a.startswith("copy:"):
            try:
                QGuiApplication.clipboard().setText(codes[int(a[5:])])
                QToolTip.showText(self.cursor().pos(), "Код скопійовано", self)
            except (ValueError, IndexError):
                pass

    def _text_of(self, index):
        it = index.data(ROLE) or {}
        return "" if it.get("typing") else str(it.get("text", ""))

    def _copy(self, index, tip=False):
        t = self._text_of(index)
        if t:
            QGuiApplication.clipboard().setText(t)
            if tip:
                QToolTip.showText(self.cursor().pos(), "Скопійовано", self)

    def _menu(self, pos):
        idx = self.indexAt(pos)
        m = QMenu(self)
        a = m.addAction("Копіювати")
        a.setEnabled(bool(idx.isValid() and self._text_of(idx)))
        code_act = None
        item = idx.data(ROLE) if idx.isValid() else None
        if item and not item.get("typing") and FENCE.search(str(item.get("text", ""))):
            code_act = m.addAction("Копіювати код")
        retry = None
        if item and not item.get("user") and not item.get("typing"):
            retry = m.addAction("Відповісти ще раз")
        b = m.addAction("Копіювати весь чат")
        pick = m.exec(self.viewport().mapToGlobal(pos))
        if pick is code_act and code_act is not None:
            QGuiApplication.clipboard().setText("\n\n".join(c.group(1).strip("\n") for c in FENCE.finditer(str(item["text"]))))
        elif pick is retry and retry is not None:
            w = self.window()
            if getattr(w, "parent_ball", None):
                w.parent_ball.handle_user_input("/retry")
        elif pick is a and idx.isValid():
            self._copy(idx)
        elif pick is b:
            QGuiApplication.clipboard().setText("\n".join(
                f"{'Ти' if i.get('user') else 'Веріті'}: {i.get('text', '')}" for i in self.model_.items if not i.get("typing")))


# ============================================================
#  Вікно чату
# ============================================================
class VerityChatWindow(QWidget):
    SH = 7  # зсув жорсткої тіні
    ai_clicked = Signal()
    stop_clicked = Signal()
    image_pasted = Signal(object)
    chats_clicked = Signal()
    settings_clicked = Signal()
    retry_clicked = Signal()

    def __init__(self, parent_ball=None):
        super().__init__()
        self.parent_ball = parent_ball
        self._drag = None
        self._typing = False
        self._busy = False
        self.t = THEMES[0]
        self.topmost = True

        self._apply_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(400, 630)

        root = QVBoxLayout(self)
        root.setContentsMargins(9, 9, 9 + self.SH, 9 + self.SH)
        root.setSpacing(0)

        # --- шапка ---
        self.header = QFrame()
        self.header.setObjectName("header")
        self.header.setFixedHeight(80)
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(14, 8, 12, 8)
        hl.setSpacing(12)

        self.face = FaceWidget(58)
        hl.addWidget(self.face)

        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        self.title = QLabel("Веріті")
        self.title.setObjectName("title")
        self.status = QLabel("онлайн")
        self.status.setObjectName("status")
        tcol.addStretch()
        tcol.addWidget(self.title)
        tcol.addWidget(self.status)
        tcol.addStretch()
        hl.addLayout(tcol, 1)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setObjectName("hbtn")
        self.settings_btn.setFixedSize(30, 30)
        self.settings_btn.setToolTip("Налаштування")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self.settings_clicked.emit)
        hl.addWidget(self.settings_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.chats_btn = QPushButton("☰")
        self.chats_btn.setObjectName("hbtn")
        self.chats_btn.setFixedSize(30, 30)
        self.chats_btn.setToolTip("Чати, фото, очистити")
        self.chats_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chats_btn.clicked.connect(self.chats_clicked.emit)
        hl.addWidget(self.chats_btn, 0, Qt.AlignmentFlag.AlignTop)
        close_btn = QPushButton("×")
        close_btn.setObjectName("close")
        close_btn.setFixedSize(30, 30)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self._close_clicked)
        hl.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addWidget(self.header)

        # --- тіло ---
        body = QWidget()
        body.setObjectName("body")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(12, 8, 12, 14)
        bl.setSpacing(8)

        self.view = ChatView()
        bl.addWidget(self.view, 1)

        # смужка: який ШІ відповідає зараз (клік відкриває вибір)
        self.ai_badge = QPushButton("ШІ: немає")
        self.ai_badge.setObjectName("badge")
        self.ai_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ai_badge.setToolTip("Клікни, щоб обрати ШІ і силу думки")
        self.ai_badge.clicked.connect(self.ai_clicked.emit)
        brow = QHBoxLayout()
        brow.setSpacing(6)
        brow.addWidget(self.ai_badge, 1)
        self.retry_btn = QPushButton("↻ ще раз")
        self.retry_btn.setObjectName("mini")
        self.retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retry_btn.setToolTip("Відповісти ще раз")
        self.retry_btn.clicked.connect(self.retry_clicked.emit)
        brow.addWidget(self.retry_btn)
        bl.addLayout(brow)

        # швидкі кнопки
        self.quick = QHBoxLayout()
        self.quick.setSpacing(6)
        bl.addLayout(self.quick)
        self.set_quick(None)

        # поле введення
        box = QFrame()
        box.setObjectName("inputbox")
        il = QHBoxLayout(box)
        il.setContentsMargins(6, 4, 4, 4)
        il.setSpacing(4)
        self.attach_btn = QPushButton("📎")
        self.attach_btn.setObjectName("attach")
        self.attach_btn.setFixedSize(30, 30)
        self.attach_btn.setToolTip("Завантажити фото (або Ctrl+V зі скриншотом)")
        self.attach_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_btn.clicked.connect(self.pick_image)
        il.addWidget(self.attach_btn)
        self.input_field = PasteLine()
        self.input_field.image_pasted.connect(self.image_pasted.emit)
        self.input_field.setObjectName("input")
        self.input_field.setPlaceholderText("Напиши Веріті...")
        self.input_field.returnPressed.connect(self.send_message)
        self.send_btn = QPushButton("→")
        self.send_btn.setObjectName("send")
        self.send_btn.setFixedSize(32, 32)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        il.addWidget(self.input_field, 1)
        il.addWidget(self.send_btn)
        bl.addWidget(box)
        root.addWidget(body, 1)

        self.anim = QPropertyAnimation(self, b"windowOpacity")
        self.anim.setDuration(180)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)

        self.apply_theme(THEMES[0])

    # ---------- стиль ----------
    def _qss(self, t):
        txt = t["bubble_text"]
        return f"""
        QFrame#header {{ background:{t['header']}; border-top:none; border-left:none; border-right:none;
            border-bottom:3px solid {t['border']};
            border-top-left-radius:13px; border-top-right-radius:13px; }}
        QLabel#title {{ color:{t['header_text']}; font-family:'{FONT_TITLE}'; font-size:18px;
            font-weight:bold; background:transparent; }}
        QLabel#status {{ color:{t['header_text']}; font-size:11px; background:transparent; }}
        QPushButton#close, QPushButton#hbtn {{ background:{t['btn_bg']}; color:{t['btn_text']}; border:2px solid {t['border']};
            border-radius:15px; font-size:17px; font-weight:bold; padding-bottom:2px; }}
        QPushButton#hbtn {{ font-size:14px; padding-bottom:0; }}
        QPushButton#close:hover, QPushButton#hbtn:hover {{ background:{t['chip_hover']}; color:{t['chip_text']}; }}
        QPushButton#chip {{ background:{t['chip_bg']}; color:{t['chip_text']}; border:2px solid {t['border']};
            border-radius:12px; padding:3px 10px; font-size:11px; }}
        QPushButton#chip:hover {{ background:{t['chip_hover']}; }}
        QPushButton#badge {{ background:transparent; color:{txt}; border:1px dashed {t['border']};
            border-radius:9px; padding:2px 8px; font-size:10px; text-align:left; }}
        QPushButton#badge:hover {{ background:{t['chip_hover']}; color:{t['chip_text']}; }}
        QPushButton#mini {{ background:transparent; color:{txt}; border:1px dashed {t['border']};
            border-radius:9px; padding:2px 8px; font-size:11px; }}
        QPushButton#mini:hover {{ background:{t['chip_hover']}; color:{t['chip_text']}; }}
        QFrame#inputbox {{ background:{t['input_bg']}; border:2px solid {t['border']}; border-radius:19px; }}
        QLineEdit#input {{ background:transparent; color:{t['input_text']}; border:none; font-size:13px;
            padding:4px 2px; selection-background-color:{t['header']}; selection-color:{t['header_text']}; }}
        QPushButton#send {{ background:{t['btn_bg']}; color:{t['btn_text']}; border:none;
            border-radius:15px; font-size:16px; font-weight:bold; }}
        QPushButton#attach {{ background:transparent; color:{t['input_text']}; border:none; border-radius:15px; font-size:15px; }}
        QPushButton#send:hover, QPushButton#attach:hover {{ background:{t['chip_hover']}; color:{t['chip_text']}; }}
        QScrollBar:vertical {{ background:transparent; width:8px; margin:2px; }}
        QScrollBar::handle:vertical {{ background:{t['scroll']}; border-radius:3px; min-height:24px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:transparent; }}
        QAbstractItemView {{ background:{t['panel']}; color:{txt}; border:2px solid {t['border']}; selection-background-color:{t['header']}; selection-color:{t['header_text']}; }}
        QMenu {{ background:{t['panel']}; color:{txt}; border:2px solid {t['border']}; padding:4px; }}
        QMenu::item {{ padding:5px 16px; border-radius:6px; }}
        QMenu::item:selected {{ background:{t['header']}; color:{t['header_text']}; }}
        QMenu::separator {{ height:1px; background:{t['border']}; margin:4px 8px; }}
        """

    def apply_theme(self, t):
        self.t = t
        self.setStyleSheet(self._qss(t))
        self.face.set_ring(t["border"])
        self.view.delegate.t = t
        self.view.delegate.clear_cache()
        self.view.viewport().update()
        self.update()

    def _apply_flags(self):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.topmost:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def set_topmost(self, value):
        was_visible = self.isVisible()
        self.topmost = bool(value)
        self._apply_flags()
        if was_visible:
            self.show()

    def set_face(self, pix):
        self.face.set_pixmap(pix)

    def set_status(self, text):
        self.status.setText(text)

    def set_ai_badge(self, text):
        self.ai_badge.setText(text)

    def glitch_title(self):
        self.title.setText("Я ТУТ")
        QTimer.singleShot(650, lambda: self.title.setText(getattr(self, "_title_text", "Веріті")))

    # ---------- малювання панелі ----------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), QColor(0, 0, 0, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        t = self.t
        r = QRectF(6, 6, self.width() - 12 - self.SH, self.height() - 12 - self.SH)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*t["shadow"]))
        p.drawRoundedRect(r.translated(self.SH, self.SH), 16, 16)
        p.setBrush(QColor(t["panel"]))
        p.setPen(QPen(QColor(t["border"]), 3))
        p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 15, 15)

    # ---------- перетягування за шапку ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < self.header.geometry().bottom():
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() == Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag = None

    def showEvent(self, e):
        super().showEvent(e)
        self.anim.start()
        self.input_field.setFocus()
        self.view.delegate.clear_cache()
        QTimer.singleShot(0, self.view.scroll_bottom)

    def _close_clicked(self):
        self.hide()
        if self.parent_ball:
            self.parent_ball.on_chat_closed()

    # ---------- повідомлення ----------
    def append_message(self, sender, text, is_user=False, stamp=None):
        stamp = stamp or datetime.datetime.now().strftime("%H:%M")
        self.view.add({"text": str(text), "user": bool(is_user), "stamp": stamp, "sender": sender})

    def show_typing(self):
        if self._typing or self.view.model_.has_typing():
            return
        self._typing = True
        self.view.add({"typing": True, "user": False, "text": "", "stamp": ""})

    def hide_typing(self):
        self._typing = False
        self.view.model_.remove_typing()

    def clear_messages(self):
        self._typing = False
        self.view.model_.clear()

    DEFAULT_QUICK = (("Привіт", "привіт"), ("Блокнот", "відкрий блокнот"), ("Що вмієш", "що ти вмієш"))

    def set_quick(self, labels):
        """Швидкі відповіді під чатом: None повертає стандартні кнопки."""
        while self.quick.count():
            it = self.quick.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        pairs = self.DEFAULT_QUICK if not labels else tuple((str(l), str(l)) for l in labels[:5])
        for label, cmd in pairs:
            b = QPushButton(label)
            b.setObjectName("chip")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=cmd: self._quick(c))
            self.quick.addWidget(b)
        self.quick.addStretch()

    def _quick(self, cmd):
        if self.parent_ball:
            self.parent_ball.handle_user_input(cmd)

    def set_busy(self, busy):
        """Поки Веріті думає, кнопка відправки стає «Стоп»."""
        self._busy = bool(busy)
        self.send_btn.setText("■" if self._busy else "→")
        self.send_btn.setToolTip("Зупинити відповідь" if self._busy else "")

    def pick_image(self):
        from PySide6.QtWidgets import QFileDialog
        from PySide6.QtGui import QImage
        path, _ = QFileDialog.getOpenFileName(self, "Обери фото", "", "Зображення (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            QToolTip.showText(self.attach_btn.mapToGlobal(self.attach_btn.rect().topLeft()), "Не вдалося відкрити файл", self)
            return
        self.image_pasted.emit(img)

    def send_message(self):
        if self._busy and not self.input_field.text().strip():
            self.stop_clicked.emit()
            return
        text = self.input_field.text().strip()
        if not text or not self.parent_ball:
            return
        self.input_field.clear()
        self.parent_ball.handle_user_input(text)

    def position_near(self, bx, by, bw, bh):
        screen = QApplication.primaryScreen().availableGeometry()
        w, h = self.width(), self.height()
        gap = 8
        x = bx + bw + gap
        if x + w > screen.right():
            x = bx - w - gap
        if x < screen.left():
            x = screen.left() + 10
        y = by + (bh - h) // 2
        y = max(screen.top() + 10, min(y, screen.bottom() - h - 10))
        self.move(int(x), int(y))



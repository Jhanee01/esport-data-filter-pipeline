"""Turnus státusz view: every block of the Battle day with its signal switch, and who plays there.

Left: the blocks of today's Battle day (venue × turnus) as card rows, like the Tippek view,
each with an ON/OFF button in the style of the Dashboard's turnus dots. OFF means the engine
sends no signal for that block's matches (see `block_filter`). Right: the players seen in the
selected block, with the number of days and matches and the last day they played there.

The layout and the widgets are the original tool's view. The original read the result CSVs and
switched its own bots; here the blocks come from the bundled schedule, the players from the
`matches` table, and the button drives the pipeline's block filter.
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..battle_day import today_battle_day
from ..schedule import Block, Schedule, block_players
from .combo_style import style_combo
from .compat import runtime

SESSION_COLORS = {"day": "#6ec532", "afternoon": "#FDB900", "night": "#4ab8c4"}
GOLD = "#FDB900"
LEAGUES = (("8min", "8 PERC"), ("12min", "12 PERC"))
WINDOWS = [(7, "Utolsó 7 nap"), (14, "Utolsó 14 nap"), (30, "Utolsó 30 nap"), (0, "Összes adat")]

# A row is the Tippek view's card (QFrame#card, drawn by the theme); selecting it only
# turns the border gold.
_ROW_SEL_QSS = "QFrame#card{border:2px solid #FDB900;}"
_HEAD_QSS = "color:#8a8d99;font-size:11px;font-weight:bold;letter-spacing:1px;background:transparent;"
# column widths, shared by the header and the rows
_W_T, _W_VENUE, _W_START, _W_SESS = 70, 150, 60, 90
_P_DAYS, _P_MATCH, _P_LAST = 70, 80, 100


def _btn_qss(on: bool, col: str) -> str:
    """The Dashboard's turnus dots: on = outlined in the session colour, off = red."""
    if on:
        return (
            f"QPushButton{{background-color:#0a1e0a;color:{col};border-radius:4px;"
            f"border:1px solid {col};font-weight:bold;padding:0 10px;}}"
            f"QPushButton:hover{{background-color:#123012;}}"
        )
    return (
        "QPushButton{background-color:#3a0808;color:#ff6b6b;border-radius:4px;"
        "border:2px solid #e03030;font-weight:bold;padding:0 10px;}"
        "QPushButton:hover{background-color:#4a0c0c;}"
    )


def _lbl(text: str = "", width: int = 0, color: str = "#e8e8e8", bold: bool = False, size: int = 12) -> QLabel:
    label = QLabel(text)
    label.setFont(QFont("Segoe UI Semibold" if bold else "Segoe UI", size))
    label.setStyleSheet(f"color:{color};background:transparent;border:none;")
    if width:
        label.setFixedWidth(width)
    return label


class _BlockRow(QFrame):
    clicked = Signal(object)  # (venue, turnus)
    toggled = Signal(object)  # (venue, turnus)

    def __init__(self, block: Block, parent=None):
        super().__init__(parent)
        self.key = (block.venue, block.turnus)
        self.session = block.session
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(52)
        col = SESSION_COLORS.get(block.session, "#aaa")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 6, 12, 6)
        row.setSpacing(8)
        row.addWidget(_lbl(f"T{block.turnus}", _W_T, col, bold=True, size=13))
        row.addWidget(_lbl(block.venue, _W_VENUE, "#d9d9d9"))
        row.addWidget(_lbl(block.start, _W_START, "#d9d9d9"))
        row.addWidget(_lbl(block.session, _W_SESS, col))
        row.addStretch()
        self.btn = QPushButton("")
        self.btn.setFixedHeight(28)
        self.btn.setMinimumWidth(90)
        self.btn.setFont(QFont("Segoe UI Semibold", 10))
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(lambda: self.toggled.emit(self.key))
        row.addWidget(self.btn)

    def set_state(self, on: bool) -> None:
        self.btn.setText("ON" if on else "OFF")
        self.btn.setStyleSheet(_btn_qss(on, SESSION_COLORS.get(self.session, "#6ec532")))
        tip = (
            "A stratégiák jelzést adhatnak erre a blokkra"
            if on
            else "Kikapcsolva: erre a blokkra nem megy jelzés"
        )
        self.btn.setToolTip(tip + "\nKattintás: váltás ON / OFF")

    def set_selected(self, selected: bool) -> None:
        self.setStyleSheet(_ROW_SEL_QSS if selected else "")

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(e)


def _player_row(name: str, days: int, matches: int, last: str) -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    frame.setFixedHeight(40)
    row = QHBoxLayout(frame)
    row.setContentsMargins(16, 4, 16, 4)
    row.addWidget(_lbl(name, 0, "#ffffff", bold=True), 1)
    for value, width in ((str(days), _P_DAYS), (str(matches), _P_MATCH)):
        label = _lbl(value, width, GOLD if width == _P_DAYS else "#d9d9d9", bold=(width == _P_DAYS))
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(label)
    label = _lbl(last, _P_LAST, "#8d8d9f")
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(label)
    return frame


def _scroll_list() -> tuple[QScrollArea, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea{border:none;background:transparent;}")
    inner = QWidget()
    inner.setStyleSheet("background:transparent;")
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(0, 0, 8, 0)
    lay.setSpacing(8)
    lay.addStretch()
    scroll.setWidget(inner)
    return scroll, lay


def _clear(lay: QVBoxLayout) -> None:
    while lay.count() > 1:  # the last item is the stretch
        item = lay.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class TurnusStatusView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._league = "8min"
        self._rows: dict[tuple[str, int], _BlockRow] = {}
        self._selected: tuple[str, int] | None = None
        self._last_day = ""  # the league's newest Battle day with results

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(12)

        # header
        hdr = QHBoxLayout()
        self.setObjectName("contentView")
        title = QLabel("Turnus státusz")
        title.setObjectName("viewTitle")
        title.setFont(QFont("Segoe UI Semibold", 16))
        hdr.addWidget(title)
        self.date_lbl = QLabel("")
        self.date_lbl.setStyleSheet("color:#8d8d9f;font-size:12px;")
        hdr.addSpacing(12)
        hdr.addWidget(self.date_lbl)
        hdr.addStretch()
        self.count_lbl = QLabel("")
        self.count_lbl.setStyleSheet("color:#8d8d9f;font-size:12px;")
        hdr.addWidget(self.count_lbl)
        hdr.addSpacing(16)
        self._league_btns: dict[str, QPushButton] = {}
        for key, text in LEAGUES:
            b = QPushButton(text)
            b.setFixedHeight(30)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_league(k))
            hdr.addWidget(b)
            self._league_btns[key] = b
        self._style_league_btns()
        root.addLayout(hdr)

        body = QHBoxLayout()
        body.setSpacing(20)

        # blocks
        left = QVBoxLayout()
        left.setSpacing(6)
        self._blocks_scroll, self._blocks_lay = _scroll_list()
        left.addWidget(self._blocks_scroll, 1)
        body.addLayout(left, 3)

        # players
        right = QVBoxLayout()
        right.setSpacing(6)
        top = QHBoxLayout()
        self.players_title = QLabel("")
        self.players_title.setStyleSheet(f"color:{GOLD};font-size:14px;font-weight:bold;")
        top.addWidget(self.players_title, 1)
        self.window_combo = QComboBox()
        for days, label in WINDOWS:
            self.window_combo.addItem(label, days)
        self.window_combo.setCurrentIndex(2)  # 30 days
        style_combo(self.window_combo)
        self.window_combo.currentIndexChanged.connect(lambda _: self._show_players())
        top.addWidget(self.window_combo)
        right.addLayout(top)
        phead = QHBoxLayout()
        phead.setContentsMargins(17, 0, 25, 0)
        for text, width, align in (
            ("JÁTÉKOS", 0, Qt.AlignmentFlag.AlignLeft),
            ("NAPOK", _P_DAYS, Qt.AlignmentFlag.AlignCenter),
            ("MECCSEK", _P_MATCH, Qt.AlignmentFlag.AlignCenter),
            ("UTOLJÁRA", _P_LAST, Qt.AlignmentFlag.AlignRight),
        ):
            label = QLabel(text)
            label.setStyleSheet(_HEAD_QSS)
            label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
            if width:
                label.setFixedWidth(width)
                phead.addWidget(label)
            else:
                phead.addWidget(label, 1)
        right.addLayout(phead)
        self._players_scroll, self._players_lay = _scroll_list()
        right.addWidget(self._players_scroll, 1)
        self.players_note = QLabel("")
        self.players_note.setStyleSheet("color:#8d8d9f;font-size:12px;")
        self.players_note.setWordWrap(True)
        right.addWidget(self.players_note)
        body.addLayout(right, 2)
        root.addLayout(body, 1)

        self._build_rows()
        self._show_players()

    # -- league ------------------------------------------------------------------------------

    def _style_league_btns(self) -> None:
        for key, b in self._league_btns.items():
            if key == self._league:
                b.setStyleSheet(
                    "QPushButton{background:#FDB900;color:#000;border:2px solid #FDB900;"
                    "padding:0 16px;font-size:12px;font-weight:600;border-radius:6px;}"
                )
            else:
                b.setStyleSheet(
                    "QPushButton{background:transparent;color:#FDB900;border:2px solid #FDB900;"
                    "padding:0 16px;font-size:12px;border-radius:6px;}"
                    "QPushButton:hover{background:rgba(253,185,0,0.15);}"
                )

    def _set_league(self, league: str) -> None:
        if league == self._league:
            return
        self._league = league
        self._style_league_btns()
        self._selected = None
        self._build_rows()
        self._show_players()

    def showEvent(self, e):
        # a new Battle day may have started, and results came in since the last visit
        super().showEvent(e)
        self._build_rows()
        self._show_players()

    # -- blocks ------------------------------------------------------------------------------

    def _build_rows(self) -> None:
        p = runtime.pipeline()
        day = today_battle_day()
        self.date_lbl.setText(f"Battle-nap: {day}")
        with p.lock:
            self._last_day = (
                p.conn.execute("SELECT MAX(battle_day) FROM matches WHERE format = ?", (self._league,)).fetchone()[0]
                or ""
            )
        _clear(self._blocks_lay)
        self._rows = {}
        for block in Schedule.bundled().blocks(day):
            if block.format != self._league:
                continue
            row = _BlockRow(block)
            row.clicked.connect(self._select)
            row.toggled.connect(self._toggle)
            self._blocks_lay.insertWidget(self._blocks_lay.count() - 1, row)
            self._rows[row.key] = row
        if self._selected in self._rows:
            self._rows[self._selected].set_selected(True)
        self._apply_states()

    def _apply_states(self) -> None:
        block_filter = runtime.pipeline().block_filter
        on_count = 0
        for (venue, turnus), row in self._rows.items():
            on = block_filter.is_on(venue, turnus)
            row.set_state(on)
            on_count += on
        self.count_lbl.setText(f"Bekapcsolt blokkok: {on_count} / {len(self._rows)}")

    def _toggle(self, key: tuple[str, int]) -> None:
        block_filter = runtime.pipeline().block_filter
        venue, turnus = key
        try:
            block_filter.set_on(venue, turnus, not block_filter.is_on(venue, turnus))
        except OSError as e:
            self._rows[key].btn.setToolTip(f"Mentési hiba: {e}")
            return
        self._apply_states()

    def _select(self, key: tuple[str, int]) -> None:
        if self._selected in self._rows:
            self._rows[self._selected].set_selected(False)
        self._selected = key
        if key in self._rows:
            self._rows[key].set_selected(True)
        self._show_players()

    # -- players -----------------------------------------------------------------------------

    def _since(self) -> str:
        """First Battle day of the chosen window, counted back from the newest day with results."""
        days = self.window_combo.currentData()
        if not days or not self._last_day:
            return ""
        return (date.fromisoformat(self._last_day) - timedelta(days=days - 1)).isoformat()

    def _show_players(self) -> None:
        _clear(self._players_lay)
        if self._selected is None:
            self.players_title.setText("Válassz egy blokkot a bal oldali listából")
            self.players_note.setText("")
            return
        venue, turnus = self._selected
        p = runtime.pipeline()
        with p.lock:
            players = block_players(p.conn, self._league, venue, turnus, self._since())
        self.players_title.setText(f"T{turnus} · {venue} — {len(players)} játékos")
        for name, days, matches, last in players:
            self._players_lay.insertWidget(self._players_lay.count() - 1, _player_row(name, days, matches, last))
        self.players_note.setText(
            "" if players else "Ebben az időszakban ebből a blokkból nincs eredmény az adatbázisban."
        )

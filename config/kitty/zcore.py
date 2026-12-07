from __future__ import annotations

__doc__ = """Pure workspace rules, running on Python 3.9 and inside kitty."""

import json
import urllib.parse

TICK = b"\x1b_zt\x1b\\"
RANK = ["", "idle", "working", "done", "error", "blocked"]
# zmx binds a socket at <its dir>/<name>, and macOS allows 103 bytes with 57 taken by the
# per-user temp folder. A longer name makes 'zmx attach' fail, so the new pane closes at once.
BASE_MAX = 30


def holder(cwd: str, home: str, unique: str) -> str:
    folder = cwd.rstrip("/").rsplit("/", 1)[-1]
    base = (
        "".join(
            c
            if c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-"
            else "-"
            for c in folder
        ).lower()[:BASE_MAX]
        or "-"
    )
    if cwd.rstrip("/") == home.rstrip("/"):
        base = "home"
    return base + "-" + unique


def label(text: str) -> str:
    """A zmx label value: zmx set takes only [a-zA-Z0-9-_.] (1.0.1). bin/zpick-rows decodes it."""
    return text.encode().hex()


def answer(name: str, pi_session: str, host: str = "", directory: str = "") -> bytes:
    """A pane without a host gets the 4-field answer older zshells read."""
    fields = [pi_session] + ([host, directory] if host else [])
    return (
        ": zq "
        + urllib.parse.quote(name, safe="")
        + "".join(" " + (urllib.parse.quote(f, safe="") if f else "-") for f in fields)
        + "\n"
    ).encode()


def worst(states: list[str]) -> str:
    return max(states, key=lambda s: RANK.index(s) if s in RANK else 0, default="")


def cwd_of(report: bytes | str | None, fallback: str) -> str:
    if isinstance(report, bytes):
        report = report.decode("utf-8", errors="replace")
    if not report:
        return fallback
    scheme, separator, rest = report.partition("://")
    if not separator or scheme not in ("kitty-shell-cwd", "file"):
        return fallback
    _, slash, tail = rest.partition("/")
    if not slash:
        return fallback
    path = slash + tail
    return urllib.parse.unquote(path) if scheme == "file" else path


def view(panes: list[dict]) -> dict:
    spaces, agents, tabs, states = {}, [], [], {}
    for pane in panes:
        if not tabs or tabs[-1][0].get("tab", 0) != pane.get("tab", 0):
            tabs.append([])
        tabs[-1].append(pane)
    for tab in tabs:
        members = [p for p in tab if p.get("vars", {}).get("role") != "sidebar"]
        name = members[0].get("session", "") if members else ""
        if not name:
            continue
        if name not in spaces:
            states[name] = []
            spaces[name] = dict(
                name=name, tabs=0, cwd=members[0].get("cwd", ""), shown="", state=""
            )
        space = spaces[name]
        space["tabs"] += 1
        space["shown"] = space["shown"] or next(
            (
                p.get("vars", {}).get("ws_name")
                for p in tab
                if p.get("vars", {}).get("ws_name")
            ),
            "",
        )
        for pane in members:
            records = pane.get("status", [])
            pane_states = [r.get("state", "") for r in records]
            state = worst(pane_states)
            states[name].extend(pane_states)
            space["state"] = worst(states[name])
            if records:
                variables = pane.get("vars", {})
                agents.append(
                    dict(
                        pane=pane.get("id", 0),
                        space=name,
                        tab=space["tabs"],
                        app=records[0].get("app") or "agent",
                        state=state,
                        model=variables.get("pi_model", ""),
                        ctx=variables.get("pi_ctx", ""),
                        tab_id=pane.get("tab", 0),
                        active=bool(pane.get("active", False)),
                    )
                )
    return {"spaces": list(spaces.values()), "agents": agents}


# The top row (tab_bar.py). State words follow kitty's program status (OSC 7501).
WORDS = {
    "working": "working",
    "blocked": "needs input",
    "done": "done",
    "error": "error",
}
# Fullest first: (workspace segment form, title cells of the other tabs, of the active tab).
# 0 keeps the whole title; the state word is never dropped.
LEVELS = ((0, 0, 0), (0, 20, 0), (0, 12, 0), (1, 12, 24), (1, 6, 16))


def segment(view: dict, current: str) -> list[str]:
    """The row's workspace segment, fullest form first: its cmd+alt number and name, then the
    number alone. None outside a workspace."""
    names = [s.get("name", "") for s in view.get("spaces", [])]
    if not current or current not in names:
        return []
    number = names.index(current) + 1
    shown = view["spaces"][number - 1].get("shown") or current
    return [f" {number} {shown} ", f" {number} "]


def contrast(a: int, b: int) -> float:
    """WCAG contrast ratio of two 0xRRGGBB colours, 1 to 21."""

    def luminance(colour: int) -> float:
        channels = [(colour >> shift & 255) / 255 for shift in (16, 8, 0)]
        linear = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            for c in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    x, y = luminance(a), luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def ink(background: int) -> int:
    """Black or white, whichever reads better on background."""
    return 0 if contrast(0, background) >= contrast(0xFFFFFF, background) else 0xFFFFFF


def legible(colour: int, background: int, toward: int, ratio: float = 4.5) -> int:
    """colour, blended toward toward in tenths until it reaches ratio on background."""
    for step in range(11):
        mixed = 0
        for shift in (16, 8, 0):
            a, b = colour >> shift & 255, toward >> shift & 255
            mixed |= round(a + (b - a) * step / 10) << shift
        if contrast(mixed, background) >= ratio:
            return mixed
    return toward


def records_of(pane: dict) -> list[dict]:
    """A pane's program status records, the malformed ones left out: the row is drawn inside
    kitty's tab bar, and an exception there drops it to plain tabs."""
    return [r for r in pane.get("status") or [] if isinstance(r, dict)]


def tab_states(panes: list[dict]) -> dict:
    """Each tab's worst program state, by tab id; sidebars are not counted."""
    states: dict = {}
    for pane in panes:
        if pane.get("vars", {}).get("role") != "sidebar":
            states.setdefault(pane.get("tab", 0), []).extend(
                r.get("state", "") for r in records_of(pane)
            )
    return {tab: worst(found) for tab, found in states.items()}


def cut(text: str, cells: int, width=len) -> str:
    """text in at most cells cells, measured by width (kitty's wcswidth: CJK and emoji take
    two), its tail replaced by an ellipsis when it is longer. 0 keeps it whole."""
    if not cells or width(text) <= cells:
        return text
    while text and width(text) > cells - 1:
        text = text[:-1]
    return text + "…"


# Pane badge: Codicons split_horizontal and Material Design arrow_expand_all.
PANE_SPLIT, PANE_ZOOM = "\ueb56", "\U000f004c"
PANE_DIGITS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def pane_marks(groups: int, stacked: bool) -> tuple[str, str]:
    """Full and compact badge; one group needs neither badge."""
    if groups <= 1:
        return "", ""
    glyph = PANE_ZOOM if stacked else PANE_SPLIT
    return glyph + str(groups).translate(PANE_DIGITS), glyph


def fit(columns: int, forms: list, tabs: list, clock: str, width=len) -> tuple:
    """The fullest segment form and tab labels ('title · state word') that leave the clock room.

    kitty caps each tab at its share of the row, counting the segment as part of tab 1, and cuts
    with an ellipsis, which would take the state word; so the labels are shortened here first.
    tabs: id, title, state, active, extra (cells kitty's template adds), and optional
    full/compact marks. Their SGR colour is zero-width under kitty's wcswidth.
    """
    room = columns - width(f" {clock} ") - 1 - len(tabs)  # a cell of slack per tab
    lead, labels = "", {}
    for form, cells, active_cells in LEVELS:
        lead = forms[min(form, len(forms) - 1)] if forms else ""
        labels = {
            tab["id"]: " · ".join(
                part
                for part in (
                    cut(tab["title"], active_cells if tab["active"] else cells, width),
                    WORDS.get(tab["state"], ""),
                )
                if part
            )
            for tab in tabs
        }
        # The segment closes with a wedge and a space; kitty adds two spaces and a separator.
        used = (width(lead) + 2 if lead else 0) + sum(
            width(labels[tab["id"]]) + 3 + tab["extra"] for tab in tabs
        )
        for variant in (0, 1):
            marks = {
                tab["id"]: tab["marks"][variant] for tab in tabs if tab.get("marks")
            }
            if used + sum(1 + width(mark) for mark in marks.values() if mark) <= room:
                return lead, {
                    ident: f"{label} {marks[ident]}" if marks.get(ident) else label
                    for ident, label in labels.items()
                }
        if used <= room:
            return lead, labels
    return lead, labels


def buffers(value: str) -> list:
    """nvim's buffer list from the user variable nvim_buffers: 'state:name|state:name', state c
    (current), v (shown in another split) or h (hidden), with + after it when modified.
    Anything else is no list, so the row draws nothing for it."""
    items = []
    for item in value.split("|") if isinstance(value, str) and value else []:
        state, colon, name = item.partition(":")
        if (
            not colon
            or not name
            or state not in ("c", "v", "h", "c+", "v+", "h+")
            or not name.isprintable()
        ):
            return []
        items.append((state, name))
    return items


def published(panes: list[dict]) -> list:
    """What the row shows at its right end for the active tab, as (text, weight), weight bold
    for the item that stays when the row is narrow, plain or dim otherwise. nvim's buffers
    when nvim has focus or the focused pane runs no agent (dim then); else the agent's
    app · model · ctx, then its state word and question."""
    members = [p for p in panes if p.get("vars", {}).get("role") != "sidebar"]
    active = next((p for p in members if p.get("active")), None)
    if active is None:
        return []
    records = records_of(active)
    nvim = next(
        (
            p
            for p in [active] + members
            if buffers(p.get("vars", {}).get("nvim_buffers", ""))
        ),
        None,
    )
    if nvim is not None and (nvim is active or not records):
        return [
            (
                name + (" ●" if state.endswith("+") else ""),
                "dim"
                if nvim is not active or state[0] == "h"
                else ("bold" if state[0] == "c" else "plain"),
            )
            for state, name in buffers(nvim["vars"]["nvim_buffers"])
        ]
    if not records:
        return []
    record = max(
        records,
        key=lambda r: (
            RANK.index(r.get("state", "")) if r.get("state", "") in RANK else 0
        ),
    )
    variables = active.get("vars", {})
    about = " · ".join(
        part
        for part in (
            record.get("app") or "agent",
            variables.get("pi_model", ""),
            "ctx " + variables["pi_ctx"] if variables.get("pi_ctx") else "",
        )
        if part
    )
    items = [(about, "plain")]
    word = WORDS.get(record.get("state", ""), "")
    if word:
        items.append(
            (word + (f": {record['msg']}" if record.get("msg") else ""), "bold")
        )
    return items


def right(items: list, clock: str, room: int, width=len) -> list:
    """The right end's cells in the room the tabs left: every item, then the bold ones alone,
    then the clock alone, then nothing. Cells are split by a one-cell rule."""
    for candidate in (items, [item for item in items if item[1] == "bold"], []):
        cells = [(f" {text} ", weight) for text, weight in candidate]
        cells.append((f" {clock} ", "dim"))
        if sum(width(text) for text, _ in cells) + len(cells) - 1 + 1 <= room:
            return cells
    return []


def line(view: dict, session: str, tab: int) -> bytes:
    agents = [
        dict(
            {k: v for k, v in a.items() if k not in ("tab_id", "active")},
            on=a.get("tab_id") == tab and bool(a.get("active", False)),
        )
        for a in view.get("agents", [])
    ]
    obj = dict(v=1, current=session, spaces=view.get("spaces", []), agents=agents)
    return (
        b"\x1b_zv"
        + json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        + b"\x1b\\"
    )


def intent(view: dict, current: str, words: list[str]) -> list[tuple]:
    spaces = [s.get("name", "") for s in view.get("spaces", [])]
    agents = view.get("agents", [])
    if len(words) == 1 and words[0] in ("next", "prev") and spaces:
        index = spaces.index(current) if current in spaces else 0
        return [
            ("goto", spaces[(index + (1 if words[0] == "next" else -1)) % len(spaces)])
        ]
    if len(words) != 2:
        return []
    command, value = words
    if command == "space":
        return [("goto", value)] if value in spaces else []
    if command not in ("switch", "agent", "pane"):
        return []
    try:
        number = int(value)
    except ValueError:
        return []
    if command == "switch":
        return [("goto", spaces[number - 1])] if 1 <= number <= len(spaces) else []
    if command == "agent":
        agent = agents[number - 1] if 1 <= number <= len(agents) else None
    else:
        agent = next((a for a in agents if a.get("pane") == number), None)
    if agent is None:
        return []
    space, pane = agent.get("space", ""), agent.get("pane")
    if not space or not isinstance(pane, int):
        return []
    return ([] if space == current else [("goto", space)]) + [("focus", pane)]

"""Tab bar (tab_bar_style custom): the top row. Left to right: the workspace segment (its cmd+alt
number and name, in the accent colour), kitty's powerline tabs labelled 'title · state word',
what the active tab's program published (nvim's buffers, or an agent's model, context and
question), then the time. The labels are fitted in zcore.fit; the published items give way first.

kitty runs this file itself. Not a documented API, checked against kitty 0.51.1 by workspaces.py's
INTERNALS and FUNCTIONS (tests/test_workspaces.py runs that check on the installed kitty):
draw_tab_with_powerline and the draw arguments, TabBarData._replace, DrawData.tab_fg,
Boss.tab_for_id, Tab.tab_manager_ref, TabManager.tab_bar, TabBar.last_laid_out_tabs, get_options
and wcswidth. A failing draw_tab makes kitty log the error and fall back to its own style.
workspaces.py redraws the bar each minute and when a pane publishes a variable the row shows.
"""

import os
import re
import sys
import time

FOLDER = os.path.dirname(os.path.abspath(__file__))
if FOLDER not in sys.path:
    sys.path.insert(0, FOLDER)
import zcore
import zkitty
from kitty.fast_data_types import Color, get_boss, get_options, wcswidth
from kitty.tab_bar import as_rgb, draw_tab_with_powerline

WEDGE = "\ue0b0"
# Set as the first tab is drawn; kitty draws the tabs in order, in its layout pass too.
_panes: list = []
_lead = ""
_labels: dict = {}
_active = 0  # the bar's active tab


def clock() -> str:
    return time.strftime("%I:%M %p", time.localtime()).lstrip("0")  # 6:38 PM


def laid_out(tab) -> list:
    """The tabs kitty is laying out in this tab's bar."""
    owner = get_boss().tab_for_id(tab.tab_id)
    manager = owner.tab_manager_ref() if owner is not None else None
    return list(manager.tab_bar.last_laid_out_tabs) if manager is not None else [tab]


def extra(tab, state: str) -> int:
    """Cells kitty.conf's title template adds for kitty's program status symbol."""
    return 3 if state not in ("", "idle") else 0


def pane_marks(tab, draw_data, host) -> tuple[str, str]:
    marks = zcore.pane_marks(tab.num_window_groups, tab.layout_name == "stack")
    if not marks[0]:
        return marks
    background = int(draw_data.tab_fg(tab) if host else draw_data.tab_bg(tab))
    colour = zcore.legible(background, background, zcore.ink(background))
    sgr = f"\x1b[38:2:{colour >> 16 & 255}:{colour >> 8 & 255}:{colour & 255}m"
    # The template restores the foreground after {title}.
    return sgr + marks[0], sgr + marks[1]


def plain(template):
    """A title template with its colours (fmt.fg.color6, fmt.fg.red ...) made the tab's own."""
    return template and re.sub(r"fmt\.fg\.(?!tab\b)\w+", "fmt.fg.tab", template)


def draw_segment(draw_data, screen) -> None:
    """The workspace segment. Tab 1's cell starts here, so a click on it goes to that tab. Its
    wedge sits on the first tab's colour, so the segment runs straight into it."""
    tab_fg, tab_bg, bold = screen.cursor.fg, screen.cursor.bg, screen.cursor.bold
    accent = as_rgb(int(get_options().color6))
    screen.cursor.fg, screen.cursor.bg, screen.cursor.bold = (
        as_rgb(int(draw_data.default_bg)),
        accent,
        True,
    )
    screen.draw(_lead)
    screen.cursor.fg, screen.cursor.bg, screen.cursor.bold = accent, tab_bg, False
    screen.draw(WEDGE)
    screen.cursor.fg, screen.cursor.bold = tab_fg, bold
    screen.draw(" ")


def draw_right(draw_data, screen) -> None:
    items = zcore.published([p for p in _panes if p.get("tab") == _active])
    cells = zcore.right(items, clock(), screen.columns - screen.cursor.x, wcswidth)
    if not cells:
        return
    background = int(draw_data.default_bg)
    colours = dict(
        bold=as_rgb(int(get_options().color6)),
        plain=as_rgb(int(get_options().foreground)),
        # The theme's inactive tab colour, lifted toward the text colour to 4.5:1.
        dim=as_rgb(
            zcore.legible(
                int(draw_data.inactive_fg), background, int(get_options().foreground)
            )
        ),
    )
    screen.cursor.x = screen.columns - (
        sum(wcswidth(text) for text, _ in cells) + len(cells) - 1
    )
    screen.cursor.bg = as_rgb(int(draw_data.default_bg))
    for position, (text, weight) in enumerate(cells):
        if position:
            screen.cursor.fg, screen.cursor.bold = colours["dim"], False
            screen.draw("│")
        screen.cursor.fg, screen.cursor.bold = colours[weight], weight == "bold"
        screen.draw(text)
    screen.cursor.bold = False


def draw_tab(
    draw_data, screen, tab, before, max_tab_length, index, is_last, extra_data
):
    global _panes, _lead, _labels, _active
    tab_data = draw_data
    host = zkitty.instance_host()
    if host:
        # Tabs drawn light: the text is black or white, whichever reads on each, and the
        # title template's palette colours (meant for dark tabs) become that text colour.
        background = int(draw_data.tab_fg(tab))
        screen.cursor.fg = as_rgb(zcore.ink(background))
        screen.cursor.bg = as_rgb(background)

        # Colors, not ints: kitty's soft separator between two inactive tabs calls
        # Color.contrast on them, and a TypeError there falls back to its fade tabs.
        def colour(value: int):
            return Color(value >> 16 & 255, value >> 8 & 255, value & 255)

        tab_data = draw_data._replace(
            active_fg=colour(zcore.ink(int(draw_data.active_fg))),
            active_bg=draw_data.active_fg,
            inactive_fg=colour(zcore.ink(int(draw_data.inactive_fg))),
            inactive_bg=draw_data.inactive_fg,
            title_template=plain(draw_data.title_template),
            active_title_template=plain(draw_data.active_title_template),
        )
    start = screen.cursor.x
    if index == 1:
        tabs = laid_out(tab)
        _panes = zkitty.snapshot(get_boss(), with_cwd=False)
        states = zcore.tab_states(_panes)
        _active = next((t.tab_id for t in tabs if t.is_active), 0)
        _lead, _labels = zcore.fit(
            screen.columns,
            zcore.segment(zcore.view(_panes), tab.active_session_name),
            [
                {
                    "id": t.tab_id,
                    "title": t.title,
                    "state": states.get(t.tab_id, ""),
                    "active": t.is_active,
                    "extra": extra(t, states.get(t.tab_id, "")),
                    "marks": pane_marks(t, draw_data, host),
                }
                for t in tabs
            ],
            clock(),
            wcswidth,
        )
        if _lead:
            draw_segment(draw_data, screen)
    lead = screen.cursor.x - start
    end = draw_tab_with_powerline(
        tab_data,
        screen,
        tab._replace(title=_labels.get(tab.tab_id, tab.title)),
        before + lead,
        max(4, max_tab_length - lead),
        index,
        is_last,
        extra_data,
    )
    if (
        is_last and not extra_data.for_layout
    ):  # a layout pass measures tabs; the right end is not one
        draw_right(draw_data, screen)
    return end

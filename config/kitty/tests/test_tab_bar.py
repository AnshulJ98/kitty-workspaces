"""tab_bar.py: kitty's powerline tabs plus the workspace number and time at the right end."""

import importlib.util
import re
import sys
import time
import types
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True  # config/kitty is kitty's live config folder
KITTY_DIR = Path(__file__).resolve().parents[1]


class Cursor:
    x, fg, bg, bold = 0, 0, 0, False


class Screen:
    def __init__(self, columns):
        self.columns, self.cursor, self.cells = columns, Cursor(), [" "] * columns
        self.drawn = []  # (text, fg, bg) as each piece was drawn

    def draw(self, text):
        self.drawn.append((text, self.cursor.fg, self.cursor.bg))
        for ch in text:
            self.cells[self.cursor.x] = ch
            self.cursor.x += 1

    def line(self):
        return "".join(self.cells)


def powerline(
    draw_data, screen, tab, before, max_tab_length, index, is_last, extra_data
):
    screen.draw(f" {tab.title} ")
    return screen.cursor.x


class Tab(types.SimpleNamespace):
    """kitty's TabBarData, the fields tab_bar.py reads."""

    tab_id = 0
    num_window_groups = 1
    layout_name = "splits"

    def _replace(self, **changes):
        return Tab(**{**vars(self), **changes})


class Color(namedtuple("Color", "red green blue")):
    """kitty's Color: contrast() raises TypeError for anything that is not a Color."""

    def __int__(self):
        return self.red << 16 | self.green << 8 | self.blue

    def contrast(self, other):
        if not isinstance(other, Color):
            raise TypeError("Not a Color")
        return 1.0


def rgb(value):
    return Color(value >> 16 & 255, value >> 8 & 255, value & 255)


class Draw(
    namedtuple(
        "Draw",
        "active_fg active_bg inactive_fg inactive_bg default_bg title_template"
        " active_title_template",
        defaults=("", None),
    )
):
    def tab_fg(self, tab):
        return self.active_fg if tab.is_active else self.inactive_fg

    def tab_bg(self, tab):
        return self.active_bg if tab.is_active else self.inactive_bg


class Boss(str):
    """get_boss(): equal to "boss"; an empty kitty, so a bar lays out only the tab drawn."""

    all_tabs = ()

    def tab_for_id(self, tab_id):
        return None


def load():
    kitty = types.ModuleType("kitty")
    fast = types.ModuleType("kitty.fast_data_types")
    fast.get_boss = lambda: Boss("boss")
    fast.Color = Color
    fast.get_options = lambda: types.SimpleNamespace(color6=6, foreground=15)
    fast.wcswidth = len
    bar = types.ModuleType("kitty.tab_bar")
    bar.draw_tab_with_powerline = powerline
    bar.as_rgb = lambda x: x
    modules = {"kitty": kitty, "kitty.fast_data_types": fast, "kitty.tab_bar": bar}
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location(
            "tab_bar_test", KITTY_DIR / "tab_bar.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


# The theme in use (void-ink), as the row sees it: kitty's tab colours, the bar background and
# the palette entries kitty.conf's title templates name.
THEME = dict(
    active_fg=0xD8D1C9,
    active_bg=0x363532,
    inactive_fg=0x6F6B68,
    inactive_bg=0x100F0E,
    default_bg=0x100F0E,
    foreground=0xD8D1C9,
    palette={1: 0xFF6856, 2: 0xAFEA7B, 3: 0xF5DF76, 5: 0xE4A3DF, 6: 0x22D3B1},
)


def luminance(colour):
    channels = [(colour >> shift & 255) / 255 for shift in (16, 8, 0)]
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a, b):
    x, y = luminance(a), luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def templates():
    text = (KITTY_DIR / "kitty.conf").read_text()
    found = dict(re.findall(r'^(\w*tab_title_template)\s+"(.*)"$', text, re.M))
    return found["tab_title_template"], found["active_tab_title_template"]


def panes():
    return [
        dict(id=1, tab=10, session="a", cwd="", vars={}, status=[], active=True),
        dict(id=2, tab=20, session="b", cwd="", vars={}, status=[], active=True),
    ]


class TabBarTests(unittest.TestCase):
    def setUp(self):
        self.bar = load()
        self.data = types.SimpleNamespace(inactive_fg=7, default_bg=0)
        self.tabs = [
            Tab(tab_id=10, title="one", is_active=False, active_session_name="b"),
            Tab(tab_id=20, title="two", is_active=True, active_session_name="b"),
        ]

    def draw(self, screen, for_layout):
        extra = types.SimpleNamespace(for_layout=for_layout)
        ends = []
        for i, tab in enumerate(self.tabs):
            ends.append(
                self.bar.draw_tab(
                    self.data,
                    screen,
                    tab,
                    screen.cursor.x,
                    99,
                    i + 1,
                    i == len(self.tabs) - 1,
                    extra,
                )
            )
        return ends

    def test_workspace_segment_leads_and_the_time_ends_the_row(self):
        screen = Screen(40)
        with (
            patch.object(self.bar.zkitty, "snapshot", return_value=panes()) as snapshot,
            patch.object(self.bar.time, "strftime", return_value="14:31"),
            patch.object(self.bar, "laid_out", return_value=self.tabs),
        ):
            self.assertEqual(self.draw(screen, True), [12, 17])
            self.assertEqual(
                screen.line().rstrip(), " 2 b \ue0b0  one  two"
            )  # a layout pass measures the segment with tab 1, and has no right end
            snapshot.assert_called_once_with("boss", with_cwd=False)
            screen = Screen(40)
            self.assertEqual(
                self.draw(screen, False), [12, 17]
            )  # tab extents unchanged
        self.assertEqual(screen.line(), " 2 b \ue0b0  one  two".ljust(33) + " 14:31 ")
        dim = self.bar.zcore.legible(7, 0, 15)  # inactive_fg lifted toward foreground
        self.assertEqual((screen.cursor.fg, screen.cursor.bg), (dim, 0))
        self.assertEqual(snapshot.call_count, 2)  # once a pass, on tab 1

    def test_host_inverts_only_tabs_and_local_passes_data_untouched(self):
        data = Draw(rgb(0xABCDEF), rgb(1), rgb(0x123456), rgb(2), rgb(3))
        self.data = data
        for host in ("box", ""):
            screen = Screen(40)
            with (
                patch.object(self.bar.zkitty, "instance_host", return_value=host),
                patch.object(self.bar.zkitty, "snapshot", return_value=panes()),
                patch.object(
                    self.bar, "draw_tab_with_powerline", wraps=powerline
                ) as draw,
            ):
                self.draw(screen, False)
            for call in draw.call_args_list:
                passed = call.args[0]
                if host:
                    # Black text on the light 0xABCDEF, white on the dark 0x123456.
                    self.assertEqual(
                        passed,
                        data._replace(
                            active_fg=Color(0, 0, 0),
                            active_bg=data.active_fg,
                            inactive_fg=Color(255, 255, 255),
                            inactive_bg=data.inactive_fg,
                        ),
                    )
                    # kitty's soft separator between two inactive tabs calls Color.contrast on
                    # these; an int there raises and kitty falls back to its fade tabs.
                    for field in passed._fields[:5]:  # the colours
                        self.assertIsInstance(getattr(passed, field), Color, field)
                    passed.inactive_bg.contrast(passed.inactive_fg)
                else:
                    self.assertIs(passed, data)
            dim = self.bar.zcore.legible(
                int(data.inactive_fg), int(data.default_bg), 15
            )
            self.assertEqual(
                (screen.cursor.fg, screen.cursor.bg), (dim, int(data.default_bg))
            )
            self.assertEqual(self.data, data)

    def test_powerline_sees_host_cursor_colours_and_local_cursor_is_untouched(self):
        data = Draw(0xABCDEF, 1, 0x123456, 2, 3)
        for host in ("box", ""):
            for active in (True, False):
                with self.subTest(host=host, active=active):
                    screen = Screen(40)
                    screen.cursor.fg, screen.cursor.bg = 41, 42
                    tab = Tab(
                        tab_id=10,
                        title="one",
                        is_active=active,
                        active_session_name="a",
                    )
                    # tab_fg can include per-tab overrides, not just the theme's fg.
                    colour = 0x987654 if active else 0x654321
                    seen = []

                    def draw(*args):
                        seen.append((screen.cursor.fg, screen.cursor.bg))
                        return powerline(*args)

                    with (
                        patch.object(
                            self.bar.zkitty, "instance_host", return_value=host
                        ),
                        patch.object(Draw, "tab_fg", return_value=colour) as tab_fg,
                        patch.object(
                            self.bar, "as_rgb", side_effect=lambda c: (c << 8) | 2
                        ),
                        patch.object(
                            self.bar, "draw_tab_with_powerline", side_effect=draw
                        ),
                    ):
                        self.bar.draw_tab(
                            data,
                            screen,
                            tab,
                            0,
                            30,
                            1,
                            False,
                            types.SimpleNamespace(for_layout=False),
                        )
                    text = (
                        0 if active else 0xFFFFFF
                    )  # what reads on 0x987654 / 0x654321
                    self.assertEqual(
                        seen,
                        [((text << 8) | 2, (colour << 8) | 2)] if host else [(41, 42)],
                    )
                    if host:
                        tab_fg.assert_called_once_with(tab)
                    else:
                        tab_fg.assert_not_called()

    def pieces(self, host):
        """(what, fg, bg) for each piece of text the row draws in THEME: the program status
        glyph, every colour the title template names, and the right end's buffers and clock."""
        t, out = THEME, []
        inactive, active = templates()
        data = Draw(*(rgb(t[k]) for k in Draw._fields[:5]), inactive, active)
        nvim = dict(panes()[0], vars={"nvim_buffers": "c:a.py|v+:b.py|h:c.py"})
        for is_active in (True, False):
            where = "active" if is_active else "inactive"
            screen = Screen(80)
            # kitty sets the tab's own colours before it calls draw_tab.
            screen.cursor.fg = t[where + "_fg"]
            screen.cursor.bg = t[where + "_bg"]
            tab = Tab(
                tab_id=10, title="π x", is_active=is_active, active_session_name="a"
            )
            seen = []

            def draw(passed, scr, *rest):
                seen.append((passed, scr.cursor.fg, scr.cursor.bg))
                powerline(passed, scr, *rest)
                seen.append(len(scr.drawn))
                return scr.cursor.x

            with (
                patch.object(self.bar.zkitty, "instance_host", return_value=host),
                patch.object(self.bar.zkitty, "snapshot", return_value=[nvim]),
                patch.object(self.bar, "draw_tab_with_powerline", side_effect=draw),
                patch.object(
                    self.bar,
                    "get_options",
                    return_value=types.SimpleNamespace(
                        color6=t["palette"][6], foreground=t["foreground"]
                    ),
                ),
                patch.object(self.bar, "clock", return_value="2:38 PM"),
            ):
                self.bar.draw_tab(
                    data,
                    screen,
                    tab,
                    0,
                    40,
                    1,
                    True,
                    types.SimpleNamespace(for_layout=False),
                )
            (passed, fg, bg), after = seen
            template = (
                passed.active_title_template if is_active else passed.title_template
            )
            tab_fg = int(passed.active_fg if is_active else passed.inactive_fg)
            tab_bg = int(passed.active_bg if is_active else passed.inactive_bg)
            out.append((where + " status glyph", fg, bg))
            for name in sorted(set(re.findall(r"fmt\.fg\.(\w+)", template))):
                colour = tab_fg if name == "tab" else t["palette"][int(name[5:])]
                out.append((f"{where} title {name}", colour, tab_bg))
            if is_active:  # the right end is the active tab's
                out += [
                    ("right " + text.strip(), f, b)
                    for text, f, b in screen.drawn[after:]
                    if text.strip() and text != "│"
                ]
        return out

    def test_every_piece_of_the_inverted_row_reaches_4_5_to_1(self):
        # The winpc row draws tabs light; kitty.conf's title colours (cyan π, yellow pane
        # marker, green ✓ ...) are for a dark tab and went unreadable there.
        pieces = self.pieces("box")
        self.assertIn("right 2:38 PM", [what for what, _, _ in pieces])
        low = [
            (what, hex(fg), hex(bg), round(contrast(fg, bg), 2))
            for what, fg, bg in pieces
            if contrast(fg, bg) < 4.5
        ]
        self.assertEqual(low, [])

    def test_right_end_of_the_local_row_reaches_4_5_to_1(self):
        right = [p for p in self.pieces("") if p[0].startswith("right ")]
        self.assertEqual(len(right), 4)  # three buffers and the clock
        low = [
            (what, round(contrast(fg, bg), 2))
            for what, fg, bg in right
            if contrast(fg, bg) < 4.5
        ]
        self.assertEqual(low, [])

    def test_clock_is_12_hour_without_seconds(self):
        for hour, expected in [
            (18, "6:38 PM"),
            (9, "9:38 AM"),
            (0, "12:38 AM"),
            (12, "12:38 PM"),
        ]:
            moment = time.struct_time((2026, 11, 13, hour, 38, 3, 4, 317, 0))
            with patch.object(self.bar.time, "localtime", return_value=moment):
                self.assertEqual(self.bar.clock(), expected)

    def test_outside_a_workspace_only_the_time_and_no_room_draws_nothing(self):
        for tab in self.tabs:
            tab.active_session_name = ""
        with (
            patch.object(self.bar.zkitty, "snapshot", return_value=panes()),
            patch.object(self.bar.time, "strftime", return_value="14:31"),
            patch.object(self.bar, "laid_out", return_value=self.tabs),
        ):
            screen = Screen(20)
            self.draw(screen, False)
            self.assertEqual(screen.line(), " one  two".ljust(13) + " 14:31 ")
            for tab in self.tabs:
                tab.active_session_name = "b"
            screen = Screen(
                19
            )  # the segment shrinks to its number; ' 14:31 ' then needs 8 of the 4 cells left
            self.draw(screen, False)
            self.assertEqual(screen.line().rstrip(), " 2 \ue0b0  one  two")


if __name__ == "__main__":
    unittest.main()

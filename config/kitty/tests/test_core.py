"""Table-driven tests for the pure workspace core."""

import ast
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
CORE_PATH = Path(__file__).resolve().parents[1] / "zcore.py"
spec = importlib.util.spec_from_file_location("zcore", CORE_PATH)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


def pane(id, tab, session, **extra):
    return dict(
        dict(
            id=id,
            tab=tab,
            session=session,
            cwd="/first",
            vars={},
            status=[],
            active=False,
        ),
        **extra,
    )


def snapshot():
    return core.view(
        [
            pane(
                1,
                10,
                "ignored",
                vars={"role": "sidebar", "ws_name": "Alpha"},
                status=[{"state": "blocked"}],
            ),
            pane(2, 10, "a", status=[{"state": "idle"}], active=True),
            pane(
                3,
                10,
                "other",
                status=[
                    {"state": "working", "app": None},
                    {"state": "error", "app": "ignored"},
                ],
                vars={"pi_model": "model", "pi_ctx": "42"},
            ),
            pane(4, 20, "b", cwd="/second", status=[{"state": "done", "app": ""}]),
            pane(
                5,
                30,
                "a",
                cwd="/not-first",
                status=[{"state": "blocked", "app": "pi"}],
                active=True,
                vars={"ws_name": "Later"},
            ),
            pane(6, 30, ""),
            pane(
                7, 40, "skip", vars={"role": "sidebar"}, status=[{"state": "blocked"}]
            ),
            pane(8, 50, "", status=[{"state": "blocked"}]),
            pane(9, 50, "skip", status=[{"state": "blocked"}]),
        ]
    )


class CoreTests(unittest.TestCase):
    def test_holder(self):
        for cwd, expected in [
            ("/Users/a/Dev/My Repo", "my-repo-U"),
            ("/Users/a", "home-U"),
            ("/", "--U"),
            ("", "--U"),
            ("/x/My Repo/", "my-repo-U"),
            ("/x/a.b_c+d", "a.b_c-d-U"),
            ("/x/Ä Z", "--z-U"),
        ]:
            with self.subTest(cwd=cwd):
                self.assertEqual(core.holder(cwd, "/Users/a", "U"), expected)

    def test_holder_fits_a_zmx_socket_path_on_macos(self):
        # zmx binds <dir>/<name>; macOS allows 103 bytes and its per-user temp folder is fixed-length.
        directory = "/var/folders/vj/vd1_qxf96633zxvwp1rmv07r0000gn/T/zmx-501"
        for cwd in ("/x/observability", "/x/" + "long-folder-name" * 8, "/Users/a"):
            with self.subTest(cwd=cwd):
                name = core.holder(cwd, "/Users/a", "0123456789ab")
                self.assertLessEqual(len(directory + "/" + name), 103)
                self.assertTrue(name.endswith("-0123456789ab"))
        self.assertEqual(
            core.holder("/x/observability", "/Users/a", "0123456789ab"),
            "observability-0123456789ab",
        )

    def test_label_fits_what_zmx_set_accepts(self):
        # zmx 1.0.1 rejects label values outside [a-zA-Z0-9-_.]; bin/zpick-rows decodes these
        for text in ("dotfiles-6", "my space", "π - dotfiles", "a/b=c;d", "x" * 90):
            with self.subTest(text=text):
                value = core.label(text)
                self.assertRegex(value, r"^[A-Za-z0-9_.-]+$")
                self.assertEqual(bytes.fromhex(value).decode(), text)

    def test_answer(self):
        for name, pi, expected in [
            ("n", "", b": zq n -\n"),
            ("my name", "/p/x y.jsonl", b": zq my%20name %2Fp%2Fx%20y.jsonl\n"),
            ("a\nb% c", "/x\ny", b": zq a%0Ab%25%20c %2Fx%0Ay\n"),
        ]:
            with self.subTest(name=name):
                data = core.answer(name, pi)
                self.assertEqual(data, expected)
                self.assertEqual(data.count(b" "), 3)
                self.assertEqual(data.count(b"\n"), 1)

    def test_answer_with_host(self):
        for name, pi, host, directory, expected in [
            ("n", "", "", "/ignored", b": zq n -\n"),
            ("n", "", "box", "", b": zq n - box -\n"),
            (
                "my name",
                "/p/s.jsonl",
                "box",
                "/home/a/my dir",
                b": zq my%20name %2Fp%2Fs.jsonl box %2Fhome%2Fa%2Fmy%20dir\n",
            ),
            ("n", "", "a b", "x\ny", b": zq n - a%20b x%0Ay\n"),
        ]:
            with self.subTest(host=host, directory=directory):
                data = core.answer(name, pi, host, directory)
                self.assertEqual(data, expected)
                self.assertEqual(data.count(b" "), 5 if host else 3)
                self.assertEqual(data.count(b"\n"), 1)

    def test_worst(self):
        rows = [([], ""), (["unknown"], "unknown"), (["unknown", "idle"], "idle")]
        rows += [([state], state) for state in core.RANK]
        rows += [(core.RANK, "blocked"), (list(reversed(core.RANK)), "blocked")]
        for states, expected in rows:
            with self.subTest(states=states):
                self.assertEqual(core.worst(states), expected)

    def test_cwd(self):
        rows = [
            (None, "/fallback"),
            ("", "/fallback"),
            (b"", "/fallback"),
            (b"kitty-shell-cwd://6e:f5:83:a1:db:ca/tmp/ksp/deep", "/tmp/ksp/deep"),
            (
                "kitty-shell-cwd://host/Users/a/my dir/50%20off",
                "/Users/a/my dir/50%20off",
            ),
            ("file://host/Users/a/my%20dir", "/Users/a/my dir"),
            ("file:///tmp/x", "/tmp/x"),
            ("kitty-shell-cwd://host", "/fallback"),
            ("ftp://h/x", "/fallback"),
            ("garbage", "/fallback"),
            (b"kitty-shell-cwd://host/tmp/\xff", "/tmp/\ufffd"),
            ("file://[bad/tmp/x", "/tmp/x"),
        ]
        for report, expected in rows:
            with self.subTest(report=report):
                self.assertEqual(core.cwd_of(report, "/fallback"), expected)

    def test_view(self):
        expected = {
            "spaces": [
                dict(name="a", tabs=2, cwd="/first", shown="Alpha", state="blocked"),
                dict(name="b", tabs=1, cwd="/second", shown="", state="done"),
            ],
            "agents": [
                dict(
                    pane=2,
                    space="a",
                    tab=1,
                    app="agent",
                    state="idle",
                    model="",
                    ctx="",
                    tab_id=10,
                    active=True,
                ),
                dict(
                    pane=3,
                    space="a",
                    tab=1,
                    app="agent",
                    state="error",
                    model="model",
                    ctx="42",
                    tab_id=10,
                    active=False,
                ),
                dict(
                    pane=4,
                    space="b",
                    tab=1,
                    app="agent",
                    state="done",
                    model="",
                    ctx="",
                    tab_id=20,
                    active=False,
                ),
                dict(
                    pane=5,
                    space="a",
                    tab=2,
                    app="pi",
                    state="blocked",
                    model="",
                    ctx="",
                    tab_id=30,
                    active=True,
                ),
            ],
        }
        self.assertEqual(snapshot(), expected)

    def test_missing_keys(self):
        empty = {"spaces": [], "agents": []}
        rows = [
            ([], empty),
            ([{}], empty),
            ([{"tab": 1}, {"tab": 2}], empty),
            (
                [{"session": "x", "status": [{}]}],
                {
                    "spaces": [dict(name="x", tabs=1, cwd="", shown="", state="")],
                    "agents": [
                        dict(
                            pane=0,
                            space="x",
                            tab=1,
                            app="agent",
                            state="",
                            model="",
                            ctx="",
                            tab_id=0,
                            active=False,
                        )
                    ],
                },
            ),
            ([{"session": "x", "vars": None}], AttributeError),
        ]
        for panes, expected in rows:
            with self.subTest(panes=panes):
                before = json.dumps(panes)
                if expected is AttributeError:
                    with self.assertRaises(AttributeError):
                        core.view(panes)
                else:
                    self.assertEqual(core.view(panes), expected)
                self.assertEqual(json.dumps(panes), before)

    def test_line(self):
        view = snapshot()
        before = json.dumps(view)
        messages = []
        for tab, ons in [
            (10, [True, False, False, False]),
            (30, [False, False, False, True]),
            (99, [False] * 4),
        ]:
            with self.subTest(tab=tab):
                data = core.line(view, "a", tab)
                expected_agents = []
                for agent, on in zip(view["agents"], ons):
                    expected_agents.append(
                        dict(
                            {
                                k: v
                                for k, v in agent.items()
                                if k not in ("tab_id", "active")
                            },
                            on=on,
                        )
                    )
                expected = dict(
                    v=1, current="a", spaces=view["spaces"], agents=expected_agents
                )
                self.assertEqual(json.loads(data[4:-2]), expected)
                self.assertEqual(
                    data,
                    b"\x1b_zv"
                    + json.dumps(
                        expected, sort_keys=True, separators=(",", ":")
                    ).encode()
                    + b"\x1b\\",
                )
                self.assertTrue(data.endswith(b"\x1b\\"))
                self.assertEqual(data.count(b"\x1b"), 2)
                messages.append(
                    [
                        {k: v for k, v in a.items() if k != "on"}
                        for a in json.loads(data[4:-2])["agents"]
                    ]
                )
        self.assertEqual(messages[0], messages[1])
        self.assertEqual(messages[1], messages[2])
        self.assertEqual(json.dumps(view), before)

    def test_frame_escapes_names_and_tick(self):
        data = core.line({"spaces": [{"name": "\x1b"}]}, "\x1b", 0)
        self.assertNotIn(b"\x1b", data[4:-2])
        self.assertEqual(json.loads(data[4:-2])["spaces"][0]["name"], "\x1b")
        self.assertEqual(core.TICK, b"\x1b_zt\x1b\\")

    def test_intent(self):
        rows = [
            ("a", ["switch", "2"], [("goto", "b")]),
            ("a", ["switch", "1"], [("goto", "a")]),
            ("a", ["space", "b"], [("goto", "b")]),
            ("a", ["space", "missing"], []),
            ("a", ["next"], [("goto", "b")]),
            ("b", ["next"], [("goto", "a")]),
            ("a", ["prev"], [("goto", "b")]),
            ("b", ["prev"], [("goto", "a")]),
            ("missing", ["next"], [("goto", "b")]),
            ("missing", ["prev"], [("goto", "b")]),
            ("a", ["agent", "3"], [("goto", "b"), ("focus", 4)]),
            ("b", ["agent", "3"], [("focus", 4)]),
            ("a", ["pane", "5"], [("focus", 5)]),
            ("b", ["pane", "2"], [("goto", "a"), ("focus", 2)]),
            ("a", ["pane", "41"], []),
        ]
        rows += [
            ("a", words, [])
            for words in [
                [],
                ["switch"],
                ["nope"],
                ["switch", "x"],
                ["agent", "0"],
                ["switch", "0"],
                ["switch", "-1"],
                ["switch", "3"],
                ["agent", "5"],
                ["agent", "-1"],
                ["agent", "x"],
                ["pane", "x"],
                ["pane", "999"],
                ["next", "extra"],
                ["agent", "1", "extra"],
            ]
        ]
        view = snapshot()
        before = json.dumps(view)
        for current, words, expected in rows:
            with self.subTest(current=current, words=words):
                self.assertEqual(core.intent(view, current, words), expected)
        self.assertEqual(json.dumps(view), before)

    def test_empty_and_malformed_commands(self):
        for view in [
            {},
            {"spaces": [], "agents": []},
            {"spaces": None, "agents": None},
        ]:
            for words in [
                ["next"],
                ["prev"],
                ["switch", "1"],
                ["agent", "1"],
                ["pane", "1"],
            ]:
                with self.subTest(view=view, words=words):
                    if view.get("spaces", []) is None:
                        with self.assertRaises(TypeError):
                            core.intent(view, "", words)
                    else:
                        self.assertEqual(core.intent(view, "", words), [])
        self.assertEqual(
            json.loads(core.line({}, "", 0)[4:-2]),
            dict(v=1, current="", spaces=[], agents=[]),
        )
        with self.assertRaises(AttributeError):
            core.line({"agents": [None]}, "", 0)
        with self.assertRaises(TypeError):
            core.intent({"spaces": None, "agents": None}, "", ["next"])
        for words in (["switch", "x"], ["agent", "1.5"], ["pane", ""]):
            self.assertEqual(core.intent(snapshot(), "", words), [])

    def test_additional_ordering(self):
        rows = [
            (
                [pane(1, 1, "a", status=[{"state": "unknown"}]), pane(2, 2, "a")],
                [dict(name="a", tabs=2, cwd="/first", shown="", state="unknown")],
            ),
            (
                [pane(1, 1, "a"), pane(2, 2, "b"), pane(3, 1, "a")],
                [
                    dict(name="a", tabs=2, cwd="/first", shown="", state=""),
                    dict(name="b", tabs=1, cwd="/first", shown="", state=""),
                ],
            ),
        ]
        for panes, expected in rows:
            with self.subTest(panes=panes):
                self.assertEqual(core.view(panes)["spaces"], expected)
        view = core.view(
            [pane(41, 1, "a", status=[{}]), pane(42, 2, "b"), pane(43, 3, "c")]
        )
        for current, words, expected in [
            ("b", ["pane", "41"], [("goto", "a"), ("focus", 41)]),
            ("a", ["pane", "41"], [("focus", 41)]),
            ("unknown", ["next"], [("goto", "b")]),
            ("unknown", ["prev"], [("goto", "c")]),
            ("c", ["next"], [("goto", "a")]),
            ("a", ["prev"], [("goto", "c")]),
        ]:
            with self.subTest(current=current, words=words):
                self.assertEqual(core.intent(view, current, words), expected)

    def test_imports(self):
        self.assertIn("Pure", core.__doc__)
        self.assertIn("Python 3.9", core.__doc__)
        tree = ast.parse(CORE_PATH.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    with self.subTest(module=alias.name):
                        self.assertIn(
                            alias.name, {"__future__", "json", "urllib.parse"}
                        )
            elif isinstance(node, ast.ImportFrom):
                with self.subTest(module=node.module):
                    self.assertIn(node.module, {"__future__", "json", "urllib.parse"})
                    self.assertEqual(node.level, 0)

    @unittest.skipUnless(
        Path("/usr/bin/python3").exists(), "/usr/bin/python3 is absent"
    )
    def test_system_python(self):
        result = subprocess.run(
            [
                "/usr/bin/python3",
                "-B",
                "-c",
                "import sys; sys.path.insert(0, 'config/kitty'); import zcore; "
                "print(zcore.worst(['idle','blocked']))",
            ],
            cwd=CORE_PATH.parents[2],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "blocked\n")


ROW_TABS = [  # tab id, title, state, active, cells kitty's title template adds
    (1, "agent.py - agentic-prep", "blocked", False, 3),
    (2, "π fix the sidebar toggle parity", "working", True, 6),
    (3, "zsh - kitty-workspaces.feature-top-row", "", False, 0),
    (4, "notes.md", "done", False, 3),
]


def row_tabs():
    return [
        dict(id=i, title=t, state=s, active=a, extra=e) for i, t, s, a, e in ROW_TABS
    ]


def used(lead, labels, tabs):
    """Cells the segment and tabs take, as zcore.fit counts them."""
    return (len(lead) + 2 if lead else 0) + sum(
        len(labels[t["id"]]) + 3 + t["extra"] for t in tabs
    )


class TopRowTests(unittest.TestCase):
    def test_segment_is_number_and_name_then_number(self):
        view = {"spaces": [dict(name="a", shown=""), dict(name="b", shown="Beta")]}
        for current, expected in [
            ("a", [" 1 a ", " 1 "]),
            ("b", [" 2 Beta ", " 2 "]),
            ("gone", []),
            ("", []),
        ]:
            with self.subTest(current=current):
                self.assertEqual(core.segment(view, current), expected)

    def test_tab_states_take_the_worst_and_skip_sidebars(self):
        panes = [
            pane(1, 10, "a", status=[{"state": "working"}, {"state": "blocked"}]),
            pane(2, 10, "a", status=[{"state": "done"}]),
            pane(3, 20, "a", vars={"role": "sidebar"}, status=[{"state": "error"}]),
            pane(4, 20, "a"),
        ]
        self.assertEqual(core.tab_states(panes), {10: "blocked", 20: ""})

    def test_fit_keeps_every_state_word_and_leaves_the_clock_room(self):
        forms = [" 1 agentic-prep ", " 1 "]
        for columns, lead, cut_titles in [
            (228, " 1 agentic-prep ", False),
            (150, " 1 ", True),
            (110, " 1 ", True),
        ]:
            with self.subTest(columns=columns):
                tabs = row_tabs()
                got_lead, labels = core.fit(columns, forms, tabs, "12:38 PM")
                self.assertEqual(got_lead, lead)
                self.assertLessEqual(
                    used(got_lead, labels, tabs), columns - len(" 12:38 PM ") - 1 - 4
                )
                for tab in tabs:
                    word = core.WORDS.get(tab["state"], "")
                    self.assertTrue(labels[tab["id"]].endswith(word), labels[tab["id"]])
                self.assertEqual(
                    any("…" in label for label in labels.values()), cut_titles
                )
        self.assertEqual(
            core.fit(228, forms, row_tabs(), "12:38 PM")[1][2],
            "π fix the sidebar toggle parity · working",
        )

    def test_fit_cuts_wide_titles_by_cells(self):
        # A CJK or emoji character takes two cells; cutting by characters left labels wider
        # than the row, and kitty's own ellipsis then took the state word.
        import unicodedata

        def cells(text):
            return sum(
                2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text
            )

        tabs = row_tabs()
        for tab in tabs:
            tab["title"] = "日本語のタイトルがとても長い場合の表示 🚀🚀🚀"
        for columns in (228, 150, 110):
            with self.subTest(columns=columns):
                lead, labels = core.fit(
                    columns, [" 1 agentic-prep ", " 1 "], tabs, "12:38 PM", cells
                )
                spent = (cells(lead) + 2 if lead else 0) + sum(
                    cells(labels[t["id"]]) + 3 + t["extra"] for t in tabs
                )
                self.assertLessEqual(
                    spent, columns - cells(" 12:38 PM ") - 1 - len(tabs)
                )
                for tab in tabs:
                    self.assertTrue(
                        labels[tab["id"]].endswith(core.WORDS.get(tab["state"], "")),
                        labels[tab["id"]],
                    )
        self.assertEqual(core.cut("日本語", 4, cells), "日…")
        self.assertEqual(core.cut("日本", 4, cells), "日本")

    def test_pane_marks_use_the_layout_and_total_only_for_multiple_groups(self):
        for groups, stacked, expected in [
            (1, False, ("", "")),
            (1, True, ("", "")),
            (2, False, ("\ueb56₂", "\ueb56")),
            (3, True, ("\U000f004c₃", "\U000f004c")),
            (12, False, ("\ueb56₁₂", "\ueb56")),
        ]:
            with self.subTest(groups=groups, stacked=stacked):
                self.assertEqual(core.pane_marks(groups, stacked), expected)

    def test_fit_loses_buffers_then_shortens_and_drops_the_mark_before_state(self):
        tabs = [
            {
                "id": 1,
                "title": "a",
                "state": "working",
                "active": True,
                "extra": 3,
                "marks": ("◫₂", "◫"),
            }
        ]
        buffers = [("agent.py", "bold")]
        for columns, label, buffer_visible in [
            (60, "a · working ◫₂", True),
            (32, "a · working ◫₂", False),
            (31, "a · working ◫", False),
            (30, "a · working", False),
        ]:
            with self.subTest(columns=columns):
                lead, labels = core.fit(columns, [], tabs, "12:38 PM")
                self.assertEqual(labels[1], label)
                right = core.right(
                    buffers, "12:38 PM", columns - used(lead, labels, tabs)
                )
                self.assertEqual((" agent.py ", "bold") in right, buffer_visible)

    def test_fit_without_a_workspace_draws_no_segment(self):
        self.assertEqual(core.fit(228, [], row_tabs(), "1:00 PM")[0], "")

    def test_buffers_present_absent_and_malformed(self):
        for value, expected in [
            (
                "c:agent.py|v+:tools.py|h:notes.md",
                [("c", "agent.py"), ("v+", "tools.py"), ("h", "notes.md")],
            ),
            ("c+:a b.py", [("c+", "a b.py")]),
            ("", []),
            ("agent.py", []),  # no state
            ("c:", []),  # no name
            ("x:agent.py", []),  # unknown state
            ("c:agent.py|", []),  # trailing separator
            ("c:agent.py|h:bad\x1bname", []),  # a control character
        ]:
            with self.subTest(value=value):
                self.assertEqual(core.buffers(value), expected)

    def test_row_inputs_of_the_wrong_type_draw_nothing_rather_than_raise(self):
        # tab_bar.py runs these inside kitty's draw: an exception there drops to plain tabs.
        for value in (None, 5, ["c:a.py"], b"c:a.py"):
            with self.subTest(buffers=value):
                self.assertEqual(core.buffers(value), [])
        no_status = pane(1, 10, "a", active=True)
        no_status["status"] = None
        self.assertEqual(core.tab_states([no_status]), {10: ""})
        self.assertEqual(core.published([no_status]), [])
        odd = pane(1, 10, "a", vars={"nvim_buffers": 7}, active=True)
        odd["status"] = [{"state": "blocked", "app": "pi", "msg": 42}, "junk", None]
        self.assertEqual(core.tab_states([odd]), {10: "blocked"})
        self.assertEqual(
            core.published([odd]), [("pi", "plain"), ("needs input: 42", "bold")]
        )

    def test_published_for_the_active_tab(self):
        nvim = {"nvim_buffers": "c:agent.py|v+:tools.py|h:notes.md"}
        agent = {"pi_model": "sonnet", "pi_ctx": "23%"}
        asking = [{"state": "blocked", "app": "pi", "msg": "Allow edit?"}]
        for name, panes, expected in [
            (
                "nvim focused: its buffers, the current one bold",
                [pane(1, 10, "a", vars=nvim, active=True)],
                [("agent.py", "bold"), ("tools.py ●", "plain"), ("notes.md", "dim")],
            ),
            (
                "an agent focused: app, model, ctx, then its state and question",
                [
                    pane(1, 10, "a", vars=nvim),
                    pane(2, 10, "a", vars=agent, status=asking, active=True),
                ],
                [
                    ("pi · sonnet · ctx 23%", "plain"),
                    ("needs input: Allow edit?", "bold"),
                ],
            ),
            (
                "a plain shell focused beside nvim: nvim's buffers, dim",
                [pane(1, 10, "a", vars=nvim), pane(2, 10, "a", active=True)],
                [("agent.py", "dim"), ("tools.py ●", "dim"), ("notes.md", "dim")],
            ),
            (
                "malformed buffers and no agent: nothing",
                [pane(1, 10, "a", vars={"nvim_buffers": "agent.py"}, active=True)],
                [],
            ),
            (
                "no variable at all: nothing",
                [pane(1, 10, "a", active=True)],
                [],
            ),
            (
                "an idle agent: no state word",
                [
                    pane(
                        1, 10, "a", status=[{"state": "idle", "app": "pi"}], active=True
                    )
                ],
                [("pi", "plain")],
            ),
            (
                "a sidebar never counts",
                [pane(1, 10, "a", vars={"role": "sidebar", **nvim}, active=True)],
                [],
            ),
        ]:
            with self.subTest(name):
                self.assertEqual(core.published(panes), expected)

    def test_right_end_gives_way_bold_first_then_the_clock(self):
        items = [("agent.py", "bold"), ("tools.py ●", "plain"), ("notes.md", "dim")]
        full = [
            (" agent.py ", "bold"),
            (" tools.py ● ", "plain"),
            (" notes.md ", "dim"),
            (" 1:00 PM ", "dim"),
        ]
        for room, expected in [
            (60, full),
            (45, full),  # 41 cells, three rules and a cell of slack
            (44, [(" agent.py ", "bold"), (" 1:00 PM ", "dim")]),
            (21, [(" agent.py ", "bold"), (" 1:00 PM ", "dim")]),
            (20, [(" 1:00 PM ", "dim")]),
            (10, [(" 1:00 PM ", "dim")]),
            (9, []),
        ]:
            with self.subTest(room=room):
                self.assertEqual(core.right(items, "1:00 PM", room), expected)

    def test_at_110_columns_buffers_give_way_before_tabs_shrink_further(self):
        tabs = row_tabs()
        lead, labels = core.fit(110, [" 1 agentic-prep ", " 1 "], tabs, "12:38 PM")
        room = 110 - used(lead, labels, tabs)
        items = [("agent.py", "bold"), ("tools.py ●", "plain"), ("notes.md", "dim")]
        cells = core.right(items, "12:38 PM", room)
        self.assertEqual(cells[-1], (" 12:38 PM ", "dim"))  # the clock stays
        self.assertNotIn((" notes.md ", "dim"), cells)  # the other buffers go
        self.assertEqual(
            labels, core.fit(110, [" 1 agentic-prep ", " 1 "], tabs, "12:38 PM")[1]
        )  # the labels do not depend on the buffers

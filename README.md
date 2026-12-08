# kitty-workspaces

Persistent workspaces for the [kitty](https://sw.kovidgoyal.net/kitty/)
terminal, backed by [zmx](https://zmx.sh) sessions. Every pane runs inside a
zmx session, so a workspace survives closing the window, restarting kitty, or
losing an ssh connection.

**Status: works, used daily, not yet a product.** This is my own kitty config
with the workspace layer in it, split out of my
[dotfiles](https://github.com/AnshulJ98/dotfiles) on 2026-11-28 with its
history. It is frozen while I decide what to rebuild. The goal is a tool you
install without replacing your `kitty.conf`; today it is the whole config
folder.

## What is here

| Path | What |
|---|---|
| `config/kitty/bin/zws` | create, list, switch and close workspaces |
| `config/kitty/bin/kmain` | focus or start the workspace kitty, local or for an ssh host |
| `config/kitty/bin/zpick` | fzf picker for workspaces and sessions, with reattach |
| `config/kitty/bin/zside`, `workspaces.py` | the sidebar and the watcher that keeps workspace state |
| `config/kitty/bin/zports` | forwards a remote workspace's listening ports |
| `config/kitty/tab_bar.py` | the top row: workspace, its tabs, what the focused program publishes, the time |
| `config/kitty/kitty.conf`, `keys.txt` | my kitty config and its key list |
| `config/zmx/zmx-pick` | the same session picker for any terminal (ssh, iPad) |

## What the top row reads

A program in a pane sets these kitty user variables (OSC 1337 `SetUserVar`,
value base64-encoded); the row reads them for the active tab. Each is
optional: when one is absent or malformed the row draws nothing for it.

| Variable | Format | Shown |
|---|---|---|
| `nvim_buffers` | `state:name` items joined by `\|`; state is `c` current, `v` shown in another split, `h` hidden, with `+` after it when modified, e.g. `c:agent.py\|v+:tools.py\|h:notes.md` | nvim's buffers at the right end; on a narrow row only the current one, then none |
| `pi_model`, `pi_ctx` | model id; context used, e.g. `42%` | an agent's model and context, beside kitty's program status (OSC 7501) |

`config/kitty/HANDOFF.md` has the design review, every behaviour and key, the
kitty and zmx limits, and the open problems.

## Requirements

kitty 0.50.0 in CI and 0.51.1 in daily use, zmx 1.0.1, fzf, Python 3.11+,
macOS for the kitty side. Colours come from `~/.config/themes/current/`, which
my dotfiles provide; without them kitty, the Go to picker and the keys list keep
default colours.

Fonts: Iosevka Term for text and Iosevka Nerd Font Mono for symbols. The tab
bar's pane icons are Nerd Font symbols (U+EB56 split, U+F004C zoom).
`kitty.conf` maps the zoom icon to Iosevka Nerd Font Mono (`symbol_map
U+F004C`) because an installed FiraCode Nerd Font drew it otherwise. The split
icon has no mapping: kitty 0.36.0 and later fall back to a built-in Nerd Font
for symbols no installed font has.

## Install

My dotfiles `install.sh` does this:

```sh
git clone https://github.com/AnshulJ98/kitty-workspaces ~/Dev/kitty-workspaces
ln -s ~/Dev/kitty-workspaces/config/kitty ~/.config/kitty
ln -s ~/Dev/kitty-workspaces/config/zmx/zmx-pick ~/.local/bin/zmx-pick
```

This replaces your kitty config folder. Read `kitty.conf` first.

## Tests

```sh
config/kitty/check.sh                                    # 259 tests, about 3 minutes
python3 -m unittest discover -s config/zmx/tests
```

## License

MIT, see [LICENSE](LICENSE). The `bearded-*` themes in `config/kitty/themes`
are ports of [bearded-theme](https://github.com/BeardedBear/bearded-theme)
(MIT); each file names its source.

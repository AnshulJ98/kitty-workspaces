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
| `config/kitty/tab_bar.py` | the tab bar |
| `config/kitty/kitty.conf`, `keys.txt` | my kitty config and its key list |
| `config/zmx/zmx-pick` | the same session picker for any terminal (ssh, iPad) |

`config/kitty/HANDOFF.md` has the design review, every behaviour and key, the
kitty and zmx limits, and the open problems.

## Requirements

kitty 0.50.0, zmx 1.0.1, fzf, Python 3.11+, macOS for the kitty side. Colours
come from `~/.config/themes/current/`, which my dotfiles provide.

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
config/kitty/check.sh                                    # 238 tests, about 3 minutes
python3 -m unittest discover -s config/zmx/tests
```

## License

MIT, see [LICENSE](LICENSE). The `bearded-*` themes in `config/kitty/themes`
are ports of [bearded-theme](https://github.com/BeardedBear/bearded-theme)
(MIT); each file names its source.

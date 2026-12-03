<div align="center">

# NiriCapture

**A lightweight, native Wayland screen capture and recording utility for the [niri](https://github.com/niri-wm/niri) compositor.**

A niri port of [HyprCapture](https://github.com/gfhdhytghd/HyprCapture) by [gfhdhytghd](https://github.com/gfhdhytghd)

[![CI](https://github.com/r3dg0d/NiriCapture/actions/workflows/ci.yml/badge.svg)](https://github.com/r3dg0d/NiriCapture/actions/workflows/ci.yml)
![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue)
![niri](https://img.shields.io/badge/compositor-niri-8a7cff)
![Nix flake](https://img.shields.io/badge/nix-flake-5277c3)

</div>

---

NiriCapture brings HyprCapture's frozen-desktop selection overlay and annotation
editor to niri, without Hyprland or a compositor plugin. Screenshots come from
`grim` (wlr-screencopy), layout and focus come from niri IPC, and recordings run
`wf-recorder` in a supervised systemd user unit so there is only ever one, it
always stops cleanly, and desktop shells that watch for `wf-recorder` (such as
[iNiR](https://github.com/snowarch/inir)) stay in sync with it.

> [!NOTE]
> NiriCapture is an independent fork. It is not affiliated with or endorsed by
> the HyprCapture author. Report NiriCapture problems
> [here](https://github.com/r3dg0d/NiriCapture/issues), not upstream.

## Features

| | |
| --- | --- |
| **Region screenshots** | Freezes every output, drag a region, annotate (arrows, shapes, text, blur, numbering…), then save and/or copy |
| **Screen screenshots** | Focused output, a named output, or all outputs composited (`--all`) |
| **Window screenshots** | niri's native `screenshot-window` action |
| **Multi-monitor** | Mixed scales and negative origins from niri's logical layout |
| **Screen recording** | Focused output, a `slurp` region, or a focused floating window's rectangle |
| **Single instance** | One recorder per session; `toggle` never starts a second one; concurrent key presses are serialised |
| **Clean lifecycle** | Recording runs in `niricapture-recording.service`; stop sends SIGINT so the file is finalised; crashes leave no orphans |
| **Shell integration** | `status --json` for widgets; detects and stops a `wf-recorder` that your shell started on the same display |
| **Nix** | Flake with package, apps, overlay, NixOS and Home Manager modules |

## Screenshots

The editor is HyprCapture's, unchanged. Upstream's preview:

<p align="center"><img src="preview.png" alt="HyprCapture editor (upstream screenshot)" width="720"></p>

## Installation

### Nix flake (NixOS / Home Manager)

```nix
{
  inputs.niricapture = {
    url = "github:r3dg0d/NiriCapture";
    inputs.nixpkgs.follows = "nixpkgs";
  };
}
```

NixOS:

```nix
{ inputs, ... }: {
  imports = [ inputs.niricapture.nixosModules.default ];
  programs.niricapture.enable = true;
}
```

Home Manager:

```nix
{ inputs, ... }: {
  imports = [ inputs.niricapture.homeManagerModules.default ];
  programs.niricapture = {
    enable = true;
    # videoDir = "${config.home.homeDirectory}/Videos/Recordings";
    # codec = "h264_vaapi";
  };
}
```

Or add the package directly: `inputs.niricapture.packages.${pkgs.system}.default`,
or use `inputs.niricapture.overlays.default` and `pkgs.niricapture`.

Try it without installing:

```sh
nix run github:r3dg0d/NiriCapture -- region
nix run github:r3dg0d/NiriCapture#niricapture-record -- toggle
```

Without flakes: `nix-build` in a checkout builds `default.nix`.

### Other distributions (CMake)

Build dependencies: CMake ≥ 3.27, a C++23 compiler, pkg-config, Qt 6 (Base,
Svg, Wayland), layer-shell-qt, Wayland + wayland-protocols, PipeWire,
libpulse, FFTW, FFmpeg (libswresample), GLib/GIO, nlohmann-json, OpenSSL, ICU,
OpenCV.

```sh
cmake -B build -DHYPRCAPTURE_NIRI_ONLY=ON -DHYPRCAPTURE_USE_SYSTEM_OPENCV=ON \
      -DHYPRCAPTURE_GAINMAP_HEIC=OFF -DCMAKE_INSTALL_PREFIX=/usr/local
cmake --build build -j"$(nproc)"
sudo cmake --install build
```

This installs `niricapture`, `niricapture-record`, the `hyprcapture-ui` editor,
a desktop entry and the `niricapture(1)` man page.

Runtime dependencies: `niri`, `grim`, `python3` with Pillow, `wf-recorder`
and `slurp` (recording), systemd user session (`systemd-run`). Optional:
`pactl` (audio source selection), `notify-send`, `wl-clipboard`, `tesseract`
(OCR in the editor).

## Usage

```text
niricapture [region|screen|window] [--cursor] [--all | --output NAME] [--save-dir DIR]
niricapture record ...                      # same as niricapture-record ...

niricapture-record start|toggle [-t screen|region|window] [-a system|mic|none]
                                [-o OUTPUT] [--fps N] [--codec ENC]
                                [--container mkv|mp4] [--output-dir DIR] [-q]
niricapture-record stop [-q]
niricapture-record status [--json]
```

| Command | What it does |
| --- | --- |
| `niricapture` / `niricapture region` | Frozen desktop, select, annotate, save/copy |
| `niricapture screen` | Quick screenshot of the focused output |
| `niricapture screen --all` | Every active output, composited |
| `niricapture screen --output DP-1` | One named output |
| `niricapture window` | niri's focused-window screenshot (niri's `screenshot-path`) |
| `niricapture-record toggle` | Start recording the focused output with system audio, or stop |
| `niricapture-record toggle -t region -a mic` | Select a region with `slurp`, record with the microphone |
| `niricapture-record toggle -t window` | Record the focused floating window's current rectangle |
| `niricapture-record status --json` | `{"recording": true, "owner": "niricapture", "pid": …, "file": …}` |

Recordings go to `$NIRICAPTURE_VIDEO_DIR`, or `$(xdg-user-dir VIDEOS)/Recordings`.
`NIRICAPTURE_CODEC` and `NIRICAPTURE_FPS` set defaults for `--codec` and `--fps`.
Editor settings live in `~/.config/hyprcapture/` (shared with HyprCapture).

Exit codes: `0` success, `1` failure (or "not recording" for `stop`/`status`),
`2` usage error, `130` region selection cancelled.

## niri configuration

```kdl
binds {
    Print       repeat=false { spawn "niricapture" "region"; }
    Ctrl+Print  repeat=false { spawn "niricapture" "screen"; }
    Shift+Print repeat=false { spawn "niricapture" "screen" "--all"; }
    Alt+Print   repeat=false { spawn "niricapture" "window"; }

    Mod+Alt+R       repeat=false { spawn "niricapture-record" "toggle"; }
    Mod+Alt+Shift+R repeat=false { spawn "niricapture-record" "toggle" "--target" "region"; }
}
```

`repeat=false` matters for toggles: a held key would otherwise start and stop
repeatedly. Validate with `niri validate` before reloading.

Screenshots of the frozen desktop need the wlr-screencopy protocol, which niri
provides. No portal configuration is needed.

## iNiR shell integration

iNiR's recorder widget, OSD and bar indicator detect recordings by looking for
a `wf-recorder` process on the session's Wayland display. NiriCapture records
with exactly such a process, so:

- a recording started with `niricapture-record` shows as active in iNiR, and
  iNiR's stop button stops it (the file is still finalised);
- `niricapture-record toggle`/`stop` stops a recording that iNiR started;
- `niricapture-record start` refuses to start a second recorder while iNiR's
  is running, instead of stacking another one.

To route iNiR's region-tool bindings through NiriCapture, bind the keys to
NiriCapture in niri (above) instead of `inir region …`. Widgets that need the
state can poll `niricapture-record status --json` (exit status 0 = recording).

## Troubleshooting

- **"run … from within a niri Wayland session"**: `WAYLAND_DISPLAY` and
  `NIRI_SOCKET` must be set. Keybindings spawned by niri have them; a TTY or
  SSH shell does not.
- **Recording exits immediately**: see
  `journalctl --user -u niricapture-recording.service -n 50`. Usually an
  unavailable encoder (`--codec`) or a bad output name.
- **NVIDIA**: `wf-recorder`'s default `libx264` works everywhere. Hardware
  encoders depend on your FFmpeg build and driver; test with
  `--codec h264_nvenc` or `--codec h264_vaapi`.
- **No audio**: `system` records the default sink's monitor and `mic` the
  default source, as reported by `pactl`. Check them with
  `pactl get-default-sink` / `get-default-source`.
- **Window recording refuses**: niri's IPC reports on-screen positions only
  for floating windows. Float the window (`toggle-window-floating`) or use
  `--target region`.

## Known limitations

- Window recording works for floating windows only (niri does not expose
  tiled window positions over IPC). It captures the rectangle at start, does
  not follow the window if it moves, and records anything overlapping it.
- One audio source per recording (`system` or `mic`, not both).
- HyprCapture's Hyprland-only features are not available on niri: the
  in-editor recorder, isolated window picking in the overlay, scrolling
  capture, HDR capture, transparent recording and plugin lock-screen
  isolation (niri itself keeps the overlay below the lock screen).
- The editor binary and its config directory keep the `hyprcapture` name
  so settings are shared with HyprCapture.
- Screenshots are SDR (grim).

## Repository layout

| Path | Contents |
| --- | --- |
| `scripts/niricapture.py` | Screenshot launcher (niri IPC + grim → editor session) |
| `scripts/niricapture_record.py` | Recorder (`niricapture-record`) |
| `src/ui/` | Upstream HyprCapture Qt editor, with small `HYPRCAPTURE_NIRI_BUILD` changes |
| `src/plugin/`, `src/shot/` | Upstream Hyprland plugin (not built with `HYPRCAPTURE_NIRI_ONLY`) |
| `nix/niricapture.nix`, `flake.nix` | Nix package, modules and checks |
| `tests/niricapture_*` | Launcher and recorder tests (fake niri/grim/wf-recorder/systemd) |
| `docs/HYPRCAPTURE-README.md` | Upstream README, unchanged |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).
Release notes: [CHANGELOG.md](CHANGELOG.md).

## Credits

- [HyprCapture](https://github.com/gfhdhytghd/HyprCapture) by **gfhdhytghd**:
  the editor, overlay and almost all of the code in this repository.
  NiriCapture is a fork of HyprCapture `8bdebbe` (v0.7.0).
- HyprCapture's annotation interface is inspired by
  [Omarchy Screenshot](https://github.com/manateelazycat/omarchy-screenshot) by
  Andy Stewart (GPL-3.0-only).
- [niri](https://github.com/niri-wm/niri), [grim](https://gitlab.freedesktop.org/emersion/grim),
  [slurp](https://github.com/emersion/slurp), [wf-recorder](https://github.com/ammen99/wf-recorder).
- Bundled third-party license texts are in `resources/licenses/`.

## License

GPL-3.0-only, the same as HyprCapture. See [LICENSE](LICENSE) and [NOTICE](NOTICE)
for the list of modifications made in this fork.

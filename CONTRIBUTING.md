# Contributing to NiriCapture

Thanks for helping. NiriCapture is a small fork: the niri-specific code is the
two launchers in `scripts/`, the `HYPRCAPTURE_NIRI_BUILD` sections in
`src/ui/`, and the Nix files. Editor features and fixes that are not
niri-specific belong upstream in
[HyprCapture](https://github.com/gfhdhytghd/HyprCapture); they reach NiriCapture
when the fork syncs.

## Development

```sh
nix develop -c true            # or install the CMake dependencies listed in README.md
nix build .#niricapture        # full build
nix flake check                # build + sandboxed launcher/recorder tests
python3 tests/niricapture_record_test.py   # recorder lifecycle (no compositor needed)
python3 tests/niricapture_adapter_test.py  # screenshot launcher (needs Pillow)
```

For manual testing, run a nested niri (`niri` inside your session opens a
window) and point `NIRI_SOCKET`/`WAYLAND_DISPLAY` at it, so a broken build
cannot disturb your real session.

## Guidelines

- Keep Hyprland behaviour unchanged: guard niri changes in C++ with
  `#ifdef HYPRCAPTURE_NIRI_BUILD` so upstream merges stay easy.
- Add or update a test in `tests/niricapture_*` for launcher/recorder changes.
- Run `shellcheck` on shell scripts and keep Python standard-library only
  (Pillow is the one exception, in the screenshot launcher).
- Do not commit recordings, screenshots of real desktops, or personal paths.
- Describe user-visible changes in `CHANGELOG.md` under *Unreleased*.
- By contributing you agree that your contribution is licensed GPL-3.0-only.

## Pull requests

Fill in the template, keep changes focused, and say how you tested on niri
(version, GPU, single or multi-monitor).

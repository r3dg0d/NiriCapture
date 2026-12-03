# Changelog

All notable changes to NiriCapture are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Upstream HyprCapture history is at
<https://gfhdhytghd.github.io/HyprCapture/>.

## [0.1.0] - 2026-12-02

First release of the niri port, based on HyprCapture 0.7.0 (`8bdebbe`).

### Added
- `niricapture region | screen | window`: frozen-desktop screenshots via grim
  and niri IPC, opened in the HyprCapture annotation editor.
- `screen --all` composites every output; `screen --output NAME` picks one.
- `niricapture-record start | stop | toggle | status [--json]`: screen
  recording with wf-recorder in the `niricapture-recording.service` user unit.
  Targets: focused output, `slurp` region, focused floating window's rectangle. Audio:
  system, mic or none.
- Single-instance recording with a session lock, startup-failure detection,
  zombie-aware process checks, and detection/stopping of a wf-recorder started
  by a desktop shell on the same display (iNiR compatibility).
- `niricapture record …` passthrough, `--version`, desktop entry, man page.
- Nix flake: packages, apps, overlay, NixOS and Home Manager modules, checks.
- CI: Nix build, sandboxed launcher/recorder tests, ShellCheck, Gitleaks.

### Changed
- The recorder uses wf-recorder (wlr-screencopy) instead of
  gpu-screen-recorder's portal capture, so it needs no portal chooser and is
  visible to shells that watch for wf-recorder.
- Notifications are branded NiriCapture in the niri build.

### Removed
- Upstream's GitHub Pages changelog workflow and Hyprland flake inputs.

[0.1.0]: https://github.com/r3dg0d/NiriCapture/releases/tag/v0.1.0

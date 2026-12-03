# Security Policy

## Supported versions

Only the latest release of NiriCapture receives fixes.

## Reporting a vulnerability

Please report security problems privately through GitHub's
[private vulnerability reporting](https://github.com/r3dg0d/NiriCapture/security/advisories/new),
not in public issues. Include the version, how to reproduce, and the impact.
You can expect an acknowledgement within a week.

Problems in the shared editor code that also affect HyprCapture should be
reported upstream as well: <https://github.com/gfhdhytghd/HyprCapture>.

## Design notes

- Screenshots are written to a private (0700) per-user scratch directory with
  0600 files and removed when the editor exits.
- The recorder runs as your user in a transient systemd user unit with
  `UMask=0077`; it never needs root or portal grants.
- Process discovery only considers your own `wf-recorder` processes on your
  own Wayland display.

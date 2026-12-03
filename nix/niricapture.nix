{ lib, stdenv, cmake, pkg-config, makeWrapper, kdePackages
, wayland, wayland-protocols, pipewire, fftw, ffmpeg, glib
, libpulseaudio, nlohmann_json, openssl, icu, opencv, python3
, grim, slurp, wf-recorder, niri, wl-clipboard, tesseract, curl, libnotify
, pulseaudio, xdg-user-dirs
, captureSource ? lib.cleanSource ../.
}:
let
  python = python3.withPackages (ps: [ ps.pillow ]);
in stdenv.mkDerivation {
  pname = "niricapture";
  version = "0.1.0";
  src = captureSource;

  nativeBuildInputs = [ cmake pkg-config makeWrapper wayland python kdePackages.wrapQtAppsHook ];
  buildInputs = [
    wayland wayland-protocols pipewire fftw ffmpeg glib libpulseaudio
    nlohmann_json openssl icu opencv kdePackages.qtbase kdePackages.qtsvg
    kdePackages.qtwayland kdePackages.layer-shell-qt
  ];

  cmakeFlags = [
    "-DHYPRCAPTURE_NIRI_ONLY=ON"
    "-DHYPRCAPTURE_USE_SYSTEM_OPENCV=ON"
    "-DHYPRCAPTURE_GAINMAP_HEIC=OFF"
    "-DBUILD_TESTING=OFF"
    "-DHYPRCAPTURE_TRUSTED_BIN_DIRS=${lib.makeBinPath [ wl-clipboard tesseract curl libnotify ffmpeg ]}"
  ];

  # The launchers are Python scripts: run them with an interpreter that has
  # Pillow, prefer the pinned capture tools, and fall back to the session's
  # niri/pactl/notify-send so they talk to the running compositor and server.
  postFixup = ''
    mkdir -p "$out/libexec"
    mv "$out/bin/niricapture" "$out/libexec/niricapture.py"
    mv "$out/bin/niricapture-record" "$out/libexec/niricapture-record.py"
    makeWrapper "${python}/bin/python3" "$out/bin/niricapture" \
      --add-flags "$out/libexec/niricapture.py" \
      --prefix PATH : "$out/bin:${lib.makeBinPath [ grim ]}" \
      --suffix PATH : "${lib.makeBinPath [ niri ]}"
    makeWrapper "${python}/bin/python3" "$out/bin/niricapture-record" \
      --add-flags "$out/libexec/niricapture-record.py" \
      --prefix PATH : "${lib.makeBinPath [ wf-recorder slurp ]}" \
      --suffix PATH : "${lib.makeBinPath [ niri pulseaudio libnotify xdg-user-dirs ]}"
    "$out/bin/niricapture" --help >/dev/null
    "$out/bin/niricapture-record" --help >/dev/null
  '';

  meta = {
    description = "Native Wayland screen capture and recording for the niri compositor";
    longDescription = ''
      NiriCapture is a niri port of HyprCapture: frozen-desktop region,
      screen and window screenshots with the HyprCapture annotation editor,
      and single-instance wf-recorder screen recording.
    '';
    homepage = "https://github.com/r3dg0d/NiriCapture";
    license = lib.licenses.gpl3Only;
    platforms = lib.platforms.linux;
    mainProgram = "niricapture";
  };
}

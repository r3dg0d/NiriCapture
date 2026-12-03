{ lib, stdenv, cmake, pkg-config, makeWrapper, kdePackages
, wayland, wayland-protocols, pipewire, fftw, ffmpeg, glib
, libpulseaudio, nlohmann_json, openssl, icu, opencv, python3
, grim, niri, wl-clipboard, tesseract, curl, libnotify
, captureSource ? lib.cleanSource ../.
}:
let
  python = python3.withPackages (ps: [ ps.pillow ]);
in stdenv.mkDerivation {
  pname = "niricapture";
  version = "0.7.0-niri1";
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
  postFixup = ''
    mkdir -p "$out/libexec"
    mv "$out/bin/niricapture" "$out/libexec/niricapture.py"
    makeWrapper "${python}/bin/python3" "$out/bin/niricapture" \
      --add-flags "$out/libexec/niricapture.py" \
      --prefix PATH : "$out/bin:${lib.makeBinPath [ grim ]}" \
      --suffix PATH : "${lib.makeBinPath [ niri ]}"
    "$out/bin/niricapture" --help >/dev/null
  '';
  meta = {
    description = "HyprCapture's screenshot and annotation UI with a niri capture backend";
    homepage = "https://github.com/gfhdhytghd/HyprCapture";
    license = lib.licenses.gpl3Only;
    platforms = lib.platforms.linux;
    mainProgram = "niricapture";
  };
}

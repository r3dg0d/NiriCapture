{
  description = "NiriCapture: native Wayland screen capture and recording for the niri compositor";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      inherit (nixpkgs) lib;
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = f: lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
      build = pkgs: pkgs.callPackage ./nix/niricapture.nix {
        captureSource = lib.cleanSource self;
      };
    in
    {
      packages = forAllSystems (pkgs: rec {
        niricapture = build pkgs;
        default = niricapture;
      });

      apps = forAllSystems (pkgs:
        let pkg = self.packages.${pkgs.stdenv.hostPlatform.system}.niricapture;
        in rec {
          niricapture = { type = "app"; program = "${pkg}/bin/niricapture"; meta.description = pkg.meta.description; };
          niricapture-record = { type = "app"; program = "${pkg}/bin/niricapture-record"; meta.description = "Single-instance screen recording for niri"; };
          default = niricapture;
        });

      overlays.default = final: _prev: { niricapture = build final; };

      nixosModules.default = import ./nix/nixos-module.nix self;
      homeManagerModules.default = import ./nix/home-module.nix self;
      homeModules.default = self.homeManagerModules.default;

      checks = forAllSystems (pkgs: {
        package = self.packages.${pkgs.stdenv.hostPlatform.system}.niricapture;
        # Launcher and recorder tests use fake niri, grim, wf-recorder and
        # systemd processes, so they run in the build sandbox.
        scripts = pkgs.runCommand "niricapture-script-tests" {
          nativeBuildInputs = [ (pkgs.python3.withPackages (ps: [ ps.pillow ])) ];
        } ''
          cp -r ${lib.cleanSource self}/{scripts,tests} .
          chmod -R u+w .
          export HOME=$TMPDIR
          python3 tests/niricapture_adapter_test.py
          python3 tests/niricapture_record_test.py
          touch $out
        '';
      });

      formatter = forAllSystems (pkgs: pkgs.nixpkgs-fmt);
    };
}

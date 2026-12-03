# Non-flake entry point: nix-build -A niricapture, or nix-build
{ pkgs ? import <nixpkgs> { } }:
rec {
  niricapture = pkgs.callPackage ./nix/niricapture.nix { };
  default = niricapture;
}

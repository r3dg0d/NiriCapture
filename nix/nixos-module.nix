self:
{ config, lib, pkgs, ... }:
let
  cfg = config.programs.niricapture;
in
{
  options.programs.niricapture = {
    enable = lib.mkEnableOption "NiriCapture, screen capture and recording for niri";
    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.niricapture;
      defaultText = lib.literalExpression "niricapture.packages.\${system}.default";
      description = "The NiriCapture package to install.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
  };
}

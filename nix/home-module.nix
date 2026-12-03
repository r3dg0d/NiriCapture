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
    videoDir = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "\${config.home.homeDirectory}/Videos/Recordings";
      description = ''
        Where niricapture-record saves recordings (NIRICAPTURE_VIDEO_DIR).
        Null keeps the default, the XDG Videos directory's Recordings folder.
      '';
    };
    codec = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "h264_vaapi";
      description = "FFmpeg encoder for recordings (NIRICAPTURE_CODEC); null keeps wf-recorder's default.";
    };
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ cfg.package ];
    home.sessionVariables =
      lib.optionalAttrs (cfg.videoDir != null) { NIRICAPTURE_VIDEO_DIR = cfg.videoDir; }
      // lib.optionalAttrs (cfg.codec != null) { NIRICAPTURE_CODEC = cfg.codec; };
  };
}

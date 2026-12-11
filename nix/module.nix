{ self }:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services."3gpp-stats";
  python = cfg.package;
  codeDir = "${cfg.statsPackage}/share/3gpp-stats";

  # Portal fetch: meetings + participants snapshots into <dataDir>/cache,
  # then rebuild the SQLite DB. Credentials come from files (typically
  # sops-rendered secrets), never from the Nix store.
  fetchScript = pkgs.writeShellScript "3gpp-stats-fetch" ''
    set -euo pipefail
    export PYTHONPATH="${codeDir}:''${PYTHONPATH:-}"
    export GPPSTATS_DATA_DIR="${cfg.dataDir}"
    export GPPSTATS_RAW_DIR="${cfg.dataDir}/cache"
    export GPPSTATS_DB="${cfg.dataDir}/db/3gpp.sqlite"
    ${lib.optionalString (cfg.portal.environmentFile == null) ''
      export GPPSTATS_USER="$(cat ${cfg.portal.usernameFile})"
      export GPPSTATS_PASSWORD="$(cat ${cfg.portal.passwordFile})"
    ''}
    cd "${cfg.dataDir}"
    ${python}/bin/python3 -m gpp_stats fetch meetings --user "$GPPSTATS_USER" ${lib.optionalString cfg.fetch.refresh "--refresh"}
    ${python}/bin/python3 -m gpp_stats fetch participants --user "$GPPSTATS_USER" ${lib.optionalString cfg.fetch.refresh "--refresh"}
    ${python}/bin/python3 -m gpp_stats ingest
  '';
in
{
  options.services."3gpp-stats" = {
    enable = lib.mkEnableOption "the 3GPP SA3 statistics tool (3gpp_stats)";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      defaultText = lib.literalExpression "3gpp_stats.packages.\${pkgs.stdenv.hostPlatform.system}.default";
      description = "Python environment with the tool's dependencies (bin/python3).";
    };

    statsPackage = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.stats;
      defaultText = lib.literalExpression "3gpp_stats.packages.\${pkgs.stdenv.hostPlatform.system}.stats";
      description = "Source package; the code tree is used from share/3gpp-stats.";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/3gpp-stats";
      description = ''
        Writable data plane: meeting spreadsheets (TDoc_List_Meeting_*.xlsx,
        not fetched by the tool), meetings.toml, portal snapshots in cache/,
        and the country DB in db/. Seed the spreadsheets and meetings.toml
        here once; the fetch timer under `fetch` refreshes cache/ + db/.
        Keep this outside the hub analytics cache.
      '';
    };

    user = lib.mkOption {
      type = lib.types.str;
      default = "3gpp-stats";
      description = "User that runs the fetch service and owns the data dir.";
    };

    group = lib.mkOption {
      type = lib.types.str;
      default = "3gpp-stats";
      description = "Group that owns the data dir.";
    };

    createUser = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Create the configured system user.";
    };

    createGroup = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Create the configured system group.";
    };

    portal = {
      usernameFile = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "File containing the 3GPP portal username, e.g. a sops secret path (config.sops.secrets.<name>.path).";
      };
      passwordFile = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "File containing the 3GPP portal password, e.g. a sops secret path.";
      };
      environmentFile = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = ''
          Environment file with GPPSTATS_USER=… and GPPSTATS_PASSWORD=…
          lines (a single sops secret, loaded via systemd EnvironmentFile).
          Alternative to usernameFile + passwordFile.
        '';
      };
    };

    fetch = {
      enable = lib.mkEnableOption "periodic portal fetch (meetings + participants snapshots, then ingest)";
      interval = lib.mkOption {
        type = lib.types.str;
        default = "weekly";
        description = "systemd OnCalendar expression for the fetch timer.";
      };
      refresh = lib.mkOption {
        type = lib.types.bool;
        default = false;
        description = "Pass --refresh to the portal fetchers (refetch already-downloaded meetings/participants).";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = lib.optional cfg.fetch.enable {
      assertion =
        cfg.portal.environmentFile != null
        || (cfg.portal.usernameFile != null && cfg.portal.passwordFile != null);
      message = "services.3gpp-stats.fetch requires portal.environmentFile or portal.usernameFile + portal.passwordFile (e.g. sops secret paths).";
    };

    users.users.${cfg.user} = lib.mkIf cfg.createUser {
      isSystemUser = true;
      group = cfg.group;
      home = cfg.dataDir;
    };

    users.groups.${cfg.group} = lib.mkIf cfg.createGroup { };

    systemd.tmpfiles.rules = [
      "d ${cfg.dataDir} 0750 ${cfg.user} ${cfg.group} -"
      "d ${cfg.dataDir}/cache 0750 ${cfg.user} ${cfg.group} -"
      "d ${cfg.dataDir}/db 0750 ${cfg.user} ${cfg.group} -"
      # Seed the meeting registry once; never overwrite a deployed copy.
      "C ${cfg.dataDir}/meetings.toml 0640 ${cfg.user} ${cfg.group} - ${codeDir}/meetings.toml"
    ];

    systemd.services."3gpp-stats-fetch" = lib.mkIf cfg.fetch.enable {
      description = "Fetch 3GPP portal meeting/participant snapshots and rebuild the country DB";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        # Bootstrapping an empty portal cache takes ~1,450 requests.
        TimeoutStartSec = "2h";
        User = cfg.user;
        Group = cfg.group;
        WorkingDirectory = cfg.dataDir;
        ExecStart = "${fetchScript}";
        UMask = "0027";
        NoNewPrivileges = true;
        PrivateTmp = true;
        ProtectHome = true;
        ProtectSystem = "full";
        ReadWritePaths = [ cfg.dataDir ];
      }
      // lib.optionalAttrs (cfg.portal.environmentFile != null) {
        EnvironmentFile = cfg.portal.environmentFile;
      };
    };

    systemd.timers."3gpp-stats-fetch" = lib.mkIf cfg.fetch.enable {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = cfg.fetch.interval;
        Persistent = true;
        RandomizedDelaySec = "1d";
      };
    };
  };
}

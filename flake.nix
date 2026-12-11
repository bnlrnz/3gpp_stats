{
  description = "3GPP SA3 contribution and attendance/country statistics";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f system nixpkgs.legacyPackages.${system});
    in
    {
      # The runtime Python environment. Consumers that drive stats.py as a
      # subprocess (e.g. the 3GPP Hub) use `bin/python3` from this package
      # with the source tree as cwd:
      #   <this>/bin/python3 stats.py plot --data-dir <data> …
      packages = forAllSystems (
        system: pkgs:
        let
          python = pkgs.python313.withPackages (ps: with ps; [
            pandas
            matplotlib
            openpyxl
            pillow
            numpy
            requests
            keyring
            pyyaml
          ]);

          # Source tree in the read-only store: stats.py with cwd here and
          # the flake's python env as interpreter. Data files (meeting
          # spreadsheets, portal cache, country DB) are gitignored and
          # live in a writable data dir instead — see nixosModules.default.
          stats = pkgs.stdenv.mkDerivation {
            pname = "3gpp-stats";
            version = "0.1.0";
            src = self;

            nativeBuildInputs = [ pkgs.makeWrapper ];

            dontConfigure = true;
            dontBuild = true;

            installPhase = ''
              runHook preInstall
              mkdir -p $out/share/3gpp-stats $out/bin
              cp -r stats.py gppstats gpp_stats config meetings.toml $out/share/3gpp-stats/
              makeWrapper ${python}/bin/python3 $out/bin/3gpp-stats \
                --add-flags "$out/share/3gpp-stats/stats.py" \
                --chdir "$out/share/3gpp-stats" \
                --set PYTHONPATH "$out/share/3gpp-stats"
              runHook postInstall
            '';

            meta = {
              description = "3GPP SA3 contribution and attendance/country statistics (source tree)";
              mainProgram = "3gpp-stats";
              platforms = systems;
            };
          };
        in
        {
          default = python;
          inherit python stats;
        }
      );

      devShells = forAllSystems (
        system: pkgs:
        let
          python = pkgs.python313.withPackages (ps: with ps; [
            pandas
            matplotlib
            openpyxl
            pillow
            numpy
            requests
            keyring
            pyyaml
            pytest
            ipdb
          ]);
        in
        {
          default = pkgs.mkShell {
            packages = [ python ];
            shellHook = ''
              echo "3gpp_stats development shell"
              echo "  Run:    python stats.py <command>"
              echo "  Fetch:  GPPSTATS_USER=… GPPSTATS_PASSWORD=… python -m gpp_stats fetch …"
              echo "  Test:   pytest"
            '';
          };
        }
      );

      checks = forAllSystems (
        system: pkgs:
        let
          python = pkgs.python313.withPackages (ps: with ps; [
            pandas
            matplotlib
            openpyxl
            pillow
            numpy
            requests
            keyring
            pyyaml
            pytest
          ]);
        in
        {
          default = pkgs.runCommand "3gpp-stats-tests" { nativeBuildInputs = [ python ]; } ''
            cp -r ${self}/. .
            chmod -R u+w .
            PYTHONPATH=. pytest -q
            mkdir -p $out
          '';
        }
      );

      nixosModules.default = import ./nix/module.nix { inherit self; };

      formatter = forAllSystems (system: pkgs: pkgs.nixfmt);
    };
}

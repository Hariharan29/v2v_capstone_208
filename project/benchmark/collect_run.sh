#!/usr/bin/env bash
# collect_run.sh — gather everything needed to analyse a hand-run live fleet
# =============================================================================
# WHY THIS EXISTS. `run_penetration_sweep.sh` writes a 30-field `<tag>.meta.json`
# beside every log, because a log alone does not say what produced it. A run
# started by hand with `docker compose up` writes no such file, so the same
# provenance has to be captured deliberately — otherwise the numbers arrive
# with no machine, image, threshold or fleet size attached.
#
# That is not hypothetical here. H.98 retired three separate crypto latency
# records BECAUSE NONE OF THEM NAMED THE HOST, and they disagreed by up to 60%.
# A number whose origin cannot be checked is not a measurement.
#
# WHAT IT DELIBERATELY DOES NOT COLLECT:
#   * common/network_keys/ and benchmark/live/keys/ — private key material.
#     It is already in the repo; there is no reason to also mail it around.
#   * the dataset — tens of gigabytes, resolved locally on both machines.
#   * container filesystems — the attack-logger JSONL is not an input to
#     analyse_sweep(), which reads container stdout.
#
# USAGE — run from project/:
#     bash benchmark/collect_run.sh <tag>          # e.g. wsl_4v1a_001
#
# Run it ONCE WHILE THE FLEET IS UP (it captures live memory and CPU); it tears
# nothing down. Stop the stack yourself, then run it AGAIN with the same tag to
# capture the final log and the exit codes.
#
# Every step is best-effort: a missing tool or a stopped daemon records the
# failure in its own file and the collection continues. A collector that aborts
# halfway is worse than one that reports gaps.
set -uo pipefail

TAG="${1:-run$(date +%Y%m%d_%H%M%S)}"
OUT="benchmark/results/collected/${TAG}"
mkdir -p "$OUT"
echo "collecting into $OUT"

_run() {   # _run <outfile> <command...>
  local f="$1"; shift
  { "$@"; } > "$OUT/$f" 2>&1 || echo "(command failed: $*)" >> "$OUT/$f"
  # An EMPTY file is ambiguous: it reads the same whether the command produced
  # nothing or never ran. Say which.
  [ -s "$OUT/$f" ] || echo "(no output: the command ran and printed nothing)" \
    > "$OUT/$f"
}

# ── 1. THE ARTIFACT ─────────────────────────────────────────────────────────
# Everything analyse_sweep() reports comes from this one file.
# `-t` since Fix D: docker prepends an RFC3339 stamp with NANOSECOND
# resolution, which is what lets `chronological()` separate lines that would
# otherwise tie on a whole second (FINDINGS 30). The parser picks its mode per
# file, so a log captured without it still reads correctly.
echo "  [1/6] container logs"
docker compose logs -t --no-color > "$OUT/${TAG}.log" 2>&1 || true
wc -l "$OUT/${TAG}.log" 2>/dev/null || true

# The tee'd live copy, if one was running. Same data, chronologically
# interleaved rather than container-blocked — useful ONLY for diagnosing the
# dashboard, never as a second metric source.
shopt -s nullglob
for f in benchmark/results/live/*.live.log; do
  cp "$f" "$OUT/" 2>/dev/null || true
done
shopt -u nullglob

# ── 2. WHAT THE CONTAINERS ACTUALLY GOT ─────────────────────────────────────
# The rendered config is ground truth for every passthrough. H.75.6 exists
# because one setting declared in three places had three different answers.
echo "  [2/6] effective configuration"
_run "compose.config.yml" docker compose config
[ -f .env ] && cp .env "$OUT/env.txt"
_run "compose.ps.txt" docker compose ps -a

# Image names are NOT guessable: the services use `build:` with no `image:`, so
# compose derives the name from the project directory. Ask the CONTAINERS what
# they ran instead — correct under any project name.
_run "images.txt" docker compose images
{
  for c in $(docker compose ps -aq 2>/dev/null); do
    name=$(docker inspect -f '{{.Name}}' "$c" 2>/dev/null)
    img=$(docker inspect -f '{{.Image}}' "$c" 2>/dev/null)
    cfg=$(docker inspect -f '{{.Config.Image}}' "$c" 2>/dev/null)
    created=$(docker image inspect -f '{{.Created}}' "$img" 2>/dev/null)
    echo "${name}  config_image=${cfg}  built=${created}"
  done
} > "$OUT/image_created.txt" 2>&1 || true
[ -s "$OUT/image_created.txt" ] || echo \
  "(no containers found — was the stack up when this ran?)" \
  > "$OUT/image_created.txt"

# THE ENVIRONMENT THE CONTAINERS ACTUALLY RECEIVED. compose.config.yml above
# renders at COLLECT time, so it cannot see a shell-prefix override: a run
# started as `FL_CONTINUOUS=0 docker compose up` rendered back as "1" and the
# file looked authoritative while being wrong about the run. Ask each container
# what it was actually given.
{
  for c in $(docker compose ps -aq 2>/dev/null); do
    echo "=== $(docker inspect -f '{{.Name}}' "$c" 2>/dev/null) ==="
    docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" 2>/dev/null
    echo
  done
} > "$OUT/container_env.txt" 2>&1 || true
[ -s "$OUT/container_env.txt" ] || echo   "(no containers found — run this while the stack is UP; this file is the "  "only record of what a shell-prefix override actually set)"   > "$OUT/container_env.txt"

# ── 3. WHICH MACHINE ────────────────────────────────────────────────────────
# The third machine to run this system. Nothing from it is comparable to
# FINDINGS 20-23 without saying so.
echo "  [3/6] host provenance"
_run "host.uname.txt"     uname -a
_run "host.cpu.txt"       lscpu
_run "host.mem.txt"       free -h
_run "host.disk.txt"      df -h .
_run "docker.version.txt" docker version
_run "docker.info.txt"    docker info

# ── 4. DID IT RUN, OR WAS IT STARVED ────────────────────────────────────────
# Each vehicle declares memory: 2G. On a 16 GB box a fleet that OOM-killed or
# swapped produces numbers about the MACHINE, not the detector — the same class
# of error as the 2,300x thread regression (H.69).
echo "  [4/6] resource health"
_run "stats.txt" docker stats --no-stream
{
  for c in $(docker compose ps -aq 2>/dev/null); do
    docker inspect -f \
      '{{.Name}} OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} Restarts={{.RestartCount}} Status={{.State.Status}}' \
      "$c" 2>/dev/null
  done
} > "$OUT/oom.txt" 2>&1 || true
[ -s "$OUT/oom.txt" ] || echo \
  "(no containers found — run this while the stack is up, and again after)" \
  > "$OUT/oom.txt"
_run "dmesg.oom.txt" bash -c 'out=$(dmesg 2>/dev/null | grep -iE "oom|killed process" | tail -40);
  if [ -n "$out" ]; then echo "$out";
  elif dmesg >/dev/null 2>&1; then
    echo "(no OOM or kill events in dmesg — this is the GOOD case)";
  else echo "(dmesg not readable here; OOM cannot be ruled out from this file — see oom.txt)"; fi'

# ── 5. WHAT THE DASHBOARD SAW ───────────────────────────────────────────────
# For diagnosing the dashboard only. Never a metric source: every number in it
# already came from the log above.
echo "  [5/6] dashboard state (if running)"
_run "dashboard.state.json" bash -c \
  'curl -s --max-time 5 http://127.0.0.1:8099/api/state || echo "{}"'
_run "dashboard.pip.txt" bash -c 'python3 -m pip freeze 2>/dev/null || pip freeze'

# ── 6. A FIRST LOOK, so the sender sees what the receiver will ──────────────
echo "  [6/6] local analysis"
LOG_LINES=$(wc -l < "$OUT/${TAG}.log" 2>/dev/null || echo 0)
if [ "${LOG_LINES:-0}" -gt 50 ]; then
  _run "analysis.txt" python3 benchmark/analyse_sweep.py --log "$OUT/${TAG}.log"
else
  {
    echo "NO USABLE LOG CAPTURED (${LOG_LINES} lines)."
    echo
    echo "This is the one file the analysis needs. Likely causes:"
    echo "  * the stack was already torn down (docker compose down -v discards"
    echo "    the logs — capture BEFORE tearing down)"
    echo "  * this was not run from project/"
    echo "  * the docker daemon was not reachable — see compose.ps.txt"
  } > "$OUT/analysis.txt"
  echo
  echo "  !! WARNING: ${TAG}.log has only ${LOG_LINES} lines."
  echo "  !! That file is the ONLY metric source. Capture it BEFORE"
  echo "  !! 'docker compose down -v', which discards the logs."
fi

cat > "$OUT/README.txt" <<'ENDNOTE'
This run was NOT produced by run_penetration_sweep.sh, so it has no
<tag>.meta.json. compose.config.yml is the substitute: it renders every
setting the containers actually received.

NOT COMPARABLE to FINDINGS 20-23 without saying so — those came from a
different machine. See host.cpu.txt and host.mem.txt for this one.

Check BEFORE quoting anything: oom.txt and stats.txt. A starved or
OOM-killed fleet measures the machine, not the detector.
ENDNOTE
{
  echo "Collected: $(date -Is 2>/dev/null || date)"
  echo "Tag:       ${TAG}"
} >> "$OUT/README.txt"

echo
echo "collected files:"
ls -1 "$OUT" | sed 's/^/    /'
echo
echo "send this back:"
echo "    tar czf ${TAG}.tar.gz -C benchmark/results/collected ${TAG}"
du -sh "$OUT" 2>/dev/null
echo "(no key material and no dataset are included)"

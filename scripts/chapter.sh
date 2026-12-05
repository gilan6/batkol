#!/usr/bin/env bash
# One chapter's interleaved audiobook, every step back to back:
#   bash scripts/chapter.sh b2ch06        # then: tail -f ~/work/logs/b2ch06.log
# Register the chapter in batkol/sources_local.py first. Resumable: rerun after any stop, cached stages
# are skipped. Exit 3: the edition check needs a decision (see ~/work/<chapter>/edition_<lang>.md).
# Ends with the indexes, the virtual-player .zip bundle/TSV/report and a state backup; publishing stays a separate step.
# PY: interpreter (default: uv run python). BACKUP=0 skips the backup. INTERLEAVED_ARGS: e.g. --mp3 or --speeds 1,1,1
set -uo pipefail
ch=${1:?usage: bash scripts/chapter.sh CHAPTER}
cd "$(dirname "$0")/.." || exit 1
PY=${PY:-uv run python}
RUN=$HOME/work/$ch
LOG=$HOME/work/logs/$ch.log
mkdir -p "$(dirname "$LOG")"

step() {  # step LABEL MODULE ARGS...: one logged step; its exit code
  local label=$1 rc
  shift
  echo "== $(date +%Y-%m-%dT%H:%M:%S%:z) $label" >> "$LOG"
  $PY -m "$@" >> "$LOG" 2>&1
  rc=$?
  echo "== $(date +%Y-%m-%dT%H:%M:%S%:z) exit $rc" >> "$LOG"
  return $rc
}
stop() {  # stop CODE MESSAGE
  echo "[chapter] $ch: $2 (log: $LOG)" | tee -a "$LOG" >&2
  exit "$1"
}
said() { tail -n 5 "$LOG" | grep -q -- "$1"; }

echo "[chapter] $ch: started; log $LOG" >&2
[ -f "$RUN/sources.json" ] || step "sources fetch $ch" batkol.sources fetch "$ch" || stop 1 "fetch failed"
for lang in nl en; do
  if [ ! -f "$RUN/${lang}_asr.jsonl" ]; then
    step "analyze $ch $lang --slice 60" batkol.analyze "$ch" "$lang" --slice 60 || stop 1 "$lang slice failed"
    grep -a "projected for" "$LOG" | tail -n 1 >&2
  fi
  for run in 1 2 3 4 5 6; do  # ASR in runs of at most 20 min (whisper needed several, Parakeet takes one)
    step "analyze $ch $lang --stop-after asr (run $run)" batkol.analyze "$ch" "$lang" --stop-after asr \
      --asr-minutes 20 && break
    said "rerun to continue" || stop 1 "$lang ASR failed"
    [ "$run" = 6 ] && stop 1 "$lang ASR not done after 6 runs"
  done
  step "edition $ch $lang" batkol.edition "$ch" "$lang" || stop 1 "edition $lang failed"
  if ! step "analyze $ch $lang" batkol.analyze "$ch" "$lang"; then
    said "edition check decided" && stop 3 "the $lang text needs a decision: $RUN/edition_$lang.md"
    stop 1 "analyze $lang failed"
  fi
done
# shellcheck disable=SC2086  # INTERLEAVED_ARGS is a list of options
step "interleaved $ch ${INTERLEAVED_ARGS:-}" batkol.interleaved "$ch" ${INTERLEAVED_ARGS:-} || stop 1 "interleaved failed"
if [ "${BACKUP:-1}" != 0 ]; then
  bash scripts/backup_state.sh >> "$LOG" 2>&1 || stop 1 "backup failed"
fi
grep -a -E "^- (Units|Cuts inside speech|Units with an index risk)" "$RUN/interleaved/"*_report.md >&2
echo "[chapter] $ch: done. Check the report, then publish, e.g.:" >&2
echo "  bash scripts/publish.sh HP/book<N> HP/meta/book<N>/$ch $RUN/interleaved/*.{zip,tsv,md} $RUN/edition_*.md" >&2

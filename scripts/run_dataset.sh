#!/usr/bin/env bash
# Demos to finished LeRobot datasets on this laptop (CPU, no network, no training), so that the paid box only downloads small videos.
#   scripts/run_dataset.sh results/demos results/dataset      writes full/ (all training demos), mini/ (12 of them, for measuring the speed), SUMMARY.md
# Half of the training demos get Unity's camera pictures (config/vla.yaml, unity_share), chosen by name as in vla_box.py.
set -uo pipefail
cd "$(dirname "$0")/.."
demos=$(realpath "$1") out=$(realpath -m "$2")
[ -e "$out/full" ] && { echo "$out/full exists already: look at it first"; exit 1; }
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:dataset" || exit 1
mkdir -p "$out"
SUBVLA_FLAGS=unity_images .venv/bin/python - "$demos" "$out" <<'P' || exit 1
import sys
from pathlib import Path
sys.path[:0] = ["."]
from scripts.vla_box import use_unity
from subvla_core.flags import flag
from subvla_core.vla_pilot import load_config
demos, out = map(Path, sys.argv[1:])
assert flag("unity_images")
names = (demos / "train.txt").read_text().split()
looks = [n for n in names if use_unity(n, load_config()["train"]["unity_share"])]
missing = [n for n in looks if not (demos / "demos" / n / "pictures_unity.zip").exists()]
assert not missing, f"Unity pictures missing: {missing[:5]}"
(out / "train.txt").write_text("\n".join(names)); (out / "unity.txt").write_text("\n".join(looks))
kinds = {}
for n in names: kinds.setdefault(n.rsplit("_", 1)[0], []).append(n)
(out / "mini.txt").write_text("\n".join(n for k in sorted(kinds) for n in kinds[k][:4]))
print(len(names), "training demos,", len(looks), "with Unity's camera pictures")
P
start=$(date +%s) code=0
for kind in mini full; do
  list=train.txt; [ $kind = mini ] && list=mini.txt
  nice -n 19 docker run --rm --init --network none --memory 4g --cpus 8 --label project=subvla --entrypoint python3 \
    -v "$PWD/scripts:/repo/scripts:ro" -v "$PWD/subvla_core:/repo/subvla_core:ro" -v "$PWD/config:/repo/config:ro" -v "$demos:/demos:ro" -v "$out:/out" \
    gurdy3/vla:cuda /repo/scripts/vla_to_lerobot.py --demos /demos/demos --list /out/$list --unity /out/unity.txt --out /out/$kind > "$out/$kind.log" 2>&1 || { code=1; break; }
done
{ echo "# Datasets: $([ $code = 0 ] && echo OK || echo FAILED)"; echo; echo "- minutes: $(( ($(date +%s) - start) / 60 ))"
  for kind in mini full; do echo "- $kind: $(du -sm "$out/$kind" 2>/dev/null | cut -f1) MB, $(tail -n 1 "$out/$kind.log" 2>/dev/null | cut -c1-300)"; done; } | tee "$out/SUMMARY.md"
exit $code

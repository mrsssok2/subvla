#!/usr/bin/env bash
# On the rented box: the speech tools of the exam (Piper reads aloud, Whisper listens), same versions and same model files as on the laptop (checksums in config/speech.yaml).
set -euo pipefail
W=/workspace; S=$W/speech
echo "SUBVLA $(date -u +%T) setup: speech"
[ -x $S/bin/python ] || python3 -m venv $S
$W/vla/bin/uv pip install -q --python $S/bin/python faster-whisper==1.2.1 ctranslate2==4.9.0 onnxruntime==1.32.0 numpy==2.5.5 av==19.0.2 tokenizers==0.23.3 piper-tts==1.8.0 huggingface_hub==2.4.0
$S/bin/python - <<'P'
import shutil
from pathlib import Path
from huggingface_hub import hf_hub_download
home = Path.home() / "p5_models"
(home / "tts").mkdir(parents=True, exist_ok=True); (home / "whisper-turbo-ct2").mkdir(exist_ok=True)
for end in ("", ".json"):
    shutil.copy(hf_hub_download("rhasspy/piper-voices", f"en/en_US/lessac/medium/en_US-lessac-medium.onnx{end}", revision="8d2c956a41f53fda9e69322732b123196795ab29"), home / f"tts/piper-lessac.onnx{end}")
for f in ("model.bin", "config.json", "tokenizer.json", "vocabulary.json", "preprocessor_config.json"):
    shutil.copy(hf_hub_download("deepdml/faster-whisper-large-v3-turbo-ct2", f, revision="4df90f75321148c3a29a9e2351b7ddf8f5b115a8"), home / "whisper-turbo-ct2" / f)
P
(cd ~/p5_models && printf '%s  %s\n' b0253ea6c0d3bea6 whisper-turbo-ct2/config.json 297b13372ac43916 whisper-turbo-ct2/tokenizer.json c69260f2ab26d659 whisper-turbo-ct2/vocabulary.json \
  7ccc62c6f2765af1 whisper-turbo-ct2/preprocessor_config.json efe19c417bed055f tts/piper-lessac.onnx.json | while read h f; do [ "$(sha256sum "$f" | cut -c1-16)" = "$h" ] || { echo "SUBVLA wrong file: $f"; exit 1; }; done)
ln -sfn ~/p5_models/tts /tts; ln -sfn ~/p5_models/whisper-turbo-ct2 /stt
echo "SUBVLA $(date -u +%T) setup: speech is ready"

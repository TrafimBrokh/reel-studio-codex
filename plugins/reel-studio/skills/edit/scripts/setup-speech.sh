#!/bin/sh
# Install local speech recognition in one user-owned directory.
set -eu
data="$HOME/.local/share/reel-studio"
env_dir="$data/speech"
model="$data/models/base"
runtime="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
python=${PYTHON:-python3}
if [ -z "${PYTHON:-}" ] && [ -x "$runtime" ]; then
    python="$runtime"
fi
mkdir -p "$model"
if [ ! -x "$env_dir/bin/python" ]; then
    "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Set PYTHON to a Python 3.10+ executable, preferably 3.12.")'
    "$python" -m venv "$env_dir"
fi
if ! "$env_dir/bin/python" -I -c 'from faster_whisper import WhisperModel' 2>/dev/null; then
    "$env_dir/bin/python" -I -m pip --disable-pip-version-check install --no-cache-dir --only-binary=:all: 'faster-whisper==1.2.1'
fi

# Fetch model data only. Pin the model revision and validate all four files.
cd "$model"
url='https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66'
check() {
    "$env_dir/bin/python" -I -c 'import hashlib,sys
with open(sys.argv[1],"rb") as f:
    h = hashlib.sha256()
    for block in iter(lambda: f.read(1048576), b""):
        h.update(block)
    sys.exit(0 if h.hexdigest() == sys.argv[2] else 1)' "$1" "$2"
}
fetch() {
    if [ -f "$1" ] && check "$1" "$2"; then return; fi
    echo "Downloading $1"
    if [ ! -f "$1.part" ] || ! check "$1.part" "$2"; then
        curl -fLSs --retry 3 --connect-timeout 20 -C - "$url/$1" -o "$1.part"
    fi
    if ! check "$1.part" "$2"; then
        echo "Checksum mismatch for $1. Review $model/$1.part and retry." >&2
        exit 1
    fi
    mv "$1.part" "$1"
}
fetch config.json 56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a
fetch tokenizer.json fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab
fetch vocabulary.txt 34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913
fetch model.bin d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9
"$env_dir/bin/python" -I -c 'from faster_whisper import WhisperModel
WhisperModel(".", device="cpu", compute_type="auto", local_files_only=True)'
echo "Offline recognition is ready in $data."

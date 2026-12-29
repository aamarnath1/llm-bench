#!/usr/bin/env bash
set -euo pipefail

if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'Build on an Apple Silicon Mac.' >&2
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info[:3] == (3, 14, 10) else "Use Python 3.14.10.")'

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
destination="${1:-"$project/dist"}"
mkdir -p "$destination"
archive="$destination/llm-bench-macos-arm64.zip"
if [[ -e "$archive" ]]; then
  echo "Archive already exists: $archive" >&2
  exit 1
fi

scratch="$(mktemp -d -t llm-bench-mac)"
trap 'rm -rf -- "$scratch"' EXIT
python3 -m PyInstaller --noconfirm --onedir --windowed --target-arch arm64 \
  --name 'LLM Bench' --osx-bundle-identifier com.aamarnath1.llmbench \
  --distpath "$scratch/dist" --workpath "$scratch/work" --specpath "$scratch" \
  --add-data "$project/web:web" --add-data "$project/tasks/synthetic:tasks/synthetic" \
  --add-data "$project/tasks/reasoning:tasks/reasoning" \
  --add-data "$project/tasks/reasoning96:tasks/reasoning96" \
  --add-data "$project/tasks/advanced:tasks/advanced" \
  --add-data "$project/tasks/intermediate:tasks/intermediate" \
  --add-data "$project/tasks/applied:tasks/applied" \
  --add-data "$project/instruction_following_eval/data:instruction_following_eval/data" \
  --add-data "$project/instruction_following_eval/LICENSE:instruction_following_eval" \
  --add-data "$project/instruction_following_eval/PROVENANCE.md:instruction_following_eval" \
  --collect-data langdetect --copy-metadata langdetect --copy-metadata absl-py \
  --copy-metadata immutabledict --recursive-copy-metadata nltk \
  "$project/bench_macos.py"

app="$scratch/dist/LLM Bench.app"
codesign --verify --deep --strict "$app"
package="$scratch/LLM Bench"
mkdir "$package"
mv "$app" "$package/"
cp "$project/README.md" "$project/docs/BENCHMARK-GUIDE.md" "$project/SECURITY.md" "$package/"
cp -R "$project/docs" "$package/"
ditto -c -k --sequesterRsrc --keepParent "$package" "$archive"
(cd "$destination" && shasum -a 256 "$(basename "$archive")" > "$(basename "$archive").sha256")

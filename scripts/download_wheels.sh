#!/usr/bin/env sh
# Pre-download Linux wheels for the API image so `docker compose build` needs no network inside the
# container (slow proxies, offline venues). Run from the repo root on any OS with Python 3.12 + pip.
set -e
cd "$(dirname "$0")/../apps/api"
python -c 'import tomllib; print("\n".join(tomllib.load(open("pyproject.toml","rb"))["project"]["dependencies"]))' > wheels/requirements.txt
python -m pip download -d wheels -r wheels/requirements.txt \
  --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 \
  --platform linux_x86_64 --platform any \
  --python-version 3.12 --implementation cp --abi cp312 --abi abi3 --abi none --only-binary=:all:
echo "wheels ready: $(ls wheels/*.whl | wc -l) files"

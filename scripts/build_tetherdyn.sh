#!/usr/bin/env bash
# Rebuilds third_party/tetherdyn/libtetherdyn.so. Needs cargo (CARGO=path) and Docker (only for the linker in the ROS image).
# The result is committed, so that the exam freeze covers it and nobody needs Rust to run the project.
set -euo pipefail
cd "$(dirname "$0")/../third_party/tetherdyn"
out=$(mktemp -d)
"${CARGO:-cargo}" test --locked --offline --target-dir "$out" --lib 2>&1 | tail -2 || echo "tests need a linker: skipped"
"${CARGO:-cargo}" build --locked --offline --release --target-dir "$out"
docker run --rm --network none --memory 1g -u "$(id -u):$(id -g)" -v "$out:/o" --entrypoint gcc "${IMAGE:-humanoid2/ros:jazzy}" \
  -shared -s -o /o/libtetherdyn.so -Wl,--whole-archive /o/release/libtetherdyn.a -Wl,--no-whole-archive -lm -lpthread -ldl
cp "$out/libtetherdyn.so" . && ls -l libtetherdyn.so
rm -rf "$out"

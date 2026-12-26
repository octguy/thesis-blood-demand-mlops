#!/bin/bash
# Đóng gói đúng một commit, không kèm lịch sử và không kèm tệp chưa commit. Chạy ở máy cá nhân:
#   infra/ecs/make-release.sh <commit> <thư mục đích>
set -euo pipefail
[ $# -eq 2 ] || { echo "make-release.sh <commit> <thư mục đích>" >&2; exit 1; }
repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
sha=$(git -C "$repo" rev-parse --verify "$1^{commit}")
out=$(cd "$2" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git init --quiet --bare "$work/release.git"
git --git-dir "$work/release.git" fetch --quiet --depth 1 "file://$repo" "$sha:refs/heads/main"
git --git-dir "$work/release.git" symbolic-ref HEAD refs/heads/main
[ "$(git --git-dir "$work/release.git" rev-parse HEAD)" = "$sha" ]
tar -C "$work" -czf "$out/release-$sha.tar.gz" release.git
echo "$out/release-$sha.tar.gz"

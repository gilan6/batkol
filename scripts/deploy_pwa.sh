#!/usr/bin/env bash
# Deploy the zero-data static PWA shell (batkol/pwa/) to the public repo's gh-pages branch
# (https://gilan6.github.io/batkol/), leaving `main` and private/publish.sh untouched.
#   bash scripts/deploy_pwa.sh [remote_url]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PWA="$ROOT/batkol/pwa"
REMOTE="${1:-https://github.com/gilan6/batkol.git}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cp "$PWA"/{index.html,manifest.webmanifest,sw.js,icon.svg,icon-192.png,icon-512.png} "$TMP/"
touch "$TMP/.nojekyll"
cd "$TMP"
git init -b gh-pages -q
git config user.name "Gil Ilan Haham"
git config user.email "32485153+gilan6@users.noreply.github.com"
git add .
git commit -q -m "Deploy batkol/pwa/ shell (offline-first, zero user data)"
git remote add origin "$REMOTE"
git push -u origin gh-pages --force
echo "Deployed batkol/pwa/ to $REMOTE (gh-pages)"

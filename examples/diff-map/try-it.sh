#!/usr/bin/env sh
# Builds a throwaway git repo from before/ and after/, then maps its diff to session.jsonl.
# Everything here is fictional. Needs git and agent-receipts on your PATH.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp "$here"/before/* "$work"
git -C "$work" init -q
git -C "$work" add -A
git -C "$work" -c user.name=demo -c user.email=demo@example.com -c commit.gpgsign=false commit -qm before
cp "$here"/after/* "$work"
agent-receipts diff-map "$here/session.jsonl" --repo "$work" --base HEAD "$@"

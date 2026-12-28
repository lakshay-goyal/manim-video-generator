#!/bin/sh
# Builds the Python server and gives it to Vercel. The next sandbox that starts runs it.
# Needs Docker, and once before: npx vercel login && npx vercel link
set -e
cd "$(dirname "$0")/.."
npx vercel@latest vcr login docker
npx vercel@latest vcr build docker . tutor:latest --push

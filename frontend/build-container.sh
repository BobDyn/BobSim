#!/bin/sh
# Runs inside the Node container. Leave host dependencies and native modules alone.
set -eu
mkdir /tmp/build
tar -C /workspace/frontend --exclude=./node_modules --exclude=./test-results \
    --exclude=./playwright-report -cf /tmp/frontend.tar .
tar -C /tmp/build -xf /tmp/frontend.tar
cd /tmp/build
npm ci --ignore-scripts --no-audit --no-fund
npm run build -- --outDir /workspace/app/static/dist --emptyOutDir

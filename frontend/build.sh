#!/usr/bin/env bash
set -e
export PATH="/home/wangshengping/myconda/envs/sp_hedian/bin:$PATH"
cd "$(dirname "$0")"
echo "Node: $(node --version)"
npm run build

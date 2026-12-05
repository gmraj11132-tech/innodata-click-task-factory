#!/bin/bash
set -u

mkdir -p /logs/verifier
cd /app
python /tests/verify_reward.py

#!/usr/bin/env bash
# SocialPilot — Production Deployment
set -e
echo "Deploying SocialPilot..."
docker compose down --remove-orphans
docker compose pull
docker compose build --no-cache
docker compose up -d
echo "Deployed. Visit http://localhost"

#!/usr/bin/env bash
# TEST ONLY: creates a self-signed certificate for DOMAIN in ./certs. Production should use a certificate from your
# corporate CA or Let's Encrypt (see README) - browsers will warn about this one.
set -euo pipefail
DOMAIN="${1:?usage: $0 hub.example.com}"
DIR="$(cd "$(dirname "$0")/.." && pwd)/certs"
mkdir -p "$DIR"
openssl req -x509 -nodes -newkey rsa:2048 -days 365 -keyout "$DIR/privkey.pem" -out "$DIR/fullchain.pem" \
  -subj "/CN=$DOMAIN" -addext "subjectAltName=DNS:$DOMAIN"
chmod 600 "$DIR/privkey.pem"
echo "wrote $DIR/fullchain.pem and privkey.pem (valid 365 days)"

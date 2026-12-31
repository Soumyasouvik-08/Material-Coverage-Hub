#!/usr/bin/env bash
# Checks the host against the production spec (4 vCPU / 8 GB / 100 GB SSD, Docker, HTTPS) before `docker compose up`.
# Exit code 1 if anything is a hard failure; warnings do not fail.
cd "$(dirname "$0")/.." || exit 1
fail=0; ok() { echo "  ok    $*"; }; warn() { echo "  WARN  $*"; }; bad() { echo "  FAIL  $*"; fail=1; }
[ -f .env ] && set -a && . ./.env && set +a

echo "Host"
cpus=$(nproc); [ "$cpus" -ge 4 ] && ok "$cpus vCPU" || warn "$cpus vCPU (spec: 4) - the container CPU limits assume 4"
mem_kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo); mem_gb=$((mem_kb / 1024 / 1024))
[ "$mem_kb" -ge 7500000 ] && ok "$(awk -v k="$mem_kb" 'BEGIN{printf "%.1f", k/1048576}') GB RAM" || bad "only $(awk -v k="$mem_kb" 'BEGIN{printf "%.1f", k/1048576}') GB RAM (spec: 8) - memory limits in docker-compose.yml would overcommit"
root_free=$(df -Pk / | awk 'NR==2 {printf "%d", $4/1048576}'); [ "$root_free" -ge 20 ] && ok "${root_free} GB free on /" || warn "${root_free} GB free on / (images + MongoDB need ~20 GB)"
if [ -r /sys/kernel/mm/transparent_hugepage/enabled ] && ! grep -q '\[never\]' /sys/kernel/mm/transparent_hugepage/enabled; then
  warn "transparent hugepages are on; MongoDB recommends 'never' (see README, host tuning)"; else ok "transparent hugepages off"; fi
[ "$(cat /proc/sys/vm/swappiness 2>/dev/null || echo 60)" -le 10 ] && ok "vm.swappiness <= 10" || warn "vm.swappiness is $(cat /proc/sys/vm/swappiness) (recommended 1)"

echo "Docker"
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then ok "$(docker --version | cut -d, -f1), $(docker compose version --short)"; else bad "docker + the compose plugin are required"; fi

echo "Configuration (.env)"
[ -f .env ] || bad ".env missing (cp .env.example .env)"
for v in DOMAIN MONGO_ROOT_PASSWORD MONGO_APP_PASSWORD JWT_SECRET; do
  val="${!v:-}"; if [ -z "$val" ]; then bad "$v is empty"; elif echo "$val" | grep -qiE 'change-me|changeme'; then bad "$v still has the placeholder value"; fi
done
[ "${#JWT_SECRET}" -ge 32 ] && ok "JWT_SECRET length ok" || bad "JWT_SECRET must be >= 32 characters (openssl rand -base64 48)"
echo "$MONGO_APP_PASSWORD$MONGO_ROOT_PASSWORD" | grep -q '[@:/?#%]' && warn "MONGO_*_PASSWORD contains URI-special characters; use letters and digits (the password is embedded in MONGO_URI)"

echo "TLS"
tls="${TLS_DIR:-./certs}"
if [ -s "$tls/fullchain.pem" ] && [ -s "$tls/privkey.pem" ]; then
  ok "certificate files found in $tls"
  if command -v openssl >/dev/null; then
    openssl x509 -in "$tls/fullchain.pem" -noout -checkend 1209600 >/dev/null && ok "certificate valid for > 14 more days" || bad "certificate expires within 14 days (or is expired)"
    [ -n "${DOMAIN:-}" ] && openssl x509 -in "$tls/fullchain.pem" -noout -ext subjectAltName 2>/dev/null | grep -q "DNS:${DOMAIN}\b\|DNS:\*\.${DOMAIN#*.}" && ok "certificate covers $DOMAIN" || warn "could not confirm the certificate covers ${DOMAIN:-DOMAIN}"
  fi
else bad "$tls/fullchain.pem and privkey.pem not found"; fi
for p in 80 443; do ss -ltn 2>/dev/null | awk '{print $4}' | grep -q ":$p\$" && warn "port $p is already in use on this host"; done

echo "Backups"
bd="${BACKUP_DIR:-/srv/mat-hub/backups}"
if [ -d "$bd" ]; then
  free=$(df -Pk "$bd" | awk 'NR==2 {printf "%d", $4/1048576}')
  [ "$free" -ge 20 ] && ok "$bd has ${free} GB free" || warn "$bd has only ${free} GB free"
  [ "$(df -P "$bd" | awk 'NR==2 {print $1}')" = "$(df -P / | awk 'NR==2 {print $1}')" ] && warn "$bd is on the same disk as / - mount the separate backup volume there so a disk failure cannot take both"
else bad "$bd does not exist (mkdir -p it or mount the backup volume)"; fi

[ "$fail" -eq 0 ] && echo "PREFLIGHT PASSED" || echo "PREFLIGHT FAILED"
exit "$fail"

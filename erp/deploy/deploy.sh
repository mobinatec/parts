#!/usr/bin/env bash
set -Eeuo pipefail

ROOT=/srv/statour-erp
EDGE_CONTAINER=codesazan-edge-1
EDGE_CONFIG=/srv/codesazan/deploy/nginx/default.conf
NGINX_BACKUP=""
DEPLOY_SUCCESS=0

PARTS_FINANCE_SECRET=""
if [[ -f /srv/auto-parts/app/.env.production ]]; then
  PARTS_FINANCE_SECRET="$(python3 - <<'PY'
from pathlib import Path
for line in Path("/srv/auto-parts/app/.env.production").read_text().splitlines():
    if line.startswith("STATOUR_FINANCE_INTEGRATION_SECRET="):
        value = line.split("=", 1)[1].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        print(value)
        break
PY
  )"
fi
if [[ -n "${STATOUR_FINANCE_INTEGRATION_SECRET:-}" && -n "$PARTS_FINANCE_SECRET" && "$STATOUR_FINANCE_INTEGRATION_SECRET" != "$PARTS_FINANCE_SECRET" ]]; then
  echo "GitHub/shell and Parts production integration secrets differ; refusing deployment." >&2
  exit 2
fi
if [[ -z "${STATOUR_FINANCE_INTEGRATION_SECRET:-}" && -n "$PARTS_FINANCE_SECRET" ]]; then
  STATOUR_FINANCE_INTEGRATION_SECRET="$PARTS_FINANCE_SECRET"
fi
unset PARTS_FINANCE_SECRET
if [[ -z "${STATOUR_FINANCE_INTEGRATION_SECRET:-}" ]]; then
  read -rsp "Parts ↔ ERP integration secret (same value configured in Parts production): " STATOUR_FINANCE_INTEGRATION_SECRET
  printf '\n'
fi
if [[ "${#STATOUR_FINANCE_INTEGRATION_SECRET}" -lt 32 || "$STATOUR_FINANCE_INTEGRATION_SECRET" == *$'\n'* ]]; then
  echo "Integration secret must be at least 32 characters and contain no newline." >&2
  exit 2
fi
export STATOUR_FINANCE_INTEGRATION_SECRET

cleanup() {
  if [[ -n "$NGINX_BACKUP" && "$DEPLOY_SUCCESS" != 1 ]]; then
    echo "Deployment failed; restoring only the previous shared Nginx config." >&2
    cp -p "$NGINX_BACKUP" "$EDGE_CONFIG" || true
    docker exec "$EDGE_CONTAINER" nginx -t && docker exec "$EDGE_CONTAINER" nginx -s reload || true
  fi
}
trap cleanup EXIT

command -v docker >/dev/null
command -v git >/dev/null
command -v curl >/dev/null
command -v python3 >/dev/null
docker inspect "$EDGE_CONTAINER" >/dev/null
test -f "$EDGE_CONFIG"

if [[ -d "$ROOT/.git" ]]; then
  git -C "$ROOT" fetch https://github.com/mobinatec/parts.git main
  git -C "$ROOT" checkout -B main FETCH_HEAD
else
  mkdir -p "$(dirname "$ROOT")"
  git clone --single-branch --branch main https://github.com/mobinatec/parts.git "$ROOT"
fi

cd "$ROOT/erp"
if [[ ! -s .env ]]; then
  umask 077
  cat > .env <<EOF
ERP_ENV=production
CORE_DB_PASSWORD=$(openssl rand -hex 32)
FINANCE_DB_PASSWORD=$(openssl rand -hex 32)
INVENTORY_DB_PASSWORD=$(openssl rand -hex 32)
HR_DB_PASSWORD=$(openssl rand -hex 32)
IAM_DB_PASSWORD=$(openssl rand -hex 32)
AUTHZ_DB_PASSWORD=$(openssl rand -hex 32)
ERP_INTERNAL_SERVICE_TOKEN=$(openssl rand -hex 48)
IAM_PUBLIC_URL=https://identity.partstator.ir
IAM_BOOTSTRAP_ADMIN_USERNAME=erp-bootstrap-admin
IAM_BOOTSTRAP_ADMIN_PASSWORD=$(openssl rand -base64 36 | tr -d '\n')
KEYCLOAK_IMAGE=docker.io/keycloak/keycloak:26.8.0
OPENFGA_IMAGE=openfga/openfga:v1.23.1
OPENFGA_PRESHARED_KEY=$(openssl rand -hex 48)
FINANCE_ADMIN_TOKEN=$(openssl rand -hex 48)
STATOUR_FINANCE_INTEGRATION_SECRET=$STATOUR_FINANCE_INTEGRATION_SECRET
FINANCE_ALLOWED_ORIGINS=https://finance.partstator.ir
ERP_RABBITMQ_USER=erp_events
ERP_RABBITMQ_PASSWORD=$(openssl rand -hex 32)
EOF
  chmod 600 .env
fi

# Migrate only the known upstream default away from the failing Quay CDN.
# Preserve any operator-supplied custom Keycloak image.
python3 - <<'PY'
from pathlib import Path
path = Path(".env")
lines = path.read_text().splitlines()
old = "KEYCLOAK_IMAGE=quay.io/keycloak/keycloak:26.8.0"
new = "KEYCLOAK_IMAGE=docker.io/keycloak/keycloak:26.8.0"
updated = False
normalized = []
for line in lines:
    if line.split("=", 1)[0].strip() == "KEYCLOAK_IMAGE":
        normalized.append(new)
        updated = True
    else:
        normalized.append(line)
if not updated:
    normalized.append(new)
path.write_text("\n".join(normalized) + "\n")
path.chmod(0o600)
PY

# Update only the shared integration secret; retain all other generated credentials.
python3 - <<'PY'
import os
from pathlib import Path
path = Path(".env")
lines = path.read_text().splitlines()
key = "STATOUR_FINANCE_INTEGRATION_SECRET"
value = os.environ[key]
lines = [line for line in lines if not line.startswith(key + "=")]
lines.append(key + "=" + value)
path.write_text("\n".join(lines) + "\n")
path.chmod(0o600)
PY

docker compose --env-file .env config --quiet
# Recreate only missing ERP networks using their original, non-overlapping CIDRs.
# Existing networks are never changed; all 17 names are external to Compose.
while IFS='|' read -r net subnet internal; do
  if docker network inspect "$net" >/dev/null 2>&1; then
    actual_subnet="$(docker network inspect "$net" --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}')"
    actual_internal="$(docker network inspect "$net" --format '{{.Internal}}')"
    if [[ "$actual_subnet" != "$subnet" || "$actual_internal" != "$internal" ]]; then
      echo "FATAL: existing ERP network $net does not match its recorded subnet/internal setting; refusing to alter it." >&2
      exit 1
    fi
  else
    echo "Recreating missing ERP-only network $net with its original subnet $subnet."
    if [[ "$internal" == "true" ]]; then
      docker network create --driver bridge --internal --subnet "$subnet" "$net" >/dev/null
    else
      docker network create --driver bridge --subnet "$subnet" "$net" >/dev/null
    fi
  fi
done < <(python3 - <<'PY'
import json
from pathlib import Path
for item in json.loads(Path("deploy/network-map.json").read_text())["networks"]:
    print(f"{item['name']}|{item['subnet']}|{str(item['internal']).lower()}")
PY
)

# Registry/CDN downloads can time out on this VPS. Pull one image at a time,
# retry transient failures, and do not start a partial stack.
pull_with_retry() {
  local service="$1" attempt delay
  delay=10
  for attempt in 1 2 3 4 5 6; do
    echo "Pulling image for $service (attempt $attempt/6)..."
    if docker compose --env-file .env pull "$service"; then
      return 0
    fi
    if [[ "$attempt" -lt 6 ]]; then
      echo "Image pull failed for $service; retrying in ${delay}s..." >&2
      sleep "$delay"
      delay=$((delay * 2))
    fi
  done
  echo "Could not pull image for $service after six attempts." >&2
  return 1
}
for service in core-db finance-db inventory-db hr-db identity-db authorization-db openfga-migrate openfga keycloak events-broker; do
  pull_with_retry "$service"
done
# Certbot is also pulled before Nginx is modified, so registry failures remain harmless.
for attempt in 1 2 3 4 5 6; do
  if docker pull certbot/certbot:latest; then break; fi
  if [[ "$attempt" -eq 6 ]]; then
    echo "Could not pull certbot image; Nginx has not been changed." >&2
    exit 1
  fi
  sleep $((10 * (2 ** (attempt - 1))))
done

# Start ERP data stores before application containers/migrations. Only ERP containers
# are recreated; persistent named volumes are preserved.
docker compose --env-file .env up -d --wait --wait-timeout 240 --force-recreate \
  core-db finance-db inventory-db hr-db identity-db authorization-db events-broker

# Repair and verify database service DNS aliases before starting any ERP application/migration.
for pair in "core-db|statour-erp_core-data" "finance-db|statour-erp_finance-data" "inventory-db|statour-erp_inventory-data" "hr-db|statour-erp_hr-data" "identity-db|statour-erp_identity-data" "authorization-db|statour-erp_authorization-data"; do
  service="${pair%%|*}"; network="${pair#*|}"
  container_id="$(docker compose --env-file .env ps -a -q "$service" | head -n 1)"
  [[ -n "$container_id" ]] || { echo "FATAL: ERP database container missing: $service"; exit 1; }
  endpoint="$(docker network inspect "$network" --format '{{json .Containers}}' | python3 -c 'import json,sys; d=json.load(sys.stdin) or {}; t=sys.argv[1]; print(json.dumps(next((v for k,v in d.items() if k==t or k.startswith(t[:12])),None)))' "$container_id")"
  [[ "$endpoint" != "null" ]] || { echo "FATAL: $service is not attached to $network"; exit 1; }
  aliases="$(printf '%s' "$endpoint" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin).get("Aliases") or []))')"
  if ! printf '%s' "$aliases" | python3 -c 'import json,sys; sys.exit(0 if sys.argv[1] in json.load(sys.stdin) else 1)' "$service"; then
    echo "Repairing pre-start database DNS alias $service on $network."
    docker network disconnect "$network" "$container_id"
    docker network connect --alias "$service" "$network" "$container_id"
  fi
done

# Reconcile existing ERP containers against declared networks AND their service DNS aliases.
# Keep this logic in sync with the inline GitHub Actions deploy step; both paths must repair stale aliases.
# Existing containers may have been manually reattached without their Compose service
# DNS alias. Repair only ERP containers and only when the expected alias is missing.
ERP_COMPOSE_CONFIG="$(docker compose --env-file .env config --format json)"
while IFS='|' read -r service network alias; do
  container_id="$(docker compose --env-file .env ps -a -q "$service" | head -n 1)"
  [[ -n "$container_id" ]] || continue
  if ! docker network inspect "$network" >/dev/null 2>&1; then
    echo "FATAL: expected ERP network $network is missing for $service." >&2
    exit 1
  fi
  # Use the network's authoritative endpoint list; container inspect may be stale
  # after Compose recreates or reattaches a service during deployment.
  network_members="$(docker network inspect "$network" --format '{{json .Containers}}')"
  endpoint_state="$(printf '%s' "$network_members" | python3 -c 'import json,sys; d=json.load(sys.stdin) or {}; target=sys.argv[1]; matches=[v for k,v in d.items() if k == target or k.startswith(target[:12])]; print(json.dumps(matches[0]) if matches else "null")' "$container_id")"
  if [[ "$endpoint_state" == "null" ]]; then
    echo "Attaching ERP service $service to $network with DNS alias $alias."
    docker network connect --alias "$alias" "$network" "$container_id"
    continue
  fi
  endpoint_aliases="$(printf '%s' "$endpoint_state" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin).get("Aliases") or []))')"
  if ! printf '%s' "$endpoint_aliases" | python3 -c 'import json,sys; sys.exit(0 if sys.argv[1] in json.load(sys.stdin) else 1)' "$alias"; then
    echo "Repairing missing ERP DNS alias $alias on $network for $service."
    docker network disconnect "$network" "$container_id"
    docker network connect --alias "$alias" "$network" "$container_id"
  fi
done < <(printf '%s' "$ERP_COMPOSE_CONFIG" | python3 -c 'import json,sys; c=json.load(sys.stdin); p=c.get("name","statour-erp"); d=c.get("networks",{}); [(print("|".join((s, d.get(n,{}).get("name") or p+"_"+n, s)))) for s,v in c.get("services",{}).items() for n in (v.get("networks") or {}).keys()]')
docker compose --env-file .env up -d --build
docker compose --env-file .env ps

# Join the shared proxy only to the three dedicated ERP ingress networks.
for net in statour-erp_web-edge statour-erp_identity-edge statour-erp_gateway-edge; do
  docker network inspect "$net" >/dev/null
  if ! docker inspect "$EDGE_CONTAINER" --format '{{range $name, $cfg := .NetworkSettings.Networks}}{{println $name}}{{end}}' | grep -Fxq "$net"; then
    docker network connect "$net" "$EDGE_CONTAINER"
  fi
done

# Verify local upstreams before changing the shared Nginx configuration.
for spec in "18160|http://127.0.0.1:18160/" "18150|http://127.0.0.1:18150/health" "18140|http://127.0.0.1:18140/realms/statour/.well-known/openid-configuration"; do
  port="${spec%%|*}"
  url="${spec#*|}"
  ok=0
  for attempt in $(seq 1 60); do
    if curl --fail --silent --show-error "$url" >/dev/null 2>&1; then ok=1; break; fi
    sleep 5
  done
  if [[ "$ok" != 1 ]]; then
    echo "ERP upstream on port $port failed readiness; Nginx has not been changed." >&2
    docker compose --env-file .env logs --tail=100
    exit 1
  fi
done

EDGE_CERT_SOURCE="$(docker inspect "$EDGE_CONTAINER" --format '{{range .Mounts}}{{if eq .Destination "/etc/letsencrypt"}}{{.Source}}{{end}}{{end}}')"
EDGE_ACME_SOURCE="$(docker inspect "$EDGE_CONTAINER" --format '{{range .Mounts}}{{if eq .Destination "/var/www/certbot"}}{{.Source}}{{end}}{{end}}')"
if [[ -z "$EDGE_CERT_SOURCE" || -z "$EDGE_ACME_SOURCE" ]]; then
  echo "FATAL: could not resolve the edge proxy's certificate and ACME webroot mounts." >&2
  docker inspect "$EDGE_CONTAINER" --format '{{json .Mounts}}'
  exit 1
fi
echo "Using edge certificate volume: $EDGE_CERT_SOURCE"
echo "Using edge ACME webroot volume: $EDGE_ACME_SOURCE"
docker run --rm -v "$EDGE_CERT_SOURCE:/etc/letsencrypt" certbot/certbot:latest certificates

NGINX_BACKUP="$EDGE_CONFIG.backup.erp.$(date +%Y%m%d%H%M%S)"
cp -p "$EDGE_CONFIG" "$NGINX_BACKUP"
python3 "$ROOT/erp/deploy/configure_nginx.py" --stage challenge --config "$EDGE_CONFIG"
docker exec "$EDGE_CONTAINER" nginx -t
docker exec "$EDGE_CONTAINER" nginx -s reload

cert_text_has_san() {
  local cert_text="$1" host="$2"
  printf '%s\n' "$cert_text" | grep -Fq "DNS:$host"
}
cert_text_for_host() {
  local host="$1" cert_pem
  cert_pem="$(docker exec --user 0 "$EDGE_CONTAINER" cat "/etc/letsencrypt/live/$host/fullchain.pem" 2>/dev/null)" || return 1
  printf '%s\n' "$cert_pem" | openssl x509 -noout -text 2>/dev/null
}
cert_file_exists() {
  local host="$1"
  docker exec --user 0 "$EDGE_CONTAINER" sh -c "test -s '/etc/letsencrypt/live/$host/fullchain.pem'" >/dev/null 2>&1
}
cert_has_san() {
  local host="$1" cert_text
  cert_text="$(cert_text_for_host "$host")" || return 1
  cert_text_has_san "$cert_text" "$host"
}

for host in erp.partstator.ir identity.partstator.ir api.erp.partstator.ir finance.partstator.ir; do
  cert_file="$EDGE_CERT_SOURCE/live/$host/fullchain.pem"
  if cert_has_san "$host"; then
    echo "Existing edge certificate SAN covers $host; no renewal needed."
    continue
  fi
  echo "Certificate path diagnostics for $host:"
  if docker exec --user 0 "$EDGE_CONTAINER" sh -c "test -L '/etc/letsencrypt/live/$host/fullchain.pem'"; then
    docker exec --user 0 "$EDGE_CONTAINER" ls -l "/etc/letsencrypt/live/$host/fullchain.pem"
  else
    echo "fullchain is not a symlink"
  fi
  if docker exec --user 0 "$EDGE_CONTAINER" sh -c "test -e '/etc/letsencrypt/live/$host/fullchain.pem'"; then
    docker exec --user 0 "$EDGE_CONTAINER" ls -l "/etc/letsencrypt/live/$host/fullchain.pem"
  else
    echo "fullchain target is missing"
  fi
  archive_dir="/etc/letsencrypt/archive/$host"
  if docker exec --user 0 "$EDGE_CONTAINER" sh -c "test -d '$archive_dir'"; then
    docker exec --user 0 "$EDGE_CONTAINER" ls -l "$archive_dir" | tail -n 5
  else
    echo "certificate archive directory is missing"
  fi
  if [ "$(date -u +%s)" -lt "$(date -u -d '2026-12-31 15:20:00' +%s)" ]; then
    if cert_file_exists "$host"; then
      echo "FATAL: existing certificate is present but SAN could not be verified for $host; refusing to reissue and exhaust Let's Encrypt limits before 2026-12-31 15:20 UTC." >&2
    else
      echo "FATAL: certificate file is missing or unreadable for $host; refusing to reissue and exhaust Let's Encrypt limits before 2026-12-31 15:20 UTC." >&2
    fi
    exit 1
  fi
  echo "Certificate missing for $host or SAN-invalid; requesting a repaired certificate lineage."
  docker run --rm \
    -v "$EDGE_CERT_SOURCE:/etc/letsencrypt" \
    -v "$EDGE_ACME_SOURCE:/var/www/certbot" \
    certbot/certbot:latest certonly --webroot -w /var/www/certbot \
    --cert-name "$host" -d "$host" --non-interactive --agree-tos \
    --register-unsafely-without-email --force-renewal --no-directory-hooks
done

for host in erp.partstator.ir identity.partstator.ir api.erp.partstator.ir finance.partstator.ir; do
  cert_file="$EDGE_CERT_SOURCE/live/$host/fullchain.pem"
  file_san="$(cert_text_for_host "$host" | grep -F "DNS:$host" || true)"
  printf 'Certificate file SAN for %s:\n%s\n' "$host" "$file_san"
  if ! cert_text_has_san "$file_san" "$host"; then
    echo "FATAL: certificate file does not cover $host; refusing to publish TLS vhost." >&2
    exit 1
  fi
done

python3 "$ROOT/erp/deploy/configure_nginx.py" --stage tls --config "$EDGE_CONFIG"
docker exec "$EDGE_CONTAINER" nginx -t
docker exec "$EDGE_CONTAINER" nginx -s reload

# Nginx reload is asynchronous; retry origin SNI before declaring a mismatch.
for host in erp.partstator.ir identity.partstator.ir api.erp.partstator.ir finance.partstator.ir; do
  presented_cert=""
  origin_sni_ok=0
  for attempt in $(seq 1 20); do
    presented_cert="$(echo | openssl s_client -connect 127.0.0.1:443 -servername "$host" 2>/dev/null | openssl x509 -noout -subject -text 2>/dev/null || true)"
    if cert_text_has_san "$presented_cert" "$host"; then
      echo "Origin SNI SAN covers $host after Nginx reload (attempt $attempt/20)."
      origin_sni_ok=1
      break
    fi
    if [ "$attempt" -lt 20 ]; then sleep 1; fi
  done
  printf 'Origin certificate for %s:\n%s\n' "$host" "$presented_cert"
  if [ "$origin_sni_ok" != 1 ]; then
    echo "FATAL: origin Nginx is not presenting a certificate whose SAN covers $host after 20 reload checks." >&2
    docker exec "$EDGE_CONTAINER" nginx -T 2>&1 | grep -B 8 -A 12 -E "server_name[[:space:]].*\\b$host\\b|ssl_certificate[[:space:]]" || true
    exit 1
  fi
done

for url in \
  https://erp.partstator.ir/ \
  https://identity.partstator.ir/realms/statour/.well-known/openid-configuration \
  https://api.erp.partstator.ir/health; do
  curl --fail --silent --show-error "$url" >/dev/null
done

DEPLOY_SUCCESS=1
echo "ERP containers are healthy; all three public HTTPS endpoints passed smoke tests."
echo "Bootstrap admin credentials remain in the root-owned ERP .env; retrieve them over SSH and rotate after first login."

from pathlib import Path
import os
import re
import sys

CONFIG = Path("/srv/codesazan/deploy/nginx/default.conf")
MODE = sys.argv[1] if len(sys.argv) > 1 else "http"

lines = CONFIG.read_text().splitlines(keepends=True)
kept = []
i = 0
removed = 0
while i < len(lines):
    if re.match(r"^\s*server\s*\{", lines[i]):
        block = []
        depth = 0
        while i < len(lines):
            line = lines[i]
            block.append(line)
            depth += line.count("{") - line.count("}")
            i += 1
            if depth == 0:
                break
        if depth != 0:
            raise SystemExit("Unbalanced Nginx block; no changes made")
        if re.search(r"^\s*server_name\s+finance\.partstator\.ir\s*;", "".join(block), re.M):
            removed += 1
        else:
            kept.extend(block)
    else:
        kept.append(lines[i])
        i += 1

http = """
# Statour Finance isolated HTTP vhost.
server {
    listen 80;
    server_name finance.partstator.ir;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
        default_type "text/plain";
    }
    location / {
        proxy_pass http://autoparts-frontend:80;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
"""
https = """
# Statour Finance isolated HTTPS vhost.
server {
    listen 443 ssl;
    server_name finance.partstator.ir;
    ssl_certificate {os.environ.get("FINANCE_CERT_DIR", "/etc/letsencrypt/live/finance.partstator.ir")}/fullchain.pem;
    ssl_certificate_key {os.environ.get("FINANCE_CERT_DIR", "/etc/letsencrypt/live/finance.partstator.ir")}/privkey.pem;
    location / {
        proxy_pass http://autoparts-frontend:80;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
"""
if MODE not in ("http", "https"):
    raise SystemExit("Usage: configure_finance_nginx.py http|https")
if MODE == "https":
    cert_dir = os.environ.get("FINANCE_CERT_DIR", "/etc/letsencrypt/live/finance.partstator.ir")
    https = https.format(os=os)
CONFIG.write_text("".join(kept) + (http if MODE == "http" else https))
print(f"Replaced {removed} finance-only vhost block(s); preserved all other server blocks.")

#!/usr/bin/env python3
"""Append/replace only the three Statour ERP Nginx vhosts; never rewrite other sites."""
import argparse
import re
from pathlib import Path

HOSTS = {
    "erp.partstator.ir": ("erp-web", 8080),
    "identity.partstator.ir": ("keycloak", 8080),
    "api.erp.partstator.ir": ("api-gateway", 8000),
    "finance.partstator.ir": ("erp-web", 8080),
}
BEGIN = "# BEGIN STATOUR ERP ROUTES"
END = "# END STATOUR ERP ROUTES"


def render(stage: str) -> str:
    blocks = []
    for host, (upstream, port) in HOSTS.items():
        if host == "finance.partstator.ir" and stage == "tls":
            continue
        blocks.append(f"""server {{
    listen 80;
    server_name {host};
    location ^~ /.well-known/acme-challenge/ {{
        root /var/www/certbot;
        default_type text/plain;
    }}
    location / {{
        {"return 301 https://$host$request_uri;" if stage == "tls" else "return 404;"}
    }}
}}""")
        if stage == "tls":
            blocks.append(f"""server {{
    listen 443 ssl;
    http2 on;
    server_name {host};
    ssl_certificate /etc/letsencrypt/live/{host}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{host}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header Strict-Transport-Security "max-age=31536000" always;
    client_max_body_size 25m;
    location / {{
        proxy_pass http://{upstream}:{port};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Port 443;
        proxy_read_timeout 120s;
    }}
}}""")
    if stage == "tls":
        blocks.append("""server {
    listen 80;
    server_name finance.partstator.ir;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
        default_type text/plain;
    }
    location / { return 301 https://$host$request_uri; }
}
server {
    listen 443 ssl;
    http2 on;
    server_name finance.partstator.ir;
    ssl_certificate /etc/letsencrypt/live/finance.partstator.ir/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/finance.partstator.ir/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header Strict-Transport-Security "max-age=31536000" always;
    client_max_body_size 25m;
    location = /health {
        proxy_pass http://api-gateway:8000/internal/health/finance;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
    }
    location / {
        proxy_pass http://erp-web:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }
}""")
    return "\n\n".join(blocks)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("challenge", "tls"), required=True)
    parser.add_argument("--config", default="/srv/codesazan/deploy/nginx/default.conf")
    args = parser.parse_args()
    path = Path(args.config)
    original = path.read_text()
    if (BEGIN in original) != (END in original):
        raise SystemExit("ERP Nginx marker mismatch; refusing to edit config")
    if BEGIN in original:
        before, tail = original.split(BEGIN, 1)
        _, after = tail.split(END, 1)
        outside = before + after
    else:
        outside = original
    # Replace only legacy server blocks explicitly naming the Finance hostname.
    host = "finance.partstator.ir"
    if re.search(r"(?m)^\s*server_name\s+[^;]*\b" + re.escape(host) + r"\b", outside):
        starts = list(re.finditer(r"(?m)^\s*server\s*\{", outside))
        removals = []
        for match in starts:
            depth = 0
            quote = None
            escaped = False
            end = None
            for pos in range(match.start(), len(outside)):
                ch = outside[pos]
                if quote:
                    if escaped: escaped = False
                    elif ch == "\\": escaped = True
                    elif ch == quote: quote = None
                    continue
                if ch in {'"', "'"}: quote = ch
                elif ch == "{": depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = pos + 1
                        break
            if end is None:
                raise SystemExit("Unbalanced Nginx server block; refusing Finance replacement")
            block_text = outside[match.start():end]
            if re.search(r"(?m)^\s*server_name\s+[^;]*\b" + re.escape(host) + r"\b", block_text):
                removals.append((match.start(), end))
        for start, end in reversed(removals):
            outside = outside[:start] + outside[end:]
    for host in HOSTS:
        if host == "finance.partstator.ir": continue
        if re.search(r"(?m)^\s*server_name\s+[^;]*\b" + re.escape(host) + r"\b", outside):
            raise SystemExit(f"{host} already exists outside the ERP marker; refusing to modify another vhost")
    block = f"{BEGIN}\n{render(args.stage)}\n{END}"
    updated = outside.rstrip() + "\n\n" + block + "\n"
    if updated != original:
        path.write_text(updated)
    print(f"Configured only Statour ERP vhosts ({args.stage}); unrelated Nginx content preserved.")


if __name__ == "__main__":
    main()

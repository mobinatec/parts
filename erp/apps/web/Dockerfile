FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
ARG ERP_STAGING_CSP=false
RUN if [ "$ERP_STAGING_CSP" = "true" ]; then \\\n    sed -i "s#connect-src 'self' #connect-src 'self' http://127.0.0.1:18250 http://127.0.0.1:18240 #" /etc/nginx/conf.d/default.conf; \\\n  fi
COPY public/ /usr/share/nginx/html/
EXPOSE 8080

FROM node:22-alpine AS month-picker-build
WORKDIR /build
RUN npm init -y \
 && npm install --no-audit --no-fund --save-exact \
      react@18.3.1 react-dom@18.3.1 react-multi-date-picker@4.5.2 esbuild@0.25.0
COPY calendar/month-picker.jsx ./month-picker.jsx
RUN mkdir -p /out \
 && ./node_modules/.bin/esbuild month-picker.jsx --bundle --format=iife --target=es2020 \
      --outfile=/out/statour-month-picker.js --loader:.css=css

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY public/ /usr/share/nginx/html/
RUN mkdir -p /usr/share/nginx/html/vendor
COPY --from=month-picker-build /out/statour-month-picker.js /usr/share/nginx/html/vendor/statour-month-picker.js
COPY --from=month-picker-build /out/statour-month-picker.css /usr/share/nginx/html/vendor/statour-month-picker.css
EXPOSE 8080

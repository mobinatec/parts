FROM node:22-alpine AS calendar-build
WORKDIR /calendar
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY calendar-entry.js calendar-tests.js ./
RUN npm run test:calendar && mkdir -p public/vendor && npm run build:calendar

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY public/ /usr/share/nginx/html/
COPY --from=calendar-build /calendar/public/vendor/jb-calendar.js /usr/share/nginx/html/vendor/jb-calendar.js
EXPOSE 8080

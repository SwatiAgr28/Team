# Stage 1: Build React application
FROM node:20-alpine AS build

WORKDIR /app

COPY package*.json ./
RUN if [ -s package.json ] && grep -q '"dependencies"' package.json 2>/dev/null; then npm install; fi

COPY . .
RUN if [ -s package.json ] && grep -q '"build":' package.json 2>/dev/null; then npm run build; else mkdir -p dist && echo '<!DOCTYPE html><html><head><title>Incident Copilot</title></head><body><div id="root"></div></body></html>' > dist/index.html; fi

# Stage 2: Serve with nginx
FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]

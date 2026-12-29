FROM node:24-alpine AS build
WORKDIR /web
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build
FROM node:24-alpine
WORKDIR /web
COPY --from=build /web/dist dist
COPY server.mjs .
USER node
EXPOSE 5173
CMD ["node","server.mjs"]

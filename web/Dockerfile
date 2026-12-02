FROM node:22-alpine AS build
WORKDIR /web
ARG VITE_DIFY_BASE
ARG VITE_DIFY_APP_SITE
ARG VITE_DIFY_APP_STUDENT
ARG VITE_DIFY_APP_EMPLOYEE
ENV VITE_DIFY_BASE=$VITE_DIFY_BASE
ENV VITE_DIFY_APP_SITE=$VITE_DIFY_APP_SITE
ENV VITE_DIFY_APP_STUDENT=$VITE_DIFY_APP_STUDENT
ENV VITE_DIFY_APP_EMPLOYEE=$VITE_DIFY_APP_EMPLOYEE
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html

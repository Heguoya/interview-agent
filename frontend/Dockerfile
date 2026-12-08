# ============================================================
# Frontend (H5) — Multi-stage build
# Stage 1: Build the Vue3 + Vite static bundle
# Stage 2: Serve via nginx with API proxy
# ============================================================
FROM node:22-alpine AS builder

WORKDIR /app

# Layer cache: install deps first
COPY package.json package-lock.json ./
RUN npm ci

# Build the H5 app
COPY . .
RUN npx vite build

# ── Production stage ──
FROM nginx:1.25-alpine AS prod

# Nginx config with API/WS proxy + H5 serving
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copy the built H5 assets
COPY --from=builder /app/dist /usr/share/nginx/html/h5

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]

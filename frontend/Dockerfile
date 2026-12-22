FROM node:22-alpine AS builder

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

ARG BACKEND_INTERNAL_URL=http://bclean-backend:8000
ARG NEXT_PUBLIC_API_URL=
ENV BACKEND_INTERNAL_URL=${BACKEND_INTERNAL_URL}
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}

RUN npm run build

FROM node:22-alpine AS runner

WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000

ARG BACKEND_INTERNAL_URL=http://bclean-backend:8000
ENV BACKEND_INTERNAL_URL=${BACKEND_INTERNAL_URL}

RUN addgroup -S bclean && adduser -S bclean -G bclean

COPY --from=builder --chown=bclean:bclean /app/package.json ./package.json
COPY --from=builder --chown=bclean:bclean /app/next.config.ts ./next.config.ts
COPY --from=builder --chown=bclean:bclean /app/public ./public
COPY --from=builder --chown=bclean:bclean /app/.next ./.next
COPY --from=builder --chown=bclean:bclean /app/node_modules ./node_modules

USER bclean
EXPOSE 3000

HEALTHCHECK --interval=20s --timeout=5s --start-period=25s --retries=5 \
    CMD wget -qO- http://127.0.0.1:3000/ >/dev/null || exit 1

CMD ["npx", "next", "start", "-H", "0.0.0.0", "-p", "3000"]

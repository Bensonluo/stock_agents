# Frontend Dockerfile - Next.js 15
# Multi-stage build for production optimization

# Stage 1: Dependencies
FROM node:20-alpine AS deps
WORKDIR /app

# Copy package files
COPY package.json package-lock.json* ./

# Configure npm to use China mirror
RUN npm config set registry https://mirrors.cloud.tencent.com/npm/

# Install dependencies
RUN npm ci

# Stage 2: Build
FROM node:20-alpine AS builder
WORKDIR /app

# Copy dependencies
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Copy environment file for build time
ARG NEXT_PUBLIC_API_URL=/stock-api
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}
ENV NEXT_TELEMETRY_DISABLED=1
ENV NODE_ENV=production

# Build the application
RUN npm run build

# Stage 3: Production
FROM node:20-alpine AS runtime-source
WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1

# Create non-root user
RUN addgroup --system --gid 1001 nodejs
RUN adduser --system --uid 1001 nextjs

# Copy built files (public directory is optional)
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

# Set correct ownership
RUN chown -R nextjs:nodejs /app

# Copy only the runtime files into a clean final image. The upstream Node
# image bundles npm documentation, which is not needed to run the app.
FROM scratch AS runner
COPY --from=runtime-source /lib/ /lib/
COPY --from=runtime-source /usr/lib/ /usr/lib/
COPY --from=runtime-source /usr/local/bin/node /usr/local/bin/node
COPY --from=runtime-source /usr/local/bin/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
COPY --from=runtime-source /bin/busybox /bin/busybox
RUN ["/bin/busybox", "ln", "-s", "/bin/busybox", "/bin/sh"]
RUN ["/bin/busybox", "ln", "-s", "/bin/busybox", "/bin/wget"]
RUN ["/bin/busybox", "mkdir", "-p", "/tmp"]
RUN ["/bin/busybox", "chmod", "1777", "/tmp"]
COPY --from=runtime-source /etc/passwd /etc/passwd
COPY --from=runtime-source /etc/group /etc/group
COPY --from=runtime-source /etc/nsswitch.conf /etc/nsswitch.conf
COPY --from=runtime-source /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=runtime-source /etc/ssl/certs/ca-certificates.crt /etc/ssl/cert.pem
COPY --from=runtime-source /app /app
RUN ["/bin/sh", "-c", "test -z \"$(/bin/busybox find /app /usr /etc /lib /bin -type d -name docs -print -quit)\""]

ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
WORKDIR /app
USER nextjs
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD wget --no-verbose --tries=1 --spider http://127.0.0.1:3000/stock || exit 1
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["node", "server.js"]

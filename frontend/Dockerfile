# syntax=docker/dockerfile:1
FROM node:24-slim AS deps
WORKDIR /srv
RUN chown node:node /srv
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci

# Local development and checks. The source folder is mounted by Docker Compose.
FROM deps AS dev
COPY --chown=node:node . .
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

# Compiles the static site. On AWS these files go to S3, so no web server image is needed.
FROM dev AS build
RUN npm run build

# Browser tests. The version must match @playwright/test in package.json.
FROM mcr.microsoft.com/playwright:v1.66.1-noble AS e2e
WORKDIR /srv
RUN chown pwuser:pwuser /srv
USER pwuser
COPY --chown=pwuser:pwuser package.json package-lock.json ./
RUN npm ci
COPY --chown=pwuser:pwuser . .
CMD ["npm", "run", "e2e"]

FROM scratch AS dist
COPY --from=build /srv/dist /

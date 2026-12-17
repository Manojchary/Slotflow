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

FROM scratch AS dist
COPY --from=build /srv/dist /

# The preview e2e gate (see .preview/preview.toml `e2e`): claude-queue builds this
# with the preview and runs `npx playwright test` once after the seed. The image
# tag must match the exact @playwright/test version in package.json.
FROM mcr.microsoft.com/playwright:v1.63.0-noble
WORKDIR /e2e
COPY package.json package-lock.json ./
RUN npm ci
COPY playwright.config.ts ./
COPY tests ./tests
RUN chown -R pwuser:pwuser /e2e
USER pwuser
CMD ["npx", "playwright", "test"]

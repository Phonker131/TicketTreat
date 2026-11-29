# Reproducible frontend deployment

The Railway Frontend service builds with:

```sh
npm ci --include=dev --no-audit --no-fund && npm run build
```

Keep `package-lock.json` committed and in sync with `package.json`. CI uses
`npm ci` and audits production dependencies. Do not replace `npm ci` with
`npm install` in CI or the Railway build command: `ci` rejects drift instead
of updating the lockfile at deployment time.

# Technical Debt Status

## Runtime policy

- Production runs one Uvicorn worker because stream tokens, extraction cache and rate
  limits are process-local.
- Downloads use the backend proxy by default. CDN URLs are not included in the API
  response, and direct redirects require the explicit `ALLOW_DIRECT_CDN_REDIRECTS=true`
  opt-in.
- Deployments require a verified SSH `known_hosts` file through `DEPLOY_KNOWN_HOSTS`
  or the operator's `~/.ssh/known_hosts`.

## Validation gates

- Backend: `python -m unittest discover -s tests -p "test_*.py"`
- Frontend: `pnpm --dir web lint` and `pnpm --dir web build`
- Container: `docker build --tag video-downloader-service:ci .`

The same checks run in `.github/workflows/ci.yml` for pushes and pull requests.

# Dify Integration

Dify is optional. The application's normal business functions work without it.

## Configuration

Use two addresses:

- `VITE_DIFY_BASE`: the Dify address reachable from the user's browser.
- `DIFY_BASE_URL`: the Dify address reachable from the API container.

They can be the same public URL. When Dify runs outside Docker on the same host, examples are `http://localhost` for the browser and `http://host.docker.internal` on Docker Desktop. Linux hosts usually need the host's LAN address or the Dify Compose network.

Application keys named `DIFY_APP_KEY_*` are Dify API keys used by backend server-side integrations. The `VITE_DIFY_APP_*` values are public application share codes used by the embedded chat page. Do not place API keys in `VITE_*` variables because Vite embeds them in browser JavaScript.

## Initial chat setup

1. Import the required DSL from `dify/apps/`.
2. Publish each application.
3. Copy the API key into the matching `DIFY_APP_KEY_*`.
4. Put the public chat share code into the matching `VITE_DIFY_APP_*`.
5. Set `VITE_DIFY_BASE` and `DIFY_BASE_URL`.
6. Rebuild and restart:

```bash
docker compose up -d --build --wait web api
```

Leaving all Dify variables empty hides the floating chat entries and produces a clear "not configured" state on direct AI pages.

## Backend tools

Some workflows call authenticated FastAPI tools. Configure the same `AI_SERVICE_TOKEN` in the API environment and in Dify's HTTP tool authentication settings. The token is a service-to-service credential, not a user's login token.

The browser sends a short-lived chat identity token supplied by the logged-in application. Dify must pass it through only to supported tool calls and should not log it.

## Knowledge bases

Knowledge documents live in Dify. The application MySQL database does not mirror knowledge chunks or vectors. Import the material under `dify/knowledge/` or bind an existing Dify dataset, then update each workflow's knowledge-base node to the actual dataset UUID for that environment.

Dataset UUIDs and API keys are environment-specific and are not committed.

## Publishing

Updating a YAML file does not update a running Dify installation. Import or update the app in Dify, verify the graph, bind environment-specific credentials and datasets, test with all three roles, then publish the new version.

After publishing, test at least:

- a knowledge question with a valid source
- a question with no matching source
- a student read-only query
- an operation that needs confirmation
- an operation whose permission must be denied

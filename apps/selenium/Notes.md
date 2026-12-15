# selenium

## FAQ

### Endpoints

- WebDriver API: `http://<host>:9001`, with health at `http://<host>:9001/status` in standalone Compose.
- noVNC: `http://<host>:7900/?autoconnect=1&resize=scale` in standalone Compose. Websoft9 does not publish this port by default. The password comes from `SE_VNC_PASSWORD`.

### Change the noVNC Password

The container reads `SE_VNC_PASSWORD` at startup. Update it in `.env` and recreate the container to apply it.

### Blank noVNC Screen

Selenium starts Chrome only when a WebDriver session is created. A blank virtual desktop with no active session is expected. Create a session to see the browser in noVNC:

```bash
curl -s -X POST "http://<host>:9001/session" \
  -H 'Content-Type: application/json' \
  -d '{"capabilities":{"alwaysMatch":{"browserName":"chrome"}}}'
```

When the session ends, Chrome closes and the noVNC screen goes blank again.

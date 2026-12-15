# ActiveMQ Notes

> Maintainer troubleshooting and verification notes. See `README.md` for the user guide.

## Sources

- Official image: https://hub.docker.com/r/apache/activemq
- Upstream Docker documentation: https://github.com/apache/activemq/tree/main/assembly/src/docker
- This package uses ActiveMQ Classic. The wrapper also handles the 5.19.x and 6.2.x image layouts.

## Image Wrapper (`src/entrypoint.sh`)

The wrapper applies Web Console changes at startup according to the Jetty layout:

| Version | Layout | Changes |
| --- | --- | --- |
| 5.19.x / 6.2.x | Monolithic `conf/jetty.xml` (Spring bean) | Add `0.0.0.0/0` and `::/0` to the allowlist. On 5.19.x, also synchronize the Jetty realm password and remove CSP `upgrade-insecure-requests`. |
| 6.3.x | Modular `conf/jetty/jetty-security.xml` | Add allowlist `<Item>` entries. |

- HTTP 403: `InetAccessHandler` permits only loopback by default. The allowlist expects `0.0.0.0/0` rather than the bare `0.0.0.0` address.
- 5.19.x authentication: The Web Console reads `jetty-realm.properties`; the upstream entrypoint writes only `users.properties`, so the wrapper synchronizes both.
- Restart loop: If the image CMD is cleared, `$@` is empty. The wrapper falls back to `activemq console`.

## Troubleshooting

- Check `docker ps`; the container should be `Up`. If it is `Restarting`, inspect `docker logs`.
- On the console listener, HTTP 401 without credentials means the allowlist passed and authentication is required. HTTP 403 indicates that the allowlist may not have taken effect.
- After upgrades, check for restart loops, console HTTP 403 responses, successful login, and the absence of `upgrade-insecure-requests` in the CSP header.

## Functional Checks

Use the console's published URL to run these deployment checks:

1. **Console login returns HTTP 200**
   ```bash
   curl -s -o /dev/null -w "%{http_code}" -u 'admin:<PASSWORD>' '<CONSOLE_URL>/admin/'
   ```

2. **Credentials can be changed**
   Change `ACTIVEMQ_WEB_PASSWORD` in `.env` and recreate the container. A restart alone does not apply the new value. The old password should return 401 and the new one 200.

3. **Sending a message increments the enqueue count**
   Use the console's Send page to send a message to a temporary queue, then inspect the broker's enqueue count through Jolokia:
   ```bash
   curl -u 'admin:<PASSWORD>' '<CONSOLE_URL>/api/jolokia/read/org.apache.activemq:brokerName=localhost,type=Broker/TotalEnqueueCount'
   ```

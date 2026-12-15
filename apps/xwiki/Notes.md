# XWiki Notes

Maintenance notes. See the app README for deployment instructions.

## Upstream

- Official image: https://hub.docker.com/_/xwiki
- Image source: https://github.com/xwiki/xwiki-docker
- Releases: https://github.com/xwiki/xwiki-platform/releases

## Version and Image

- The `18.7` tag uses the MySQL and Tomcat variant. The package does not set `XWIKI_VERSION`; the floating tag tracks the 18.7 patch releases.
- Upstream also publishes the `17.10` and `18.4` LTS lines. This package follows the stable line.

## Database

- The bundled `db` service uses MySQL 8.4. `DB_USER`, `DB_DATABASE`, `DB_PASSWORD`, and `DB_HOST` configure the connection. For direct Compose deployments, `DB_HOST` defaults to `db`.
- The bundled `src/mysql_init.sql` grants global privileges to the XWiki user. The migration reads `information_schema` and needs `PROCESS`; schema-only grants can leave the database at version 0.
- The MySQL configuration retains `utf8mb4`, `utf8mb4_bin`, and `explicit-defaults-for-timestamp=1`.

## First Start and Upgrades

- The Distribution Wizard downloads the Standard Flavor and needs outbound connectivity. Create the administrator in the wizard, not in the environment file.
- Before upgrading from 17.x to 18.x, back up both the XWiki and MySQL volumes, then complete the schema migration in the wizard.
- The package uses embedded Solr; it does not provision an external Solr service.
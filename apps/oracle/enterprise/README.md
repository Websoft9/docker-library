# Oracle Database Enterprise Edition

This package uses Oracle's [Enterprise base image](https://container-registry.oracle.com/ords/ocr/ba/database/enterprise). Accept Oracle's terms and authenticate to Oracle Container Registry on the host that will pull the image. See [Notes](Notes.md) for release acceptance.

Use the Oracle account and its Registry Auth Token (not the web password) when prompted by `docker login container-registry.oracle.com`. The `pullAuth` marker declares this prerequisite to App Store consumers; no credentials are stored in the package.

SQL*Net listens on port 1521. The default SID is `ORCLCDB`, the default pluggable database is `ORCLPDB1`, and the `data` volume persists `/opt/oracle/oradata`.

The 26ai image does not configure Enterprise Manager Express (port 5500), so this package publishes only the SQL*Net endpoint.

Keep the Compose hostname `oracle` when reusing the data volume: Oracle saves it in the listener configuration. For new databases, the package sets an SGA target of 1536 MiB and a PGA target of 512 MiB to leave headroom in a 4 GiB container. These settings do not reconfigure an existing database.
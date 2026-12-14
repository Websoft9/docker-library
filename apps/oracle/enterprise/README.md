# Oracle Database Enterprise Edition

This package uses Oracle's [Enterprise Release Update image](https://container-registry.oracle.com/ords/ocr/ba/database/enterprise_ru). To test manually, accept Oracle's terms and authenticate to Oracle Container Registry in an authorized test environment. See [Notes](Notes.md) for release acceptance.

SQL*Net listens on port 1521. Oracle documents port 5500 for Enterprise Manager Express. The default SID is `ORCLCDB`, the default pluggable database is `ORCLPDB1`, and the `data` volume persists `/opt/oracle/oradata`.
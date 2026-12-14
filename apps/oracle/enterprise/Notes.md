# Oracle Database Enterprise Edition Notes

Oracle documents `enterprise_ru:latest` and, for the current 26ai image, 4 GB of memory and 25 GB of disk. The minimum CPU requirement is not verified. The floating tag is not a pinned or tested release.

The [Oracle GitHub build directories](https://github.com/oracle/docker-images/tree/main/OracleDatabase/SingleInstance/dockerfiles) are used for version discovery, not proof of registry tags or platform availability. Downloads from the [Enterprise RU repository](https://container-registry.oracle.com/ords/ocr/ba/database/enterprise_ru) require accepting the Oracle Container Registry CPU Repository Terms and Restrictions.

Before publishing, verify an exact RU tag and architecture with an authorized account, confirm image-specific resource requirements, and validate fresh startup, SQL connectivity, persistence across recreation, and installation from the filtered library artifact. Do not share data volumes with the XE package.
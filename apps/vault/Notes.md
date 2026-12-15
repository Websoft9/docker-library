# Vault

HashiCorp Vault manages secrets and supports multiple authentication methods, including LDAP.

## Startup

This package starts Vault in dev mode. Vault initializes and unseals automatically, then prints the root token to the container logs. Dev mode keeps secrets in memory and is not suitable for production.

## GUI

The web UI is available on port `8200` and includes an interactive CLI.

## Configuration

Use `VAULT_LOCAL_CONFIG` to supply JSON configuration through the environment.
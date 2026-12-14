# App Lifecycle UX Spec

| Property | Value |
|---|---|
| Status | Draft |
| Applies to | platform app install and maintenance UX |
| Purpose | define minimal UX rules for dynamic app lifecycle problems |

## Core Rules

### 1. Entry First

- supported package model: V3 declares port groups in `services.<service>.ports[]`, identified by the owning service, container port and transport. Each group controls default publishing with `public`, lists `endpoints` and can declare `requireDomain` / `requireHttps` and native-variable `bindings`; see [V3 access declarations](app-package-redesign-spec.md#v3-访问声明)
- package validation is implemented; this platform UX and instance resolution are separate downstream work
- a verified no-entry V3 package has no port groups; an unknown legacy record is not a completed migration and must not be treated as confirmed no-entry
- default UI should show the entry, not raw ports
- Keep route configuration and reachability separate. Show **Configured, not verified** when user-facing reachability has not been checked; a probe from a Docker network does not prove reachability from the user's browser. Show a detected failure separately from an unconfigured route. Offer **Open** only for browser UI endpoints with an effective user-facing URL; for client endpoints, show the appropriate copyable connection address instead.
- For a declared endpoint with neither a gateway route nor a published host port, keep its purpose visible (for example, WordPress) and show **No browser access configured** with no **Open** action. If the consumer has verified reachability from the indicated Docker network, show **Docker network only** and offer a copyable internal address such as `wordpress-1uy84:80`, labeled with that network. Use the resolved instance-specific service address and container port, not a bare service key or transient container IP. If the target is inactive or unresolved, show its status without an address. This is distinct from an app with no declared endpoints.

### 2. Ports Are Secondary

- ports are advanced details, not the default interaction surface
- when an app has multiple exposed ports, label them by purpose: primary, admin, auxiliary, internal

### 3. Running Is Not Installed

- app state must distinguish between runtime health and setup completion
- minimum states: `not_ready`, `running_uninitialized`, `running_ready`

### 4. Account Mode Must Be Declared

- each app should declare how the first admin identity is obtained
- minimum modes: `package-managed`, `runtime-generated`, `first-login-created`, `external-auth`

### 5. Domain Change Is A Workflow

- changing domain must not be treated as a plain field edit
- the platform should handle it as an action with validation, rewrite, restart or rebuild, and verification

### 6. App-Specific Logic Belongs In Skills

- when correct install or maintenance depends on app-specific behavior, the platform should use an app-specific skill
- do not force all lifecycle operations into one generic form

# Developer Guide

- Write the dockerfile if there no suitale image for the application
- Write the docker-compose file and .env as per specifications
- Test it and pull request

Our specifications is very simple, you just only add the environments begin with **APP\_** reference from template

## Architecture

The architecture of the library is relatively simple, which is a collection of a large number of apps that are uniformly placed in the apps director. Each folder under apps is an independent and runnable Docker Compose project.

## Docker compose

You can understand the basic composition and specifications through the [Docker Compose template](../metadata/templates/new-app/docker-compose.yml.tmpl), The following points will help you quickly integrate into library project.

### Use official docker image

Try to use the official image as much as possible, unless there is no maintenance or updates have been stopped.

And you can also get image from public image hub:

- [DockerHub](https://hub.docker.com/)
- [Amazon ECR Public Gallery](https://gallery.ecr.aws)

### Microservices

The images used should be componentized as much as possible, with app main images and DB images, and web server images connected to achieve software availability.

### Networks

Use the Compose project network by default. Keep dependencies project-local and refer to them by their service names. Add an external network only when the package needs one.

### Volumes

We define all the names that need to be mounted at the end of docker-compose.yml and use them through references in different container.

### Health check

Whether the container starts normally through [Health check](https://docs.docker.com/engine/reference/builder/#healthcheck)

### Container name

Let Compose or the instance renderer assign container names. Set a hostname only when upstream requires it and preserve instance isolation.
 
### Logs limit

Some application have lots of logs which will need storages. If you want to limit it, below is referance

```
  wordpress:
    image: wordpress:6.9
    restart: unless-stopped
    logging:
      driver: "json-file"
      options:
          max-file: "5"
          max-size: 10m
```

### Bind mount

Suggest use the unified bind mount *src* which include config or script files for creating/modify application.

| file name          | Description                                                                                                                                                          | Necessity |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- |
| nginx-proxy.conf         | nginx config code section which will insert to server{} by websoft9 api, and it can override the exist location                                 | no        |
| php_exra.ini         | extra php.ini for PHP application, you can add it to docker-compose.yml if you want to use it                    | no        |


> you should add **proxy_pass  $forward_scheme://$server:$port$request_uri;** to your nginx-proxy.conf if you override default location /{}

> The Websoft9 platform reads this file as exactly `src/nginx-proxy.conf` and injects it into the Nginx Proxy Manager Proxy Host `server{}` block. It is not mounted into the app container, so `docker-compose.yml` does not reference it. Only server-context directives belong here; http-context directives such as `limit_req_zone` / `limit_conn_zone` are defined platform-side and must not be declared in this file.

## Environments

Use native application variables. Keep instance inputs in [.env](../metadata/templates/new-app/.env.tmpl) or the owning service's Compose environment as appropriate. Follow the [V3 package contract](app-package-redesign-spec.md). Do not add legacy platform environment aliases.
Declare access port groups and native address/port bindings under `services.<service>.ports[]` per [V3 access declarations](app-package-redesign-spec.md#v3-访问声明). Internal-scope services may declare optional `public: false` ports without domain/HTTPS support and without changing upstream Compose. Run `libs app-check --app <app> --gate access` and keep unverified evidence distinct from deployment results. Do not add top-level `access` or legacy port and URL aliases.

Declare generated secrets, database providers, and bindings on the owning service. Declare credentials on the corresponding access endpoint. Do not add legacy `W9_*` fields to V3 packages.


## Dockerfile

When we cannot find a suitable image, we have to compile the image by Dockerfile,We make a requirement in the following aspects.

### Parent Image

The parent image needs to follow the following point:

- The preferred image is the one provided by the official, as the official image has undergone extensive testing and verification, and has good stability and reliability.
- Select the smallest possible base image to reduce the size of the image and potential security vulnerabilities.
- Select images that have undergone security review and frequent updates.

### Files path

Main related files are all placed in two directories:

- root directory: Dockerfile, cmd.sh, entrypoint.sh
- src directory: config files or need to edit executable files

### Maintainability

Sufficient external interfaces need to be provided through environment variables, such as username,passowrd,port.

### LABEL

The elements of label are necessary: such as version,vendor,description.

## Configure fils

Configure files use src to mount to container

### PHP

1. Docker official image or Bitnami image have different method for php configuration
2. Docker official image need mount php_exra.ini to container
3. Bitnami image have envs of php configuration
4. As a reference, other php application should check if php conf.d directoy exist in container, mount php_exra.ini to this path

### MySQL 

## Metedata and Docs

### variables.json

Every application must contain a variables.json, which contains information such as version, trademark, document reference address, and running environment requirements.

### Repository Documentation

Finalize shared specifications, runbooks, and skill instructions in English. Chinese may be used for drafts and discussion. Keep intentional localizations, upstream names, and literal examples in their original form. Preserve document paths and existing link targets when translating, or update their references in the same change.

When retiring a shared document or compatibility path, check its callers and references in the CLI, workflows, skills, tests, and package templates. Keep a clearly labeled compatibility link where readers still depend on the old path. Retain dated evidence as evidence, not as a second source of current policy.

### App Documentation

Write top-level `README.md`, `CHANGELOG.md`, and `Notes.md` prose in English. When creating, updating, or migrating an app, review all three (where present), translate existing non-English prose, and correct stale facts related to the change. Preserve upstream names, URLs, literal commands, and generated section markers.

- `README.md` is the user-facing deployment and usage guide. `libs app-new` scaffolds it; `libs app-gen-readme --app <app>` regenerates package-derived content. Keep hand-written usage, package notes, and troubleshooting in the generator's marked `W9_GUIDE`, `W9_NOTE`, and `W9_TROUBLESHOOT` blocks. Correct derived facts in their source or the generator, not in generated output alone.
- `CHANGELOG.md` is scaffolded by `libs app-new` and maintained by hand. Record material package changes under `## YYYY-MM-DD`, with one bullet list per date. Keep it as the single change history; do not duplicate that history in the README or Notes. Do not add a changelog entry solely for a translation or wording fix.
- `Notes.md` is optional and maintained by hand. Create it only for durable maintainer context such as upstream quirks, design constraints, or reproduction steps. Move user-facing instructions to the README, and keep transient acceptance results in the test report rather than in Notes.

## FAQ

#### How to create new application?

Create a new application with `libs app-new` from `metadata/templates/new-app/`, then set your files:

1. docker-compose.yml

- Use a fixed image tag and keep selectable versions in `edition` and the corresponding service's `image` metadata.
- Do not expose external ports in the main database and message queue of web applications
- Reference `.env` from services that need its native variables.
- Use after declaring volumes
- The configuration file volumes uses the absolute path reference of src
- Do not write upstream reference comments in docker-compose.yml; upstream references live only in `variables.json` `upstream`
- Every published port line must carry an inline `# purpose` comment, e.g. `- "9001:80" # Web Console`

2. .env

- Use native application variable names and the new-app environment template.
- Declare access under `services.<service>.ports[]`; use port-level bindings for native address or port inputs and endpoint paths for shortcuts.
- Keep the container listener and the default host mapping literal in `docker-compose.yml`; do not reuse one variable for both sides of the mapping
- Declare verified database providers and bindings on the owning service.

#### Which environments added to .env file?

You know there three type container for an application:

- Application container
- Application assisting container: Which help application container for automatic install wizard, monitor...
- Independent Service: e.g database, mq, redis

We suggest add Application container and Application assisting container 's environments to .env

#### Which image tag should use?

- Prefer stable `x.x` tags when upstream publishes them and no exact patch pin is required.
- Use `x.x.x` only when the upstream image does not provide a usable `x.x` tag, or when an exact patch pin is required for compatibility, migration safety, or a known upstream regression.
- Do not use prerelease tags unless the issue explicitly targets prerelease testing.

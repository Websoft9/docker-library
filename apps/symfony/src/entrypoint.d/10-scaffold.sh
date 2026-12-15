#!/bin/sh
set -e

APP_DIR="${APP_DIR:-/var/www/html}"

if [ -f "${APP_DIR}/bin/console" ]; then
  echo "[symfony-runtime] Symfony application detected; skipping scaffold"
else
  echo "[symfony-runtime] No Symfony application found; creating a starter project..."
  TMP_ROOT="$(mktemp -d)"
  case "${SYMFONY_VERSION:-}" in
    ""|latest|stable)
      composer create-project symfony/skeleton "${TMP_ROOT}/app" \
        --no-interaction --prefer-dist
      ;;
    *)
      composer create-project symfony/skeleton "${TMP_ROOT}/app" \
        "${SYMFONY_VERSION%.*}.*" --no-interaction --prefer-dist
      composer require "symfony/framework-bundle:${SYMFONY_VERSION}" \
        --working-dir="${TMP_ROOT}/app" --with-all-dependencies --no-interaction --no-progress
      ;;
  esac

  cp -a "${TMP_ROOT}/app/." "${APP_DIR}/"
  rm -rf "${TMP_ROOT}"

  # composer create-project has already warmed var/cache inside the temp
  # directory, i.e. before the starter controller below existed. That cache
  # references the removed temp path and, because Symfony does not revalidate
  # the compiled container in prod, would leave the app without any route.
  rm -rf "${APP_DIR}/var/cache" "${APP_DIR}/var/log"

  mkdir -p "${APP_DIR}/src/Controller"
  cat > "${APP_DIR}/src/Controller/HomeController.php" <<'PHP'
<?php

namespace App\Controller;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

final class HomeController
{
    #[Route('/', name: 'app_home')]
    public function __invoke(): Response
    {
        return new Response('Symfony application is ready.');
    }
}
PHP

  if ! grep -q '^APP_SECRET=[^[:space:]]' "${APP_DIR}/.env.local" 2>/dev/null; then
    printf 'APP_SECRET=%s\n' "$(php -r 'echo bin2hex(random_bytes(32));')" >> "${APP_DIR}/.env.local"
  fi

  echo "[symfony-runtime] Starter project created."
fi

#!/usr/bin/env bash
# Start the whole app in GitHub Codespaces: database, API, Spring and web, with both books.
# Run it again at any time (bash .devcontainer/start.sh): what is already done is skipped.
set -euo pipefail
cd "$(dirname "$0")/.."

compose() { docker compose -f infra/docker-compose.yml "$@"; }

is_indexed() {
  local count
  count=$(compose exec -T db psql -U studymate -Atc \
    "SELECT count(*) FROM chunks WHERE course_id = '$1'" 2>/dev/null || echo 0)
  [ "$count" -gt 0 ]
}

# Signs the login tokens: created once, kept in a file that Git ignores.
[ -f infra/.env ] || echo "JWT_SECRET=$(openssl rand -hex 32)" > infra/.env

echo "1/4 Building the images (several minutes the first time)..."
timeout 60 sh -c 'until docker info > /dev/null 2>&1; do sleep 1; done'
compose build

echo "2/4 Database and books..."
mkdir -p data
compose up -d --wait db
for course in data-science statistics; do
  is_indexed "$course" || compose run --rm --user root api \
    sh -c "python -m scripts.download_book $course && python -m rag.ingest $course"
done
# The API does not run as root: let it save the PDFs added from the Library page.
compose run --rm --user root api chmod -R a+rwX data

echo "3/4 API and Spring..."
compose up -d api core
for _ in $(seq 1 60); do
  health=$(curl -s localhost:8000/health || true)
  [[ "$health" == *'"database":true'*'"spring":true'* ]] && break
  sleep 2
done
if [[ "$health" != *'"database":true'*'"spring":true'* ]]; then
  compose logs --tail 40 api core
  echo "The API or Spring did not start: read the lines above."
  exit 1
fi

echo "4/4 Web..."
compose up -d web
curl -s -o /dev/null --retry 30 --retry-delay 1 --retry-connrefused localhost:3000/login

if [ -n "${CODESPACE_NAME:-}" ]; then
  echo "Ready: https://${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
else
  echo "Ready: http://localhost:3000"
fi
if [ -z "${GOOGLE_API_KEY:-}" ]; then
  echo "No GOOGLE_API_KEY: answers, quizzes and Feynman grades need it. Add it in"
  echo "https://github.com/settings/codespaces for this repository, then restart the codespace."
fi

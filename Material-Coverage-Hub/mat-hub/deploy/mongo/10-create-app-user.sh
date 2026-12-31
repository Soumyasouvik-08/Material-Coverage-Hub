#!/bin/bash
# Runs once, on first start with an empty data volume. Creates the least-privilege user the API (and the backup
# job) connect with: readWrite on the application database only. The root user is never used by the app.
set -euo pipefail
mongosh --quiet -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin <<JS
const dbName = "${MONGO_DB:-material_hub}";
db.getSiblingDB(dbName).createUser({
  user: "${MONGO_APP_USER:-mathub}",
  pwd: "${MONGO_APP_PASSWORD}",
  roles: [{ role: "readWrite", db: dbName }]
});
print("created application user for " + dbName);
JS

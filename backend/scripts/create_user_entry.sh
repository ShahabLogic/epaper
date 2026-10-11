#!/bin/sh
# Create a real account inside the running API container:
#   docker compose -f docker-compose.prod.yml exec fastapi create-user --email E --name N --role teacher --school "Demo School"
# Passwords are prompted for, never passed on the command line, unless --password is given.
exec python -m app.create_user "$@"

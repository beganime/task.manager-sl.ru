# Elite Task production deployment

Target: Ubuntu, `task.manager-sl.ru`, PostgreSQL, Nginx and systemd.

The release is copied to `/opt/elite-task/releases/<timestamp>` and activated through
`/opt/elite-task/current`. Persistent files live in `/var/lib/elite-task`; secrets live only in
`/etc/elite-task/elite-task.env` with mode `0600`.

## Required production environment

```dotenv
APP_NAME=Elite Task API
ENVIRONMENT=production
DATABASE_URL=postgresql+asyncpg://elite_task:<generated>@127.0.0.1/elite_task
JWT_SECRET=<generated-64-byte-secret>
JWT_EXPIRE_MINUTES=1440
WS_TICKET_EXPIRE_SECONDS=60
CORS_ORIGINS=https://task.manager-sl.ru
AUTO_SEED=false
ALLOW_REGISTRATION=false
LOGIN_MAX_ATTEMPTS=5
LOGIN_WINDOW_SECONDS=900
UPLOAD_DIR=/var/lib/elite-task/uploads
MAX_UPLOAD_MB=20
```

Run `alembic upgrade head` before switching the `current` symlink. Create the first owner once:

```bash
cd /opt/elite-task/current/apps/api
/opt/elite-task/venv/bin/python -m app.cli bootstrap-owner --email admin@manager-sl.ru
```

The command prints a generated password once. Change it immediately through the admin panel.

Rollback switches `current` to the previous release and restarts `elite-task`; database rollback
requires a reviewed migration or restoration from `/var/backups/elite-task`.

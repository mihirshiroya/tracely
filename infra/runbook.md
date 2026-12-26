# Local operations

Use synthetic data only. Keep ports on loopback. All development roles including admin are available to anyone with local access.

- Check `docker compose ps`, then `curl -fsS http://localhost:5173/api/ready`. Inspect `docker compose logs --tail 50 worker` for a stalled queue. Never log batch contents or key values.
- Inspect backlog with `docker compose exec db psql -U postgres tracely_test -c "select attempts,count(*),min(created) from jobs where body is not null group by attempts"`. Five attempts stop automatic dispatch. Diagnose before replay. Restart with `docker compose restart worker`.
- If a credential is exposed, revoke it in the issuing admin session or use the key prefix with the authenticated DELETE endpoint. Stop ingestion during investigation. Isolate affected storage and verify deletion records before restoring any copy.
- Use `docker compose down` to stop while preserving PostgreSQL. Keep the local .env file private. No production backup or restore service is configured.

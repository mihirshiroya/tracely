# Local operations

Use synthetic data only. Keep ports on loopback. All development roles including admin are available to anyone with local access.

- Check `docker compose ps`, then `curl -fsS http://localhost:5173/api/ready`. Inspect `docker compose logs --tail 50 worker` for a stalled queue. Never log batch contents or key values.
- Inspect backlog with `docker compose exec db psql -U postgres tracely_test -c "select attempts,count(*),min(created) from jobs where body is not null group by attempts"`. Five attempts stop automatic dispatch. Diagnose before replay. Restart with `docker compose restart worker`.
- If a credential is exposed, revoke it in the issuing admin session or use the key prefix with the authenticated DELETE endpoint. Stop ingestion during investigation. Isolate affected storage and verify deletion records before restoring any copy.
- Use `docker compose down` to stop while preserving PostgreSQL. Keep the local .env file private. No production backup or restore service is configured.

## Isolated rehearsals

Run `scripts/recovery.sh` with the local database running. It creates two temporary synthetic databases, upgrades a previous schema, checks removal of plaintext fields, dumps and restores with PostgreSQL tools and replays a newer deletion. Both databases are discarded. The timer includes the logical backup. This does not establish point-in-time recovery or a production recovery time.

Run `scripts/qualification.sh` on Linux after setup from a committed tree with ports 55433 and 58000 free. It creates a disposable stack and random secrets. It schedules 20-span batches of synthetic approved content at 50 spans/s for a minute and 250 spans/s for five minutes. Check elapsed time against the requested duration because a slow system may fall behind. The probe measures acknowledgment and visibility of all batch spans using database polling, then requests the 24-hour metrics endpoint concurrently. It does not measure browser paint time. Avoid running other workloads while measuring.

## Incident drills

- Ingest backlog. Compare pending count and oldest job with the incoming rate. Scale consumers only with database headroom. Verify a synthetic trace and inspect the failure before using the admin replay control. Replay refuses live leases and completed batches.
- Provider outage. Stop new customer runner dispatches. Keep uncertain reservations intact. Reconcile using provider records before resuming. A lost response alone is insufficient evidence to release a reservation.
- Faulty deployment. Pause writers, preserve audit history and check compatibility before reverting application code. Rehearse schema fixes against a restored database and use a forward migration for data cleanup.
- Data loss. Restore to an isolated database, replay the independently retained deletion ledger before serving reads, invalidate derived snapshots and verify erasure across spans and payloads. Measure actual recovery point and time. Reissue affected credentials.
- Sensitive content. Disable capture and judging, revoke affected keys, restrict access and notify the responsible incident lead. Review exports and historical backups under the retention policy. Upgrade through 011_metadata before re-enabling reads on an older database. That revision removes any content field previously stored in trace metadata and queued jobs.

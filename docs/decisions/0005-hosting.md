# 0005: Hosting for Chief testing

Status: Accepted for Chief testing

Run one non-root Docker image on a free Render web service. Next standalone
owns the public port and proxies /api, including upgrades, to one Uvicorn
worker on loopback. This preserves host-only cookies and one room owner
without a second service, proxy dependency or custom domain.

Use a fresh database on the chief-testing Neon branch. Use a direct connection
for the API and migrations so a session lock lasts through the upgrade.
[Render reserves pre-deploy commands for paid services](https://render.com/docs/deploys).
Migrate before starting either process. Deploy only compatible schema changes
because the previous release may still be serving traffic.

[Free services sleep after 15 minutes without inbound traffic](https://render.com/docs/free).
An idle socket alone is insufficient. Allow time for cold starts, avoid
releases during interviews and rehearse reconnects. Reassess paid hosting
before using this for real interviews. Saved work survives, in-flight edits
can be lost. See [spec 08](../specs/08-deployment.md).

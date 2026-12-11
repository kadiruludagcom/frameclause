# Security and privacy

- CLI/MCP operations work on local clips and evidence. The workspace restriction and supported demuxer list are application guards, not an OS sandbox. Run only trusted local inputs by default and isolate untrusted media; keep FFmpeg, Pillow, the browser, and dependencies updated.
- The Studio binds to loopback and is not intended to sit behind a reverse proxy. Local processes with access to the Studio can see its listed media. Do not expose it to a network.
- Three.js capture executes trusted local scene code in its own browser profile. Code in a scene or dependency can make requests; do not hand this adapter arbitrary projects. Do not disable the browser sandbox outside a disposable isolated environment.
- MCP hosts can read requested evidence. Local reports and repair queues may contain literal prompt clauses, media names or decoded imagery. Review all exports and do not treat an approved result as permission to publish. See the [publication checklist](docs/publication.md).
- Report vulnerabilities privately via the maintainer's GitHub contact mechanism after publication. Do not put secrets, customer information or unredacted clips into public issues.

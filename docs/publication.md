# Publication checklist

Release only the reviewed source archive and synthetic fixtures. The package has no dependency on private media, production prompts, real evidence traces, credentials, or published video IDs.

- **Do not upload local runs.** Local JSON, HTML, evidence crops and receipt files can contain literal prompt clauses, work filenames, user data and identifiable video frames. Assume they are private until reviewed.
- **Check the actual Git history.** A clean archive does not audit a different checkout or existing Git commits, branches, tags, release attachments or CI artifacts. Publish from a clean, verified source tree, not a development workspace. Do not include editor caches, credentials, private notes or raw production assets.
- **Validate the target platforms.** Linux has been exercised locally. Run the documented test suite on Windows and macOS before promoting an RC to stable; do not imply green runs until observed.
- **Dependencies.** Do not ship external tools or their caches in the source archive. If a binary distribution is later proposed, audit its precise build configuration, notices, and redistribution requirements separately.

The release receipt checks integrity of known local files, not audience authorization or primary-source licensing.

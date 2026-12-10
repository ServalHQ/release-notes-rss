# Serval release notes RSS

The public subscription URL is [release-notes.xml](https://servalhq.github.io/release-notes-rss/release-notes.xml). The hourly workflow discovers weekly pages in the public Mintlify sitemap and reads their published Markdown. It keeps existing RSS items and stable IDs, appends newly published items, and uses the published highlight areas when available.

## Activate after review

1. Merge the refresh workflow.
2. In this repository's **Settings → Pages**, set the publishing source to **GitHub Actions**.
3. Run **Refresh release notes RSS** on `main` from the Actions tab. A manual run deploys even when the feed has no new items. Open the subscription URL signed out and confirm it serves XML.
4. If GitHub disables the schedule after 60 days without repository activity, re-enable the workflow from its Actions page and run it manually to catch up.

The workflow uses the RSS repository’s GitHub Pages permissions. The serving URL must be reachable for the refresh to preserve the published archive. On a fetch or parse failure, the run stops before deploying.

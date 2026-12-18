# ACN.TV Network — Daily Playlist Auto-Updater

## Quick Setup (~4 Minutes)

1. **Create a public GitHub repository** named `acn-tv-channels`.
2. **Upload the extracted files from this ZIP** into the repository:
   - `custom_channels.json` *(custom overrides + exclusion list)*
   - `update_channels.py` *(merges `iptv-org` `mal.m3u`, `in-kl.m3u`, `in.m3u`, and `sports.m3u`)*
   - `docs/my_channels.json` *(starter fallback only — overwritten with the full merged list on the first Action run)*
   - `.github/workflows/update-channels.yml` *(if drag-and-drop skips `.github`, create it manually via **Add file -> Create new file**)*
3. **Run the updater once:** Go to **Actions -> Update ACN TV Channels -> Run workflow**.
   - Open the finished run summary to see every Malayalam and Sports channel pulled from `iptv-org`.
4. **Enable GitHub Pages:** **Settings -> Pages -> Deploy from a branch -> `main` / `/docs` -> Save**.
5. Live playlist URL: `https://YOUR_GITHUB_USERNAME.github.io/acn-tv-channels/my_channels.json`

## Excluded Channels
- 24 News HD
- Asianet Suvarna News
- IN 24 News
- Janam TV
- Shekinah TV
- Raj Musix Malayalam
- Kannur Vision
- Wayanad Vision

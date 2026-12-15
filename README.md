# ASMR Description Search

Search ASMR videos on YouTube, Dailymotion and PeerTube by exact words in their descriptions. Free: GitHub Pages hosts it,
GitHub Actions updates it every 6 hours, and the YouTube Data API free quota feeds it.

## Setup (about 15 minutes)

1. **Get a YouTube API key (free, no card needed for this API).**
   At https://console.cloud.google.com create a project, enable **YouTube Data API v3**, then
   Credentials > Create credentials > API key. Restrict the key to YouTube Data API v3.
2. **Create a public GitHub repository** (for example `asmr-search`).
3. **Upload the contents of this folder** to it, including the `.github` folder.
   GitHub Desktop is the easiest way, because the web uploader can miss hidden folders.
4. In the repository: **Settings > Secrets and variables > Actions > New repository secret.**
   Name `YOUTUBE_API_KEY`, value your key. Never put the key in a file.
5. **Settings > Pages > Source: GitHub Actions.**
6. **Actions tab > Update and publish > Run workflow.**

Your site appears at `https://YOUR-USERNAME.github.io/asmr-search/`.

## How searching works
- Matching ignores case and punctuation but needs whole words in order:
  `no talking` matches "No-Talking", not "no more talking". `tap` does not match "tapping".
- Commas separate terms. Japanese, Chinese, Korean and Thai match inside unspaced text.

## Google search box (optional, free)
1. Go to https://programmablesearchengine.google.com and create a search engine.
2. Under "Sites to search" add up to 50, for example `youtube.com/watch*`, `vk.com/video*`,
   `bilibili.com/video/*`, `dailymotion.com/video/*`, plus ASMR directory sites you like.
3. Copy its Search engine ID into `site/config.js`. Google may show ads in the results.

## Translations
Common ASMR terms are built into `site/translate.js` (edit them if a phrase is off). Other words go to
MyMemory's free service (about 5,000 characters per visitor per day). Machine translations can be wrong.

## Other sites
- Dailymotion and PeerTube (via sepiasearch.org) are searched for "asmr" on each update. No keys needed.
- Dailymotion is moving to a new API, so its source may stop working. The run then shows a warning and
  everything else carries on.
- A video with the same title and length as a YouTube one is skipped as a likely copy. This cannot prove
  an uploader is the original creator; add bad accounts to `blocked_uploaders.txt`.

## Coverage and limits
- It cannot search all of YouTube at once. YouTube allows 100 searches a day, so the crawler
  uses them to find ASMR channels, then reads each channel's uploads. The index grows daily.
- A video counts as ASMR if its title, description, tags or channel name says so.
- Add favorite channels to `channels.txt` to index them first; edit `queries.txt` to widen discovery.
- Capped at 200,000 videos to stay within GitHub Pages' size limit (`MAX_VIDEOS` in `crawler/crawl.py`).

## Keeping it running
- GitHub can pause schedules in a public repo after 60 days without activity. If the "updated"
  date on the site goes stale, open the Actions tab and re-enable the workflow.
- YouTube's API Developer Policies apply to you as the operator. Read them:
  https://developers.google.com/youtube/terms/developer-policies . Google can ask for an audit or
  revoke a key. Do not use several projects to get extra quota.

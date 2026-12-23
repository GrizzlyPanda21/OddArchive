# The Odd Archive: setup

A faceless "weird history" page that makes and posts one short video a day.

Every day at 4:13 pm New York time, GitHub Actions:
1. reads Wikipedia's "On this day" for today's date,
2. has Claude pick the strangest story and write a 6–7 slide script (every number must appear in the Wikipedia text, or the story is thrown out),
3. narrates it with a free AI voice and renders a 1080×1920 video, using a freely licensed archive photo when one exists (credited on screen and in the caption),
4. publishes it to Instagram as a Reel, and sends it to your TikTok drafts.

Cost: about $0.01 a day for Claude. Everything else is free.

---

## Brand

- **Name:** The Odd Archive
- **Handle:** `@theoddarchives.daily` (on both TikTok and Instagram)
- **Profile picture:** `profile-picture.png`
- **Bio (both apps):**
  > History's strangest true moments, one a day. 📜
  > Real events. Sources in every caption.
- **Category (Instagram):** Education / Digital creator

---

## Step 1. Create the accounts (you)
1. TikTok and Instagram: sign up with the handle above, upload the profile picture and paste the bio.
2. Instagram: Settings → Account type and tools → **Switch to professional account** → Creator → category "Education". This is free and needed for automatic posting.

## Step 2. Put this folder on GitHub (you, in GitHub Desktop)
1. File → Add local repository → choose this folder → **create a repository** → name it `OddArchive`.
2. **Publish repository** and **untick "Keep this code private".** Instagram fetches each video from a public link, so the repo must be public. Nothing secret is in these files; keys go in GitHub Secrets.
3. On github.com → the repo → Settings → Secrets and variables → Actions → **New repository secret**:
   `ANTHROPIC_API_KEY` = your Claude API key (the same one Frontier Feed uses).

## Step 3. First test run
Actions tab → **Daily video** → **Run workflow**. In about 5 minutes the run page has a **video-1** download with the finished video and caption. Until Step 4 and Step 5 are done, the videos aren't posted automatically, so you can post these by hand.

## Step 4. Instagram auto-posting
1. Go to developers.facebook.com → My Apps → **Create app** → use case "Manage messaging & content on Instagram".
2. Open the app → Instagram → **API setup with Instagram login**.
3. Under "Generate access tokens", add your Instagram account and log in. Copy the **access token** and the **Instagram user ID** shown.
4. Add both as GitHub secrets: `IG_USER_ID` and `IG_ACCESS_TOKEN`.

The app can stay in development mode, because it only posts to your own account.

**Keep the token alive (optional, recommended).** Instagram tokens last 60 days. The job refreshes the token every day, but it needs permission to save the new one:
1. In GitHub → your profile → Settings → Developer settings → Fine-grained tokens → **Generate**.
2. Allow only the OddArchive repo, with **Secrets: Read and write**.
3. Save it as the repo secret `GH_SECRETS_TOKEN`.

## Step 5. TikTok drafts
1. Go to developers.tiktok.com → **Manage apps** → Connect an app.
2. Add **Login Kit** and the **Content Posting API**, with the scope `video.upload`.
3. Authorize your own TikTok account once to get a **refresh token**. Claude can walk you through this.
4. Add the GitHub secrets `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` and `TIKTOK_REFRESH_TOKEN`.

Each day the video then appears in TikTok's inbox and drafts. Open it, turn on **"AI-generated content"** and tap **Post**.

Fully automatic TikTok posting needs TikTok to audit the app. You can apply later in the developer portal.

---

## Rules that keep the account safe
- No bots for follows, likes or comments. They get accounts banned, and this project doesn't do them.
- No copyrighted music. Videos use only the narrator voice. You can add a sound from TikTok's or Instagram's own library when posting.
- Captions say "Narration: AI voice" and credit Wikipedia and the photo.
- Spend 10 minutes a day replying to comments. It's the biggest growth lever and can't be automated.

## Changing things
- **Posting time:** edit the `cron:` line in `.github/workflows/daily.yml` (the time is in UTC).
- **Voice:** set `VOICE` in the same file to another [Piper voice](https://huggingface.co/rhasspy/piper-voices). If it isn't a US voice, also update the download path.
- **Look:** edit `render.py` (colours near the top).
# The Odd Archive: setup

A faceless "weird history" page that makes and posts three short videos a day.

Three times a day (11:47 am, 4:13 pm and 7:37 pm New York time), GitHub Actions:
1. reads Wikipedia's "On this day" for today's date,
2. has Claude pick the strangest story and write a 6–7 slide script (every number must appear in the Wikipedia text, or the story is thrown out),
3. narrates it with a free AI voice and renders a 1080×1920 video, using a freely licensed archive photo when one exists (credited on screen and in the caption),
4. publishes it to Instagram as a Reel, and sends it to your TikTok drafts.

Cost: about $0.01 a day for Claude. Everything else is free.

---

## Brand

- **Name:** The Odd Archive
- **Handle:** `@theoddarchives.daily` (on both TikTok and Instagram)
- **Profile picture:** `profile-picture.png`
- **Bio (both apps):**
  > History's strangest true moments, three a day. 📜
  > Real events. Sources in every caption.
- **Category (Instagram):** Education / Digital creator

---

## Step 1. Create the accounts (you)
1. TikTok and Instagram: sign up with the handle above, upload the profile picture and paste the bio.
2. Instagram: Settings → Account type and tools → **Switch to professional account** → Creator → category "Education". This is free and needed for automatic posting.

## Step 2. Put this folder on GitHub (you, in GitHub Desktop)
1. File → Add local repository → choose this folder → **create a repository** → name it `OddArchive`.
2. **Publish repository** and **untick "Keep this code private".** Instagram fetches each video from a public link, so the repo must be public. Nothing secret is in these files; keys go in GitHub Secrets.
3. On github.com → the repo → Settings → Secrets and variables → Actions → **New repository secret**:
   `ANTHROPIC_API_KEY` = your Claude API key (the same one Frontier Feed uses).

## Step 3. First test run
Actions tab → **Daily video** → **Run workflow**. In about 5 minutes the run page has a **video-1** download with the finished video and caption. Until Step 4 and Step 5 are done, the videos aren't posted automatically, so you can post these by hand.

## Step 4. Instagram auto-posting
1. Go to developers.facebook.com → My Apps → **Create app** → use case "Manage messaging & content on Instagram".
2. Open the app → Instagram → **API setup with Instagram login**.
3. Under "Generate access tokens", add your Instagram account and log in. Copy the **access token** and the **Instagram user ID** shown.
4. Add both as GitHub secrets: `IG_USER_ID` and `IG_ACCESS_TOKEN`.

The app can stay in development mode, because it only posts to your own account.

**Keep the token alive (optional, recommended).** Instagram tokens last 60 days. The job refreshes the token every day, but it needs permission to save the new one:
1. In GitHub → your profile → Settings → Developer settings → Fine-grained tokens → **Generate**.
2. Allow only the OddArchive repo, with **Secrets: Read and write**.
3. Save it as the repo secret `GH_SECRETS_TOKEN`.

## Step 5. TikTok drafts
1. Go to developers.tiktok.com → **Manage apps** → Connect an app.
2. Add **Login Kit** and the **Content Posting API**, with the scope `video.upload`.
3. Authorize your own TikTok account once to get a **refresh token**. Claude can walk you through this.
4. Add the GitHub secrets `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` and `TIKTOK_REFRESH_TOKEN`.

Each day the video then appears in TikTok's inbox and drafts. Open it, turn on **"AI-generated content"** and tap **Post**.

Fully automatic TikTok posting needs TikTok to audit the app. You can apply later in the developer portal.

---

## Rules that keep the account safe
- No bots for follows, likes or comments. They get accounts banned, and this project doesn't do them.
- No copyrighted music. Videos use only the narrator voice. You can add a sound from TikTok's or Instagram's own library when posting.
- Captions say "Narration: AI voice" and credit Wikipedia and the photo.
- Spend 10 minutes a day replying to comments. It's the biggest growth lever and can't be automated.

## Changing things
- **Posting time:** edit the `cron:` lines in `.github/workflows/daily.yml` (the time is in UTC).
- **Voice:** set `VOICE` in the same file to another [Piper voice](https://huggingface.co/rhasspy/piper-voices). If it isn't a US voice, also update the download path.
- **Look:** edit `render.py` (colours near the top).
# The Odd Archive: setup

A faceless "weird history" page that makes and posts one short video a day.

Every day at 4:13 pm New York time, GitHub Actions:
1. reads Wikipedia's "On this day" for today's date,
2. has Claude pick the strangest story and write a 6–7 slide script (every number must appear in the Wikipedia text, or the story is thrown out),
3. narrates it with a free AI voice and renders a 1080×1920 video, using a freely licensed archive photo when one exists (credited on screen and in the caption),
4. publishes it to Instagram as a Reel, and sends it to your TikTok drafts.

Cost: about $0.01 a day for Claude. Everything else is free.

---

## Brand

- **Name:** The Odd Archive
- **Handle:** `@theoddarchive` (backups: `@oddarchive.history`, `@the.odd.archive`)
- **Profile picture:** `profile-picture.png`
- **Bio (both apps):**
  > History's strangest true moments, one a day. 📜
  > Real events. Sources in every caption.
- **Category (Instagram):** Education / Digital creator

---

## Step 1. Create the accounts (you)
1. TikTok and Instagram: sign up with the handle above, upload the profile picture and paste the bio.
2. Instagram: Settings → Account type and tools → **Switch to professional account** → Creator → category "Education". This is free and needed for automatic posting.

## Step 2. Put this folder on GitHub (you, in GitHub Desktop)
1. File → Add local repository → choose this folder → **create a repository** → name it `OddArchive`.
2. **Publish repository** and **untick "Keep this code private".** Instagram fetches each video from a public link, so the repo must be public. Nothing secret is in these files; keys go in GitHub Secrets.
3. On github.com → the repo → Settings → Secrets and variables → Actions → **New repository secret**:
   `ANTHROPIC_API_KEY` = your Claude API key (the same one Frontier Feed uses).

## Step 3. First test run
Actions tab → **Daily video** → **Run workflow**. In about 5 minutes the run page has a **video-1** download with the finished video and caption. Until Step 4 and Step 5 are done, the videos aren't posted automatically, so you can post these by hand.

## Step 4. Instagram auto-posting
1. Go to developers.facebook.com → My Apps → **Create app** → use case "Manage messaging & content on Instagram".
2. Open the app → Instagram → **API setup with Instagram login**.
3. Under "Generate access tokens", add your Instagram account and log in. Copy the **access token** and the **Instagram user ID** shown.
4. Add both as GitHub secrets: `IG_USER_ID` and `IG_ACCESS_TOKEN`.

The app can stay in development mode, because it only posts to your own account.

**Keep the token alive (optional, recommended).** Instagram tokens last 60 days. The job refreshes the token every day, but it needs permission to save the new one:
1. In GitHub → your profile → Settings → Developer settings → Fine-grained tokens → **Generate**.
2. Allow only the OddArchive repo, with **Secrets: Read and write**.
3. Save it as the repo secret `GH_SECRETS_TOKEN`.

## Step 5. TikTok drafts
1. Go to developers.tiktok.com → **Manage apps** → Connect an app.
2. Add **Login Kit** and the **Content Posting API**, with the scope `video.upload`.
3. Authorize your own TikTok account once to get a **refresh token**. Claude can walk you through this.
4. Add the GitHub secrets `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` and `TIKTOK_REFRESH_TOKEN`.

Each day the video then appears in TikTok's inbox and drafts. Open it, turn on **"AI-generated content"** and tap **Post**.

Fully automatic TikTok posting needs TikTok to audit the app. You can apply later in the developer portal.

---

## Rules that keep the account safe
- No bots for follows, likes or comments. They get accounts banned, and this project doesn't do them.
- No copyrighted music. Videos use only the narrator voice. You can add a sound from TikTok's or Instagram's own library when posting.
- Captions say "Narration: AI voice" and credit Wikipedia and the photo.
- Spend 10 minutes a day replying to comments. It's the biggest growth lever and can't be automated.

## Changing things
- **Posting time:** edit the `cron:` line in `.github/workflows/daily.yml` (the time is in UTC).
- **Voice:** set `VOICE` in the same file to another [Piper voice](https://huggingface.co/rhasspy/piper-voices). If it isn't a US voice, also update the download path.
- **Look:** edit `render.py` (colours near the top).

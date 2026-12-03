**Telegram bot to manage GitHub repos, branches, files, PRs and releases directly from Telegram.**

## Variables 
<details>
<summary><strong>Click Here</strong></summary>

### Required Variables

- **`TELEGRAM_API`** - Get this from [my.telegram.org](https://my.telegram.org)
- **`TELEGRAM_HASH`** - Get this from [my.telegram.org](https://my.telegram.org)
- **`BOT_TOKEN`** - Get this from [@BotFather](https://t.me/BotFather)
- **`DATABASE_URL`** - MongoDB database URL
- **`OWNER_ID`** - Your Telegram user ID
- **`GITHUB_PAT`** - GitHub Personal Access Token (scope: `repo`, add `delete_repo` to delete repos)
- **`UPSTREAM_REPO`** - Your forked repository URL for auto update
- **`UPSTREAM_BRANCH`** - Repository branch name
  
### Optional Variables

- **`AUTHORIZED_CHATS`** - Space-separated Telegram chat IDs where the bot is authorized to work (topics supported as `CHAT_ID|TOPIC_ID`)
- **`SUDO_USERS`** - Space-separated Telegram user IDs with sudo/admin-level access
- **`BASE_URL`** - Base URL used for web access (auto-set when using the Cloudflare tunnel)
- **`CMD_SUFFIX`** - Suffix added to bot commands
- **`SET_COMMANDS`** - Automatically sets bot commands in Telegram
- **`TG_PROXY`** - Telegram proxy configuration
- **`TIMEZONE`** - Timezone used by the bot for date and time operations
- **`REPO_URL`** - Repo button link shown in `/start`
- **`SUPPORT_URL`** - Support button link shown in `/start`
- **`UPTIMEROBOT_API_KEY`** - UptimeRobot Main API key, auto-creates and updates a monitor for `BASE_URL`
- **`UPTIMEROBOT_MONITOR_NAME`** - Monitor name used in UptimeRobot (default: `TheZake`)

</details>

## Main Feature

<details>
<summary><strong>GitHub Manager</strong></summary>

### Open Manager

Manage your GitHub repos and files directly from Telegram. Requires `GITHUB_PAT`.
```
/github
```

---

### Repositories

- List your repos (private/public icons, pagination)
- Create new repo (private or public)
- Rename repo, edit description and topics
- Change visibility (private/public)
- Delete repo (type repo name to confirm)
- Account info (login, public & private repo count)

---

### Branches

- Switch active branch
- Create new branch from active branch
- Merge active branch into default branch
- Change default branch
- Delete branch (default branch can't be deleted)

---

### Files

- Browse folders with pagination
- View file content or download it
- Create new file (text or upload, subfolders supported)
- Replace full file content
- Find & Replace inside a file
- Delete file

---

### Upload & Import

| Option | Description |
|--------|-------------|
| Push ZIP | Upload a `.zip`, all files are committed in one commit |
| Upload Files | Send multiple documents one by one, `/done` to finish |
| Import URL | Commit a GitHub repo URL or direct `.zip` link into the repo |
| Download ZIP | Get repo/branch archive in Telegram |
| Get Repo / ZIP | Fetch any repo URL or `.zip` link without opening a repo |

---

### Pull Requests

- List open PRs and view details
- Create new PR
- Merge, Squash or Rebase
- Close PR

---

### Releases & Actions

- Browse releases with assets and download count
- View workflow runs and Re-run them

---

### Extras

- **Custom Commit Message:** Saved per user, kept after restart. Send `-` to reset to auto.
- **Fork / Star:** Fork, star or unstar any repo by URL

</details>

## Deployment

<details>
<summary>
<strong>Heroku (One-Click Deploy)</strong>
</summary>

[![Deploy](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/ImKrishana/Telegram-To-Github/tree/main)

</details>
<details>
<summary>
<strong>Render (One-Click Deploy)</strong>
</summary>

[![Deploy to
Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/ImKrishana/Telegram-To-Github&branch=main)

</details>
<details>
<summary>
<strong>VPS/Locally</strong>
</summary>

### Prerequisites

Before starting, ensure you have:

- Docker installed ([Installation
  Guide](https://docs.docker.com/engine/install/))
- Docker Compose installed ([Installation
  Guide](https://docs.docker.com/compose/install/))

### Installation Steps

1.  **Clone the Repository**

    ``` bash
    git clone https://github.com/ImKrishana/Telegram-To-Github psb
    cd psb
    ```

2.  **Setup Configuration File**

    Create `config.py`:

    ``` bash
    nano config.py
    ```

    Add the required variables:

    ``` python
    BOT_TOKEN = "your_bot_token"
    TELEGRAM_API = 12345678
    TELEGRAM_HASH = "your_telegram_api_hash"
    DATABASE_URL = "your_mongodb_url"
    OWNER_ID = 123456789
    GITHUB_PAT = "your_github_token"
    UPSTREAM_REPO = "https://github.com/ImKrishana/Telegram-To-Github"
    UPSTREAM_BRANCH = "main"
    ```

    Save and exit (`Ctrl + X`, then `Y`, then `Enter`).

3.  **Start the Bot**

    ``` bash
    docker-compose up -d
    ```

    The bot will start in detached mode (background).

4.  **Verify Bot is Running**

    ``` bash
    docker-compose ps
    ```

    You should see the bot container with status `Up`.

</details>

### Other
<details>
<summary><strong>Broadcast System</strong></summary>

**Forward with Tag:**
Broadcast with original sender tag.
```
/broadcast -f
```

**Silent Broadcast:**
Broadcast without notification sound.
```
/broadcast -q
```

**Combined Options:**
```
/broadcast -f -q
```

---

### Edit Broadcasts

Edit previously sent broadcast messages.
```
/broadcast BROADCAST_ID -e
```

---

### Delete Broadcasts

Delete broadcast messages from all users.

```
/broadcast BROADCAST_ID -d
```

---

### Broadcast Options

| Flag | Description |
|------|-------------|
| `-f` or `-forward` | Forward message with tag |
| `-q` or `-quiet` | Send without notification |
| `-e` or `-edit` | Edit existing broadcast |
| `-d` or `-delete` | Delete broadcast |

**Important Notes:**
- Broadcast IDs are valid only until bot restart
- After restart, you cannot edit/delete old broadcasts
- Forwarded messages can only be deleted, not edited
- Stats show: Total, Success, Blocked, Deleted, Failed

</details>

<details>
<summary><strong>Authorization Management</strong></summary>

### Authorize Users/Chats

Grant access to users or groups to use the bot.

Authorizes the current chat.
```
/authorize
```
**Authorize Specific User/Chat:**
```
/authorize CHAT_ID or USER_ID
```
**Authorize Topic in Group:**
```
/authorize CHAT_ID|TOPIC_ID
```

---

### Unauthorize Users/Chats

Remove access from authorized users or groups.

Unauthorizes the current chat.
```
/unauthorize
```

**Unauthorize Specific User/Chat:**
```
/unauthorize CHAT_ID
```

**Unauthorize Topic:**
```
/unauthorize CHAT_ID|TOPIC_ID
```

</details>

<details>
<summary><strong>Sudo Management</strong></summary>

### Add Sudo

Promote a user to sudo. Sudo users can use all admin commands.
```
/addsudo USER_ID
```
Or reply to the user's message:
```
/addsudo
```

---

### Remove Sudo

Demote a sudo user.
```
/rmsudo USER_ID
```
Or reply to the user's message:
```
/rmsudo
```

**Note:** Sudo users added from config must be removed from config.

</details>

<details>
<summary><strong>BlackList System</strong></summary>

### BlackList Users

Restrict a user from using the bot.

**Permanent:**
```
/blacklist USER_ID
```

**Temporary:**
```
/blacklist USER_ID -t 1d
```

**Reply to User:**
```
/blacklist -t 2h
```

---

### Remove BlackList

```
/rmblacklist USER_ID
```

---

### Time Format

| Format | Description |
|--------|-------------|
| `30m` | Minutes |
| `12h` | Hours |
| `3d` | Days |

**Important Notes:**
- Temporary blacklist is removed automatically after expiry
- Blacklisted users get a restricted message on every command

</details>

## Extras

[![License](https://img.shields.io/github/license/ImKrishana/Telegram-To-Github)](https://github.com/ImKrishana/Telegram-To-Github/blob/main/LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-26A5E4?logo=telegram&logoColor=white)](https://t.me/LeechBots)

If you like this project, don't forget to give it a Star ⭐!

**Developer:** [The Zake](https://t.me/TheZake)

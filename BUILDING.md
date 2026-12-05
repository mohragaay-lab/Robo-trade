# Building the Windows installer (RoboTrader-Setup.exe)

You don't build it on your computer. GitHub builds it for free on a Windows machine every time the code changes. This is a one-time setup, about 10 minutes.

## One-time setup

1. **Create a free GitHub account** at github.com.
2. **Create a repository** (top right **+** → **New repository**). Name it `robo-trader`.
   - **Public** is simplest: then anyone you send the download link to can download the installer. The code holds no keys or passwords, so it's safe to be public.
   - **Private** also works, but then only you can download the installer, and you pass it on yourself.
3. **Give Claude access** so it can upload the code and start builds for you: in claude.ai, open **Settings → Connectors**, connect **GitHub**, and allow access to the `robo-trader` repository. Then tell Claude "done".

   (Or upload it yourself: on the repository page press **uploading an existing file**, drag in everything from the robo-trader folder, and press **Commit changes**.)

## Every build

- GitHub starts a build automatically after each change. Open the **Actions** tab to watch it: about 5 to 10 minutes.
- When it shows a green tick, open it and download **RoboTrader-Setup** under **Artifacts**.
- For a version to share with others, Claude (or you) adds a tag such as `v0.1.0`. The build then also publishes the installer under **Releases**, with a permanent link:
  `https://github.com/<your-user-name>/robo-trader/releases/latest/download/RoboTrader-Setup.exe`
  The website's "Download my robo app" button will point to that link.

## What the installer does

- Installs Robo Trader for the current Windows user only, so no administrator password is needed.
- Adds it to the Start menu, and optionally the desktop.
- Optionally starts it when you log in, so it never misses a trading day.
- Runs in the background with a green robot icon by the clock: right-click it for **Open dashboard**, **Stop the robo**, **Resume**, **Quit**. No black window.
- Keeps your settings, robo and history in `%LOCALAPPDATA%\RoboTrader`, so updating or reinstalling never loses them.

## Windows "unknown publisher" warning

Windows SmartScreen will warn that the publisher is unknown, because the installer isn't code-signed yet. Press **More info → Run anyway**. Before a public launch, buy a code-signing certificate so the warning goes away.

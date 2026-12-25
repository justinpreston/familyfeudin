# Family Feudin' 🏡
**Neighborhood, Soulful Christmas and Sasha's Sweet 16 editions**

A Family Feud–style station. **Each team plays alone**: **5 random questions** from the live edition's answer key, a **60-second clock** per question, **3 strikes**. Points come straight from the answer key (every board adds up to 100), totals go on the leaderboard, and the highest score wins.

**Editions:** each edition is an answer key with its own questions, title and colors. Three are saved in `data/editions/`: `neighborhood.json`, `soulful-christmas.json` (30 questions for a Black family Christmas; cranberry, evergreen and gold) and `sasha-sweet16.json`. A fresh copy of the game starts on Soulful Christmas.

**Switching editions:** open the Answer-key editor → pick an **Edition** → **Load this edition** → **Save**. The TV board and host phone change over by themselves. Then tap **New game** on the host phone to clear scores from the last edition. Loading replaces the live key (`data/answer_key.json`), so **Export JSON** first if you changed it. The original Sasha's Sweet 16 look (purple & gold) is preserved on the `sasha-sweet16-edition` branch.

**Making an edition:** copy a file in `data/editions/` and change its `edition` block: `title` (shown before "Family Feud"), `tagline`, and `skin` (a color set in `public/skins.css`; `neighborhood` is the base look).

**Answer-key settings:** `roundSize` (questions per team, also in the editor), `featuredMin` (minimum Sasha questions per round; 0 for Neighborhood), and `votesArePoints: true` (the key's numbers are already points, so the host phone hides "of N surveyed").

| Screen | Device | Address |
|---|---|---|
| **Game board** | TV at the party (Mac browser, full screen) | `http://localhost:8765` |
| **Connect your phone** | The Mac only (QR code setup) | `http://localhost:8765/setup` |
| **Host controls** | The station host's phone | Scan the QR code (or `http://<mac-wifi-ip>:8765/host?pin=######`; iPhones can also use `http://<mac-name>.local:8765/...`) |
| **Answer-key editor** | Laptop, before the party | `http://localhost:8765/editor?pin=######` |

Terminal prints the exact addresses and the 6-digit PIN when the game starts. Everything runs on your Wi-Fi only: no internet, accounts or installs beyond Python 3, which comes with macOS.

---

## Start it (about 2 minutes)
1. Double-click **`START_GAME.command`**. The first time, right-click it and choose **Open → Open**. If the Mac asks about incoming connections for Python, click **Allow**.
2. The Mac opens the **Connect your phone** page. On the host phone (iPhone or Android), open the **Camera**, point it at the big QR code and tap the link. The host controls open **already unlocked**, and the Mac shows **✓ Phone connected**.
   - The big code uses the Mac's Wi-Fi address. If it doesn't open, reload the setup page. On iPhone, you can also scan the **smaller backup code**, which uses the Mac's `.local` name.
   - On iPhone, open the backup link in Safari and tap **Share → Add to Home Screen**. Next time, just tap the **Feud Host** icon.
3. Click **Open the TV board →**. Press **F** for full screen and **click once** for sound.
4. Keep the Terminal window open all party. **Control+C** stops the game.

The connect page and the PIN only open **on the Mac itself**; guests' phones get "only opens on the Mac". The server also only answers requests sent to the Mac's own address (its IP, `localhost` or its `.local` name), so a website can't read the PIN through your browser. Wrong PINs lock a device out for a minute after 8 tries, and after 30 wrong PINs in 10 minutes from anywhere, only devices that already unlocked (the host phone) can get in. It also has a **Print the day-of checklist** button. The printout has no QR code or PIN on it.

**If the phone won't connect:** make sure it's on the **same Wi-Fi** as the Mac and that you clicked **Allow**. On guest or venue Wi-Fi, turn on the iPhone's **Personal Hotspot**, join the Mac to it, and reload the connect page; new codes appear.

---

## Test it on your Mac + iPhone (5 minutes, before the party)
1. **Mac:** open Terminal and run `cd ~/Downloads/SashasFamilyIsFeuding && python3 -m unittest discover -s tests`. The test run should end with **OK**.
2. **Mac:** double-click **`START_GAME.command`** (first time: right-click → **Open → Open**, then **Allow** incoming connections for Python). Terminal prints the PIN and addresses, and the **Connect your phone** page opens at `http://localhost:8765/setup`.
3. **iPhone:** join the **same Wi-Fi** as the Mac, open **Camera**, scan the big QR code, tap the link. The host controls open, and the Mac shows **✓ Phone connected**.
4. **Mac:** click **Open the TV board →**. **iPhone:** tap **Start ▶** on any team, start the clock, tap an answer and a strike. The board should flip the answer and show the X within a second.
5. **Clean up:** press **Control+C** in Terminal, then run `python3 server.py --reset` so the test scores don't carry into the party.

**Troubleshooting**
- *"Address already in use"*: another copy is still running. Close the other Terminal window, or run on another port with `FEUD_PORT=8766 python3 server.py`.
- *QR opens but the page won't load*: reload the connect page (the Wi-Fi address may have changed) and check you clicked **Allow** (System Settings → Network → Firewall). On an iPhone you can also scan the small backup code, which uses the Mac's `.local` name. Android can't open `.local` names, so the big code uses the Wi-Fi address.
- *`START_GAME.command` won't open*: run `chmod +x START_GAME.command` in Terminal, then right-click → **Open**.

---

## Running the station (host phone)

**Between teams** the TV shows the leaderboard. The phone lists every team with a **Start ▶** button.

| Step | What you do | What the TV shows |
|---|---|---|
| 1. Team arrives | Tap **Start ▶** next to their name | "Now playing" banner, Q1 with a **READY** clock |
| 2. Read the question | Read it aloud and say *"There are N answers on the board"* | Question and numbered panels |
| 3. Go | Tap **▶ Start 60-second clock** | Gold countdown ring, red for the last 10 s with ticks |
| 4. Guesses | Tap each **correct answer** (it flips and dings). Tap **✕ Strike** for a wrong one. A repeat of an answer already found is not a strike, so just ignore it. | Answer with its points, score climbs with a "+N" pop, big red X on strikes |
| 5. Question ends | Happens by itself at **3 strikes**, **0:00**, or **all answers found** (or tap **End question**) | "Time's up!" / "Three strikes!" / "Board cleared!" |
| 6. Wrap up | **Reveal the rest** (for fun, no points), then **Next question →** | Missed answers shown dimmed |
| 7. After the last question | **Final score →** reveals it on the TV. Copy the breakdown onto the traveling scorecard, then tap **Done** | Big score, points per question, current rank, then the leaderboard |

**Handy controls**
- **⏸ Pause / ▶ Resume** for disputes.
- **Undo** steps back one tap (an answer, a strike, end question…). If you undo while the clock was running, it comes back **paused**; tap Resume.
- **Answer given right at the buzzer?** After time's up, tap it. The phone asks *"Did they say it before time ran out?"*: OK counts it, Cancel just shows it.
- **Team options → Stop team** throws away a run in progress (for example, the team has to leave).
- **Results & Setup → Reset** next to a finished team lets them replay. **New game** clears every score.
- On a laptop: **Space** start/pause, **1–8** answer, **X** strike, **Z** undo.

## Questions and scoring
- All questions in the answer key form **one shared pool** (the team headings in the editor are just for organising). When a team starts, it draws **Questions per team** (5 for Neighborhood) random questions in random order (at least `featuredMin` about Sasha when the key has any). Questions no team has played yet come first, so **every question gets used**; after that, rounds can repeat questions. **New game** starts the pool over.
- Points work like the TV show: **every question is worth 100 points**, split by each answer's share of the votes on that board and rounded so the board always adds up to exactly 100 (Cranberry sauce, 5 of the 15 votes on its board → **33 points**). More votes never earns fewer points; when answers tie, a leftover point goes to the one listed higher. The answer key keeps the raw vote counts, and points are worked out when a team starts. A team's score is the **total points** it finds, and every team has the same maximum (100 × questions), so a team can't win just by drawing a bigger question.
- The TV board plays the bundled clips for team intros, question transitions, clock starts, answer reveals, strikes, timeouts, cleared boards, and final scores. Open **Settings** on the TV board to play or stop any of the 14 clips manually.
- **Ties share a rank.**
- Unrevealed answers are never sent to the TV, and the TV never shows another team's questions.
- On the host phone, unfound answers start **blurred** so nearby players can't peek. Tap **👁 Show answers** to read them; the phone remembers the choice. Tapping a blurred answer only un-blurs the list, it never scores.

## The answer key
Pre-loaded: 24 survey questions (6 about Sasha or Blaze): the 15 from the Director Guide plus 9 more from the same survey. 22 people surveyed, single-vote answers excluded. Questions are stored under the team headings only for organising.

Open the **Answer-key editor** to change anything:
- Survey size, seconds per question, and strikes.
- Team names. Add, remove or reorder teams and their questions (up to 5 questions per team, 8 answers per question).
- Answers and vote counts. Answers **rank themselves** by votes, and each shows how many **points** it's worth.
- **"Also accept"** wordings for each answer. Only the host sees these.
- **Paste** a whole key (format shown in the editor, starting each team with `Team:`), and **Export/Import JSON** to back it up.
- Press **Save**. A team already playing keeps the version it started with.

## Light or dark look

Every screen starts in the usual dark winter-night look. To switch, tap the **Look** button (top of the host phone, setup page and answer-key editor) or pick **Look** in the TV board's **Settings**. It cycles **Dark → Light → Auto** (Auto follows the device's own light/dark setting). Each device remembers its own choice, and tabs on the same Mac follow along, so changing it on the setup page also changes the TV board.

## Paper backup
If anything fails, switch to the printed answer sheets. The host phone always shows **points found** and **strikes** for the current question, and the final screen lists points per question, so you can transfer mid-game as the guide describes.

## Does progress survive a restart?
**Yes.** Every tap is saved to `data/game_state.json`. Restart and the station picks up exactly where it was, including finished scores and the team in progress. To clear all scores, use **New game** or run `python3 server.py --reset`. The answer key is never touched by a reset.

## Buzzers (optional)
Not needed for station mode. If you plug in USB or Bluetooth buzzers, **Results & Setup → Buzzers** can learn them, and pressing one shows a fun "LEFT buzzer works ✓" on the TV.

## Windows
**Build** (on a Windows PC with Python 3): run `.\build_windows.ps1` in PowerShell. It runs the tests and creates `dist\FamilyFeudin-Windows.zip` with a desktop launcher and **Play Family Feudin** shortcut.

**Play:** extract the complete ZIP folder and double-click **Play Family Feudin**. The launcher starts the game server without a terminal window and provides buttons for the TV board, phone QR setup, host controls and answer-key editor. Leave the launcher open while playing; **Quit** stops the server, and progress resumes next time.
- Windows may say *"Windows protected your PC"* (the app isn't code-signed): click **More info → Run anyway**.
- When Windows Firewall asks, allow **Private networks** so the phone can connect.
- Keep **Play Family Feudin** beside the `FamilyFeudin` folder when moving the package; the shortcut uses a relative path.
- Saved games, the PIN and the answer key live in the `data` folder next to the `.exe`. Launcher logs are in `%LOCALAPPDATA%\SashasFamilyFeudin\logs`.

## Mac app
**Get it:** download `FamilyFeudin-Mac.dmg` from the GitHub release (or from the **Build Mac app** run under the repo's Actions tab), or build it yourself on a Mac with `./build_mac.sh`. It runs on Apple Silicon and Intel Macs with macOS 11 or later, and doesn't need Python.

**Play:** open the DMG, drag **Family Feudin** onto **Applications**, then open it from Applications or Launchpad. The same launcher window as on Windows appears, with buttons for the TV board, phone setup and QR, host controls and the question editor. Keep it open while playing. Quit with the Quit button or Cmd+Q.
- When macOS asks about incoming network connections or Local Network access, click **Allow** so the phone can connect.
- Saved games, the PIN and the answer key live in `~/Library/Application Support/Family Feudin`. Launcher logs are in `~/Library/Logs/Family Feudin`.
- If the build was **not** signed (see below), macOS blocks it the first time: open **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.

### Signing and notarizing the Mac app
`build_mac.sh` follows Apple's guidance for apps distributed outside the Mac App Store: hardened runtime, every binary signed separately (no `--deep`), secure timestamps, notarization, and stapled tickets on the app and the DMG. Without credentials it falls back to an ad-hoc signature without the hardened runtime (its library check would reject the bundled Python). That build runs, but other Macs show the security warning.

To get builds that open with no warning, you need a paid [Apple Developer Program](https://developer.apple.com/programs/) membership. Add these five **repository secrets** (Settings → Secrets and variables → Actions):

| Secret | What it is |
|---|---|
| `MACOS_CERT_P12_BASE64` | Your **Developer ID Application** certificate and private key, exported from Keychain Access as a `.p12`, then `base64 -i cert.p12 \| pbcopy` |
| `MACOS_CERT_PASSWORD` | The password you set when exporting the `.p12` |
| `NOTARY_KEY_P8_BASE64` | An App Store Connect API key (Users and Access → Integrations → App Store Connect API, role **Developer**), `base64 -i AuthKey_XXXX.p8 \| pbcopy` |
| `NOTARY_KEY_ID` | That key's Key ID |
| `NOTARY_ISSUER` | The Issuer ID shown above the keys list |

After that, every build is signed and notarized automatically. Pushing a tag such as `v1.1.0` makes a release with version 1.1.0 and attaches the DMG and zip to it. **Signing on your own Mac** (with Xcode signed in to your developer team): `./build_mac.sh` picks up the **Developer ID Application** certificate from your keychain automatically. If you don't have one yet, create it in Xcode → Settings → Accounts → Manage Certificates → **+** → Developer ID Application. To notarize too, save your credentials once with an [app-specific password](https://account.apple.com):
```
xcrun notarytool store-credentials familyfeudin --apple-id you@example.com --team-id YOURTEAMID
NOTARY_PROFILE=familyfeudin ./build_mac.sh
```
The finished DMG in `dist/` then opens on any Mac with no warning.

## Files
| Path | What it is |
|---|---|
| `START_GAME.command` | Mac double-click launcher |
| `build_mac.sh` | Builds, signs and packages the Mac app (`dist/FamilyFeudin-Mac.dmg`); also run by GitHub Actions |
| `packaging/macos/` | Mac code-signing entitlements |
| `build_windows.ps1` | Builds the Windows app (`dist\FamilyFeudin-Windows.zip`) |
| `server.py` | Local web server and clock (Python 3 standard library only) |
| `engine.py` | All game rules and scoring |
| `public/` | `board.html`, `host.html`, `editor.html`, `setup.html`, `theme.css`, `client.js`, `icon.png` |
| `public/qrcode.js` | QR code generator by Kazuhiko Arase (MIT license, included so it works offline) |
| `data/answer_key.json` | Teams, questions, answers and votes |
| `tests/test_engine.py` | Rule tests: `python3 -m unittest discover -s tests` |

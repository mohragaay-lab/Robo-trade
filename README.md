# Robo Trader: setup guide

Robo Trader runs the robo you built on the Trading Lab website, **automatically**, on **your own EFG Hermes account**, from **your own Windows computer**. Once a day on trading days it checks your robo's rules and places the orders by itself, within the safety limits you set. You watch everything on a dashboard.

It starts in **paper mode**: real prices, but orders are simulated on your computer and nothing real is ever sent. Stay in paper mode for a few weeks before you switch to real money.

Setup takes about 15 minutes, once.

> **Coming soon: one-click installer.** Once `RoboTrader-Setup.exe` is built (see BUILDING.md), installing is: download it, double-click, Next, Finish. The app then runs with a green robot icon by the clock (no black window), starts with Windows, and finds your robo in Downloads by itself. Until then, follow the steps below.

---

## What you need

- A **Windows 10 or 11** computer (a real one, not a cloud server or virtual machine). For real orders it needs a **TPM 2.0** security chip; almost every Windows computer from the last few years has one. EFG only accepts real orders from such a computer.
- Your **EFG Hermes** account with API access: your **Trading ID** and an **API key** from the EFG ONE website (API Key page).
- The computer **on and logged in at the run time** (13:30 by default) on trading days, Sunday to Thursday.

---

## Step 1. Install uv (once)

uv installs Python and EFG's software for you. Click Start, type **PowerShell**, open it, paste this and press Enter:

```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Close the window when it finishes.

## Step 2. Download your app from the website

On the Trading Lab website, open **Test**, choose your robo, and press **Download my robo app**. You get one zip file, `Robo Trader - <your robo's name>.zip`, with the app **and your robo already inside**.

Unzip it into your Documents folder, so you have `Documents\robo-trader`.

## Step 3. Open Robo Trader

Double-click **`Robo Trader.bat`** in that folder.

The first time, it takes a minute or two to download what it needs. Then your browser opens the **Robo Trader dashboard**. A black window also stays open: that's the program running. **Keep it open** (you can minimise it).

## Step 4. Enter your EFG key

The dashboard already shows your robo. It only asks for your **Trading ID** and **API key**. Paste them and press **Connect**; it tests the connection right away. That's it.

**Changing your robo later:** edit it on the website, then press **Already have the app? Download only this robo**. The app notices the new file in your Downloads folder by itself and asks **"Switch?"**. Press **Switch**.

## Step 5. Download real price history (recommended)

Open **Settings** on the dashboard and press **Update price history**. It downloads about 6 years of daily EGX prices for your approved stocks (about 4 seconds per stock).

The robo needs this history for its rules. It also updates it by itself every trading day.

**Bonus:** the file it creates, `prices.csv`, can be uploaded in the website's **Prices** tab. From then on, every test on the website uses real EGX prices.

## Step 6. Make it start with Windows (recommended)

So you never have to remember to open it: in the robo-trader folder, click the address bar, type `powershell`, press Enter, then paste:

```
powershell -ExecutionPolicy Bypass -File windows\start-with-windows.ps1
```

Robo Trader will now open by itself each time you log in.

---

## What you see on the dashboard

Three tabs:

- **Overview:** your robo, when it checks next, the red **Stop the robo** button, what it holds (stocks it bought are marked "Robo"; your other stocks are marked "You (not touched)"), today's orders, everything it did, and **What would it do now?**, which shows its next trades without sending anything.
- **Performance:** the robo's value over time (holdings plus the cash it may use), compared with what the website's test expected for the same days and with simply buying and holding. Also: return since start, trades, winning sells, estimated fees, best sell. The app records the value every trading day after the market closes, so keep it open until about 14:45.
- **History:** every trade the robo made, with the date, price, reason and result.

**Settings** (bottom of Overview): run time, budget and limits, approved stocks, price history, a new key, and paper or real money.

## Every week: a new API key

EFG API keys **expire 7 days after you create them**. Two days before, the dashboard shows a yellow warning with a box: create a new key on the EFG ONE website, paste it in, and press **Save new key**.

## Going from paper to real money

Only after a few weeks of paper trading you were happy with.

1. Keep the **Budget** small at first (Settings).
2. In Settings, type **REAL** and press **Switch to real money**.
3. The **first real order enrolls your computer** with EFG: Windows shows **one administrator prompt**. Choose **Yes**. Be at the computer at the run time that first day.

EFG allows **one enrolled computer per account**. To move to another computer, first remove the old one on the EFG ONE website's API Key page.

---

## How it trades

- At the run time (13:30 by default, adjustable from 10:30 to 14:00) on trading days, it updates prices, adds today's live price as "today", and checks your robo's rules: the same rules and the same engine as the website's test screen.
- It checks buy rules on your robo's check days (every day, week or month). Stop loss, take profit and "fell from its best" are checked every trading day.
- It sends **limit orders**: buys up to 0.5% above the live price, sells down to 0.5% below. Orders last for the day; if one doesn't fill, it expires and the robo tries again next run.
- Sells first, then buys, 16 seconds apart (EFG allows 4 new orders a minute).
- It only manages stocks **it bought itself**, and never uses more than your **budget**.

**Why 13:30?** The robo's rules, and the website's tests, use each day's closing price. By 13:30 the price is close to where it will close at 14:30, so the robo acts on almost the same numbers it was tested on, and its orders still have an hour to fill. It never trades in the last 15 minutes, which EFG's fair-trading guide warns against.

## Safety limits it can never break

| Limit | What it does |
|---|---|
| Approved stocks | Only these stocks can ever be traded |
| Budget | Most money the robo can use, holdings plus cash. Your other money is never touched. |
| Max per order | Biggest single buy; larger buys are cut down |
| Max per day | Most it can spend on buys in one day |
| Always on | No buying and selling the same stock on one day · prices within 2% of the market and inside the day's allowed range · no orders in the last 15 minutes · at most 6 orders a day |

## How real results differ from the website test

The website tests at each day's closing price with a flat 0.2% fee. Real trading uses limit orders, real fees (2 EGP under 2,000 EGP, 0.15% above), whole shares only, and EGX settlement: a stock can only be sold once its shares are free to sell. Real results will differ a little. That's normal, and it's why paper trading comes first.

## Rules from EFG you must follow

EFG's fair-trading guide says each API key is for **its owner's account only**. Each person runs their own copy, on their own computer, with their own key. Never share your key.

## Emergency stop

- Press **Stop the robo** on the dashboard, or double-click `windows\stop.bat`.
- Or revoke your API key on the EFG ONE website. Nothing can trade with it after that.
- To sell what the robo holds, use the EFG app yourself.

## When something goes wrong

| Message | What to do |
|---|---|
| "Your EFG API key was refused" | The key expired (every 7 days). Paste a new one in Settings. |
| "Not enough price history yet" | Settings → Update price history. |
| "No security chip (TPM) was found" | Switch on TPM in the BIOS. Paper mode works without it. |
| "The Younit signer could not be started" | Your antivirus blocked EFG's signer. Allow `younit-signer`. |
| The dashboard says the program is not running | Double-click `Robo Trader.bat` again. |

For problems on EFG's side (keys, enrollment), contact support@younit.io with the full message, never your key.

## For the technically curious

Commands, from PowerShell in this folder: `uv run robotrader check`, `plan`, `run`, `prices`, `stop`, `resume`, `backtest 2022`, `app`. Tests: `tests\test_parity.py` checks the Python engine makes exactly the same trades as the website's engine.

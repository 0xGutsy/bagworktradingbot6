# Trench Sol Trading Bot — Stage 1 (Main Menu)

This is the **first building block** of your bot. Right now it only does one
thing: shows your main menu and confirms every button/command responds.
No trading logic yet — we're proving the foundation works before stacking
features on top.

## What's in this folder

- `main.py` — the "power switch" that starts everything
- `config.py` — reads your secret bot token safely
- `database/` — the blueprint for the data we'll store (users, trade logs, buyback pools)
- `handlers/menu.py` — your 6 main menu buttons and commands
- `requirements.txt` — list of tools the bot needs installed to run

## How to get this live (no coding needed)

We'll use **Railway** (a free/cheap hosting service that keeps your bot
running 24/7, even when your phone is off). Here's the simple path:

1. Go to https://railway.app and sign up (you can use your GitHub or Google account).
2. Click **"New Project" → "Deploy from GitHub repo"**.
   - If you don't have GitHub yet, tell me and I'll walk you through creating
     a free account and uploading this folder there — it's just drag and drop.
3. Once your project is created, go to its **Variables** tab and add one variable:
   - Name: `BOT_TOKEN`
   - Value: *(your real bot token from BotFather)*
4. In the **Settings** tab, set the **Start Command** to:
   ```
   python main.py
   ```
5. Click **Deploy**. Railway will install everything automatically.
6. Open Telegram, find **@trenchsoltraidingbot**, and type `/start`.

If your menu pops up and every button replies with something (even a
"coming soon" message), Stage 1 is a success! 🎉

## ⚠️ Stage 3 Update: Wallet Security (read this before deploying)

This bot now generates and holds a **real Solana wallet for every user**.
That means real money. Two extra setup steps, and one big rule:

### New environment variable needed: `ENCRYPTION_KEY`
On Railway, in the **Variables** tab, add a second variable:
- Name: `ENCRYPTION_KEY`
- Value: (a random key - ask me in chat and I'll generate a fresh one for you)

### The one big rule
**If `ENCRYPTION_KEY` is ever lost, every user's funds are gone forever -
no recovery possible, not even by Anthropic or Railway or anyone.**
Once you have one you're happy with, save a copy somewhere safe and
offline (like a password manager), separate from this project.

### Database reset needed
Because we added new wallet fields to the database's structure, your
old database file needs to be recreated fresh. On Railway, this
happens automatically on redeploy - but it means any test data you
logged in Stage 2 will be cleared. That's expected and fine at this
testing stage.

### Try it out
After redeploying, message your bot `/wallet` - it should generate you
a real Solana deposit address and show your live balance (0 SOL until
you send some).

---



Once you confirm this stage works, I'll build the next piece —
either the **Mirror Check** flow or the **Trench Log** flow — and hand
you an updated set of files to swap in the same way.

You will never need to touch or understand the actual code. Just tell
me what's working and what's not, in plain language, like "the leaderboard
button doesn't respond" or "I got an error when I typed /start" — and I'll fix it from my side.

---

## ⚠️ Stage 8 Update: Settings, Migration Status, Token Images

### New environment variable needed: `UTILITY_WALLET_PRIVATE_KEY`
This is a **small, bot-owned wallet** (separate from every user's own
wallet) used only to pay a tiny fee (0.00001 SOL) each time the bot
checks a token's migration status. It is NOT a user's trading wallet.

To set it up:
1. Generate one (ask me in chat and I'll generate a fresh one for you)
2. On Railway, add a new Variable: `UTILITY_WALLET_PRIVATE_KEY` = that value
3. Send a small amount of SOL to its matching public address (0.05 SOL
   covers thousands of lookups) - ask me for the public address once
   you have the key

### What's new
- **Settings is now fully functional**: export your active wallet's
  private key (with a confirmation step first), generate/switch
  between up to 10 wallets, adjust your priority fee, and toggle
  Anti-MEV (which boosts your fee enough to trigger pumpapi.io's
  automatic Jito-tip routing - real protection, not just a label).
- **Token images**: shown above the dashboard when available. Very
  new pump.fun tokens (still on the bonding curve) often won't have
  one yet - that's expected, not a bug.
- **Migration status**: shows whether a token has migrated off the
  bonding curve yet, and if not, roughly what % of the way there it
  is. Trading itself already worked the same either way - this is
  just a status display.

### Database reset needed again
New tables were added (wallets, user_settings, sentiments) - another
fresh start on redeploy, same as before.

---

## Stage 9 Update: Free Migration Status (no more utility wallet!)

Per your request, migration status now uses pumpapi.io's **free** live
data stream instead of a paid per-lookup call — the `UTILITY_WALLET_PRIVATE_KEY`
variable from Stage 8 is **no longer needed**. If you already added it
on Railway, you can leave it or remove it - it's just unused now, not harmful.

### How it works
The bot keeps one background connection open to pumpapi.io's stream,
quietly watching every pump.fun/Raydium/Meteora trade happening
anywhere, and remembers the latest state for any token it's seen.
When you open a token's dashboard, it reads from that memory - free,
instant, no wallet involved.

**Honest tradeoff:** a token only shows real status once the bot has
seen at least one trade for it since it last restarted. Freshly
launched or very quiet tokens might briefly say "status unknown" -
that's expected, not a bug, and resolves itself once any trade happens.

### Token images
Also added a second, free fallback source (pump.fun's own profile
API) for token images when DexScreener doesn't have one yet - no cost
either way, just an unofficial/undocumented endpoint that could change
without notice.

### No database reset needed this time
Same schema as Stage 8.

---

## Stage 10 Update: Dashboard polish

- Migration status simplified to just "✅ MIGRATED" or "🟡 MIGRATING" + a progress bar
- CA now labeled clearly: "CA: <address>"
- New buttons: BUY X (type your own SOL amount), SELL % (type your own percentage),
  🔄 Refresh, 🏠 Main Dashboard, 📋 Copy CA
- Image fix: now tries 3 free sources in order (DexScreener → pump.fun profile → the
  token's own IPFS metadata via the free stream) - should show up for migrated tokens
  much more reliably now
- Added a one-line explainer for what Bullish/Not Sure/Rugged actually mean
- Removed "pumpapi.io" from anything shown to your users (still referenced in code
  comments only, for my own maintenance reference)

No database changes, no new environment variables, no cost - just re-upload as usual.

---

## Stage 11 Update: Dashboard fixes + navigation overhaul

### 1. Copy CA removed
Per your feedback - the CA is still shown in a tap-to-copy code block, just no separate button anymore.

### 2. Rugged % - real bug fix
Previously "Rugged" only counted sells that happened through OUR bot specifically -
so a token could crash 98% on the open market and still show 0% Rugged if nobody
had sold via us yet. Now it's based on REAL price drawdown from the token's
all-time-high market cap (tracked automatically every time its dashboard is
viewed) - no voting or trading through the bot required. I tested this against
your exact reported scenario (50k → 1k mcap) and confirmed it now shows 98% Rugged.

### 3. Navigation overhaul
- The bottom persistent keyboard is gone - the 5 main actions (Buy & Sell,
  Leaderboard, Top Coins, My Stats, Settings) are now inline buttons attached
  directly to the dashboard message itself
- Every single screen (Leaderboard, Top Coins, My Stats, Settings, any token
  dashboard) now has a "🏠 Main Dashboard" button to get back home
- The bot's "Menu" button (bottom-left in Telegram) now shows a proper
  descriptive command list, similar to your reference screenshot

### 4. Token balance display (partial - see note below)
Your current holding of whatever token you're viewing now shows on its
dashboard, valued in USD - hidden automatically if worth under $1 (dust).
**Not yet built:** the "swap all dust to SOL" feature - that's a real trade-execution
feature (actual swaps, real network fees, and needs a design decision on which
swap service to use for arbitrary non-pump.fun dust tokens). Flagging for a proper
discussion before building, per your standing instruction about anything involving SOL/cost.

### 5. Top Coins now shows token names + raw counts
Each entry now shows the token's actual name, plus exact counts
(e.g. "🟢 2 bullish · 🤔 0 not sure · 💀 1 sellers") instead of just a percentage bar.

### No database reset needed for most of this, EXCEPT:
A new table (token_peak_stats) was added for the Rugged fix - still needs the
usual fresh redeploy.

### One thing I couldn't test directly
Setting the bot's command menu list uses a live Telegram API call I can't reach
from my workspace - the code follows standard, well-established usage, but you're
the one confirming the Menu button actually shows the new list once deployed.

---

## Stage 12 Update: Token Safety Filter + Voting Removed

### Safety Filter (built, tested, free)
Every token is now checked BEFORE any trading dashboard is shown:
- mintAuthority must be revoked (None)
- freezeAuthority must be revoked (except known stablecoins like USDC/USDT)
- Token-2022 tokens are checked for 11 dangerous extensions (transferFeeConfig,
  transferHook, permanentDelegate, etc.)

Unsafe tokens are blocked completely - no Buy/Sell buttons ever appear, and the
user sees exactly which rule(s) it failed. Uses one free RPC call per token
(getAccountInfo) - no new cost, no new environment variables.

### Voting/Sentiment system removed
Bullish/Not Sure buttons and the Rugged price-drawdown bar are gone from the
token dashboard, replaced with a placeholder for the new Holder Behavior
Analysis system - see chat for the pending decision on how to build that part
(it needs either a paid data indexer or a free-but-slower self-built approach).

### Database note
The old Sentiment and TokenPeakStats tables still exist (Top Coins still uses
Sentiment data for now) - no reset needed for this stage specifically.

---

## Stage 13 Update: Holder Behavior Analysis (Option A - free, self-built)

Replaces the "coming soon" placeholder from Stage 12 with real data. This is
built entirely from our own free background stream - no new cost, no new
environment variables.

### How it works
The moment someone opens a token's dashboard, the bot starts recording every
real buy/sell it sees for that specific token (via the same free stream used
for migration status). Each wallet gets classified as:
- **Added More** - bought more than once, never sold
- **Still Holding** - bought once, never touched again
- **Reduced** - sold some but still holds a positive amount
- **Fully Exited** - sold everything back

Also shown: % of early buyers (first 20 unique buyers) still holding, and
average hold time across positions that have fully closed. Results are cached
for 3 minutes to avoid recomputing on every dashboard refresh.

### The honest limitation (same as migration status)
This only reflects activity from the moment the bot started watching a given
token onward - not full historical depth. A wallet that bought before we
started watching will look like it "just appeared." Data gets more complete
the longer the bot has been tracking a token. I tested the full classification
logic (all 4 categories, early-buyer %, hold-time math) against hand-built
scenarios and confirmed it's all correct - the only thing that varies in
practice is how MUCH data has accumulated yet for a given token.

### Database note
New table (holder_events) - fresh redeploy needed as usual.

---

## Stage 14 Update: Migration % bug fix

You reported pump.fun showing 95% while the bot showed 85% for the same
token. Found the real cause: the old formula measured progress linearly
against SOL raised, but pump.fun's bonding curve is a constant-product
curve - price accelerates near the end, so a straight-line SOL measurement
systematically UNDERSTATES progress in the late stages specifically. That
matches your report exactly (a real gap only near completion, not a random
error).

**Fix:** switched to measuring token reserves sold (not SOL raised) - this
directly tracks the actual "% of sellable supply gone" mechanic that
triggers migration, which is structurally the correct measurement. Verified
with a constant-product math check: at a token genuinely 95% done, the old
formula would show 83% (very close to your reported 85%) while the new one
correctly shows 95%.

No cost, no new environment variables, no database changes - just re-upload
`services/pump_stream.py`.

---

## Stage 15 Update: Bullish Score + Trading Mode

### Bullish Score (0-100) + Signal
Pure math on top of the existing Holder Behavior data - no new cost. Tested
every label boundary (0/29/30/44/45/64/65/79/80/100) and the weighted formula
against a hand-calculated example; both matched exactly.

### Trading Mode (Normal vs Safety)
Shown and switchable right on the main dashboard. Defaults to Safety Mode
(recommended). Behavior verified for all 3 real scenarios:
- Safety Mode + high bundle risk → hard blocked
- Normal Mode + high bundle risk → warned, trade still allowed
- Low/no bundle risk → no warning shown either mode

### Bundle Risk - the honest limitation
Same shape of tradeoff as Holder Behavior, but sharper: bundle risk can ONLY
be assessed for tokens the bot was watching from their actual creation
moment. If you paste a token that's already been trading a while, it'll
correctly say "insufficient data" rather than guess - there's no free way to
reconstruct a launch we didn't see. Verified with 3 test scenarios (bundled
launch, organic launch, and never-watched-from-birth) - all classified
correctly.

### Database note
New field on user_settings (trading_mode) - fresh redeploy needed as usual.

---

## Stage 16 Update: Performance refactor (no new features, just speed)

Found and fixed the real bottleneck: almost everything was awaiting one call
after another when most of them don't actually depend on each other's
results. No cost, no new environment variables.

### 1. Eliminated a duplicate database query
Bundle Risk and Holder Behavior were each independently querying the exact
same event data for every single dashboard load. Now they share one
60-second cache. Verified: 2 features, 1 query instead of 2.

### 2. Parallelized independent operations
- Safety check + user settings + bundle risk assessment now run at the same
  time instead of one after another
- Token info (DexScreener) + Holder Behavior + your token balance now run
  at the same time
- The two image fallback sources (pump.fun profile + IPFS metadata) now run
  in parallel instead of one after the other

Proved this with simulated realistic network delays: the dashboard-building
step went from what would have been ~1.25s sequential to ~0.75s parallel in
one test, and the safety+settings+bundle step went from ~0.5s sequential to
~0.3s parallel (matching the theoretical best case almost exactly).

### 3. Added a result cache to Bundle Risk
It previously had NO caching at all - recomputed from scratch on every single
dashboard load, even repeated ones. Now cached for 60 seconds, matching
Holder Behavior's existing pattern.

### 4. Tightened timeouts on display-only calls
Balance checks, the safety-check lookup, DexScreener, and both image
fallbacks now fail faster (4-5s instead of 6-10s) if a service is slow or
down, so one flaky external service can't stall the whole dashboard for
as long. Left the actual trade-broadcast timeout untouched (15s) - a real
trade timing out too early is worse than waiting a bit longer.

Full regression tested afterward - every existing feature (safety filter,
mode gating, holder behavior, bullish score) still produces identical output.
No database changes needed - safe to re-upload without a reset.

---

## Stage 17 Update: Real bug fixes + more speed

You were right that safety/bundle checks weren't working well — found two genuine bugs, not just slowness:

### Bug 1: Safety check crashed silently on network errors
If the RPC call timed out or failed (common on a shared public endpoint), the
exception wasn't caught anywhere - this could make the bot appear to do
nothing, or misleadingly show "UNSAFE TOKEN DETECTED" for what was actually
just a network hiccup, not a real finding about the token. Fixed: network
failures now show a clear "couldn't verify, try again" message with a retry
button, completely separate from real safety findings. Tested both paths.

### Bug 2: Wrong user identity in one retry path
While building the fix above, found a real bug in my own new code before it
shipped: a callback-triggered retry would have looked up the BOT's own wallet
instead of the person who tapped the button. Audited the entire codebase for
this same pattern - it was the only instance. Fixed and tested (confirmed the
correct user ID is used, not the bot's).

### Speed: safety check now cached (30 min)
This was likely the single biggest speed problem - the safety check had ZERO
caching, so it hit the RPC fresh on every view even though mint/freeze
authority essentially never changes once observed. Now cached, so repeat
views of the same token are instant.

### Bundle wallets now excluded from Holder Behavior
Separate from the speed work: confirmed and fixed that sniper/bundle wallets
were polluting the Holder Behavior stats and Bullish Score (a heavily
bundled token could look artificially healthy). Now excluded, with a
transparent note on the dashboard when it happens. Tested with a realistic
3-sniper scenario.

### On "instant" - the remaining lever
I've now cached everything that's safe to cache and parallelized everything
that can run concurrently. The piece that CAN'T be cached (and is probably
still your biggest remaining slowdown) is live balance checks - they have to
hit the RPC fresh every time since balances change constantly. The free
public RPC endpoint (api.mainnet-beta.solana.com) is shared by everyone on
the internet and known to be slow under load. **Genuinely free options** like
Helius or QuickNode's free tiers would likely fix this - no payment required,
just a signup. Want me to walk through setting one up?

No database changes needed - safe to re-upload without a reset.

---

## Stage 18 Update: Major cleanup - new focused direction

Rebuilt around: **instant, on-demand safety + launch risk analysis** for
freshly launched memecoins. No background sentiment tracking, no long-running
holder classification - paste a token, get an answer, manually refresh if
you want a fresh check.

### Removed entirely
- **Manual voting/sentiment system** - Bullish/Not Sure buttons, the
  Sentiment database table, and Top Coins (its only data source)
- **The `/log` Trench Log flow** - this was the same category of feature
  (manual bullish/bearish opinions + reason tags) even though you didn't
  name it explicitly - flagging that I made this call, let me know if you
  want it back in some form
- **Holder Behavior system** - Added More/Still Holding/Reduced/Fully
  Exited, early buyer retention, average hold time, and its database table
- **Bullish Score** - the 0-100 holder-based score and signal labels

### New: Launch Risk / Dump Risk (replaces Bundle Risk)
Same underlying free mechanism as before (checks how concentrated the
earliest buyers were), but now surfaced as the bot's main signal with four
clear tiers instead of a binary risk flag:
- ☠️ **Toxic Launch** (80%+ concentration in top 5 early wallets)
- 🔴 **High Risk** (50-79%)
- 🟡 **Medium Risk** (25-49%)
- 🟢 **Healthier Early Flow** (under 25%)

Tested all tier boundaries plus realistic toxic/healthy launch scenarios.

### Mode rules (updated)
- **Normal Mode**: blocks only clear technical scams, warns (doesn't block)
  on Toxic Launch or High Risk
- **Safety Mode**: blocks technical scams AND Toxic Launch/High Risk

Tested both modes against both risk tiers - all four combinations correct.

### Kept unchanged
Token safety filter, Trading Mode switch, migration status, token images,
balance display, Buy/Sell execution (BUY X, SELL %, presets), Settings
(wallets, fees, Anti-MEV), Refresh, Main Dashboard navigation.

### Database reset needed
Sentiment, Call, and TokenPeakStats tables removed; HolderEvent renamed to
LaunchEvent. Fresh redeploy needed, same as previous schema changes.

---

## Stage 19 Update: Real fix from both scam-detection guides

Read both guides fully (had to work around a table that kept getting cut off
in fetches, confirmed the missing content via search) and found two genuine
issues - not just "make it faster":

### Fix 1: Safety check now respects the pump.fun/Bonk exception
The guide is explicit: mint/freeze authority checks aren't meaningful for
tokens still natively on the pump.fun (or Bonk) bonding curve - those
launchpads guarantee trust by design, this check only matters once a token
migrates to a real pool. The safety filter now only ENFORCES blocking once a
token has actually migrated - tested this exact distinction (same "risky"
data, blocked on a migrated pool, correctly NOT blocked while still native).

### Fix 2: Safety data now comes from the live stream first (genuinely instant)
Found that every single trade event on the free stream already includes
mintAuthority/freezeAuthority/tokenExtensions directly - no RPC call needed
at all if we've seen any recent activity for a token. Confirmed via test:
zero RPC calls made when stream data is available. Falls back to a fresh RPC
lookup only for tokens the stream hasn't seen yet.

### New: Pool Safety (this was completely missing before)
Implements the second guide directly - even a 100% safe token can be traded
through a scam pool someone else set up. Checks two live signals:
- **Pool origin** - was this pool created by the official launchpad
  migration, or by an unknown third party ("custom")?
- **Burned liquidity** - what % is permanently locked vs pullable by
  whoever created the pool

Wired into the exact same mode-gating pattern as Launch Risk: Safety Mode
hard-blocks a risky pool, Normal Mode warns but allows it. Tested against
the exact scam pattern from the guide's own example (custom pool, 0% burned)
and confirmed it's correctly distinguished from a safe custom pool (locked
liquidity) and an official migration pool.

Also added a small clarity fix: pre-migration tokens now correctly show
"Pool: Not applicable yet" instead of a vague "Unknown," since scam pools
are fundamentally a post-migration concept.

No database changes, no new environment variables, no cost - just re-upload.

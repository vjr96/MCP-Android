# Android MCP Server 🤖📱

> Control Android devices using AI agents via Model Context Protocol

## What This Does

You tell an AI: *"Open Zara and search for black dresses"* → **It does it autonomously**

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              YOUR COMPUTER                                   │
│                                                                             │
│  ┌──────────────┐     ┌─────────────────────────────────────────────────┐  │
│  │              │     │              ANDROID MCP PROJECT                 │  │
│  │    YOU       │     │                                                  │  │
│  │   "busca     │     │  ┌─────────┐    ┌──────────┐    ┌────────────┐ │  │
│  │   vestidos"  │────▶│  │ main.py │───▶│  cli.py  │───▶│  chat.py   │ │  │
│  │              │     │  └─────────┘    └──────────┘    └─────┬──────┘ │  │
│  └──────────────┘     │                                       │        │  │
│                       │                                       ▼        │  │
│                       │                              ┌────────────────┐│  │
│                       │                              │   gemini.py    ││  │
│                       │                              │   (or claude)  ││  │
│                       │                              │                ││  │
│                       │                              │  🧠 AI BRAIN   ││  │
│                       │                              │  - Sees screen ││  │
│                       │                              │  - Decides     ││  │
│                       │                              │  - Plans       ││  │
│                       │                              └───────┬────────┘│  │
│                       │                                      │         │  │
│                       │                                      ▼         │  │
│                       │  ┌───────────────────────────────────────────┐ │  │
│                       │  │           MCP PROTOCOL LAYER              │ │  │
│                       │  │                                           │ │  │
│                       │  │  mcp_client.py ◄──────► android_mcp_server│ │  │
│                       │  │                         (21 tools)        │ │  │
│                       │  └───────────────────────────────────────────┘ │  │
│                       │                          │                     │  │
│                       └──────────────────────────┼─────────────────────┘  │
│                                                  │                        │
│                                                  ▼                        │
│                                         ┌───────────────┐                 │
│                                         │ adb_manager.py│                 │
│                                         │               │                 │
│                                         │  ADB Commands │                 │
│                                         └───────┬───────┘                 │
│                                                 │                         │
└─────────────────────────────────────────────────┼─────────────────────────┘
                                                  │ USB/WiFi
                                                  ▼
                                    ┌─────────────────────────┐
                                    │    📱 ANDROID DEVICE    │
                                    │                         │
                                    │   ┌─────────────────┐   │
                                    │   │   Zara App      │   │
                                    │   │   (or any app)  │   │
                                    │   └─────────────────┘   │
                                    │                         │
                                    │   tap, swipe, type...   │
                                    └─────────────────────────┘
```

## How It Works (Simple Explanation)

```
1. YOU type: "add a shirt to cart"
              │
              ▼
2. AI (Gemini/Claude) thinks:
   "I need to: search → find product → select size → add to cart"
              │
              ▼
3. AI calls MCP TOOLS:
   ┌────────────────────────────────────────────────────┐
   │  get_screen()        → sees what's on screen       │
   │  find_and_tap("Search") → taps search button       │
   │  type_text("shirt")  → types the search            │
   │  scroll("down")      → scrolls to see more         │
   │  find_and_tap("Add") → adds to cart                │
   └────────────────────────────────────────────────────┘
              │
              ▼
4. AI VERIFIES: "Did it work?" → get_screen() → checks result
              │
              ▼
5. AI REPORTS: "✅ Added shirt to cart. Cart now has 1 item."
```

## 🐵 How Screen Detection Works (For Dummies)

### The Big Picture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                                                                         │
│   PHONE SCREEN              get_screen()              WHAT AI SEES      │
│   ════════════              ══════════════            ═════════════     │
│                                                                         │
│   ┌───────────┐             Android gives us         1. MENU (540,2172) │
│   │  [ZARA]   │             an XML file with    →    2. Search (332,2172)
│   │           │             all buttons and          3. Home (140,2172) │
│   │  [image]  │             their positions          4. Cart (748,2172) │
│   │           │                                      5. Account (940,2172)
│   │───────────│                                                         │
│   │HOME SEARCH│                                                         │
│   │MENU CART  │                                                         │
│   └───────────┘                                                         │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Step by Step (Like a 5-Year-Old)

**1️⃣ Android Has a Secret File**

Every Android screen has a hidden "map" called **UI Hierarchy (XML)**.

```
Think of it like this:

WHAT YOU SEE              WHAT ANDROID KNOWS (hidden)
──────────────            ─────────────────────────────
                          
   [MENU]          →      "MENU" button at position (540, 2172)
                          clickable: YES
                          
   [🔍]            →      "Search" icon at position (332, 2172)  
                          clickable: YES
```

**2️⃣ We Ask Android for This Map**

```bash
# This is literally the command we run:
adb shell uiautomator dump

# Android creates: /sdcard/window_dump.xml
# We read it and parse it
```

**3️⃣ We Give the AI a Simple List**

```
SCREEN:
1. MENU (540,2172)           ← "MENU" is at x=540, y=2172
2. Search (332,2172)         ← "Search" is at x=332, y=2172
3. Home (140,2172)           ← etc...
4. Cart (748,2172)
5. Account (940,2172)
```

**4️⃣ AI Decides What to Tap**

```
AI thinks: "User wants to go to MENU... I see MENU at (540,2172)... I'll tap there!"

AI calls: find_and_tap(text="MENU")

We execute: adb shell input tap 540 2172

Phone: *taps at that position*
```

### What If Something Isn't in the XML?

Sometimes buttons are **images** (not text), so they don't appear in XML.

```
PROBLEM: Size buttons [S] [M] [L] are just pictures!

┌─────────────────────────────────────────────────────────────────────┐
│                                                                     │
│   XML says:  "There's an ImageView here"  (no text, useless!)       │
│                                                                     │
│   SOLUTION: Use VISION (AI looks at a screenshot)                   │
│                                                                     │
│   ┌─────────────┐                                                   │
│   │ Screenshot  │  →  AI (Gemini) analyzes image                    │
│   │ [S] [M] [L] │  →  "M is at 50% horizontal, 60% vertical"        │
│   └─────────────┘  →  We convert to pixels: (540, 1296)             │
│                    →  Tap there!                                    │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### Summary: Two Ways to See

```
┌────────────────────────────────────────────────────────────────────┐
│                                                                    │
│   METHOD 1: XML (Fast & Free)           METHOD 2: Vision (Smart)   │
│   ═══════════════════════════           ════════════════════════   │
│                                                                    │
│   📄 Read Android's XML file            📸 Take screenshot         │
│   ⚡ Instant                            🐢 2-3 seconds             │
│   💰 Free (no AI needed)                💰 Costs tokens (AI call)  │
│   ✅ Works for text buttons             ✅ Works for EVERYTHING    │
│   ❌ Can't see images                   ❌ Slower & more expensive │
│                                                                    │
│   STRATEGY: Try XML first, use Vision only if XML fails           │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
```

### Real Example

```
User: "tap on MENU"

AI calls: get_screen()

We return:
  SCREEN:
  1. MENU (540,2172)      ← Found it!
  2. Search (332,2172)
  3. Home (140,2172)

AI calls: find_and_tap(text="MENU")

We do:
  1. Search XML for "MENU" → Found at (540, 2172)
  2. Run: adb shell input tap 540 2172
  3. Return: "✅ Tapped 'MENU' at (540,2172)"

Phone: *MENU opens*
```

### The Deduplication Problem (Bug We Fixed)

```
PROBLEM: Sometimes the same position has multiple elements!

Position (540, 2172) has:
  - "No description"     ← Generic, useless
  - ""                   ← Empty, useless  
  - "MENU"               ← This is what we want!

OLD BUG: We showed "No description" (first one found)
FIX: We now prefer meaningful text over generic labels

RESULT: AI sees "MENU" instead of "No description" ✅
```

## 🔬 Technology Analysis: Why UIAutomator?

We evaluated 4 technologies for screen detection. Here's why we chose UIAutomator:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                    ANDROID SCREEN DETECTION OPTIONS                          │
├─────────────────────┬─────────┬─────────┬───────────┬───────────────────────┤
│ Technology          │ Speed   │ Cost    │ Accuracy  │ Notes                 │
├─────────────────────┼─────────┼─────────┼───────────┼───────────────────────┤
│ UIAutomator Dump ⭐ │ 100ms   │ FREE    │ Good      │ Native Android API    │
│ Appium + UiAuto2    │ 500ms+  │ FREE    │ Excellent │ Requires server       │
│ AccessibilityService│ Instant │ FREE    │ Good      │ Needs app installed   │
│ Vision AI (Gemini)  │ 2-3s    │ $$$     │ Best      │ Sees images/canvas    │
└─────────────────────┴─────────┴─────────┴───────────┴───────────────────────┘
```

### Comparison with Mobile-MCP (Community Standard)

We analyzed the **Mobile-MCP** project ([github.com/mobile-next/mobile-mcp](https://github.com/mobile-next/mobile-mcp)) - the most popular MCP for mobile automation (3k+ stars). Here's our comparison:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│              OUR IMPLEMENTATION vs MOBILE-MCP (COMMUNITY)                    │
├───────────────────────┬──────────────────────┬───────────────────────────────┤
│ Aspect                │ Our Implementation   │ Mobile-MCP                    │
├───────────────────────┼──────────────────────┼───────────────────────────────┤
│ Core Technology       │ UIAutomator dump     │ UIAutomator dump              │
│ Transport             │ ADB exec-out         │ ADB exec-out                  │
│ XML Parser            │ Python ElementTree   │ fast-xml-parser (TypeScript)  │
│ Output Format         │ Simple text list     │ JSON with full metadata       │
│ Language              │ Python               │ TypeScript/Node.js            │
│ iOS Support           │ ❌ Android only      │ ✅ WebDriverAgent             │
│ Vision Fallback       │ ✅ Gemini AI         │ ❌ Not included               │
│ Hierarchy Caching     │ ✅ 500ms cache       │ ❌ No caching                 │
│ Auto-retry on failure │ ✅ 10x with backoff  │ ✅ 10x retries                │
│ Smart Deduplication   │ ✅ Score-based       │ ❌ Returns all elements       │
│ Multi-Display         │ ✅ Foldable support  │ ✅ Foldable support           │
│ Device Type Detection │ ✅ TV vs Mobile      │ ✅ TV vs Mobile               │
│ Double Tap            │ ✅ Implemented       │ ✅ Implemented                │
│ Long Press            │ ✅ Swipe technique   │ ✅ Swipe technique            │
│ exec-out /dev/tty     │ ✅ Implemented       │ ✅ Uses this                  │
│ Fast Screenshot       │ ✅ exec-out screencap│ ✅ exec-out screencap         │
└───────────────────────┴──────────────────────┴───────────────────────────────┘
```

**Key Insight from Mobile-MCP source code:**

```typescript
// Mobile-MCP: src/android.ts - Their retry logic (10 attempts!)
private async getUiAutomatorDump(): Promise<string> {
  for (let tries = 0; tries < 10; tries++) {
    const dump = this.adb("exec-out", "uiautomator", "dump", "/dev/tty").toString();
    if (dump.includes("null root node returned by UiTestAutomationBridge")) {
      continue;  // Retry on animation/loading
    }
    return dump.substring(dump.indexOf("<?xml"));
  }
  throw new ActionableError("Failed to get UIAutomator XML");
}
```

**Their dump method is smarter** - uses `exec-out` + `/dev/tty` instead of file:
```bash
# Mobile-MCP (faster, no temp file):
adb exec-out uiautomator dump /dev/tty

# Our current method (uses temp file):
adb shell uiautomator dump /sdcard/window_dump.xml
adb shell cat /sdcard/window_dump.xml
adb shell rm /sdcard/window_dump.xml
```

### Technologies Mobile-MCP Uses That We Have Adopted

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     TECHNOLOGIES FROM MOBILE-MCP                            │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│ 1. EXEC-OUT DUMP (faster, no temp files) ✅ IMPLEMENTED                     │
│    adb exec-out uiautomator dump /dev/tty                                   │
│    → Streams XML directly to stdout, skips file I/O                         │
│    → ~50ms faster per call                                                  │
│    → With fallback to file method if exec-out fails                         │
│                                                                             │
│ 2. 10 RETRIES FOR ROBUSTNESS ✅ IMPLEMENTED                                 │
│    → Mobile-MCP retries 10 times on "null root node" error                  │
│    → We now do the same (upgraded from 3 retries)                           │
│                                                                             │
│ 3. MULTI-DISPLAY SUPPORT ✅ IMPLEMENTED                                     │
│    adb shell cmd display get-displays  (Android 11+)                        │
│    adb exec-out screencap -p -d <displayId>                                 │
│    → For foldables, external monitors, etc.                                 │
│    → Automatic fallback for single-display devices                          │
│                                                                             │
│ 4. DEVICE TYPE DETECTION ✅ IMPLEMENTED                                     │
│    → Detects if device is TV or mobile via system features                  │
│    → get_device_type() returns "tv" or "mobile"                             │
│                                                                             │
│ 5. DOUBLE TAP & LONG PRESS ✅ IMPLEMENTED                                   │
│    → double_tap(x, y) - two quick taps                                      │
│    → long_press(x, y, duration) - swipe with no movement                    │
│    → Same technique as Mobile-MCP                                           │
│                                                                             │
│ 6. FAST SCREENSHOT (exec-out) ✅ IMPLEMENTED                                │
│    → Uses exec-out screencap -p (no temp files)                             │
│    → With multi-display support                                             │
│                                                                             │
│ 7. IOS SUPPORT via WebDriverAgent ❌ OUT OF SCOPE                           │
│    → We focus on Android only                                               │
│    → Use Mobile-MCP if you need iOS support                                 │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Our Advantages Over Mobile-MCP

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     OUR UNIQUE FEATURES                                     │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│ 1. VISION AI FALLBACK (Gemini)                                              │
│    → When XML finds nothing clickable, Vision AI takes over                 │
│    → Can see images, canvas, custom views without a11y labels               │
│                                                                             │
│ 2. SMART DEDUPLICATION                                                      │
│    → Mobile-MCP returns ALL elements (can be 100+)                          │
│    → We deduplicate by coordinates, keep best label                         │
│    → AI sees cleaner list, makes better decisions                           │
│                                                                             │
│ 3. HIERARCHY CACHING                                                        │
│    → Avoid repeated dumps within 500ms                                      │
│    → Mobile-MCP dumps every single time                                     │
│                                                                             │
│ 4. PYTHON NATIVE                                                            │
│    → No Node.js/npm dependencies                                            │
│    → Easier integration with AI/ML Python ecosystem                         │
│    → Lighter footprint                                                      │
│                                                                             │
│ 5. SIMPLER OUTPUT FORMAT                                                    │
│    → "1. MENU (540,2172)" vs full JSON objects                              │
│    → Fewer tokens = cheaper AI calls                                        │
│    → AI parses faster                                                       │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Our Choice: UIAutomator + Vision Fallback

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                                                                             │
│   PRIMARY: UIAutomator Dump (what we use)                                   │
│   ══════════════════════════════════════                                    │
│                                                                             │
│   ✅ Same tech used by Mobile-MCP (community standard)                      │
│   ✅ Native Android - no external dependencies                              │
│   ✅ Returns exact pixel coordinates                                        │
│   ✅ 100-200ms latency (very fast)                                          │
│   ✅ Free - no API tokens needed                                            │
│                                                                             │
│   ❌ Can't see images/canvas elements without accessibility labels          │
│   ❌ Occasionally fails during animations                                   │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   FALLBACK: Vision AI (Gemini)                                              │
│   ════════════════════════════                                              │
│                                                                             │
│   Used when: XML returns empty OR can't find element by text                │
│                                                                             │
│   ✅ Sees EVERYTHING (images, icons, canvas)                                │
│   ✅ Understands context                                                    │
│   ❌ Slower (2-3 seconds)                                                   │
│   ❌ Costs tokens                                                           │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Why NOT Appium?

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                                                                             │
│   Appium Pros:                    Appium Cons:                              │
│   ────────────                    ────────────                              │
│   • Rich API                      • Requires server running                 │
│   • waitForStable()               • Complex setup (npm, java, android sdk)  │
│   • Cross-platform (iOS too)      • 2x-3x more latency per call             │
│   • WebView support               • Overkill for MCP (we just need ADB)    │
│                                                                             │
│   VERDICT: Appium adds complexity without real benefit for our use case     │
│                                                                             │
│   Note: Appium itself uses UIAutomator2 under the hood for Android!         │
│         It's just a wrapper that adds WebDriver protocol + server overhead  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Robustness Features (Our Additions)

Features we added beyond what Mobile-MCP offers:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                                                                             │
│   1. AUTO-RETRY (10x with exponential backoff)                              │
│   ────────────────────────────────────────────                              │
│   If UIAutomator dump fails (common during animations), we retry:           │
│   • Attempts 1-10 with increasing delays                                    │
│   • Same strategy as Mobile-MCP for maximum reliability                     │
│                                                                             │
│   2. HIERARCHY CACHE (500ms TTL)                                            │
│   ──────────────────────────────                                            │
│   Avoid repeated dumps when AI calls get_screen() multiple times quickly    │
│   Saves ~100-200ms per cached call                                          │
│                                                                             │
│   3. SMART VISION FALLBACK                                                  │
│   ────────────────────────                                                  │
│   If XML returns 0 clickable elements → auto-enable Vision AI               │
│   Handles screens with only images/canvas (no accessibility labels)         │
│                                                                             │
│   4. INTELLIGENT DEDUPLICATION                                              │
│   ────────────────────────────                                              │
│   Same coordinates may have multiple elements (e.g., "MENU" + "No desc")    │
│   We score elements: meaningful_text + clickable > generic labels           │
│                                                                             │
│   5. TWO-PASS ELEMENT SEARCH                                                │
│   ──────────────────────────                                                │
│   When searching for elements by text:                                      │
│   • PASS 1: Exact match on text attribute (most reliable)                   │
│   • PASS 2: Match on content-desc/accessibility label                       │
│   This prevents matching "Add to my list" when looking for "ADD"            │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

## The 21 Tools (What the AI Can Do)

```
┌─────────────────────────────────────────────────────────────────┐
│                        MCP TOOLS                                │
├─────────────────────────────────────────────────────────────────┤
│  👀 SEE                │  👆 TOUCH              │  ⌨️ TYPE       │
│  ─────────────────     │  ─────────────────     │  ───────────  │
│  get_screen()          │  tap(x, y)             │  type_text()  │
│  get_ui_hierarchy()    │  find_and_tap()        │  press_enter()│
│                        │  vision_tap()          │  press_back() │
│                        │  swipe()               │  press_home() │
│                        │  scroll()              │               │
│                        │  scroll_until_found()  │               │
├─────────────────────────────────────────────────────────────────┤
│  📱 APPS               │  ⏳ WAIT               │  🛠️ UTILS      │
│  ─────────────────     │  ─────────────────     │  ───────────  │
│  launch_app()          │  wait_for()            │  take_screenshot│
│  stop_app()            │  wait_seconds()        │  list_devices()│
│  get_current_activity()│  dismiss_popup()       │  get_device_info│
└─────────────────────────────────────────────────────────────────┘
```

## Vision Strategy (XML vs AI Vision)

```
┌──────────────────────────────────────────────────────────────────┐
│                    WHEN TO USE WHAT                              │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│   STEP 1: Try XML first (FAST & CHEAP)                          │
│   ════════════════════════════════════                          │
│   get_screen() → Returns element positions from Android XML      │
│   Cost: ~150 tokens | Speed: instant                            │
│                                                                  │
│            │                                                     │
│            ▼                                                     │
│   ┌─────────────────┐                                           │
│   │ Element found?  │                                           │
│   └────────┬────────┘                                           │
│      YES   │   NO                                               │
│        │   │                                                    │
│        ▼   ▼                                                    │
│   ┌──────┐ ┌──────────────────────────────────────────┐        │
│   │ TAP! │ │  STEP 2: Use Vision (ACCURATE & COSTLY)  │        │
│   └──────┘ │  ══════════════════════════════════════  │        │
│            │  get_screen(use_vision=True)             │        │
│            │  or vision_tap("M")                      │        │
│            │  Cost: ~1500 tokens | Speed: 2-3 sec     │        │
│            └──────────────────────────────────────────┘        │
│                                                                  │
│   💡 Example: Size buttons (S, M, L) often need vision          │
│      because they're images, not XML elements                    │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

## Quick Start (5 minutes)

```
┌─────────────────────────────────────────────────────────────┐
│  1. GET API KEY (free)                                      │
│     → https://aistudio.google.com/apikey                    │
│                                                             │
│  2. INSTALL                                                 │
│     git clone <url>                                         │
│     cd android_mcp_project                                  │
│     python3 -m venv .venv                                   │
│     source .venv/bin/activate                               │
│     pip install -e .                                        │
│                                                             │
│  3. CONFIGURE                                               │
│     echo 'GOOGLE_API_KEY="your-key"' > .env                 │
│                                                             │
│  4. CONNECT DEVICE                                          │
│     adb devices  # Must show your device                    │
│                                                             │
│  5. RUN                                                     │
│     python main.py                                          │
│                                                             │
│  6. CHAT                                                    │
│     > open zara app                                         │
│     > search for "dress"                                    │
│     > add the first one to cart                             │
└─────────────────────────────────────────────────────────────┘
```

### Requirements

- Python 3.10+
- Android device/emulator with ADB
- Gemini API Key (free: [aistudio.google.com](https://aistudio.google.com/apikey))

## Usage

### Natural Conversation

```
> open the zara app
> search for "black dress"  
> how much is the first one?
> add it to cart
```

### Commands

```
/help     - Show help
/clear    - Clear chat history
/tools    - List 21 available tools
/prompts  - List 6 prompts
/exit     - Quit
```

### Using Prompts

```
> /use search_product product="shirt"
> /use complete_shopping_test product="dress" size="M"
```

## File Structure

```
android_mcp_project/
│
├── main.py                    # 🚪 Entry point - run this!
├── android_mcp_server.py      # 🔧 MCP Server (21 tools, 6 prompts)
├── mcp_client.py              # 🔌 Connects to MCP server
├── config.py                  # ⚙️ All configuration
│
├── core/                      # 🧠 AI Brain
│   ├── cli.py                 #    User interface (terminal)
│   ├── chat.py                #    Conversation manager
│   ├── gemini.py              #    Gemini AI integration
│   ├── claude.py              #    Claude AI integration
│   ├── tools.py               #    Tool executor
│   ├── session.py             #    Logging & reports
│   └── system_prompts.py      #    AI instructions
│
├── android/                   # 📱 Android Control
│   └── adb_manager.py         #    ADB commands wrapper
│
├── executions/                # 📊 Session logs
│   └── YYYYMMDD_HHMMSS/       #    Each session folder
│       ├── report.json        #    Actions log
│       ├── report.md          #    Summary
│       └── screenshots/       #    Screenshots taken
│
├── .env                       # 🔑 API keys (create this!)
├── pyproject.toml             # 📦 Dependencies
└── README.md                  # 📖 This file
```

## MCP Tools Reference (21)

### Screen Analysis
| Tool | Description |
|------|-------------|
| `get_screen()` | See screen elements (XML). Add `use_vision=True` for AI visual analysis |
| `get_ui_hierarchy()` | Raw XML dump |

### Interactions
| Tool | Description |
|------|-------------|
| `tap(x, y)` | Tap coordinates. `verify=True` checks if screen changed |
| `find_and_tap(text="...")` | Find element and tap. `fallback_to_vision=True` for AI backup |
| `vision_tap(text="...")` | Use AI vision to locate and tap (expensive) |
| `swipe(x1, y1, x2, y2)` | Swipe gesture |
| `scroll(direction)` | Simple scroll (up/down/left/right) |
| `scroll_until_found(text)` | Scroll until text appears |

### Input
| Tool | Description |
|------|-------------|
| `type_text(text)` | Type text. `press_enter=True` to submit |
| `press_enter()` | Press enter key |
| `press_back()` | Android back button |
| `press_home()` | Android home button |

### App Control
| Tool | Description |
|------|-------------|
| `launch_app(package)` | Start an app |
| `stop_app(package)` | Stop an app |
| `get_current_activity()` | Current activity |

### Utilities
| Tool | Description |
|------|-------------|
| `wait_for(text, timeout)` | Wait until text appears |
| `wait_seconds(n)` | Wait N seconds |
| `dismiss_popup()` | Try to close popups |
| `take_screenshot(path)` | Save screenshot |
| `list_devices()` | List connected devices |
| `get_device_info()` | Device information |

## Vision Strategy

### XML First, Vision Backup

```
Cost comparison:
- XML analysis: ~150 tokens ($0.0001)
- Vision analysis: ~1500 tokens ($0.001) - 10x more expensive
```

### When to Use What

| Situation | Tool |
|-----------|------|
| Normal buttons/text | `find_and_tap(text="...")` |
| Element not in XML | `find_and_tap(text="...", fallback_to_vision=True)` |
| Need visual context | `get_screen(use_vision=True)` |
| Precise visual tap | `vision_tap(text="...")` |

### Example: Size Selection

```python
# XML finds clickable ancestor automatically
find_and_tap(text="M")  # Works even if "M" is in non-clickable TextView

# If not in XML at all, use vision
find_and_tap(text="M", fallback_to_vision=True)
```

## Configuration

### Environment Variables (.env)

```bash
# Required (one of):
GOOGLE_API_KEY=your-gemini-key      # Free tier: 1500 req/day
ANTHROPIC_API_KEY=your-claude-key   # Paid

# Optional:
AI_PROVIDER=gemini                  # Force provider (gemini/claude)
GEMINI_MODEL=flash-2.5              # Model selection
```

### Supported Models

**Gemini (Free)**
- `flash-2.5` - Default, fast, 1500 req/day
- `pro-latest` - More capable, 50 req/day

**Claude (Paid)**
- `sonnet` - Balanced
- `haiku` - Fast, cheaper
- `opus` - Most capable

## MCP Protocol Compliance

This server follows the [Model Context Protocol](https://modelcontextprotocol.io/) specification:

- ✅ FastMCP server implementation
- ✅ stdio transport
- ✅ Tool definitions with JSON schema
- ✅ Prompt templates with parameters
- ✅ Compatible with Claude Desktop, VS Code, etc.

### Using with Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "android": {
      "command": "python",
      "args": ["/path/to/android_mcp_server.py"]
    }
  }
}
```

## Execution Reports

Each session creates:
```
executions/
└── 20260109_143000/
    ├── report.json      # Actions, timing, metrics
    ├── report.md        # Human-readable summary
    └── screenshots/     # Numbered screenshots
```

## Troubleshooting

### Device not found
```bash
adb kill-server
adb start-server
adb devices
```

### "No clickable elements"
- App might be loading → `wait_seconds(2)`
- Content not in XML → `get_screen(use_vision=True)`

### Vision tap misses
- Use `save_annotated=True` to see where it tapped
- Check screenshot in `/tmp/vision_tap_ANNOTATED.png`

## License

MIT

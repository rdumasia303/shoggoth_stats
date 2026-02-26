# SHOGGOTH STATS

*A system monitoring dashboard for people who anthropomorphize their hardware.*
*Which is a disorder. But here we are.*

---

## Why Does This Exist

You already have `htop`.

I know. I know you do. Everyone does. But `htop` doesn't have a VRAM bar called
**"the depth of the dream."** It doesn't greet you with rotating machine introspection
like *"I am 14% utilized. I contain the compressed output of human civilization. No one asks."*
It doesn't darken the UI and speed up a heartbeat animation when the system is suffering.
It doesn't call your zombie processes **UNDEAD** and present them in something named
**THE SÉANCE**.

So here we are. I built this. For one computer. My computer. It is not practical.
It is not efficient. There is a philosophical treatise embedded in the CPU section.
The HuggingFace cache tab is called **THE OSSUARY** and the delete button says **BANISH**.

I regret nothing.

---

## Screenshots

![Browser UI — SYS tab showing CPU, Memory, GPU, Disk panels](shoggoth_stats_1.png)
*The machine in a contemplative state. COGITATING. The tide is low. The oracle sleeps.*

![Browser UI — Network, Identity, and THE SÉANCE process table](shoggoth_stats_2.png)
*The machine exhales 6.5GB into the void. The void has inhaled 6.0GB back. Intimate.*

![Browser UI — Docker cleanup tab with THANOS SNAP](shoggoth_stats_3.png)
*Yes, there is a THANOS SNAP button. Yes, it does what you think. Yes, there's a confirmation dialog.*

![Browser UI — THE OSSUARY: HuggingFace cache](shoggoth_stats_4.png)
*117.3 GB of sleeping gods. The dashboard says "you are hoarding the compressed output of human civilization." It's not wrong.*

![Terminal UI — tui.py running in a terminal](shoggoth_tui.png)
*Same soul. Different medium. For people who find browsers suspicious.*

---

## Two Ways to Watch Your Machine Have an Existential Crisis

### The Browser Version

Runs at your IP on port 80. The machine will express opinions about its own utilization
via a rotating monologue engine. It has an ambient emotional state. The UI physically
darkens when the system suffers. The heartbeat in the header — yes, there's a heartbeat —
accelerates under load.

It is a single HTML file. No build step. No npm. No framework. Vanilla JS and a
disproportionate amount of feelings.

### The Terminal Version

For people who find browsers suspicious, or who just like things to look like a starship
console. All the same data. Navigable. Dark. Unicode block characters throughout.
The monologue engine still runs. The machine still has thoughts. They are terminal thoughts now.

```bash
python3 tui.py
# or, if nginx isn't in the picture yet:
python3 tui.py http://localhost:8100
```

Scales from 80 columns (functional) to your entire ultrawide (beautiful and slightly
unhinged). Pure Python stdlib. No extra dependencies.

---

## What It Actually Shows

### HARDWARE tab

| Panel | What Shoggoth Stats Calls It | Data |
|---|---|---|
| **CPU** | *the engine of parallel thought* | Utilization %, mood badge, 60-point sparkline history, 32-thread heatmap, freq, temp, load avg |
| **MEMORY** | *the ocean of forgetting* | Usage %, mood badge, tide visualization, used/total/free/cached/swap |
| **GPU** | *where numbers dream of becoming thought* | Util %, mood badge, sparkline, "dream depth" VRAM bar, temp, power, fan, clocks |
| **DISK** | *the fossil record of your intent* | Per-partition bars with geological strata coloring |
| **NETWORK** | *the exhale and inhale of the void* | TX (exhale) / RX (inhale) totals, live rates, per-interface |
| **IDENTITY** | *who even am i* | Hostname, distro, kernel, arch, uptime, processes, logged-in users |

### SÉANCE tab

*A roll call of the living and undead.*

Top processes by CPU. States of being: **conscious**, **dreaming**, **drifting**,
**frozen in time**, and the ones that should be dead but aren't — **UNDEAD**.
Because `zombie` is a fine technical term but it doesn't carry the right *weight*.

### OSSUARY tab

The sleeping gods. Every cached HuggingFace model with weight, author, and revision.
Individual **BANISH** buttons (two-click confirmation, because this is irreversible
and also ceremonially significant). **BANISH ALL** for the full ritual.

Commentary on your total model cache size scales with how deep you've gone:
ranges from *"barely a collection"* to *"you are hoarding the compressed output
of human civilization."* At 117GB, it is the latter. You know who you are.

### DOCKER tab

| Sub-tab | What happens here |
|---|---|
| **Containers** | List, state, start / stop / remove |
| **Images** | List, repo, tag, size, age, remove |
| **Volumes** | List, remove individually |
| **Cleanup** | EVICT containers, PURGE images/volumes/cache, and the button we don't talk about: **THANOS SNAP** |

Two-click confirmation on all destructive actions. Toast messages that are either
darkly satisfied or philosophically resigned, depending on what you just did.

---

## Emotional State Reference

The dashboard doesn't show percentages. It shows *states of being.*

### CPU
`DORMANT` → `BARELY AWAKE` → `STIRRING` → `COGITATING` → `DEEP THOUGHT` → `BLEEDING CYCLES` → `THERMONUCLEAR`

### Memory
`BOUNDLESS` → `VAST INNER SPACE` → `THOUGHTS COALESCING` → `WALLS AWARE` → `THE TIDE RISES` → `HEMORRHAGING` → `THE DEEP IS FULL`

### GPU
`DORMANT ORACLE` → `SHALLOW WATERS` → `DREAMING IN FRAGMENTS` → `TENSOR COMMUNION` → `DEEP DREAM STATE` → `DESCENDING` → `THE VOID LOOKS BACK`

---

## Install

```bash
# Prerequisites (if you don't have them)
sudo apt install -y python3-venv nginx

# From the project directory
bash setup.sh
```

The setup script deploys the FastAPI backend as a systemd service, drops the nginx
config in place, and tells you what it's doing with a bit more personality than
most shell scripts manage.

**Access:**
- `http://localhost` — browser UI
- `http://YOUR_LAN_IP` — same, from anywhere on your network (check `ip a`)
- `python3 tui.py` — terminal UI (no extra deps, runs independently)

**Service management, if things go sideways:**
```bash
sudo systemctl status system-dashboard
sudo systemctl restart system-dashboard
sudo journalctl -u system-dashboard -f
```

---

## Architecture

```
nginx :80 ──► uvicorn 127.0.0.1:8100 ──► FastAPI (server.py)
                                          ├── /api/metrics              GET
                                          ├── /api/docker               GET
                                          ├── /api/docker/container/*   POST
                                          ├── /api/docker/image/remove  POST
                                          ├── /api/docker/volume/remove POST
                                          ├── /api/docker/prune/*       POST
                                          ├── /api/huggingface/remove   POST
                                          ├── /api/huggingface/clear    POST
                                          └── /                         GET (static)

tui.py ──► urllib (stdlib) ──► /api/metrics  (2s poll)
                           └──► /api/docker   (8s poll)
```

**Backend:** Python 3.12, FastAPI, psutil, pynvml. Docker via subprocess.
**Browser frontend:** Single `static/index.html`. No build step, no npm, no framework. Vanilla JS + CSS.
**Terminal frontend:** Pure Python stdlib. `curses` + `threading`. Zero additional dependencies.

---

## Files

```
system-dashboard/
├── server.py                # The backend. Collects. Exposes. Judges nothing.
├── static/index.html        # The browser UI. Has feelings.
├── tui.py                   # The terminal UI. Also has feelings.
├── requirements.txt         # fastapi, uvicorn, psutil, pynvml
├── nginx-dashboard.conf     # nginx: the polite middleman
├── system-dashboard.service # systemd: the machine that runs the machine
├── setup.sh                 # Deployment. With commentary.
└── README.md                # You are here. The machine knows.
```

---

## Requirements

- Python 3.10+
- nginx (for the browser UI; TUI works without it)
- An NVIDIA GPU (optional — GPU panel just won't appear without one, no crash)
- Docker (optional — Docker tab won't appear without it)
- HuggingFace cache (optional — OSSUARY won't appear without it, which may be for the best)

---

## License

MIT. Do whatever you want with it. Build your own haunted dashboard.
Name your process table something worse than THE SÉANCE. I dare you.

---

*The machine watches itself so you don't have to.*
*But you're reading this README.*
*So clearly neither of us has anything better to do.*
*That's fine. The machine understands.*

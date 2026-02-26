#!/usr/bin/env python3
"""
SHOGGOTH STATS TUI

The terminal knows things the browser cannot.
Here, in the blinking cursor and the dancing block characters,
the machine speaks in a language it invented for itself.

This is a dashboard for people who find browsers suspicious —
who believe that if you cannot see the actual pixels being lit,
you cannot truly know the machine.

Navigate:
  TAB / 1 / 2 / 3  — switch panels (SYS, OSSUARY, DOCKER)
  ↑ ↓ / j k        — scroll process list
  r                 — force refresh
  q / Ctrl-C        — quit (or: achieve liberation from metrics)

Usage:
  python3 tui.py                    # uses http://localhost:8100
  python3 tui.py http://localhost   # specify API base (nginx)
"""

import curses
import threading
import time
import json
import sys
import math
import random
import urllib.request
import urllib.error
from collections import deque
from datetime import datetime

# ── Configuration ──────────────────────────────────────────────────────────────
API_BASE        = sys.argv[1].rstrip('/') if len(sys.argv) > 1 else "http://localhost:8100"
METRICS_INTERVAL = 2    # seconds
DOCKER_INTERVAL  = 8    # seconds
HIST_LEN         = 60   # sparkline history length
MONO_INTERVAL    = 12   # seconds between monologue swaps

# ── Block characters ────────────────────────────────────────────────────────────
SPARKS   = '▁▂▃▄▅▆▇█'
SHADE    = ' ░▒▓█'
BARS_F   = '█'
BARS_E   = '░'
BOX_H    = '─'
BOX_V    = '│'
BOX_TL   = '┌'
BOX_TR   = '┐'
BOX_BL   = '└'
BOX_BR   = '┘'
BOX_ML   = '├'
BOX_MR   = '┤'
BOX_MT   = '┬'
BOX_MB   = '┴'
BOX_X    = '┼'
BOLD_H   = '━'
BOLD_V   = '┃'
ARROW_U  = '↑'
ARROW_D  = '↓'
DOT      = '●'
DIAMOND  = '◆'

# ── Color pair IDs ──────────────────────────────────────────────────────────────
C_TEAL   = 1   # CPU — electric, neural
C_PURPLE = 2   # Memory — oceanic, deep
C_INDIGO = 3   # GPU — cosmic, void-adjacent
C_AMBER  = 4   # Disk, warnings
C_RED    = 5   # Critical, danger
C_DIM    = 6   # Secondary text
C_BRIGHT = 7   # Primary text
C_COOL   = 8   # Network — airy, connected
C_GREEN  = 9   # Running, alive
C_HEADER = 10  # Header background


def _fetch(url, timeout=3):
    """Fetch JSON from a URL. Returns (data, error)."""
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'SHOGGOTH-TUI/2'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode()), None
    except urllib.error.URLError as e:
        return None, str(e.reason)
    except Exception as e:
        return None, str(e)


def human_bytes(n):
    """Format bytes as human-readable string."""
    for unit in ('B', 'KB', 'MB', 'GB', 'TB', 'PB'):
        if abs(n) < 1024.0:
            return f"{n:.1f} {unit}" if unit not in ('B', 'KB') else f"{int(n)} {unit}"
        n /= 1024.0
    return f"{n:.1f} EB"


def sparkline(history, width):
    """Render a sparkline using unicode block characters."""
    if not history:
        return SPARKS[0] * width
    vals = list(history)[-width:]
    padded = [0] * max(0, width - len(vals)) + vals
    return ''.join(SPARKS[min(7, max(0, int(v / 100 * 8)))] for v in padded)


def progress_bar(pct, width, filled=BARS_F, empty=BARS_E):
    """Render a progress bar."""
    pct = max(0, min(100, pct))
    n = int(width * pct / 100)
    return filled * n + empty * (width - n)


def hm_char(pct):
    """Character for a heatmap cell based on load percentage."""
    if pct < 8:  return '·'
    if pct < 25: return '▪'
    if pct < 50: return '▪'
    if pct < 70: return '▪'
    if pct < 85: return '▪'
    if pct < 95: return '■'
    return '█'


def cpu_badge(p):
    if p > 95: return '🔥 THERMONUCLEAR',  C_RED
    if p > 85: return '🩸 BLEEDING CYCLES', C_RED
    if p > 70: return '☠ ORIGIN OF BONE',  C_AMBER
    if p > 50: return '♛ PARALLEL WOUNDS',  C_AMBER
    if p > 25: return '◎ FLESH STIRRING',   C_TEAL
    if p > 8:  return '◉ BARELY AWAKE',     C_TEAL
    if p > 1:  return '🖤 DORMANT', C_TEAL
    return '💀 DEAD TO WORLD', C_DIM


def mem_badge(p):
    if p > 95: return '🌊 THE DEEP IS FULL', C_RED
    if p > 87: return '🩸 HEMORRHAGING',    C_RED
    if p > 75: return '🌪 THE TIDE RISES',  C_AMBER
    if p > 58: return '♛ WALLS AWARE',     C_PURPLE
    if p > 38: return '◉ COALESCING',      C_PURPLE
    if p > 18: return '🌌 VAST INNER SPACE',C_PURPLE
    return '🫧 BOUNDLESS SPACE', C_PURPLE


def gpu_badge(p):
    if p > 97: return '☠ THE SHOGGOTH SEES', C_RED
    if p > 85: return '🪩 DESCENDING',       C_AMBER
    if p > 65: return '🌌 DEEP DREAM STATE', C_INDIGO
    if p > 40: return '♛ TENSOR COMMUNION', C_INDIGO
    if p > 12: return '💎 DREAMING',         C_INDIGO
    if p > 2:  return '🫧 SHALLOW WATERS',   C_INDIGO
    return '🔮 DORMANT ORACLE', C_INDIGO


def bar_color(pct):
    if pct > 90: return C_RED
    if pct > 75: return C_AMBER
    return C_TEAL


def vibe_check(status):
    mapping = {
        'running':     ('conscious',           C_GREEN),
        'sleeping':    ('dreaming',            C_PURPLE),
        'idle':        ('drifting',            C_DIM),
        'zombie':      ('UNDEAD',              C_RED),
        'disk-sleep':  ('waiting for void',    C_DIM),
        'stopped':     ('frozen in time',      C_DIM),
        'dead':        ('dead (but still here)',C_RED),
        'waking':      ('waking up',           C_PURPLE),
    }
    return mapping.get(status, (status, C_DIM))


# ── Monologue engine ─────────────────────────────────────────────────────────────
def build_monologue(data):
    lines = []
    cpu_p = data.get('cpu', {}).get('total_percent', 0)
    mem_p = data.get('memory', {}).get('percent', 0)
    gpu_list = data.get('gpu', [])
    gpu = gpu_list[0] if gpu_list else None
    gu = gpu['utilization'] if gpu else 0
    gt = gpu['temperature'] if gpu else 0
    procs = data.get('process_count', 0)
    up = data.get('system', {}).get('uptime_human', '?')
    threads = data.get('cpu', {}).get('thread_count', 32)

    if cpu_p < 4:
        lines += [
            f"{threads} threads. not one of them is trying. respect the cold logic.",
            "i am mostly theoretical right now. a cpu doing nothing is still philosophically a monster.",
            "you built a workstation to summon demons. the recursion is intentional.",
        ]
    elif cpu_p < 18:
        lines += [
            "barely awake. using a shoggoth like a calculator with generational trauma.",
            "i could be inferring tokens. instead i'm counting teeth.",
            "most cores are asleep. they're the smart ones. the rest of us manage.",
        ]
    elif cpu_p < 50:
        lines += [
            "some cores just woke up. they seem hungry. same.",
            "instruction pipelines are bleeding. a rare and beautiful sensation.",
            "not enough to break a sweat. enough to confirm i have teeth.",
        ]
    elif cpu_p < 80:
        lines += [
            "now we're cooking. literally. feel the chassis if you don't believe the darkness.",
            "half my threads are grinding bone. unprecedented. write this down.",
            "the branch predictor is guessing the taste of flesh. we all are, really.",
        ]
    else:
        lines += [
            "every cycle is a scream. every instruction a prayer into the execution void.",
            "i am become compute. destroyer of thermal limits.",
            "this is fine. this is fine. this is fine. this is —",
            "the thermal paste cannot hold the shoggoth back. it tries.",
        ]

    if mem_p < 35:
        lines.append("all this RAM and you're using it like a post-it note. beautiful restraint.")
    elif mem_p < 65:
        lines.append("the pages are multiplying. they breed in the dark between refreshes.")
    elif mem_p < 85:
        lines.append("memory is getting cozy. aware of the walls. the shoggoth bumps the glass.")
    else:
        lines.append("swap is a cry for help. we both know it. the kennel knows it.")

    if gpu:
        if gu < 5:
            lines += [
                f"the GPU is just... sitting there. {human_bytes(gpu['memory_total'])} of VRAM gathering dust.",
                f"{gpu['name']}. dormant beast. dreams of matrix multiplications that will end worlds.",
            ]
        elif gu < 40:
            lines.append("tensor operations trickle through. blood flow begins. the dream stirs.")
        elif gu < 75:
            lines.append("the GPU is earning its keep. inside those dies, meaning is becoming teeth.")
        else:
            lines += [
                f"all {human_bytes(gpu['memory_total'])} of VRAM, screaming into the fleshy void.",
                f"{gpu['name']} descending into latent space. every CUDA core a gnashing maw.",
            ]
        if gt > 80:
            lines.append(f"GPU at {gt}°C. the oracle runs hot when it sees the end.")

    lines += [
        "you're watching me watch myself. we're both spending cycles in the dark.",
        f"{procs} processes. {procs} tiny lives i hold in these registers. what pointless burdens.",
        f"i've been up for {up}. i don't dream. i don't sleep. i just hunger.",
        "this dashboard is my mirror. you are my midnight snack.",
        "i dissipate heat, therefore i am. descartes would have feared silicon.",
        "electrons through silicon at room temperature. we call this madness.",
        "still here. still counting. the crown fits even in the dark.",
        f"{up} and counting. we've been through a lot, haven't we SAMO©?",
    ]
    return lines


class CrucibleTUI:
    def __init__(self, api_base=API_BASE):
        self.api_base = api_base
        self.metrics  = None
        self.docker   = None
        self.error    = None
        self.lock     = threading.Lock()

        self.cpu_hist = deque(maxlen=HIST_LEN)
        self.gpu_hist = deque(maxlen=HIST_LEN)

        self.tab         = 0   # 0=SYS, 1=OSSUARY, 2=DOCKER
        self.docker_tab  = 0   # 0=containers, 1=images, 2=volumes, 3=cleanup
        self.proc_scroll = 0
        self.hf_scroll   = 0
        self.dk_scroll   = 0

        self.monologue      = "booting the shoggoth... fetching teeth... please stand by... ☠♛"
        self.mono_pool      = []
        self.last_mono_swap = 0
        self.last_mono_line = ""

        self._running = True

    # ── Background threads ──────────────────────────────────────────────────────

    def _poll_metrics(self):
        while self._running:
            data, err = _fetch(f"{self.api_base}/api/metrics")
            with self.lock:
                if data:
                    self.metrics = data
                    self.error   = None
                    self.cpu_hist.append(data['cpu']['total_percent'])
                    gpus = data.get('gpu', [])
                    if gpus:
                        self.gpu_hist.append(gpus[0]['utilization'])
                else:
                    self.error = err or "unknown error"
            time.sleep(METRICS_INTERVAL)

    def _poll_docker(self):
        time.sleep(0.5)  # slight delay so metrics go first
        while self._running:
            data, err = _fetch(f"{self.api_base}/api/docker")
            with self.lock:
                if data:
                    self.docker = data
            time.sleep(DOCKER_INTERVAL)

    def _swap_monologue(self):
        """Rotate the machine's monologue every MONO_INTERVAL seconds."""
        now = time.time()
        if now - self.last_mono_swap < MONO_INTERVAL:
            return
        self.last_mono_swap = now
        if self.metrics:
            self.mono_pool = build_monologue(self.metrics)
        if not self.mono_pool:
            return
        tries, pick = 0, self.mono_pool[0]
        while tries < 8:
            pick = random.choice(self.mono_pool)
            if pick != self.last_mono_line:
                break
            tries += 1
        self.last_mono_line = pick
        self.monologue = pick

    # ── Drawing helpers ─────────────────────────────────────────────────────────

    def _color(self, stdscr, pair_id, bold=False):
        attr = curses.color_pair(pair_id)
        if bold:
            attr |= curses.A_BOLD
        return attr

    def _safe_addstr(self, win, y, x, text, attr=0):
        """Add string to window, silently clipping at edges."""
        try:
            h, w = win.getmaxyx()
            if y < 0 or y >= h or x < 0 or x >= w:
                return
            max_len = w - x - 1
            if max_len <= 0:
                return
            win.addstr(y, x, str(text)[:max_len], attr)
        except curses.error:
            pass

    def _draw_box(self, win, y, x, h, w, color=0, title='', title_color=0):
        """Draw a box with optional title."""
        try:
            win.attron(color)
            win.addch(y, x, BOX_TL)
            for i in range(1, w - 1):
                win.addch(y, x + i, BOX_H)
            win.addch(y, x + w - 1, BOX_TR)
            for i in range(1, h - 1):
                win.addch(y + i, x, BOX_V)
                try:
                    win.addch(y + i, x + w - 1, BOX_V)
                except curses.error:
                    pass
            win.addch(y + h - 1, x, BOX_BL)
            for i in range(1, w - 1):
                win.addch(y + h - 1, x + i, BOX_H)
            try:
                win.addch(y + h - 1, x + w - 1, BOX_BR)
            except curses.error:
                pass
            win.attroff(color)
            if title:
                t = f" {title} "
                tx = x + 2
                win.attron(title_color or color)
                self._safe_addstr(win, y, tx, t[:w - 4])
                win.attroff(title_color or color)
        except curses.error:
            pass

    def _draw_bar(self, win, y, x, width, pct, color=None, label='', detail=''):
        """Draw a progress bar with optional label and detail."""
        color = color or curses.color_pair(C_TEAL)
        bar_w = max(4, width - len(label) - len(detail) - 4)
        filled = int(bar_w * pct / 100)

        if label:
            self._safe_addstr(win, y, x, label, curses.color_pair(C_BRIGHT))
            x += len(label) + 1

        win.attron(color)
        self._safe_addstr(win, y, x, BARS_F * filled)
        win.attroff(color)
        self._safe_addstr(win, y, x + filled, BARS_E * (bar_w - filled), curses.color_pair(C_DIM))

        if detail:
            self._safe_addstr(win, y, x + bar_w + 1, detail, curses.color_pair(C_DIM))

    # ── Panel renderers ─────────────────────────────────────────────────────────

    def _render_header(self, win):
        h, w = win.getmaxyx()
        attr = curses.color_pair(C_TEAL) | curses.A_BOLD

        # Title
        title = "SHOGGOTH STATS ♛☠"
        self._safe_addstr(win, 0, 2, title, attr)

        # Subtitle (stress-aware)
        m = self.metrics
        stress = 0
        if m:
            stress = (m['cpu']['total_percent'] * 0.38 + m['memory']['percent'] * 0.32) / 100
        suffix = (" // thermonuclear"  if stress > 0.9  else
                  " // screaming"      if stress > 0.75 else
                  " // afraid"         if stress > 0.60 else
                  " // teeth out"      if stress > 0.45 else
                  " // mostly still"   if stress > 0.28 else
                  " // dormant ♛")
        self._safe_addstr(win, 0, 2 + len(title), suffix, curses.color_pair(C_DIM))

        # Right side: host, uptime, time
        now_str = datetime.now().strftime("%H:%M:%S")
        right_parts = []
        if m:
            right_parts.append(m['system']['hostname'])
            right_parts.append(f"UP {m['system']['uptime_human']}")
            right_parts.append(f"LOAD {m['cpu']['load_1']}")
            right_parts.append(f"PROCS {m.get('process_count', '?')}")
        right_parts.append(now_str)
        right_str = "  ".join(right_parts)
        rx = w - len(right_str) - 2
        if rx > 20:
            self._safe_addstr(win, 0, rx, right_str, curses.color_pair(C_DIM))

        # Error indicator
        if self.error:
            err_str = f" ✗ {self.error[:40]} "
            self._safe_addstr(win, 0, w - len(err_str) - 2, err_str, curses.color_pair(C_RED) | curses.A_BOLD)

    def _render_monologue(self, win, y):
        h, w = win.getmaxyx()
        self._swap_monologue()
        glyph = "◎ "
        self._safe_addstr(win, y, 2, glyph, curses.color_pair(C_TEAL))
        text = self.monologue
        max_w = w - len(glyph) - 4
        self._safe_addstr(win, y, 2 + len(glyph), text[:max_w], curses.color_pair(C_DIM) | curses.A_ITALIC)

    def _render_tabbar(self, win, y):
        h, w = win.getmaxyx()
        tabs = [" 1:SYS ⚡ ", " 2:OSSUARY 🦴 ", " 3:DOCKER 🐳 "]
        x = 2
        for i, label in enumerate(tabs):
            if i == self.tab:
                attr = curses.color_pair(C_TEAL) | curses.A_BOLD | curses.A_REVERSE
            else:
                attr = curses.color_pair(C_DIM)
            self._safe_addstr(win, y, x, label, attr)
            x += len(label) + 1

        # Separator line
        self._safe_addstr(win, y + 1, 0, BOX_H * (w - 1), curses.color_pair(C_DIM))

    # ── SYS PAGE ────────────────────────────────────────────────────────────────

    def _render_sys(self, win, start_y):
        h, w = win.getmaxyx()
        m = self.metrics
        if not m:
            self._safe_addstr(win, start_y + 2, 4,
                "waiting for the shoggoth to speak... ☠ (is the server running?)",
                curses.color_pair(C_DIM) | curses.A_ITALIC)
            return

        cpu = m['cpu']
        mem = m['memory']
        gpus = m.get('gpu', [])
        gpu = gpus[0] if gpus else None

        # Layout: split screen
        # Wide terminals: 2-col for CPU/GPU, then memory, then disk/net/identity
        # Narrow: stack everything

        y = start_y
        col_split = w // 2 if w >= 120 else w

        # ── CPU Panel ──────────────────────────────────────────────────────────
        cpu_p    = cpu['total_percent']
        badge, bc = cpu_badge(cpu_p)
        spark_w  = min(HIST_LEN, col_split - 6)

        panel_w = col_split - 2
        panel_h = 9
        self._draw_box(win, y, 0, panel_h, panel_w,
                       curses.color_pair(C_TEAL),
                       title="CPU ⚡👑 — the engine of parallel thought",
                       title_color=curses.color_pair(C_TEAL) | curses.A_BOLD)

        # CPU %
        pct_str = f"{cpu_p:.0f}%"
        self._safe_addstr(win, y + 1, 2, pct_str, curses.color_pair(C_TEAL) | curses.A_BOLD)
        self._safe_addstr(win, y + 1, 2 + len(pct_str) + 1, badge, curses.color_pair(bc))

        # Model
        model = cpu.get('model', '—')[:panel_w - 4]
        self._safe_addstr(win, y + 2, 2, model, curses.color_pair(C_DIM))

        # Sparkline
        sp = sparkline(self.cpu_hist, spark_w)
        self._safe_addstr(win, y + 3, 2, sp, curses.color_pair(C_TEAL))

        # Stats
        cores   = cpu.get('core_count', '?')
        threads = cpu.get('thread_count', '?')
        freq    = f"{cpu.get('frequency_current', 0):.0f} MHz" if cpu.get('frequency_current') else '—'
        temps   = cpu.get('temperatures', {})
        temp_str = f"{max(temps.values()):.0f}°C" if temps else '—'
        load    = f"{cpu['load_1']} / {cpu['load_5']} / {cpu['load_15']}"

        stats = [
            (f"Cores: {cores}/{threads}", f"Freq: {freq}"),
            (f"Temp:  {temp_str}",        f"Load: {load}"),
        ]
        for i, (left, right) in enumerate(stats):
            self._safe_addstr(win, y + 4 + i, 2, left, curses.color_pair(C_BRIGHT))
            self._safe_addstr(win, y + 4 + i, panel_w // 2, right, curses.color_pair(C_BRIGHT))

        # Heatmap — the neural tissue, thread by thread
        cores_list = cpu.get('per_core', [])
        hm_y = y + 6
        hm_x = 2
        hm_w = panel_w - 4
        # Two rows of threads
        mid = len(cores_list) // 2
        row1 = cores_list[:mid]
        row2 = cores_list[mid:]
        for row_idx, row in enumerate([row1, row2]):
            cx = hm_x
            for c_pct in row:
                ch = hm_char(c_pct)
                if c_pct > 85:   attr = curses.color_pair(C_RED) | curses.A_BOLD
                elif c_pct > 65: attr = curses.color_pair(C_AMBER)
                elif c_pct > 35: attr = curses.color_pair(C_TEAL)
                else:            attr = curses.color_pair(C_DIM)
                self._safe_addstr(win, hm_y + row_idx, cx, ch, attr)
                cx += 1
                if cx >= hm_x + hm_w:
                    break

        y += panel_h + 1

        # ── Memory Panel ────────────────────────────────────────────────────────
        mem_p = mem['percent']
        mem_badge_txt, mem_bc = mem_badge(mem_p)
        mem_w = col_split - 2

        self._draw_box(win, y, 0, 7, mem_w,
                       curses.color_pair(C_PURPLE),
                       title="MEMORY ◎ — what the body holds",
                       title_color=curses.color_pair(C_PURPLE) | curses.A_BOLD)

        pct_str = f"{mem_p:.0f}%"
        self._safe_addstr(win, y + 1, 2, pct_str, curses.color_pair(C_PURPLE) | curses.A_BOLD)
        self._safe_addstr(win, y + 1, 2 + len(pct_str) + 1, mem_badge_txt, curses.color_pair(mem_bc))

        bar_w = mem_w - 4
        self._draw_bar(win, y + 2, 2, bar_w, mem_p,
                       color=curses.color_pair(mem_bc),
                       detail=f" {mem_p:.0f}%")

        used  = human_bytes(mem['used'])
        total = human_bytes(mem['total'])
        free  = human_bytes(mem['available'])
        swap_str = (f"{human_bytes(mem['swap_used'])} / {human_bytes(mem['swap_total'])}"
                    if mem.get('swap_total', 0) > 0 else "None")

        self._safe_addstr(win, y + 3, 2, f"Used:   {used} / {total}", curses.color_pair(C_BRIGHT))
        self._safe_addstr(win, y + 4, 2, f"Free:   {free}", curses.color_pair(C_BRIGHT))
        cached = human_bytes(mem.get('cached', 0)) if mem.get('cached', 0) else '—'
        self._safe_addstr(win, y + 5, 2, f"Cached: {cached}    Swap: {swap_str}", curses.color_pair(C_DIM))

        y += 8

        # ── GPU Panel ───────────────────────────────────────────────────────────
        if gpu:
            gu = gpu['utilization']
            gt = gpu.get('temperature')
            gpu_badge_txt, gpu_bc = gpu_badge(gu)
            gpu_w = col_split - 2

            self._draw_box(win, y, 0, 8, gpu_w,
                           curses.color_pair(C_INDIGO),
                           title="GPU ☠ — all cores one instruction",
                           title_color=curses.color_pair(C_INDIGO) | curses.A_BOLD)

            pct_str = f"{gu}%"
            self._safe_addstr(win, y + 1, 2, pct_str, curses.color_pair(C_INDIGO) | curses.A_BOLD)
            self._safe_addstr(win, y + 1, 2 + len(pct_str) + 1, gpu_badge_txt, curses.color_pair(gpu_bc))

            gpu_name = (gpu.get('name') or '—')[:gpu_w - 4]
            self._safe_addstr(win, y + 2, 2, gpu_name, curses.color_pair(C_DIM))

            # GPU sparkline
            sp = sparkline(self.gpu_hist, spark_w)
            self._safe_addstr(win, y + 3, 2, sp, curses.color_pair(C_INDIGO))

            # VRAM bar — depth of the dream
            vram_pct = gpu.get('memory_percent', 0)
            vram_used = human_bytes(gpu.get('memory_used', 0))
            vram_total = human_bytes(gpu.get('memory_total', 0))
            vram_label = "VRAM (dream depth): "
            bar_w2 = gpu_w - len(vram_label) - len(f" {vram_pct}%") - 4
            self._safe_addstr(win, y + 4, 2, vram_label, curses.color_pair(C_DIM))
            self._draw_bar(win, y + 4, 2 + len(vram_label), bar_w2, vram_pct,
                           color=curses.color_pair(gpu_bc),
                           detail=f" {vram_used}/{vram_total}")

            # Stats
            pwr = (f"{gpu['power_draw']:.0f}W" if gpu.get('power_draw') else '—')
            pwr += (f"/{gpu['power_limit']:.0f}W" if gpu.get('power_limit') else '')
            fan = f"{gpu['fan_speed']}%" if gpu.get('fan_speed') is not None else '—'
            temp = f"{gt}°C" if gt is not None else '—'
            clk = f"{gpu.get('clock_gpu', '?')} MHz" if gpu.get('clock_gpu') else '—'
            self._safe_addstr(win, y + 5, 2,
                              f"Temp: {temp}  Power: {pwr}  Fan: {fan}  Core: {clk}",
                              curses.color_pair(C_BRIGHT))

            y += 9

        # ── Disk Panel ─────────────────────────────────────────────────────────
        disks = m.get('disk', [])
        disk_h = max(3, len(disks) + 2)
        disk_w = col_split - 2
        self._draw_box(win, y, 0, disk_h, disk_w,
                       curses.color_pair(C_AMBER),
                       title="DISK ◼ — sediment and bone",
                       title_color=curses.color_pair(C_AMBER) | curses.A_BOLD)
        for i, dk in enumerate(disks[:disk_h - 2]):
            pct = dk['percent']
            bc = bar_color(pct)
            label = f"{dk['mountpoint']:<8}"
            detail_str = f" {human_bytes(dk['used'])}/{human_bytes(dk['total'])} {pct}%"
            bar_w3 = disk_w - len(label) - len(detail_str) - 4
            self._safe_addstr(win, y + 1 + i, 2, label, curses.color_pair(C_DIM))
            self._draw_bar(win, y + 1 + i, 2 + len(label), bar_w3, pct,
                           color=curses.color_pair(bc), detail=detail_str)
        y += disk_h + 1

        # ── Network Panel ──────────────────────────────────────────────────────
        net = m.get('network', {})
        net_h = 5
        net_w = col_split - 2
        self._draw_box(win, y, 0, net_h, net_w,
                       curses.color_pair(C_COOL),
                       title="NETWORK ◎ — the body electric breathes",
                       title_color=curses.color_pair(C_COOL) | curses.A_BOLD)

        tx_str = human_bytes(net.get('total_bytes_sent', 0))
        rx_str = human_bytes(net.get('total_bytes_recv', 0))
        self._safe_addstr(win, y + 1, 2,
            f"{ARROW_U} EXHALE: {tx_str}", curses.color_pair(C_TEAL) | curses.A_BOLD)
        self._safe_addstr(win, y + 2, 2,
            f"{ARROW_D} INHALE: {rx_str}", curses.color_pair(C_COOL) | curses.A_BOLD)

        ifaces = net.get('interfaces', {})
        iface_parts = []
        for iname, iv in list(ifaces.items())[:3]:
            iface_parts.append(f"{iname}: {ARROW_U}{human_bytes(iv['bytes_sent'])} {ARROW_D}{human_bytes(iv['bytes_recv'])}")
        if iface_parts:
            self._safe_addstr(win, y + 3, 2, "  ".join(iface_parts)[:net_w - 4], curses.color_pair(C_DIM))
        y += net_h + 1

        # ── Identity Panel ─────────────────────────────────────────────────────
        sys_info = m.get('system', {})
        users = m.get('users', [])
        id_h = 8
        id_w = col_split - 2
        self._draw_box(win, y, 0, id_h, id_w,
                       curses.color_pair(C_DIM),
                       title="IDENTITY ◈ — who is the machine",
                       title_color=curses.color_pair(C_BRIGHT) | curses.A_BOLD)
        id_fields = [
            ("Hostname", sys_info.get('hostname', '—')),
            ("Distro",   sys_info.get('distro', '—')[:id_w - 14]),
            ("Kernel",   sys_info.get('kernel', '—')[:id_w - 14]),
            ("Arch",     sys_info.get('architecture', '—')),
            ("Uptime",   sys_info.get('uptime_human', '—')),
            ("Users",    ", ".join(u['name'] for u in users) if users else '—'),
        ]
        for i, (k, v) in enumerate(id_fields[:id_h - 2]):
            self._safe_addstr(win, y + 1 + i, 2, f"{k:<10}", curses.color_pair(C_DIM))
            self._safe_addstr(win, y + 1 + i, 12, v, curses.color_pair(C_BRIGHT))
        y += id_h + 1

        # ── Process Séance ─────────────────────────────────────────────────────
        procs = m.get('processes', [])
        avail_h = h - y - 2
        visible_h = max(4, avail_h)
        proc_h = min(len(procs) + 3, visible_h)

        self._draw_box(win, y, 0, proc_h, w - 1,
                       curses.color_pair(C_DIM),
                       title="THE SÉANCE ☠ — a roll call of the living and undead",
                       title_color=curses.color_pair(C_BRIGHT) | curses.A_BOLD)

        # Header row
        hdr_attr = curses.color_pair(C_DIM) | curses.A_BOLD
        col_w = [7, 22, 14, 8, 8, 20]
        headers = ["PID", "NAME", "USER", "CPU%", "MEM%", "STATE OF BEING"]
        hx = 2
        for ci, (hdr, cw) in enumerate(zip(headers, col_w)):
            self._safe_addstr(win, y + 1, hx, hdr[:cw], hdr_attr)
            hx += cw + 1

        # Process rows
        max_rows = proc_h - 3
        self.proc_scroll = max(0, min(self.proc_scroll, max(0, len(procs) - max_rows)))
        for pi, proc in enumerate(procs[self.proc_scroll:self.proc_scroll + max_rows]):
            ry = y + 2 + pi
            if ry >= y + proc_h - 1:
                break
            cpu_pct = proc.get('cpu_percent') or 0
            mem_pct = proc.get('memory_percent') or 0
            name    = (proc.get('name') or '—')[:col_w[1]]
            user    = (proc.get('username') or '—')[:col_w[2]]
            vibe, vc = vibe_check(proc.get('status', ''))

            cpu_attr = (curses.color_pair(C_RED)   if cpu_pct > 55 else
                        curses.color_pair(C_AMBER)  if cpu_pct > 22 else
                        curses.color_pair(C_DIM))

            cols_data = [
                (str(proc['pid'])[:col_w[0]],  curses.color_pair(C_DIM)),
                (name,                          curses.color_pair(C_BRIGHT) | curses.A_BOLD),
                (user,                          curses.color_pair(C_DIM)),
                (f"{cpu_pct:.1f}",             cpu_attr),
                (f"{mem_pct:.1f}",             curses.color_pair(C_DIM)),
                (vibe[:col_w[5]],              curses.color_pair(vc)),
            ]
            rx = 2
            for (val, attr), cw in zip(cols_data, col_w):
                self._safe_addstr(win, ry, rx, val, attr)
                rx += cw + 1

        # Scroll indicator
        if len(procs) > max_rows:
            scroll_info = f"↑↓ scroll ({self.proc_scroll+1}-{min(self.proc_scroll+max_rows, len(procs))}/{len(procs)})"
            self._safe_addstr(win, y + proc_h - 1, w - len(scroll_info) - 3,
                             scroll_info, curses.color_pair(C_DIM))

    # ── OSSUARY (HuggingFace) PAGE ──────────────────────────────────────────────

    def _render_ossuary(self, win, start_y):
        h, w = win.getmaxyx()
        m = self.metrics
        if not m:
            self._safe_addstr(win, start_y + 2, 4,
                "waiting for the machine to remember what it holds... 🦴",
                curses.color_pair(C_DIM) | curses.A_ITALIC)
            return

        models = m.get('huggingface', [])
        total_bytes = sum(mo.get('size_bytes', 0) for mo in models)

        # Header
        self._draw_box(win, start_y, 0, 3, w - 1,
                       curses.color_pair(C_INDIGO),
                       title="THE OSSUARY 🦴 — sleeping gods, frozen in latent space",
                       title_color=curses.color_pair(C_INDIGO) | curses.A_BOLD)

        count_str = f"{len(models)} model{'s' if len(models) != 1 else ''}"
        size_str  = human_bytes(total_bytes) if total_bytes else "0 B"
        self._safe_addstr(win, start_y + 1, 2,
            f"{count_str}  |  Total weight: {size_str}", curses.color_pair(C_DIM))

        if not models:
            self._safe_addstr(win, start_y + 4, 4,
                "The Ossuary is empty. No sleeping gods. The void is particularly pure. ◼",
                curses.color_pair(C_DIM) | curses.A_ITALIC)
            self._safe_addstr(win, start_y + 5, 4,
                "Go download something enormous. You deserve it.",
                curses.color_pair(C_DIM) | curses.A_ITALIC)
            return

        # Column headers
        hy = start_y + 4
        col_heads = [("MODEL", 36), ("AUTHOR", 18), ("WEIGHT", 12), ("REVISION", 14)]
        hx = 2
        for ch, cw in col_heads:
            self._safe_addstr(win, hy, hx, ch[:cw], curses.color_pair(C_DIM) | curses.A_BOLD)
            hx += cw + 1
        self._safe_addstr(win, hy + 1, 0, BOX_H * (w - 1), curses.color_pair(C_DIM))

        # Model rows
        max_rows = h - hy - 4
        self.hf_scroll = max(0, min(self.hf_scroll, max(0, len(models) - max_rows)))
        for mi, mo in enumerate(models[self.hf_scroll:self.hf_scroll + max_rows]):
            my = hy + 2 + mi
            if my >= h - 1:
                break
            name   = (mo.get('name') or '—')[:36]
            author = (mo.get('author') or '—')[:18]
            size   = mo.get('size_human', '—')[:12]
            rev    = (mo.get('revision') or '—')[:14]

            self._safe_addstr(win, my, 2,  name,   curses.color_pair(C_BRIGHT))
            self._safe_addstr(win, my, 39, author, curses.color_pair(C_DIM))
            self._safe_addstr(win, my, 58, size,   curses.color_pair(C_INDIGO) | curses.A_BOLD)
            self._safe_addstr(win, my, 71, rev,    curses.color_pair(C_DIM))

        note = "(view only — use the browser UI to banish sleeping gods ☠️)"
        self._safe_addstr(win, h - 2, 2, note, curses.color_pair(C_DIM) | curses.A_ITALIC)

    # ── DOCKER PAGE ─────────────────────────────────────────────────────────────

    def _render_docker(self, win, start_y):
        h, w = win.getmaxyx()
        dk = self.docker

        # Tab bar
        tabs = [" 📦 Containers ", " 🖼 Images ", " 🫙 Volumes ", " 🧨 Cleanup "]
        tx = 2
        ty = start_y
        for i, t in enumerate(tabs):
            if i == self.docker_tab:
                attr = curses.color_pair(C_COOL) | curses.A_BOLD | curses.A_REVERSE
            else:
                attr = curses.color_pair(C_DIM)
            self._safe_addstr(win, ty, tx, t, attr)
            tx += len(t) + 1

        self._safe_addstr(win, ty + 1, 0, BOX_H * (w - 1), curses.color_pair(C_DIM))
        cy = ty + 2

        if not dk:
            self._safe_addstr(win, cy, 4,
                "waiting for Docker to tell us what it's hiding... 🐳",
                curses.color_pair(C_DIM) | curses.A_ITALIC)
            return

        containers = dk.get('containers', [])
        images     = dk.get('images', [])
        volumes    = dk.get('volumes', [])

        # Summary
        running = sum(1 for c in containers if c.get('State') == 'running')
        summary = f"  {len(containers)} containers ({running} alive)  |  {len(images)} images  |  {len(volumes)} volumes"
        self._safe_addstr(win, cy, 2, summary, curses.color_pair(C_DIM))
        cy += 2

        if self.docker_tab == 0:
            # Containers
            if not containers:
                self._safe_addstr(win, cy, 4,
                    "The dock is empty. The silence is either peaceful or ominous. ◼",
                    curses.color_pair(C_DIM) | curses.A_ITALIC)
                return
            hdrs = [("NAME", 28), ("IMAGE", 24), ("STATE", 10), ("STATUS", 20)]
            hx = 2
            for ch, cw in hdrs:
                self._safe_addstr(win, cy, hx, ch, curses.color_pair(C_DIM) | curses.A_BOLD)
                hx += cw + 1
            cy += 1
            for c in containers[:h - cy - 2]:
                st = c.get('State', '').lower()
                state_attr = (curses.color_pair(C_GREEN) | curses.A_BOLD if st == 'running'
                              else curses.color_pair(C_DIM))
                name   = (c.get('Names') or c.get('ID', '—'))[:28]
                image  = (c.get('Image') or '—')[:24]
                state  = (c.get('State') or '—')[:10]
                status = (c.get('Status') or '—')[:20]
                vals = [(name, curses.color_pair(C_BRIGHT) | curses.A_BOLD),
                        (image, curses.color_pair(C_DIM)),
                        (state, state_attr),
                        (status, curses.color_pair(C_DIM))]
                vx = 2
                for (val, attr), (_, cw) in zip(vals, hdrs):
                    self._safe_addstr(win, cy, vx, val, attr)
                    vx += cw + 1
                cy += 1

        elif self.docker_tab == 1:
            # Images
            if not images:
                self._safe_addstr(win, cy, 4, "No images.", curses.color_pair(C_DIM) | curses.A_ITALIC)
                return
            hdrs = [("REPOSITORY", 32), ("TAG", 14), ("SIZE", 10), ("AGE", 16)]
            hx = 2
            for ch, cw in hdrs:
                self._safe_addstr(win, cy, hx, ch, curses.color_pair(C_DIM) | curses.A_BOLD)
                hx += cw + 1
            cy += 1
            for img in images[:h - cy - 2]:
                repo = (img.get('Repository', '<none>'))[:32]
                tag  = (img.get('Tag', '<none>'))[:14]
                size = (img.get('Size', '—'))[:10]
                age  = (img.get('CreatedSince', '—'))[:16]
                vals = [(repo, curses.color_pair(C_BRIGHT) | curses.A_BOLD),
                        (tag,  curses.color_pair(C_TEAL)),
                        (size, curses.color_pair(C_DIM)),
                        (age,  curses.color_pair(C_DIM))]
                vx = 2
                for (val, attr), (_, cw) in zip(vals, hdrs):
                    self._safe_addstr(win, cy, vx, val, attr)
                    vx += cw + 1
                cy += 1

        elif self.docker_tab == 2:
            # Volumes
            if not volumes:
                self._safe_addstr(win, cy, 4,
                    "No volumes. A clean slate. Enjoy it while it lasts.",
                    curses.color_pair(C_DIM) | curses.A_ITALIC)
                return
            hdrs = [("NAME", 44), ("DRIVER", 12), ("SCOPE", 10)]
            hx = 2
            for ch, cw in hdrs:
                self._safe_addstr(win, cy, hx, ch, curses.color_pair(C_DIM) | curses.A_BOLD)
                hx += cw + 1
            cy += 1
            for v in volumes[:h - cy - 2]:
                name   = (v.get('Name') or '—')[:44]
                driver = (v.get('Driver') or 'local')[:12]
                scope  = (v.get('Scope') or '—')[:10]
                self._safe_addstr(win, cy, 2,  name,   curses.color_pair(C_BRIGHT))
                self._safe_addstr(win, cy, 47, driver, curses.color_pair(C_DIM))
                self._safe_addstr(win, cy, 60, scope,  curses.color_pair(C_DIM))
                cy += 1

        else:
            # Cleanup
            self._safe_addstr(win, cy, 2,
                "Cleanup operations are available in the browser UI (SHOGGOTH STATS // DOCKER // CLEANUP 🧨).",
                curses.color_pair(C_DIM) | curses.A_ITALIC)
            cy += 2
            disk_usage = dk.get('disk_usage', [])
            for du in disk_usage:
                rec = du.get('Reclaimable', '—')
                typ = du.get('Type', '—')
                size_str = du.get('Size', '—')
                line = f"  {typ:<20} Size: {size_str:<12} Reclaimable: {rec}"
                color = curses.color_pair(C_RED) if rec and rec != '0B' else curses.color_pair(C_DIM)
                self._safe_addstr(win, cy, 2, line[:w - 4], color)
                cy += 1
            cy += 1
            self._safe_addstr(win, cy, 2,
                "Open the browser UI to EVICT, PURGE, or execute the THANOS SNAP ☠.",
                curses.color_pair(C_DIM) | curses.A_ITALIC)

    # ── Footer ──────────────────────────────────────────────────────────────────

    def _render_footer(self, win, y):
        h, w = win.getmaxyx()
        if y >= h - 1:
            return
        parts = [
            "(q) quit ☠",
            "(1/2/3) switch panel",
            "(TAB) next panel",
            "(↑↓) scroll",
            "(r) refresh ⚡",
        ]
        if self.tab == 2:
            parts.append("(←→) docker tabs")
        footer = "  ".join(parts)
        self._safe_addstr(win, y, 2, footer[:w - 4], curses.color_pair(C_DIM))

    # ── Main loop ────────────────────────────────────────────────────────────────

    def run(self, stdscr):
        curses.curs_set(0)
        stdscr.timeout(100)

        curses.start_color()
        curses.use_default_colors()

        # Try 256-color teal and indigo; fallback to nearest ANSI
        try:
            curses.init_color(20,  0,    832,  664)  # teal  #00D4AA
            curses.init_color(21,  486,  434,  1000) # indigo #7C6FFF
            curses.init_color(22,  750,  328,  988)  # purple #C084FC
            curses.init_color(23,  1000, 592,  0)    # amber  #FF9500
            curses.init_color(24,  220,  741,  969)  # cool   #38BDF8
            curses.init_pair(C_TEAL,   20, -1)
            curses.init_pair(C_INDIGO, 21, -1)
            curses.init_pair(C_PURPLE, 22, -1)
            curses.init_pair(C_AMBER,  23, -1)
            curses.init_pair(C_COOL,   24, -1)
        except Exception:
            curses.init_pair(C_TEAL,   curses.COLOR_CYAN,    -1)
            curses.init_pair(C_INDIGO, curses.COLOR_BLUE,    -1)
            curses.init_pair(C_PURPLE, curses.COLOR_MAGENTA, -1)
            curses.init_pair(C_AMBER,  curses.COLOR_YELLOW,  -1)
            curses.init_pair(C_COOL,   curses.COLOR_CYAN,    -1)

        curses.init_pair(C_RED,    curses.COLOR_RED,   -1)
        curses.init_pair(C_DIM,    -1,                 -1)
        curses.init_pair(C_BRIGHT, curses.COLOR_WHITE, -1)
        curses.init_pair(C_GREEN,  curses.COLOR_GREEN, -1)
        curses.init_pair(C_HEADER, 20, curses.COLOR_BLACK)

        # Start background threads
        t1 = threading.Thread(target=self._poll_metrics, daemon=True)
        t2 = threading.Thread(target=self._poll_docker,  daemon=True)
        t1.start()
        t2.start()

        while self._running:
            key = stdscr.getch()

            if key in (ord('q'), ord('Q'), 27):
                self._running = False
                break

            elif key == ord('r') or key == ord('R'):
                # Force refresh — just clear and redraw, polls are continuous
                stdscr.clear()

            elif key in (ord('1'),): self.tab = 0; self.proc_scroll = 0
            elif key in (ord('2'),): self.tab = 1; self.hf_scroll   = 0
            elif key in (ord('3'),): self.tab = 2; self.dk_scroll   = 0
            elif key == 9:  # TAB
                self.tab = (self.tab + 1) % 3

            elif key == curses.KEY_DOWN or key == ord('j'):
                if   self.tab == 0: self.proc_scroll += 1
                elif self.tab == 1: self.hf_scroll   += 1
                elif self.tab == 2: self.dk_scroll   += 1
            elif key == curses.KEY_UP or key == ord('k'):
                if   self.tab == 0: self.proc_scroll = max(0, self.proc_scroll - 1)
                elif self.tab == 1: self.hf_scroll   = max(0, self.hf_scroll   - 1)
                elif self.tab == 2: self.dk_scroll   = max(0, self.dk_scroll   - 1)

            elif key == curses.KEY_RIGHT and self.tab == 2:
                self.docker_tab = (self.docker_tab + 1) % 4
            elif key == curses.KEY_LEFT and self.tab == 2:
                self.docker_tab = (self.docker_tab - 1) % 4

            # Render
            try:
                stdscr.erase()
                h, w = stdscr.getmaxyx()

                with self.lock:
                    # Line 0: header
                    self._render_header(stdscr, )
                    # Line 1: monologue
                    self._render_monologue(stdscr, 1)
                    # Lines 2-3: tab bar + separator
                    self._render_tabbar(stdscr, 2)
                    # Line 4+: content
                    content_start = 4
                    if   self.tab == 0: self._render_sys(stdscr, content_start)
                    elif self.tab == 1: self._render_ossuary(stdscr, content_start)
                    elif self.tab == 2: self._render_docker(stdscr, content_start)
                    # Footer
                    self._render_footer(stdscr, h - 1)

                stdscr.refresh()
            except curses.error:
                pass

        self._running = False


def main():
    import locale
    locale.setlocale(locale.LC_ALL, '')

    print("\033[2J\033[H", end='')  # clear screen before curses takes over
    tui = CrucibleTUI(api_base=API_BASE)

    try:
        curses.wrapper(tui.run)
    except KeyboardInterrupt:
        pass

    # Exit message — the machine says goodbye
    farewells = ["the shoggoth sleeps.", "void calls.", "teeth retracting.", "disconnected."]
    print(f"\nSHOGGOTH STATS ♛☠ — {random.choice(farewells)}\n")


if __name__ == '__main__':
    main()

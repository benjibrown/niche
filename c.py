import socket
import threading
import curses
import getpass
import platform
import sys
import time
import textwrap
import argparse

# ---------------- ARGPARSE ----------------
parser = argparse.ArgumentParser(description="Lantern Chat Client")
parser.add_argument("-s", "--server", default="25.ip.gl.ply.gg", help="Server address")
parser.add_argument("-p", "--port", type=int, default=6273, help="Server port")
parser.add_argument("-u", "--username", default=getpass.getuser(), help="Username")

args = parser.parse_args()

SERVER_HOST = args.server
SERVER_PORT = args.port

raw_name = args.username.strip()
USERNAME = f"{raw_name}@{platform.node()}" if raw_name else f"{getpass.getuser()}@{platform.node()}"

# ---------------- CONFIG ----------------

MAX_MSG_LEN = 400
MAX_INPUT_LEN = 300
MAX_MESSAGES = 500
FETCH_COOLDOWN = 30
start_time = time.time()
last_ping_sent = 0.0
last_ping_recv = 0.0
ping_ms = None
# ----------------------------------------

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setblocking(False)

messages = []          # list of (text, is_self)
users = set([USERNAME])
lock = threading.Lock()
running = True
last_fetch = 0

# ---- join ----
sock.sendto(f"[JOIN]|{USERNAME}".encode(), (SERVER_HOST, SERVER_PORT))


# ---- system fetch ----
def system_fetch():
    return {
        "OS": f"{platform.system()} {platform.release()}",
        "Kernel": platform.version().split()[0],
        "Host": platform.node(),
        "Arch": platform.machine(),
    }


# ---- keepalive ----
def keepalive():
    global last_ping_sent
    while running:
        try:
            last_ping_sent = time.time()
            sock.sendto(b"[ping]", (SERVER_HOST, SERVER_PORT))
            time.sleep(5)
        except:
            pass


# ---- request users ----
def fetch_user_list():
    sock.sendto(f"[REQ_USERS]|{USERNAME}".encode(), (SERVER_HOST, SERVER_PORT))


# ---- receive thread ----
def receive():
    global users
    while running:
        try:
            data, _ = sock.recvfrom(4096)
            msg = data.decode(errors="ignore").strip()

            if not msg:
                continue
            if msg == "[ping]":
                global ping_ms, last_ping_recv
                last_ping_recv = time.time()
                if last_ping_sent > 0:
                    ping_ms = int((last_ping_recv - last_ping_sent) * 1000) 
                continue

            with lock:
                # user list sync
                if msg.startswith("[USERS]|"):
                    users = set(msg.split("|", 1)[1].split(";"))
                    continue

                is_self = msg.startswith(f"[{USERNAME}]:") or msg.startswith(f"[{USERNAME}] system")

                messages.append((msg[:MAX_MSG_LEN], is_self))
                messages[:] = messages[-MAX_MESSAGES:]

        except BlockingIOError:
            time.sleep(0.03)
        except:
            time.sleep(0.1)


# ---- help popup ----
def show_help(stdscr):
    h, w = stdscr.getmaxyx()
    lines = [
        "Lantern Help",
        "",
        "/exit   Quit chat",
        "/fetch  Send system info (30s cooldown)",
        "/help   Show this menu",
        "",
        "Press any key to close",
    ]

    win_h = len(lines) + 2
    win_w = max(len(l) for l in lines) + 4
    y = (h - win_h) // 2
    x = (w - win_w) // 2

    win = curses.newwin(win_h, win_w, y, x)
    win.border()

    for i, line in enumerate(lines, 1):
        win.addstr(i, 2, line)

    win.refresh()
    win.getch()
    win.clear()
    stdscr.touchwin()
    stdscr.refresh()
# ------- status bar ------- 
def draw_status_bar(stdscr, h, w, y):
    now = time.time()

    uptime = int(now - start_time)
    hrs = uptime // 3600
    mins = (uptime % 3600) // 60
    secs = uptime % 60
    uptime_str = f"{hrs:02d}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"

    clock = time.strftime("%H:%M:%S")
    ping_str = f"{ping_ms}ms" if ping_ms is not None else "—"

    with lock:
        user_count = len(users)

    status = f" {clock} │ users: {user_count} │ ping: {ping_str} │ up: {uptime_str} "
    stdscr.addstr(y, 0, status[:w-1].ljust(w-1), curses.A_DIM)

# ---- shutdown ----
def shutdown():
    global running
    running = False
    try:
        sock.sendto(f"[LEAVE]|{USERNAME}".encode(), (SERVER_HOST, SERVER_PORT))
    except:
        pass
    try:
        sock.close()
    except:
        pass
    sys.exit(0)

# ----- draw confirmation dialog (shutdown) ------ 
def confirm_exit(stdscr):
    h, w = stdscr.getmaxyx()

    lines = [
        "Are you sure you want to exit?",
        "Press Enter to confirm, any other key to cancel."
    ]

    win_h = len(lines) + 2
    win_w = max(len(l) for l in lines) + 4
    y = (h - win_h) // 2
    x = (w - win_w) // 2

    win = curses.newwin(win_h, win_w, y, x)
    win.border()
    win.keypad(True)
    win.nodelay(False)

    for i, line in enumerate(lines, start=1):
        win.addstr(i, 2, line)

    win.refresh()

    ch = win.getch()
    return ch in (10, 13)  # Enter key

# ---- UI ----
def ui(stdscr):
    global last_fetch
    curses.cbreak()
    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_GREEN, -1)

    # no esc delay 
    stdscr.nodelay(True)
    stdscr.keypad(True)

    input_buf = ""

    fetch_user_list()

    while running:
        stdscr.erase()
        h, w = stdscr.getmaxyx()

        user_w = 22
        chat_w = max(10, w - user_w - 1)
        chat_h = h - 2

        with lock:
            chat_snapshot = list(messages)
            user_snapshot = sorted(users)

        # ---- chat ----
        lines = []
        for text, is_self in chat_snapshot:
            prefix = "[you] " if is_self else ""
            for l in textwrap.wrap(prefix + text, chat_w) or [""]:
                lines.append((l, is_self))

        for i, (line, is_self) in enumerate(lines[-chat_h:]):
            if is_self:
                stdscr.addstr(i, 0, line, curses.color_pair(1))
            else:
                stdscr.addstr(i, 0, line)

        # ---- users ----
        stdscr.vline(0, chat_w, '|', chat_h)
        for i, u in enumerate(user_snapshot[:chat_h]):
            stdscr.addstr(i, chat_w + 2, u[:user_w - 2])

        # ---- input ----
        INPUT_Y = h - 3
        SEP_Y = h - 2
        STATUS_Y = h - 1

        prompt = "> "
        visible = input_buf[-(chat_w - len(prompt) - 1):]
        stdscr.move(INPUT_Y, 0)
        stdscr.clrtoeol()
        stdscr.addstr(INPUT_Y, 0, f"{prompt}{visible}")

# ---- separator ----
        stdscr.hline(SEP_Y, 0, curses.ACS_HLINE, w)

# ---- status bar ----
        draw_status_bar(stdscr, h, w, y=STATUS_Y)  # pass STATUS_Y


        stdscr.refresh()

        try:
            ch = stdscr.getch()

            if ch == -1:
                time.sleep(0.02)
                continue

            # if user double taps esc then quit quickly without confirmation
            if ch == 27:  # ESC key  
                ch2 = stdscr.getch()
                if ch2 == 27:
                    shutdown()
                else:
                    continue



            if ch in (10, 13):
                msg = input_buf.strip()
                input_buf = ""

                if not msg:
                    continue

                if msg == "/exit":
                    if confirm_exit(stdscr):
                        shutdown()
                    continue

                if msg == "/help":
                    show_help(stdscr)
                    continue

                if msg == "/fetch":
                    now = time.time()
                    if now - last_fetch < FETCH_COOLDOWN:
                        with lock:
                            messages.append(("[system] fetch cooldown", True))
                        continue

                    last_fetch = now
                    info = system_fetch()

                    with lock:
                        messages.append(("system", True))
                        for k, v in info.items():
                            messages.append((f"  {k}: {v}", True))

                    sock.sendto(f"[{USERNAME}] system".encode(), (SERVER_HOST, SERVER_PORT))
                    for k, v in info.items():
                        sock.sendto(f"  {k}: {v}".encode(), (SERVER_HOST, SERVER_PORT))
                    continue

                msg = msg[:MAX_MSG_LEN]
                out = f"[{USERNAME}]: {msg}"
                sock.sendto(out.encode(), (SERVER_HOST, SERVER_PORT))
                with lock:
                    messages.append((msg, True))

            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                input_buf = input_buf[:-1]

            elif 32 <= ch <= 126 and len(input_buf) < MAX_INPUT_LEN:
                input_buf += chr(ch)

        except:
            pass


# ---- threads ----
threading.Thread(target=receive, daemon=True).start()
threading.Thread(target=keepalive, daemon=True).start()

# ---- start ----
try:
    curses.wrapper(ui)
except KeyboardInterrupt:
    shutdown()
except Exception as e:
    print(f"Fatal error: {e}")
    sys.exit(1)


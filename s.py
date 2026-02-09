import socket
import time
from rich import print

HOST = "0.0.0.0"
PORT = 6000

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind((HOST, PORT))

print(f"[blue][*][/blue] UDP server listening on {HOST}:{PORT}")

# addr -> {"username": str, "last_seen": float}
clients = {}


def broadcast(msg: str, exclude_addr=None):
    """Send message to all clients except exclude_addr"""
    for addr in list(clients):
        if addr == exclude_addr:
            continue
        try:
            sock.sendto(msg.encode(), addr)
        except Exception:
            clients.pop(addr, None)


def send_user_list(target_addr=None):
    """Send current user list to one client or all clients"""
    user_list = ";".join(info["username"] for info in clients.values())

    msg = f"[USERS]|{user_list}"

    if target_addr:
        try:
            sock.sendto(msg.encode(), target_addr)
        except:
            pass
    else:
        broadcast(msg)


while True:
    try:
        data, addr = sock.recvfrom(4096)
        msg = data.decode(errors="ignore").strip()
        now = time.time()

        # update heartbeat
        if addr in clients:
            clients[addr]["last_seen"] = now

        # ---- ping ----
        if msg == "[ping]":
            sock.sendto(b"[ping]", addr)
            if addr in clients:
                clients[addr]["last_seen"] = time.time()
            continue

        # ---- join ----
        if msg.startswith("[JOIN]|"):
            username = msg.split("|", 1)[1]
            clients[addr] = {
                "username": username,
                "last_seen": now
            }

            print(f"[green][+][/green] {username} joined from {addr}")

            # notify others
            broadcast(f"[{username} joined]", exclude_addr=addr)

            # sync user lists
            send_user_list()           # everyone
            send_user_list(addr)       # just in case (belt + braces)

            continue

        # ---- leave ----
        if msg.startswith("[LEAVE]|"):
            username = clients.get(addr, {}).get("username", "unknown")
            clients.pop(addr, None)

            print(f"[red][-][/red] {username} left")

            broadcast(f"[{username} left]")
            send_user_list()

            continue

        # ---- request user list ----
        if msg.startswith("[REQ_USERS]|"):
            send_user_list(addr)
            continue

        # ---- normal messages ----
        sender = clients.get(addr, {}).get("username", str(addr))
        print(f"[purple][>][/purple] {sender}: {msg}")

        broadcast(msg, exclude_addr=addr)

    except Exception as e:
        print("[red][ERROR][/red]", e)


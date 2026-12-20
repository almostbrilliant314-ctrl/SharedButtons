#!/usr/bin/python3

import argparse
import queue
import socket
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from button_shared import decode_message, encode_message


class ClientWindow:
    def __init__(self, root, connection, client_name):
        self.root = root
        self.connection = connection
        self.client_name = client_name
        self.client_id = None
        self.buttons = []
        self.send_lock = threading.Lock()
        root.title(f"Shared Buttons - {client_name}")
        self.status = ttk.Label(root, text="Connecting...", anchor="w", padding=10)
        self.status.pack(fill=tk.X)
        self.buttons_frame = ttk.Frame(root, padding=10)
        self.buttons_frame.pack(fill=tk.BOTH, expand=True)

    def send(self, message):
        try:
            with self.send_lock:
                self.connection.sendall(encode_message(message))
            return True
        except OSError:
            self.status.config(text="Disconnected")
            return False

    def click(self, button_id):
        self.send({"type": "click", "button_id": button_id})

    def render(self):
        for child in self.buttons_frame.winfo_children():
            child.destroy()
        if not self.buttons:
            ttk.Label(self.buttons_frame, text="Waiting for buttons").pack()
            return
        columns = 3
        for index, button in enumerate(self.buttons):
            owner = button["owner_name"]
            is_mine = button["owner"] == self.client_id
            unavailable = owner is not None and not is_mine
            if is_mine:
                background = "#55b86a"
                foreground = "#ffffff"
            elif unavailable:
                background = "#d9534f"
                foreground = "#ffffff"
            else:
                background = "#d9d9d9"
                foreground = "#000000"

            frame = tk.Frame(
                self.buttons_frame,
                bg=background,
                highlightbackground="#777777",
                highlightthickness=1,
                padx=8,
                pady=8,
                cursor="arrow" if unavailable else "hand2",
            )
            frame.grid(row=index // columns, column=index % columns, padx=5, pady=5, sticky="nsew")
            title = tk.Label(
                frame,
                text=button["label"],
                bg=background,
                fg=foreground,
                font=("TkDefaultFont", 12, "bold"),
            )
            title.pack(fill=tk.X)
            owner_label = tk.Label(
                frame,
                text=("Claimed: " + owner if unavailable else ("Claimed by you" if is_mine else "Unclaimed")),
                bg=background,
                fg=foreground,
            )
            owner_label.pack(fill=tk.X)

            def card_click(
                _event,
                button_id=button["id"],
                unavailable=unavailable,
            ):
                if not unavailable:
                    self.click(button_id)

            frame.bind("<Button-1>", card_click)
            title.bind("<Button-1>", card_click)
            owner_label.bind("<Button-1>", card_click)


def main():
    parser = argparse.ArgumentParser(description="Connect to a shared-buttons host")
    parser.add_argument("host", nargs="?", default=None)
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--name", default=None)
    args = parser.parse_args()

    root = tk.Tk()
    root.withdraw()
    host = args.host
    if host is None:
        host = simpledialog.askstring(
            "Server",
            "Host address or hostname:",
            initialvalue="127.0.0.1",
            parent=root,
        )
        if host is None:
            root.destroy()
            return
    name = args.name
    if name is None:
        name = simpledialog.askstring(
            "Player",
            "Player name:",
            initialvalue="Player",
            parent=root,
        )
        if name is None:
            root.destroy()
            return
    root.deiconify()
    args.host = host.strip()
    args.name = name.strip() or "Player"
    stopped = False
    connection = None
    window = None

    def connect():
        nonlocal connection, window
        connection = socket.create_connection((args.host, args.port), timeout=10)
        connection.settimeout(None)
        if window is None:
            window = ClientWindow(root, connection, args.name)
        else:
            window.connection = connection
        window.send({"type": "hello", "name": args.name})
        return connection

    try:
        connect()
    except OSError as error:
        window = ClientWindow(root, None, args.name)
        window.status.config(text=f"Connection failed: {error}")
        messages = queue.Queue()
    else:
        messages = queue.Queue()

    def receive_loop():
        nonlocal connection
        while not stopped:
            current = connection
            if current is None:
                messages.put({"type": "disconnected"})
            else:
                try:
                    with current:
                        stream = current.makefile("r", encoding="utf-8")
                        for raw_line in stream:
                            if stopped:
                                return
                            if not raw_line:
                                break
                            message = decode_message(raw_line)
                            messages.put(message)
                except (OSError, UnicodeDecodeError, ValueError):
                    pass
            if stopped:
                return
            messages.put({"type": "disconnected"})
            threading.Event().wait(2)
            if stopped:
                return
            try:
                connection = connect()
                messages.put({"type": "reconnecting"})
            except OSError as error:
                messages.put({"type": "reconnect_failed", "message": str(error)})

    def apply_message(message):
        message_type = message.get("type")
        if message_type == "welcome":
            window.client_id = message["client_id"]
            window.buttons = message["buttons"]
            window.status.config(text=f"Connected as {args.name}")
        elif message_type == "state":
            window.buttons = message["buttons"]
        elif message_type == "error":
            window.status.config(text=message["message"])
        elif message_type == "reconnecting":
            window.status.config(text="Reconnecting...")
        elif message_type == "reconnect_failed":
            window.status.config(text=f"Reconnection failed: {message['message']}")
        window.render()

    def poll_messages():
        if stopped:
            return
        while True:
            try:
                message = messages.get_nowait()
            except queue.Empty:
                break
            if message.get("type") == "disconnected":
                window.status.config(text="Disconnected; retrying...")
                window.render()
            else:
                apply_message(message)
        root.after(100, poll_messages)

    def on_close():
        nonlocal stopped
        stopped = True
        if connection is not None:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    threading.Thread(target=receive_loop, daemon=True).start()
    root.after(100, poll_messages)
    root.mainloop()


if __name__ == "__main__":
    main()

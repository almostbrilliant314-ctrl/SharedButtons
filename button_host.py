#!/usr/bin/python3

import argparse
import queue
import socket
import threading
import tkinter as tk
from tkinter import ttk
import uuid

from button_shared import ButtonStore, decode_message, encode_message


def get_hostname():
    try:
        return socket.gethostname()
    except OSError:
        return "Unavailable"


def get_lan_addresses():
    addresses = set()
    hostname = get_hostname()
    if hostname != "Unavailable":
        try:
            addresses.update(socket.gethostbyname_ex(hostname)[2])
        except OSError:
            pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("8.8.8.8", 80))
        addresses.add(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    return sorted(address for address in addresses if address and not address.startswith("127."))


class ButtonServer:
    def __init__(self, host, port, store, on_change):
        self.host = host
        self.port = port
        self.store = store
        self.on_change = on_change
        self.clients = {}
        self.clients_lock = threading.Lock()
        self.send_locks = {}
        self.send_locks_lock = threading.Lock()
        self.running = False
        self.listener = None

    def start(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((self.host, self.port))
        self.listener.listen()
        self.running = True
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _accept_loop(self):
        while self.running:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(
                target=self._handle_connection,
                args=(connection,),
                daemon=True,
            ).start()

    def _send(self, connection, message):
        try:
            with self.send_locks_lock:
                send_lock = self.send_locks.setdefault(connection, threading.Lock())
            with send_lock:
                connection.sendall(encode_message(message))
            return True
        except OSError:
            return False

    def broadcast(self):
        message = {"type": "state", "buttons": self.store.snapshot()}
        with self.clients_lock:
            dead = []
            for client_id, client in list(self.clients.items()):
                if not self._send(client["connection"], message):
                    dead.append(client_id)
            for client_id in dead:
                self.clients.pop(client_id, None)
        self.on_change(self.store.snapshot())

    def add_button(self, label):
        try:
            self.store.add(label)
        except ValueError as error:
            return str(error)
        self.broadcast()
        return None

    def remove_button(self, button_id):
        self.store.remove(button_id)
        self.broadcast()

    def _handle_connection(self, connection):
        client_id = None
        client_name = "Anonymous"
        try:
            with connection:
                stream = connection.makefile("r", encoding="utf-8")
                for raw_line in stream:
                    if not raw_line:
                        break
                    message = decode_message(raw_line)
                    message_type = message.get("type")
                    if message_type == "hello" and client_id is None:
                        client_id = uuid.uuid4().hex
                        client_name = str(message.get("name") or "Anonymous").strip() or "Anonymous"
                        with self.clients_lock:
                            self.clients[client_id] = {
                                "connection": connection,
                                "name": client_name,
                            }
                        self._send(
                            connection,
                            {
                                "type": "welcome",
                                "client_id": client_id,
                                "buttons": self.store.snapshot(),
                            },
                        )
                    elif message_type == "click" and client_id is not None:
                        changed, error = self.store.toggle_claim(
                            message.get("button_id"), client_id, client_name
                        )
                        if error:
                            self._send(connection, {"type": "error", "message": error})
                        if changed:
                            self.broadcast()
        except (OSError, UnicodeDecodeError, ValueError):
            pass
        finally:
            if client_id is not None:
                with self.clients_lock:
                    self.clients.pop(client_id, None)
                with self.send_locks_lock:
                    self.send_locks.pop(connection, None)
                if self.store.release_client(client_id):
                    self.broadcast()

    def shutdown(self):
        self.running = False
        if self.listener:
            self.listener.close()
        with self.clients_lock:
            for client in self.clients.values():
                try:
                    client["connection"].close()
                except OSError:
                    pass
            self.clients.clear()


class HostWindow:
    def __init__(self, root, server, port, hostname, addresses):
        self.root = root
        self.server = server
        self.buttons_frame = None
        root.title("Shared Buttons - Host")

        connection_info = ttk.Frame(root, padding=(10, 10, 10, 0))
        connection_info.pack(fill=tk.X)
        address_text = ", ".join(addresses) if addresses else "Unavailable"
        ttk.Label(
            connection_info,
            text=f"Hostname: {hostname}\nLAN address(es): {address_text}\nListening on port {port}",
            justify=tk.LEFT,
        ).pack(anchor="w")

        controls = ttk.Frame(root, padding=10)
        controls.pack(fill=tk.X)
        ttk.Label(controls, text="New button:").pack(side=tk.LEFT)
        self.label_entry = ttk.Entry(controls, width=24)
        self.label_entry.pack(side=tk.LEFT, padx=5)
        self.label_entry.bind("<Return>", lambda _event: self.add_button())
        ttk.Button(controls, text="Add", command=self.add_button).pack(side=tk.LEFT)

        self.status = ttk.Label(root, text="", anchor="w", padding=(10, 0))
        self.status.pack(fill=tk.X)
        self.buttons_frame = ttk.Frame(root, padding=10)
        self.buttons_frame.pack(fill=tk.BOTH, expand=True)

    def add_button(self):
        error = self.server.add_button(self.label_entry.get())
        if error:
            self.status.config(text=error)
        else:
            self.status.config(text="")
            self.label_entry.delete(0, tk.END)

    def render(self, buttons):
        for child in self.buttons_frame.winfo_children():
            child.destroy()
        if not buttons:
            ttk.Label(self.buttons_frame, text="No buttons").pack()
            return
        columns = 3
        for index, button in enumerate(buttons):
            frame = ttk.Frame(self.buttons_frame, borderwidth=1, relief=tk.RIDGE, padding=8)
            frame.grid(row=index // columns, column=index % columns, padx=5, pady=5, sticky="nsew")
            ttk.Label(frame, text=button["label"], font=("TkDefaultFont", 12, "bold")).pack()
            owner = button["owner_name"] or "Unclaimed"
            ttk.Label(frame, text=owner).pack()
            ttk.Button(
                frame,
                text="Remove",
                command=lambda button_id=button["id"]: self.server.remove_button(button_id),
            ).pack(pady=(5, 0))


def main():
    parser = argparse.ArgumentParser(description="Host the shared-buttons server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()

    root = tk.Tk()
    events = queue.Queue()

    def on_change(buttons):
        events.put(buttons)

    store = ButtonStore()
    server = ButtonServer(args.host, args.port, store, on_change)
    hostname = get_hostname()
    addresses = get_lan_addresses()
    window = HostWindow(root, server, args.port, hostname, addresses)
    window.render(store.snapshot())

    def poll_events():
        latest = None
        while True:
            try:
                latest = events.get_nowait()
            except queue.Empty:
                break
        if latest is not None:
            window.render(latest)
        root.after(100, poll_events)

    try:
        server.start()
    except OSError as error:
        window.status.config(text=f"Could not start server: {error}")
        return

    root.after(100, poll_events)

    def on_close():
        server.shutdown()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


if __name__ == "__main__":
    main()

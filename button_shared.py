import json
import threading
import uuid


def encode_message(message):
    return (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")


def decode_message(line):
    if isinstance(line, bytes):
        line = line.decode("utf-8")
    return json.loads(line)


class ButtonStore:
    def __init__(self):
        self._lock = threading.RLock()
        self.buttons = {}

    def snapshot(self):
        with self._lock:
            return [
                {
                    "id": button_id,
                    "label": button["label"],
                    "owner": button["owner"],
                    "owner_name": button["owner_name"],
                }
                for button_id, button in self.buttons.items()
            ]

    def add(self, label):
        label = label.strip()
        if not label:
            raise ValueError("A button label is required")
        with self._lock:
            button_id = uuid.uuid4().hex
            self.buttons[button_id] = {
                "label": label,
                "owner": None,
                "owner_name": None,
            }
            return button_id

    def remove(self, button_id):
        with self._lock:
            return self.buttons.pop(button_id, None) is not None

    def toggle_claim(self, button_id, client_id, client_name):
        with self._lock:
            button = self.buttons.get(button_id)
            if button is None:
                return False, "Button no longer exists"
            if button["owner"] == client_id:
                button["owner"] = None
                button["owner_name"] = None
                return True, None
            if button["owner"] is not None:
                return False, "That button is already claimed"
            button["owner"] = client_id
            button["owner_name"] = client_name
            return True, None

    def release_client(self, client_id):
        changed = False
        with self._lock:
            for button in self.buttons.values():
                if button["owner"] == client_id:
                    button["owner"] = None
                    button["owner_name"] = None
                    changed = True
        return changed

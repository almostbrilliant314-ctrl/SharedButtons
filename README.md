# Shared Buttons

> **AI disclaimer:** Literally all of it, I am so sorry.

This project has separate host and client Tkinter programs. The host owns the
button state and serves it over TCP; clients receive live updates and can claim
or release buttons.

## Run

Start the host (Tkinter is required):

```sh
/usr/bin/python3 button_host.py
```

The host listens on `0.0.0.0:5000` by default. Connect one or more clients:

```sh
/usr/bin/python3 button_client.py HOSTNAME --port 5000 --name Alice
```

Ready-to-run executables are in `dist/`:

- `SharedButtonsServerLinux`
- `SharedButtonsClientLinux`
- `SharedButtonsServer.exe`
- `SharedButtonsClient.exe`

Linux executables are for x86-64 Linux systems. Windows executables are
64-bit Windows builds and do not require Python to be installed.

The Windows and Linux client executables prompt for the host address and
player name when launched without arguments. They also accept `host`,
`--port`, and `--name` command-line arguments.

Use `--host` and `--port` to change the host listener address and port.

The host window shows its hostname and LAN address(es). Give players a LAN
address shown there (or the hostname if it resolves on their devices), along
with the port. For example:

```sh
/usr/bin/python3 button_client.py 192.168.1.20 --port 5000 --name Alice
```

## Behavior

- Clicking an unclaimed button claims it for the connected client.
- Clicking a button owned by that client releases it.
- Buttons owned by another client cannot be claimed.
- The client card is green while claimed by that client and red while claimed
  by another client.
- The host can add and remove buttons. Removing a button also removes its
  claim.
- If a client connection drops, the client retries automatically every two
  seconds. Claims held by a disconnected client are released.

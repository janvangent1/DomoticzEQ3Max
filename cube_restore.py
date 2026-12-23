#!/usr/bin/env python3
"""Compare the MAX! Cube with a backup, and write back a lost room list.

First set "Connection to Cube" to Off in the plugin settings, because the Cube
accepts one connection at a time.

    python3 cube_restore.py show  [backup]            list what is in a backup
    python3 cube_restore.py check <cube ip> [backup]  compare the Cube with a backup (reads only)
    python3 cube_restore.py write <cube ip> [backup]  write the room list back, after a question

Without [backup] the newest file in the folder "backups" is used.

The Cube stores two things: the room list (names, and which device is in which
room) and the link with every device. Only the room list can be written back. A
device whose link is lost must be paired again, so this tool refuses to write then.
"""
import pathlib
import sys
import time

from maxcube.connection import MaxCubePermanentConnection
from maxcube.cube import MaxCube

FOLDER = pathlib.Path(__file__).resolve().parent / "backups"
PORT = 62910


class Config:
    """Configuration part of what the Cube sends: room list (M) and device links (C)."""

    def __init__(self, text):
        self.text = text
        lines = [line.strip() for line in text.splitlines()]
        self.room_lines = [line for line in lines if line.startswith("M:")]
        self.links = {line[2:].split(",")[0].upper() for line in lines if line.startswith("C:")}
        self.cube_address = next((line.split(",")[1].upper() for line in lines if line.startswith("H:")), None)
        self.devices, self.rooms = [], {}
        try:
            cube = MaxCube(self)
            self.devices = cube.devices
            self.rooms = {room.id: room.name for room in cube.rooms}
        except (IndexError, ValueError):
            pass  # an empty Cube has no usable room list

    # MaxCube reads from a connection; this one only replays the text
    def connect(self):
        self.response = self.text

    def disconnect(self):
        pass

    def label(self, device):
        return "%-20s %-24s serial %s  address %s" % (
            self.rooms.get(device.room_id, "?"), device.name.strip(), device.serial, device.rf_address)


def lost_links(live, backup):
    """Devices that were linked when the backup was made, but are not any more."""
    return [device for device in backup.devices
            if device.rf_address in backup.links and device.rf_address not in live.links]


def check(live, backup):
    """Print the differences. Returns True when writing the room list back can help."""
    if not backup.devices:
        print("This backup contains no devices.")
        return False
    if live.cube_address != backup.cube_address:
        print("This backup is from another Cube (%s, this one is %s)." % (backup.cube_address, live.cube_address))
        return False
    linked = sum(device.rf_address in backup.links for device in backup.devices)
    for device in backup.devices:
        if device.rf_address not in backup.links and device.rf_address not in live.links:
            print("Not linked, and already so in the backup. Pair it again: " + backup.label(device))
    if live.room_lines == backup.room_lines and not lost_links(live, backup):
        print("The Cube still has the room list and all %d linked devices of this backup. Nothing to restore." % linked)
        return False
    lost = lost_links(live, backup)
    if lost:
        print("The Cube lost its link with %d of %d devices. A backup cannot restore that." % (len(lost), linked))
        print("Pair these again: with Restore on the plugin's web page, which also puts back their room, name and settings,")
        print("or with the MAX! software, giving them the same room and name:")
        for device in lost:
            print("  " + backup.label(device))
        return False
    print("The Cube still has its link with all %d devices, but its room list differs from the backup." % linked)
    print("The room list can be written back. Devices in the room list now: %d, in the backup: %d."
          % (len(live.devices), len(backup.devices)))
    return True


def read(connection):
    connection.connect()
    return Config(connection.response)


def write(connection, backup):
    for line in backup.room_lines:
        number, _, data = line[2:].split(",", 2)  # M:<number>,<count>,<data>
        connection.socket.sendall(("m:%s,%s\r\n" % (number, data)).encode("utf-8"))
        connection.read_until("A:")
    connection.close()
    time.sleep(2)
    return read(connection).room_lines == backup.room_lines


def main(arguments, ask=input):
    if not arguments or arguments[0] not in ("show", "check", "write"):
        print(__doc__)
        return 2
    action, rest = arguments[0], arguments[1:]
    address = None
    if action != "show":
        if not rest:
            print(__doc__)
            return 2
        address = rest.pop(0)
    files = [pathlib.Path(rest[0])] if rest else sorted(FOLDER.glob("cube_*.txt"))
    if not files:
        print("No backup found in " + str(FOLDER))
        return 1
    print("Backup: " + str(files[-1]))
    backup = Config(files[-1].read_text(encoding="utf-8"))

    if action == "show":
        for device in backup.devices:
            print("  " + backup.label(device) + ("" if device.rf_address in backup.links else "  (no link)"))
        print("%d devices in %d rooms" % (len(backup.devices), len(backup.rooms)))
        return 0

    host, _, port = address.partition(":")
    connection = MaxCubePermanentConnection(host, int(port or PORT))
    try:
        live = read(connection)
        possible = check(live, backup)
        if action == "check" or not possible:
            return 0
        before = pathlib.Path("before_restore_" + time.strftime("%Y-%m-%d_%H%M%S") + ".txt")
        before.write_text(live.text, encoding="utf-8")
        print("Current situation saved in " + str(before.resolve()))
        if ask("Write the room list of the backup to the Cube? Type yes: ").strip().lower() != "yes":
            print("Nothing written.")
            return 1
        if write(connection, backup):
            print("Done: the Cube has the room list of the backup again.")
            return 0
        print("The Cube does not show the restored room list. Check it with the MAX! software.")
        return 1
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

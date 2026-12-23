"""Runs changes to the MAX! system (pairing, rooms, names, removing, settings) one step at a time over the
connection to the Cube, watching the Cube's radio time. No Domoticz code here: the plugin calls
step() from its heartbeat and from requests of the web page, and gets text for its log back.

Radio time: the Cube may transmit 1% of the time (36 s an hour). Every s: command reports how much
of that is used. Above DUTY_PAUSE_PERCENT the manager waits before the next command, so that the
heating itself (setpoints) keeps working; a command the Cube refuses is sent again later.
"""
import datetime
import socket
import time

from maxcube import admin

DUTY_PAUSE_PERCENT = 75
DUTY_WAIT_SECONDS = 10 * 60
REFUSED_WAIT_SECONDS = 5 * 60
# The Cube updates its records only when a device confirms a message, which can take a minute:
# the check looks this many times, this far apart, before it reports a difference
VERIFY_TRIES = 3
VERIFY_WAIT_SECONDS = 60
# After the Cube's own pairing time, wait this long for its answer before giving up
PAIRING_GRACE_SECONDS = 10

# Settings put back after pairing a device again (sent as 0x11 and 0x12), with the values the
# MAX! system uses when a record has none
TEMPERATURE_DEFAULTS = {"comfort": 21.0, "eco": 17.0, "max": 30.5, "min": 4.5, "offset": 0.0,
                        "windowTemperature": 12.0, "windowMinutes": 15}
VALVE_DEFAULTS = {"boostMinutes": 5, "boostValve": 80, "descaleDay": 0, "descaleHour": 12, "maxValve": 100, "valveOffset": 0}


class Manager:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.job = None
        self.last = None            # the job that finished last, for the page
        self.duty = None            # radio time used, %, as the Cube last reported it
        self.finished = False       # set when a job ended; the plugin rereads the Cube then
        self.messages = []          # (level, text) for the Domoticz log
        # rf -> {"record": the device's last C: line, "saved": when}: kept by the plugin from its
        # backups, so that a device the Cube forgot gets its own settings back when paired again
        self.remembered = {}

    # --- for the plugin ----------------------------------------------------------------------

    @property
    def active(self):
        return self.job is not None

    @property
    def pairing(self):
        """True while the Cube listens for a device: then nothing else may be sent or read."""
        return self.job is not None and self.job.get("pairingSince") is not None

    def take_messages(self):
        messages, self.messages = self.messages, []
        return messages

    def log(self, level, text):
        self.messages.append((level, text))
        if self.job is not None:
            self.job["log"].append(text)

    # --- starting a change -------------------------------------------------------------------

    def start(self, raw, request):
        """raw: everything the Cube sent on connecting (H:, M:, C:, L:). Returns an error text or None."""
        if self.job is not None:
            return "Another change is still running"
        lines = raw.splitlines()
        if not any(line.startswith("M:") for line in lines):
            return "The Cube sent no room list"
        meta = admin.decode_metadata(lines)
        info = admin.paired_info(lines)
        paired = {rf: entry["room"] for rf, entry in info.items()}
        action = request.get("action")
        job = {"action": action, "meta": meta, "paired": paired, "info": info, "steps": [], "i": 0, "waitUntil": 0,
               "log": [], "pairingSince": None, "expect": None, "result": None, "title": "",
               "settings": admin.device_settings(lines), "verify": {}}
        plan = getattr(self, "plan_" + str(action), None)
        if plan is None:
            return "Unknown action"
        try:
            error = plan(job, request)
        except KeyError as e:
            return "Incomplete request: " + str(e)
        except (TypeError, ValueError) as e:
            return "Not allowed: " + str(e)
        if error:
            return error
        self.job = job
        self.log("Status", "MAX! change started: " + job["title"])
        return None

    def plan_pair(self, job, request):
        meta, rf = job["meta"], request.get("rf")
        if rf:  # pair again a device that is in the room list but no longer paired
            entry = admin.device(meta, rf)
            if entry is None:
                return "Unknown device " + rf
            if rf in job["paired"]:
                return entry["name"] + " is still paired with the Cube"
            job["expect"] = rf
            job["room"], job["name"] = entry["room"], entry["name"]
            job["title"] = "restore '" + entry["name"] + "'"
        else:
            room_name, name = request["room"].strip(), request.get("name", "").strip()
            if not room_name:
                raise ValueError("room")
            room = admin.room_by_name(meta, room_name)
            job["room"] = room["id"] if room else None
            job["newRoom"] = None if room else room_name
            job["name"] = name
            job["title"] = "pair a new device into '" + room_name + "'"
        job["steps"] = [{"kind": "pair", "text": "Waiting for the device: press its pairing button now", "state": "todo"}]

    def plan_room(self, job, request):
        """Give a device another (or a new) room, or a room to a device that is paired but in no room."""
        meta, paired, rf = job["meta"], job["paired"], request["rf"]
        room_name = request["room"].strip()
        if not room_name:
            raise ValueError("room")
        entry = admin.device(meta, rf)
        if entry is None and rf not in paired:
            return "Unknown device " + rf
        if rf not in paired:
            return "Pair the device again first"
        kind = entry["type"] if entry else job["info"][rf]["type"]
        steps = []
        if entry is not None:
            old = entry["room"]
            if admin.room_by_name(meta, room_name) and admin.room_by_name(meta, room_name)["id"] == old:
                return "The device is already in that room"
            steps += admin.leave_steps(kind, rf, old, admin.partners_in_room(meta, paired, old, rf))
        room = admin.room_by_name(meta, room_name) or admin.add_room(meta, room_name, rf)
        admin.place_device(meta, kind, rf, entry["serial"] if entry else job["info"][rf]["serial"],
                           request.get("name") or (entry["name"] if entry else admin.DEVICE_TYPES.get(kind, "Device")), room["id"])
        steps.append(("Save the room list", None))
        steps += admin.join_steps(kind, rf, room["id"], admin.partners_in_room(meta, paired, room["id"], rf))
        job["steps"] = [self.radio_step(text, command) for text, command in steps]
        job["title"] = "move " + rf + " to '" + room_name + "'"

    def plan_fix_room(self, job, request):
        """A device whose own record has another room number than the room list: give it its room again,
        so that messages for the other room no longer reach it."""
        rf = request["rf"]
        entry = admin.device(job["meta"], rf)
        if entry is None or rf not in job["paired"]:
            return "Unknown or unpaired device " + rf
        if job["paired"][rf] == entry["room"]:
            return "The device already has the right room"
        job["steps"] = [self.radio_step("Give " + self.name(job, rf) + " room " + str(entry["room"]) + " (it had " + str(job["paired"][rf]) + ")",
                                        admin.set_group(rf, entry["room"]))]
        job["title"] = "fix the room of " + self.name(job, rf)

    def plan_remove(self, job, request):
        meta, paired, rf = job["meta"], job["paired"], request["rf"]
        entry = admin.device(meta, rf)
        if entry is None and rf not in paired:
            return "Unknown device " + rf
        steps = []
        if entry is not None and rf in paired:
            reachable = bool(request.get("reachable", True))
            steps += admin.leave_steps(entry["type"], rf, entry["room"],
                                       admin.partners_in_room(meta, paired, entry["room"], rf), reachable)
        if rf in paired:
            steps.append(("Remove " + rf + " from the Cube", "delete:" + rf))
        if entry is not None:
            admin.drop_device(meta, rf)
            steps.append(("Save the room list", None))
        job["steps"] = [self.radio_step(text, command) for text, command in steps]
        job["title"] = "remove " + (entry["name"] if entry else rf)

    def plan_rename(self, job, request):
        entry = admin.device(job["meta"], request["rf"])
        name = request["name"].strip()
        if entry is None or not name:
            return "Unknown device or empty name"
        entry["name"] = name
        job["steps"] = [self.radio_step("Save the room list", None)]
        job["title"] = "rename " + request["rf"] + " to '" + name + "'"

    def plan_rename_room(self, job, request):
        room = next((r for r in job["meta"]["rooms"] if r["id"] == int(request["room"])), None)
        name = request["name"].strip()
        if room is None or not name:
            return "Unknown room or empty name"
        if admin.room_by_name(job["meta"], name):
            return "A room with that name exists already"
        room["name"] = name
        job["steps"] = [self.radio_step("Save the room list", None)]
        job["title"] = "rename room to '" + name + "'"

    # --- settings ---------------------------------------------------------------------------------

    def room_of(self, job, request):
        room = next((r for r in job["meta"]["rooms"] if r["id"] == int(request["room"])), None)
        if room is None:
            raise ValueError("unknown room")
        return room

    def rooms_of(self, job, request):
        if request["room"] == "all":
            return list(job["meta"]["rooms"])
        return [self.room_of(job, request)]

    @staticmethod
    def thermostats(job, room, kinds=admin.THERMOSTATS):
        return [d for d in job["meta"]["devices"] if d["room"] == room["id"] and d["type"] in kinds
                and d["rf"] in job["paired"] and d["rf"] in job["settings"]]

    @staticmethod
    def targets(job, room, devices):
        """Where to send a room setting: once to the room (as the MAX! software does) when every device
        has this room in its own record, otherwise to each device. [(rf, room id, group)]"""
        if not devices:
            return []
        in_room = {d["rf"] for d in job["meta"]["devices"] if d["room"] == room["id"]}
        strangers = [rf for rf, record_room in job["paired"].items() if record_room == room["id"] and rf not in in_room]
        if not strangers and all(job["paired"][d["rf"]] == room["id"] for d in devices):
            members = [d["rf"] for d in devices]
            return [(room["group"] if room["group"] in members else members[0], room["id"], True)]
        return [(d["rf"], job["paired"][d["rf"]], False) for d in devices]

    @staticmethod
    def name(job, rf):
        entry = admin.device(job["meta"], rf)
        return "'" + entry["name"] + "'" if entry and entry["name"] else rf

    def expect(self, job, rf, **values):
        job["verify"].setdefault(rf, {}).update(values)

    def settings_steps(self, job, steps):
        if not steps:
            raise ValueError("nothing to change")
        job["steps"] = [self.radio_step(text, command) for text, command in steps]
        if job["verify"]:
            job["steps"].append({"kind": "verify", "text": "Check that the Cube stored it", "state": "todo"})

    def plan_temperatures(self, job, request):
        """Comfort, eco, max, min and open-window temperature and time of a room."""
        room = self.room_of(job, request)
        new = {key: request[key] for key in ("comfort", "eco", "max", "min", "windowTemperature", "windowMinutes")}
        steps = []
        for d in self.thermostats(job, room):
            old = job["settings"][d["rf"]]
            steps.append(("Temperatures of " + d["name"], admin.config_temperatures(
                d["rf"], new["comfort"], new["eco"], new["max"], new["min"], old.get("offset", 0),
                new["windowTemperature"], new["windowMinutes"])))
            stored = {k: float(v) for k, v in new.items() if k in old}
            self.expect(job, d["rf"], **stored)
        self.settings_steps(job, steps)
        job["title"] = "temperatures of '" + room["name"] + "'"

    def plan_offset(self, job, request):
        """Temperature offset of one thermostat: added to what it measures."""
        rf = request["rf"]
        entry, old = admin.device(job["meta"], rf), job["settings"].get(rf)
        if entry is None or old is None or rf not in job["paired"]:
            return "Unknown or unpaired thermostat " + rf
        offset = float(request["offset"])
        command = admin.config_temperatures(rf, old["comfort"], old["eco"], old["max"], old["min"], offset,
                                            old.get("windowTemperature", 12), old.get("windowMinutes", 15))
        self.expect(job, rf, offset=offset)
        self.settings_steps(job, [("Offset of " + entry["name"], command)])
        job["title"] = "offset of '" + entry["name"] + "' to " + ("%+.1f" % offset) + " °C"

    def plan_week(self, job, request):
        """Week program of a room. week: 7 days from Saturday, each [[temperature, until minute]]."""
        room = self.room_of(job, request)
        week = [admin.check_day(day) for day in request["week"]]
        if len(week) != 7:
            raise ValueError("a week has 7 days")
        devices = self.thermostats(job, room)
        changed = [day for day in range(7) if any(job["settings"][d["rf"]].get("week", [None] * 7)[day] != week[day] for d in devices)]
        steps = []
        for rf, room_id, group in self.targets(job, room, devices):
            for day in changed:
                for i, command in enumerate(admin.config_week_day(rf, room_id, day, week[day], group)):
                    steps.append((admin.DAYS[day] + (" (part 2)" if i else "") + (" for the room" if group else " for " + self.name(job, rf)), command))
        for d in devices:
            self.expect(job, d["rf"], week=week)
        self.settings_steps(job, steps)
        job["title"] = "week program of '" + room["name"] + "' (" + str(len(changed)) + " days)"

    def plan_valve(self, job, request):
        """Boost, descaling and valve limits of the radiator thermostats of a room, or of all rooms."""
        values = [request[k] for k in ("boostMinutes", "boostValve", "descaleDay", "descaleHour", "maxValve", "valveOffset")]
        rooms = self.rooms_of(job, request)
        steps = []
        for room in rooms:
            radiators = self.thermostats(job, room, admin.RADIATORS)
            for rf, room_id, group in self.targets(job, room, radiators):
                steps.append(("Valve settings " + ("for '" + room["name"] + "'" if group else "for " + self.name(job, rf)),
                              admin.config_valve(rf, room_id, *values, group=group)))
            for d in radiators:
                self.expect(job, d["rf"], boostMinutes=int(values[0]), boostValve=int(values[1]), descaleDay=int(values[2]),
                            descaleHour=int(values[3]), maxValve=int(values[4]), valveOffset=int(values[5]))
        self.settings_steps(job, steps)
        job["title"] = "valve settings of " + ("all rooms" if request["room"] == "all" else "'" + rooms[0]["name"] + "'")

    def plan_display(self, job, request):
        """Wall thermostat: show the measured temperature or the setpoint."""
        entry = admin.device(job["meta"], request["rf"])
        if entry is None or entry["type"] != 3 or entry["rf"] not in job["paired"]:
            return "Not a paired wall thermostat"
        actual = bool(request["actual"])
        self.settings_steps(job, [("Display of " + entry["name"], admin.set_display(entry["rf"], actual))])
        job["title"] = "'" + entry["name"] + "' shows the " + ("measured temperature" if actual else "setpoint")

    def plan_holiday(self, job, request):
        """Keep a temperature until a date and time in a room, or in all rooms; then the week program."""
        until = datetime.datetime.strptime(request["until"], "%Y-%m-%dT%H:%M")
        rooms = self.rooms_of(job, request)
        steps = []
        for room in rooms:
            for rf, room_id, group in self.targets(job, room, self.thermostats(job, room)):
                steps.append(("Holiday " + ("for '" + room["name"] + "'" if group else "for " + self.name(job, rf)),
                              admin.holiday(rf, room_id, request["temperature"], until, group)))
        self.settings_steps(job, steps)
        job["title"] = "holiday until " + until.strftime("%d-%m-%Y %H:%M") + " in " + ("all rooms" if request["room"] == "all" else "'" + rooms[0]["name"] + "'")

    def plan_holiday_end(self, job, request):
        rooms = self.rooms_of(job, request)
        steps = []
        for room in rooms:
            for rf, room_id, group in self.targets(job, room, self.thermostats(job, room)):
                steps.append(("Week program " + ("for '" + room["name"] + "'" if group else "for " + self.name(job, rf)), admin.auto_mode(rf, room_id, group)))
        self.settings_steps(job, steps)
        job["title"] = "end the holiday in " + ("all rooms" if request["room"] == "all" else "'" + rooms[0]["name"] + "'")

    @staticmethod
    def radio_step(text, command):
        if command is None:
            return {"kind": "meta", "text": text, "state": "todo"}
        if command.startswith("delete:"):
            return {"kind": "delete", "text": text, "command": admin.delete_devices([command[7:]]), "state": "todo"}
        return {"kind": "radio", "text": text, "command": command, "state": "todo"}

    def cancel(self):
        if self.job is not None:
            self.job["cancelled"] = True

    # --- running it ----------------------------------------------------------------------------

    def step(self, connection):
        """Do what is due now. connection: an open MaxCubePermanentConnection."""
        job = self.job
        if job is None:
            return
        now = self.clock()
        try:
            if job.get("cancelled") and not self.pairing:
                return self.finish("cancelled", "Stopped on request after " + str(job["i"]) + " of " + str(len(job["steps"])) + " steps")
            if job["i"] >= len(job["steps"]):
                return self.finish("done", None)
            if now < job["waitUntil"]:
                return
            current = job["steps"][job["i"]]
            current["state"] = "busy"
            getattr(self, "do_" + current["kind"])(job, current, connection, now)
        except (OSError, socket.timeout, ConnectionError, ValueError) as e:
            connection.close()
            self.finish("failed", "The Cube did not answer as expected: " + str(e))

    def advance(self, job, current):
        current["state"] = "done"
        job["i"] += 1
        if job["i"] >= len(job["steps"]):
            self.finish("done", None)

    def do_pair(self, job, current, connection, now):
        if job["pairingSince"] is None:
            connection.discard_input()
            connection.socket.sendall((admin.start_pairing(admin.PAIRING_SECONDS) + "\r\n").encode())
            job["pairingSince"] = now
            self.log("Status", "MAX! pairing: the Cube listens for " + str(admin.PAIRING_SECONDS) + " s, press the pairing button of the device")
            return
        for line in read_available(connection):
            if line.startswith("N:"):
                job["pairingSince"] = None
                found = admin.parse_new_device(line)
                if found is None:
                    connection.close()
                    return self.finish("failed", "No device paired within " + str(admin.PAIRING_SECONDS) + " s")
                return self.paired(job, current, connection, *found)
        if now - job["pairingSince"] > admin.PAIRING_SECONDS + PAIRING_GRACE_SECONDS:
            job["pairingSince"] = None
            connection.close()  # the Cube may still send its answer: start clean
            self.finish("failed", "No device paired within " + str(admin.PAIRING_SECONDS) + " s")

    def paired(self, job, current, connection, kind, rf, serial):
        meta = job["meta"]
        self.log("Status", "MAX! pairing: " + admin.DEVICE_TYPES.get(kind, "device") + " " + rf + " (" + serial + ") paired with the Cube")
        if job["expect"] and rf != job["expect"]:
            return self.finish("failed", "Another device paired: " + rf + " instead of " + job["expect"]
                               + ". It is paired with the Cube now, but in no room: give it a room on the page.")
        if job["room"] is None:
            job["room"] = admin.add_room(meta, job["newRoom"], rf)["id"]
        name = job["name"] or (admin.device(meta, rf) or {}).get("name") or (admin.DEVICE_TYPES.get(kind, "Device") + " " + rf)
        admin.place_device(meta, kind, rf, serial, name, job["room"])
        partners = admin.partners_in_room(meta, job["paired"], job["room"], rf)
        job["paired"][rf] = job["room"]
        current["text"] = "Paired " + rf
        job["steps"] += [self.radio_step("Save the room list", None)]
        job["steps"] += [self.radio_step(text, command) for text, command in admin.join_steps(kind, rf, job["room"], partners)]
        source = self.restore_source(job, kind, rf, name)
        if source is not None:
            job["restore"] = source
            job["steps"].append({"kind": "restore", "text": "Settings of '" + name + "' " + source["text"], "state": "todo"})
        self.advance(job, current)

    def restore_source(self, job, kind, rf, name):
        """Where the settings of a device just paired come from: its own record in the plugin's backups
        (a device the Cube forgot), else another thermostat of its room (as the MAX! software gives a
        new device the program of its room; the offset belongs to each device and is not copied)."""
        if kind not in admin.THERMOSTATS:
            return None
        saved = self.remembered.get(rf) if job.get("expect") else None
        if saved:
            settings = admin.device_settings([saved["record"]]).get(rf)
            if settings and settings["type"] == kind:
                return {"rf": rf, "kind": kind, "name": name, "settings": settings, "text": "from the backup of " + saved["saved"]}
        mates = [d for d in job["meta"]["devices"] if d["room"] == job["room"] and d["rf"] != rf
                 and d["rf"] in job["paired"] and d["rf"] in job["settings"]]
        if not mates:
            return None
        mate = sorted(mates, key=lambda d: (d["type"] in admin.RADIATORS) != (kind in admin.RADIATORS))[0]
        # A wall thermostat's record has no open-window time and no valve settings
        skip = {"offset", "type"} | ({"windowMinutes"} | set(VALVE_DEFAULTS) if kind == 3 else set())
        settings = {k: v for k, v in job["settings"][mate["rf"]].items() if k not in skip}
        settings["type"] = kind
        return {"rf": rf, "kind": kind, "name": name, "settings": settings, "text": "as '" + mate["name"] + "' in the same room"}

    def do_meta(self, job, current, connection, now):
        connection.discard_input()
        for message in admin.encode_metadata(job["meta"]):
            connection.socket.sendall((message + "\r\n").encode())
            connection.read_until("A:")
        self.advance(job, current)

    def do_delete(self, job, current, connection, now):
        connection.discard_input()
        connection.socket.sendall((current["command"] + "\r\n").encode())
        connection.read_until("A:")
        self.advance(job, current)

    def do_radio(self, job, current, connection, now):
        connection.discard_input()
        connection.socket.sendall((current["command"] + "\r\n").encode())
        duty, refused, slots = admin.parse_command_reply(connection.read_until("S:").splitlines()[-1])
        self.duty = duty
        if refused:
            current["state"] = "waiting"
            job["waitUntil"], job["waitReason"] = now + REFUSED_WAIT_SECONDS, "radio"
            self.log("Status", "MAX! change: the Cube refused '" + current["text"] + "' (radio time used " + str(duty)
                     + "%); trying again in " + str(REFUSED_WAIT_SECONDS // 60) + " min")
            return
        following = job["steps"][job["i"] + 1:]
        if duty >= DUTY_PAUSE_PERCENT and any(s["kind"] in ("radio", "pair", "restore") for s in following):
            # Pause only when more radio messages follow; checking the result uses no radio time
            job["waitUntil"], job["waitReason"] = now + DUTY_WAIT_SECONDS, "radio"
            self.log("Status", "MAX! change: radio time used " + str(duty) + "%, pausing " + str(DUTY_WAIT_SECONDS // 60) + " min")
        self.advance(job, current)

    def do_restore(self, job, current, connection, now):
        """Compare the device's new record in the Cube with the settings it should have, and send only
        what differs: temperatures and offset, valve settings, and the days of the week program."""
        source = job["restore"]
        rf, kind, room, want = source["rf"], source["kind"], job["room"], source["settings"]
        connection.close()  # a new connection makes the Cube send its records, with the new device
        connection.connect()
        have = admin.device_settings(connection.response.splitlines()).get(rf, {})
        steps, sent = [], {}

        def differs(keys):
            return {k: want[k] for k in keys if k in want and have.get(k) != want[k]}

        def add(text, build, values):
            try:
                commands = build()
            except ValueError as e:
                self.log("Error", "MAX! change: not put back for '" + source["name"] + "': " + text + " (" + str(e) + ")")
                return
            steps.extend((text + (" (part 2)" if i else ""), c) for i, c in enumerate(commands))
            sent.update(values)

        if differs(TEMPERATURE_DEFAULTS):
            v = {**TEMPERATURE_DEFAULTS, **{k: have[k] for k in TEMPERATURE_DEFAULTS if k in have},
                 **{k: want[k] for k in TEMPERATURE_DEFAULTS if k in want}}
            add("Temperatures of " + source["name"], lambda: [admin.config_temperatures(
                rf, v["comfort"], v["eco"], v["max"], v["min"], v["offset"], v["windowTemperature"], v["windowMinutes"])],
                {k: want[k] for k in TEMPERATURE_DEFAULTS if k in want})
        if kind in admin.RADIATORS and differs(VALVE_DEFAULTS):
            v = {**VALVE_DEFAULTS, **{k: have[k] for k in VALVE_DEFAULTS if k in have},
                 **{k: want[k] for k in VALVE_DEFAULTS if k in want}}
            add("Valve settings of " + source["name"], lambda: [admin.config_valve(rf, room, *(v[k] for k in VALVE_DEFAULTS))],
                {k: want[k] for k in VALVE_DEFAULTS if k in want})
        if want.get("week"):
            old = have.get("week") or [None] * 7
            days = [day for day in range(7) if old[day] != want["week"][day]]
            before = len(steps)
            for day in days:
                add(admin.DAYS[day] + " for " + source["name"], lambda day=day: admin.config_week_day(rf, room, day, want["week"][day]), {})
            if days and len(steps) - before >= len(days):
                sent["week"] = want["week"]

        current["text"] += ": " + (str(len(steps)) + " radio commands" if steps else "the Cube has them already")
        new = [self.radio_step(text, command) for text, command in steps]
        expected = {k: v for k, v in sent.items() if (k in have if have else not (kind == 3 and k == "windowMinutes"))}
        if new and expected:
            self.expect(job, rf, **expected)
            new.append({"kind": "verify", "text": "Check that the Cube stored it", "state": "todo"})
        job["steps"][job["i"] + 1:job["i"] + 1] = new
        self.advance(job, current)

    def do_verify(self, job, current, connection, now):
        # A new connection makes the Cube send its records again
        connection.close()
        connection.connect()
        stored = admin.device_settings(connection.response.splitlines())
        names = {d["rf"]: d["name"] for d in job["meta"]["devices"]}
        wrong = []
        for rf, values in job["verify"].items():
            have = stored.get(rf, {})
            keys = [k for k, v in values.items() if have.get(k) != v]
            if keys:
                wrong.append(names.get(rf, rf) + " (" + ", ".join(keys) + ")")
        if wrong and job.get("verifyTries", 0) < VERIFY_TRIES:
            job["verifyTries"] = job.get("verifyTries", 0) + 1
            current["state"] = "waiting"
            job["waitUntil"], job["waitReason"] = now + VERIFY_WAIT_SECONDS, "confirm"
            return
        if wrong:
            self.log("Error", "MAX! change: the Cube passed the change on, but its records still have the old value for: "
                     + "; ".join(wrong) + ". The devices may have it anyway; check on the device.")
        else:
            self.log("Status", "MAX! change: the Cube stored the new settings")
        self.advance(job, current)

    def finish(self, result, text):
        job, self.job = self.job, None
        job["result"] = result
        if text:
            job["log"].append(text)
        level = "Status" if result == "done" else "Error"
        self.messages.append((level, "MAX! change " + ("finished" if result == "done" else result) + ": " + job["title"] + ("" if not text else " - " + text)))
        self.last = job
        self.finished = True

    # --- for the page ---------------------------------------------------------------------------

    def describe_job(self, job):
        if job is None:
            return None
        return {"title": job["title"], "result": job["result"], "pairing": job.get("pairingSince") is not None,
                "pairingLeft": max(0, int(admin.PAIRING_SECONDS - (self.clock() - job["pairingSince"]))) if job.get("pairingSince") is not None else None,
                "waiting": max(0, int(job["waitUntil"] - self.clock())) if job["result"] is None else 0,
                "waitReason": job.get("waitReason", "radio"),
                "steps": [{"text": s["text"], "state": s["state"]} for s in job["steps"]], "log": job["log"][-20:]}


def read_available(connection):
    """Lines the Cube has sent, without waiting."""
    connection.socket.setblocking(False)
    try:
        while True:
            data = connection.socket.recv(4096)
            if not data:
                raise ConnectionError("connection closed by Cube")
            connection.buffer += data
    except BlockingIOError:
        pass
    finally:
        connection.socket.settimeout(connection.TIMEOUT)
    lines = []
    while b"\n" in connection.buffer:
        line, connection.buffer = connection.buffer.split(b"\n", 1)
        lines.append(line.decode("utf-8", "replace").strip())
    return lines


def overview(raw, devices, manager):
    """Rooms and devices for the page. devices: the plugin's parsed devices (status) by rf."""
    lines = raw.splitlines()
    meta = admin.decode_metadata(lines) if any(line.startswith("M:") for line in lines) else {"rooms": [], "devices": []}
    info = admin.paired_info(lines)
    paired = {rf: entry["room"] for rf, entry in info.items()}
    settings = admin.device_settings(lines)
    header = next((line for line in lines if line.startswith("H:")), "")
    fields = header[2:].split(",")
    duty = manager.duty if manager.duty is not None else (int(fields[5], 16) if len(fields) > 5 else None)

    def state(rf, kind, name, room):
        status = devices.get(rf)
        notes = []
        if rf not in paired:
            notes.append("not paired")
        elif room is not None and paired[rf] != room:
            notes.append("the Cube's record says room " + str(paired[rf]))
        if status is not None:
            if getattr(status, "awaiting", False):
                notes.append("waiting for its first report")
            elif rf in paired and not getattr(status, "reported", False):
                notes.append("sends no data")
            if getattr(status, "link_error", False):
                notes.append("no radio contact")
            if getattr(status, "battery", False):
                notes.append("low battery")
        values = {}
        if status is not None:
            for key in ("target_temperature", "actual_temperature", "valve_position"):
                value = getattr(status, key, None)
                if value is not None:
                    values[key] = value
        return {"rf": rf, "type": kind, "typeName": admin.DEVICE_TYPES.get(kind, str(kind)), "name": name,
                "room": room, "paired": rf in paired, "notes": notes, "values": values, "settings": settings.get(rf),
                "saved": None if rf in paired else (manager.remembered.get(rf) or {}).get("saved"),
                "wrongRoom": rf in paired and room is not None and paired[rf] != room}

    rooms = []
    for room in meta["rooms"]:
        devices_in_room = [state(d["rf"], d["type"], d["name"], room["id"]) for d in meta["devices"] if d["room"] == room["id"]]
        rooms.append({"id": room["id"], "name": room["name"], "devices": devices_in_room,
                      "settings": room_settings([settings[d["rf"]] for d in devices_in_room if d["paired"] and d["rf"] in settings])})
    known = {d["rf"] for d in meta["devices"]}
    loose = [state(rf, info[rf]["type"], "", None) for rf in sorted(paired) if rf not in known]
    for entry in loose:
        entry["serial"] = info[entry["rf"]]["serial"]
        entry["cubeRoom"] = info[entry["rf"]]["room"]
    radiators = [settings[d["rf"]] for d in meta["devices"] if d["rf"] in paired and d["rf"] in settings
                 and settings[d["rf"]]["type"] in admin.RADIATORS and d["room"] in {r["id"] for r in meta["rooms"]}]
    house = room_settings(radiators)
    if house:
        house["radiators"] = len(radiators)
    return {"rooms": rooms, "unassigned": loose, "house": house, "duty": duty, "dutyPause": DUTY_PAUSE_PERCENT,
            "days": admin.DAYS, "boostMinutes": admin.BOOST_MINUTES,
            "job": manager.describe_job(manager.job), "last": manager.describe_job(manager.last)}


def room_settings(entries):
    """The settings of a room, from its thermostats: the radiator thermostats' values first, and the
    names of settings in which the thermostats of the room differ."""
    if not entries:
        return None
    entries = sorted(entries, key=lambda e: e["type"] not in admin.RADIATORS)
    keys = ("comfort", "eco", "max", "min", "windowTemperature", "windowMinutes", "week", "boostMinutes",
            "boostValve", "descaleDay", "descaleHour", "maxValve", "valveOffset")
    result = {k: next((e[k] for e in entries if k in e), None) for k in keys}
    result["differs"] = [k for k in keys if len({repr(e[k]) for e in entries if k in e}) > 1]
    return result

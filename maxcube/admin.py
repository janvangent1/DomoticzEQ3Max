"""Managing the MAX! system through the Cube, without the MAX! software: pairing devices, rooms,
names, links between the devices of a room, removing devices, and the settings of the thermostats
(temperatures, offset, open window, week program, boost, descaling, valve limits, holiday).

Message formats from the reverse-engineered protocol (github.com/Bouni/max-cube-protocol, valid for
Cube firmware 1.1.3) and the Cube's own configuration. No Domoticz code here.

A room in the MAX! system is three things that must agree:
  - the room list (M:) in the Cube: rooms with an id, a name and a "group address" (the rf address
    of the first device of the room), and devices with their name and room id;
  - the group id stored in each device (s: command 0x22), so that room commands reach it;
  - links between every two devices of the room (s: command 0x20, in both directions), so that a
    wall thermostat and the radiator thermostats of its room talk to each other directly.
Every s: command goes over the radio and uses part of the Cube's 1% radio time (36 s an hour).
"""
import base64

DEVICE_TYPES = {0: "Cube", 1: "Radiator thermostat", 2: "Radiator thermostat+", 3: "Wall thermostat",
                4: "Window contact", 5: "Push button"}

SET_GROUP, REMOVE_GROUP, ADD_LINK, REMOVE_LINK = 0x22, 0x23, 0x20, 0x21
CONFIG_WEEK, CONFIG_TEMPERATURES, CONFIG_VALVE, SET_TEMPERATURE, SET_DISPLAY = 0x10, 0x11, 0x12, 0x40, 0x82
THERMOSTATS = (1, 2, 3)
RADIATORS = (1, 2)

# Day numbers of the MAX! system: Saturday is 0
DAYS = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
BOOST_MINUTES = [0, 5, 10, 15, 20, 25, 30, 60]
MAX_POINTS = 13     # switch points per day of a week program
END_OF_DAY = 24 * 60

# Seconds the Cube listens for a device to pair (n: command)
PAIRING_SECONDS = 60


# --- messages -----------------------------------------------------------------------------------

def s_command(command, rf, room, payload=b"", group=False):
    """s: message: unknown 00, flags (00 one device, 04 all devices of room `room`), command,
    from 000000, to rf, room, payload."""
    data = bytes([0, 4 if group else 0, command, 0, 0, 0]) + bytes.fromhex(rf) + bytes([room]) + payload
    return "s:" + base64.b64encode(data).decode("ascii")


def set_group(rf, room):
    # 0x22: "Not used" byte 00, then the room number
    return s_command(SET_GROUP, rf, 0, bytes([room]))


def remove_group(rf, room):
    return s_command(REMOVE_GROUP, rf, 0, bytes([room]))


def add_link(rf, partner_rf, partner_type):
    # 0x20: room byte 00 (as in the protocol documentation and FHEM), partner rf, partner type
    return s_command(ADD_LINK, rf, 0, bytes.fromhex(partner_rf) + bytes([partner_type]))


def remove_link(rf, partner_rf, partner_type):
    return s_command(REMOVE_LINK, rf, 0, bytes.fromhex(partner_rf) + bytes([partner_type]))


def start_pairing(seconds=PAIRING_SECONDS):
    return "n:%04x" % seconds


def delete_devices(rfs):
    # t:<count>,<force 1>,<base64 of the rf addresses>
    return "t:%02x,1,%s" % (len(rfs), base64.b64encode(b"".join(bytes.fromhex(rf) for rf in rfs)).decode("ascii"))


def parse_new_device(line):
    """N: answer -> (type, rf, serial), or None when it carries no device."""
    text = line.strip()[2:]
    if not text:
        return None
    data = base64.b64decode(text)
    if len(data) < 14:
        return None
    return data[0], data[1:4].hex().upper(), data[4:14].decode("ascii", "replace")


def parse_command_reply(line):
    """S:<duty cycle %, hex>,<0 processed / 1 discarded>,<free memory slots, hex> -> (duty, discarded, slots)."""
    fields = line.strip()[2:].split(",")
    if len(fields) != 3:
        raise ValueError("unexpected answer from the Cube: " + line.strip())
    return int(fields[0], 16), fields[1] == "1", int(fields[2], 16)


# --- the room list (M:) ---------------------------------------------------------------------------

def decode_metadata(lines):
    """M: lines -> {"head", "rooms": [{id, name, group}], "devices": [{type, rf, serial, name, room}], "tail"}."""
    chunks = sorted((line for line in lines if line.startswith("M:")), key=lambda line: int(line[2:4], 16))
    data = base64.b64decode("".join(line.split(",", 2)[2].strip() for line in chunks))
    meta = {"head": data[:2], "rooms": [], "devices": []}
    pos = 3
    for _ in range(data[2]):
        length = data[pos + 1]
        meta["rooms"].append({"id": data[pos], "name": data[pos + 2:pos + 2 + length].decode("latin-1"),
                              "group": data[pos + 2 + length:pos + 5 + length].hex().upper()})
        pos += 5 + length
    count = data[pos]
    pos += 1
    for _ in range(count):
        length = data[pos + 14]
        meta["devices"].append({"type": data[pos], "rf": data[pos + 1:pos + 4].hex().upper(),
                                "serial": data[pos + 4:pos + 14].decode("latin-1"),
                                "name": data[pos + 15:pos + 15 + length].decode("latin-1"),
                                "room": data[pos + 15 + length]})
        pos += 16 + length
    meta["tail"] = data[pos:]
    return meta


def encode_metadata(meta, chunk=1900):
    """Room list -> m: messages, each with at most `chunk` characters of base64."""
    data = bytearray(meta["head"])
    data.append(len(meta["rooms"]))
    for room in meta["rooms"]:
        name = room["name"].encode("latin-1")[:255]
        data += bytes([room["id"], len(name)]) + name + bytes.fromhex(room["group"])
    data.append(len(meta["devices"]))
    for device in meta["devices"]:
        name = device["name"].encode("latin-1")[:255]
        serial = device["serial"].encode("latin-1")[:10].ljust(10, b" ")
        data += bytes([device["type"]]) + bytes.fromhex(device["rf"]) + serial + bytes([len(name)]) + name + bytes([device["room"]])
    data += meta["tail"]
    text = base64.b64encode(bytes(data)).decode("ascii")
    return ["m:%02x,%s" % (i, text[pos:pos + chunk]) for i, pos in enumerate(range(0, len(text), chunk))]


def paired_info(lines):
    """C: lines -> {rf: {"room", "type", "serial"}} for the devices paired with the Cube."""
    info = {}
    for line in lines:
        if line.startswith("C:"):
            data = base64.b64decode(line.split(",", 1)[1].strip())
            if len(data) > 17 and data[4] != 0:  # type 0 is the Cube itself
                info[data[1:4].hex().upper()] = {"room": data[5], "type": data[4],
                                                 "serial": data[8:18].decode("latin-1")}
    return info


def paired_rooms(lines):
    """C: lines -> {rf: room id the Cube has for the device} for the devices paired with the Cube."""
    return {rf: entry["room"] for rf, entry in paired_info(lines).items()}


# --- changes to the room list -------------------------------------------------------------------

def room_by_name(meta, name):
    return next((room for room in meta["rooms"] if room["name"].strip().lower() == name.strip().lower()), None)


def device(meta, rf):
    return next((d for d in meta["devices"] if d["rf"] == rf), None)


def add_room(meta, name, group):
    room = {"id": max([r["id"] for r in meta["rooms"]] + [0]) + 1, "name": name.strip(), "group": group}
    meta["rooms"].append(room)
    return room


def place_device(meta, kind, rf, serial, name, room_id):
    """Put a device in the room list (or move/rename it there). Gives an empty room its group address."""
    entry = device(meta, rf)
    old_room = entry["room"] if entry else None
    if entry is None:
        entry = {"type": kind, "rf": rf, "serial": serial, "name": name, "room": room_id}
        meta["devices"].append(entry)
    entry.update(room=room_id, name=name or entry["name"])
    if serial:
        entry["serial"] = serial
    fix_groups(meta)
    return old_room


def drop_device(meta, rf):
    meta["devices"] = [d for d in meta["devices"] if d["rf"] != rf]
    fix_groups(meta)


def fix_groups(meta):
    # A room's group address is one of its devices; keep it valid when devices come and go
    for room in meta["rooms"]:
        members = [d["rf"] for d in meta["devices"] if d["room"] == room["id"]]
        if members and room["group"] not in members:
            room["group"] = members[0]
        if not members:
            room["group"] = "000000"


# --- radio steps ------------------------------------------------------------------------------

def join_steps(kind, rf, room_id, partners):
    """Radio commands to give a device its room: group id, then links both ways with every other
    device of the room. partners: [(rf, type)]. Each step: (text for the page, command)."""
    steps = [("Set room of " + rf, set_group(rf, room_id))]
    for partner_rf, partner_type in partners:
        steps.append(("Link " + rf + " with " + partner_rf, add_link(rf, partner_rf, partner_type)))
        steps.append(("Link " + partner_rf + " with " + rf, add_link(partner_rf, rf, kind)))
    return steps


def leave_steps(kind, rf, room_id, partners, device_reachable=True):
    """Radio commands to take a device out of its room: links removed both ways, group removed."""
    steps = []
    for partner_rf, partner_type in partners:
        if device_reachable:
            steps.append(("Unlink " + rf + " from " + partner_rf, remove_link(rf, partner_rf, partner_type)))
        steps.append(("Unlink " + partner_rf + " from " + rf, remove_link(partner_rf, rf, kind)))
    if device_reachable:
        steps.append(("Remove room of " + rf, remove_group(rf, room_id)))
    return steps


def partners_in_room(meta, paired, room_id, rf):
    """The other devices of a room that are paired with the Cube: [(rf, type)]."""
    return [(d["rf"], d["type"]) for d in meta["devices"]
            if d["room"] == room_id and d["rf"] != rf and d["rf"] in paired]


# --- settings of the thermostats ---------------------------------------------------------------------
#
# The Cube keeps the settings of every thermostat in its C: record, and updates that record from the
# configuration commands it passes on. Record layout (radiator thermostat; Bouni's C-Message.md,
# checked against a real Cube):
#   18 comfort, 19 eco, 20 max, 21 min (temperature x2), 22 offset ((offset + 3.5) x2),
#   23 open-window temperature x2, 24 open-window minutes / 5, 25 boost (minutes/5 in bits 7-5,
#   7 = 60 min; valve %/5 in bits 4-0), 26 descaling (day in bits 7-5, hour in bits 4-0),
#   27 max valve and 28 valve offset (% x 255 / 100), 29 week program (7 days x 13 x 2 bytes).
# Wall thermostat: 18-21 as above, 22 week program, then 204 offset, 205 open-window
# temperature, 206 boost (found on a real Cube; the documentation lists only 18-21).

def temperature(value, low=4.5, high=30.5):
    value = float(value)
    if not low <= value <= high or value * 2 != int(value * 2):
        raise ValueError("temperature %s (allowed %s to %s in steps of 0.5)" % (value, low, high))
    return value


def _week(data):
    days = []
    for day in range(7):
        points = []
        for i in range(MAX_POINTS):
            word = int.from_bytes(data[day * 26 + i * 2:day * 26 + i * 2 + 2], "big")
            points.append([(word >> 9) / 2, (word & 0x1FF) * 5])
            if points[-1][1] >= END_OF_DAY:
                break
        days.append(points)
    return days


def device_settings(lines):
    """C: lines -> {rf: settings} for the thermostats. Week: 7 days from Saturday, each a list of
    [temperature, until minute of the day]; the last point of a day lasts until 1440 (24:00)."""
    result = {}
    for line in lines:
        if not line.startswith("C:"):
            continue
        data = base64.b64decode(line.split(",", 1)[1].strip())
        if len(data) < 22 or data[4] not in THERMOSTATS:
            continue
        rf, kind = data[1:4].hex().upper(), data[4]
        entry = {"type": kind, "comfort": data[18] / 2, "eco": data[19] / 2, "max": data[20] / 2, "min": data[21] / 2}
        if kind in RADIATORS and len(data) >= 29 + 182:
            entry.update(offset=data[22] / 2 - 3.5, windowTemperature=data[23] / 2, windowMinutes=data[24] * 5,
                         boostMinutes=BOOST_MINUTES[data[25] >> 5], boostValve=(data[25] & 0x1F) * 5,
                         descaleDay=data[26] >> 5, descaleHour=data[26] & 0x1F,
                         maxValve=round(data[27] * 100 / 255), valveOffset=round(data[28] * 100 / 255),
                         week=_week(data[29:29 + 182]))
        elif kind == 3 and len(data) >= 22 + 182:
            entry["week"] = _week(data[22:22 + 182])
            if len(data) >= 207:
                entry.update(offset=data[204] / 2 - 3.5, windowTemperature=data[205] / 2,
                             boostMinutes=BOOST_MINUTES[data[206] >> 5], boostValve=(data[206] & 0x1F) * 5)
        result[rf] = entry
    return result


def config_temperatures(rf, comfort, eco, maximum, minimum, offset, window_temperature, window_minutes):
    """0x11 to one device: comfort, eco, max, min, offset, open-window temperature and minutes.
    The offset belongs to the device, so this goes to each device on its own."""
    offset = float(offset)
    if not -3.5 <= offset <= 3.5 or offset * 2 != int(offset * 2):
        raise ValueError("offset %s (allowed -3.5 to 3.5 in steps of 0.5)" % offset)
    window_minutes = int(window_minutes)
    if not 0 <= window_minutes <= 60 or window_minutes % 5:
        raise ValueError("open-window time %s (allowed 0 to 60 minutes in steps of 5)" % window_minutes)
    values = [temperature(comfort), temperature(eco), temperature(maximum), temperature(minimum)]
    if values[3] > values[2]:
        raise ValueError("minimum temperature above the maximum")
    payload = bytes([int(v * 2) for v in values] + [int((offset + 3.5) * 2), int(temperature(window_temperature) * 2), window_minutes // 5])
    return s_command(CONFIG_TEMPERATURES, rf, 0, payload)


def config_valve(rf, room, boost_minutes, boost_valve, descale_day, descale_hour, max_valve, valve_offset, group=False):
    """0x12: boost time and valve opening, descaling day and hour, max valve and valve offset (%)."""
    boost_minutes, boost_valve = int(boost_minutes), int(boost_valve)
    if boost_minutes not in BOOST_MINUTES:
        raise ValueError("boost time %s (allowed %s minutes)" % (boost_minutes, BOOST_MINUTES))
    if not 0 <= boost_valve <= 100 or boost_valve % 5:
        raise ValueError("boost valve opening %s (allowed 0 to 100%% in steps of 5)" % boost_valve)
    descale_day, descale_hour, max_valve, valve_offset = int(descale_day), int(descale_hour), int(max_valve), int(valve_offset)
    if not 0 <= descale_day <= 6 or not 0 <= descale_hour <= 23:
        raise ValueError("descaling time")
    if not 0 <= max_valve <= 100 or not 0 <= valve_offset <= 100:
        raise ValueError("valve limits (0 to 100%)")
    payload = bytes([BOOST_MINUTES.index(boost_minutes) << 5 | boost_valve // 5, descale_day << 5 | descale_hour,
                     round(max_valve * 255 / 100), round(valve_offset * 255 / 100)])
    return s_command(CONFIG_VALVE, rf, room, payload, group)


def check_day(points):
    """[[temperature, until minute]] -> the same, checked: 1 to 13 points, times rising in steps of 5
    minutes, the last one until 24:00."""
    if not 1 <= len(points) <= MAX_POINTS:
        raise ValueError("a day has 1 to %d switch points" % MAX_POINTS)
    checked, last = [], 0
    for value, until in points:
        until = int(until)
        if until % 5 or until <= last or until > END_OF_DAY:
            raise ValueError("times of a day must rise in steps of 5 minutes, up to 24:00")
        checked.append([temperature(value), until])
        last = until
    if last != END_OF_DAY:
        raise ValueError("the last switch point of a day must last until 24:00")
    return checked


def config_week_day(rf, room, day, points, group=False):
    """0x10: the program of one day (0 = Saturday). One message carries 7 switch points; a day with
    more needs a second message, marked with 0x10 in the day byte (as FHEM sends it). Unused points
    repeat the last one, as the MAX! software does (seen in the Cube's records)."""
    words = [int(value * 2) << 9 | until // 5 for value, until in check_day(points)]
    words += [words[-1]] * (MAX_POINTS - len(words))
    data = b"".join(w.to_bytes(2, "big") for w in words)
    messages = [s_command(CONFIG_WEEK, rf, room, bytes([day]) + data[:14], group)]
    if len(points) > 7:
        messages.append(s_command(CONFIG_WEEK, rf, room, bytes([0x10 | day]) + data[14:], group))
    return messages


def set_display(rf, actual):
    """0x82, wall thermostats: show the measured temperature (True) or the setpoint (False)."""
    return s_command(SET_DISPLAY, rf, 0, bytes([4 if actual else 0]))


def holiday(rf, room, value, until, group=False):
    """0x40 in holiday mode: keep `value` °C until `until` (datetime; whole or half hours), then
    follow the week program again."""
    if until.minute not in (0, 30) or until.second:
        raise ValueError("the end of a holiday is on a whole or half hour")
    year = until.year - 2000
    if not 0 <= year <= 63:
        raise ValueError("year")
    date = (until.month & 0x0E) << 4 | until.day, (until.month & 1) << 7 | year
    payload = bytes([0x80 | int(temperature(value) * 2), date[0], date[1], until.hour * 2 + until.minute // 30])
    return s_command(SET_TEMPERATURE, rf, room, payload, group)


def auto_mode(rf, room, group=False):
    """0x40, mode auto without temperature: follow the week program (ends a holiday)."""
    return s_command(SET_TEMPERATURE, rf, room, bytes([0]), group)

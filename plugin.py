"""
<plugin key="eq3max" name="eQ-3 MAX!" author="janvangent1" version="0.11.0" wikilink="https://github.com/janvangent1/DomoticzEQ3Max" externallink="https://github.com/janvangent1/DomoticzEQ3Max">
    <description>
        <h2>eQ-3 MAX!</h2>
        Reads and controls MAX! thermostats through the MAX! Cube.<br/>
        Leave the Cube address empty to let the plugin find the Cube on the network (UDP port 23272).<br/>
        Pairing, rooms, names, week programs and other settings: with the MAX! software, or with this plugin's
        own web page (port 8091, also in the menu Custom &gt; MAX). See the README for details.<br/>
        <b>Web page:</b> <a href="#" onclick="var w = window.open('about:blank'); fetch('templates/MAX.json', {cache: 'no-store'}).then(function (r) { return r.json(); }).then(function (d) { w.location = d.url; }).catch(function () { w.close(); alert('The web page is not running: set Pairing, rooms and names with to the web page'); }); return false;">open the MAX! rooms and devices page</a>
        (http://&lt;local address of Domoticz&gt;:8091/, only on your own network)
    </description>
    <params>
        <param field="Address" label="Cube address (empty: find it)" width="110px" required="false" default=""/>
        <param field="Port" label="Cube port" width="50px" required="true" default="62910"/>
        <param field="Connection" label="Connection to Cube" width="400px" required="true">
            <options>
                <option label="Connect for every update" value="Periodic" default="true"/>
                <option label="Stay connected (MAX! software cannot connect)" value="Permanent"/>
                <option label="Off, to use the MAX! software (no heating control)" value="Off"/>
            </options>
        </param>
        <param field="Mode1" label="Valve positions" width="230px" required="true">
            <options>
                <option label="Do not create/delete if present" value="False"/>
                <option label="Create devices" value="True" default="true"/>
            </options>
        </param>
        <param field="Mode2" label="Thermostat modes" width="230px" required="true">
            <options>
                <option label="Do not create/delete if present" value="False" default="true"/>
                <option label="Create devices" value="True"/>
            </options>
        </param>
        <param field="Mode3" label="Heat demand switch" width="230px" required="true">
            <options>
                <option label="Do not create/delete if present" value="False" default="true"/>
                <option label="Create" value="True"/>
            </options>
        </param>
        <param field="Mode4" label="Min valve pos for heat demand" width="30px" required="true" default="25"/>
        <param field="Mode5" label="Update every" width="155px" required="true">
            <options>
                <option label="1 minute" value=60/>
                <option label="2 minutes" value=120/>
                <option label="5 minutes (default)" value=300 default="true"/>
                <option label="10 minutes" value=600/>
                <option label="30 minutes" value=1800/>
            </options>
        </param>
        <param field="Mode6" label="Debug mode" width="75px" required="true">
            <options>
                <option label="Off" value="False" default="true"/>
                <option label="On" value="True"/>
            </options>
        </param>
        <param field="Management" label="Pairing, rooms and names with" width="400px" required="true">
            <options>
                <option label="The MAX! software (set the connection to Off while using it)" value="Software" default="true"/>
                <option label="This plugin's web page (port 8091, in Domoticz under Custom)" value="Web"/>
            </options>
        </param>
    </params>
</plugin>
"""


import glob
import json
import os
import socket
import time
import urllib.parse

import Domoticz
from maxcube.cube import MaxCube
from maxcube.connection import MaxCubeConnection, MaxCubePermanentConnection, traffic
from maxcube import admin
from maxcube.manager import Manager, overview
from maxcube.webpage import PAGE, MENU_PAGE

# Port of the web page for pairing and rooms (setting "Pairing, rooms and names with": web page)
WEB_PORT = 8091
MENU_PAGE_NAME = "MAX.html"   # in Domoticz's www/templates: shown in the menu "Custom"
# Next to it: the page's address on the local network, for the links on the hardware page and in the menu.
# Domoticz may be opened under another name (a domain on the internet), where port 8091 must never answer.
LINK_FILE_NAME = "MAX.json"
# After a change, read the Cube's records again this many seconds later (devices confirm late)
REREAD_AFTER_CHANGE = (60, 180)

# Switch heat demand off when the Cube has given no data for this long
CUBE_LOST_MINUTES = 30
# Repeat the warning that the connection is switched off in the settings
OFF_REPEAT_SECONDS = 3600
# A device problem must be seen in this many reads in a row before the alarm, then repeat it daily
PROBLEM_READS = 2
PROBLEM_REPEAT_SECONDS = 24 * 3600
# Retry a setpoint or mode that the Cube did not confirm: every 2 minutes, for an hour
COMMAND_RETRY_SECONDS = 120
COMMAND_MAX_ATTEMPTS = 30

# Number of versions of the Cube configuration to keep in the folder "backups"
BACKUPS_TO_KEEP = 20
# The last record (C:) of every device ever paired, so that a device the Cube forgets gets its own
# settings back when it is paired again; it outlives the rotation of the backups
REMEMBERED_FILE = "devices.json"

# The Cube's answer normally changes at least every 70 minutes (the longest quiet spell seen, at
# night, in December 2026). Exactly the same answer for this long means its radio has stopped
# receiving: heat demand goes off, the plugin opens a new connection and then restarts the Cube.
FROZEN_SECONDS = 2 * 3600
# After the new connection, wait this long for new data before restarting the Cube
RECONNECT_WAIT_SECONDS = 10 * 60
# After a restart, wait this long for new data before asking for a restart by hand
RESTART_WAIT_SECONDS = 15 * 60
# Restart the Cube at most this often: a restart can make the Cube forget pairings
RESTART_REPEAT_SECONDS = 6 * 3600
# A device the Cube has not heard from since it started gets this long before its alarm
AWAITING_SECONDS = 15 * 60
# The Cube's UDP port for discovery and restart (the MAX! software uses it too)
CUBE_UDP_PORT = 23272
SCAN_REPEAT_SECONDS = 300      # search the network for the Cube at most every 5 min
SCAN_AFTER_FAILURES = 2        # search when the Cube's address stops answering

MODES = {0: (0, "Auto"), 10: (1, "Manual"), 20: (2, "Vacation"), 30: (3, "Boost")}


def restartCube(address, serial, timeout=3):
    """Ask the Cube to restart over UDP: "eQ3Max*", a zero byte, its serial number and "R".
    Returns True when the Cube confirmed. This is not a factory reset: settings stay."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("", CUBE_UDP_PORT))  # the Cube answers to this port
        except OSError:
            pass  # in use: send anyway, only the confirmation is lost
        s.settimeout(timeout)
        s.sendto(b"eQ3Max*\x00" + serial.encode("ascii") + b"R", (address, CUBE_UDP_PORT))
        traffic.add(">", "UDP to " + address + ": restart the Cube " + serial)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            data, sender = s.recvfrom(1024)
            if sender[0] == address and data[:8] == b"eQ3MaxAp" and data[18:20] == b">R":
                traffic.add("<", "UDP from " + address + ": restart confirmed")
                return True
    except (OSError, socket.timeout):
        pass
    finally:
        s.close()
    return False


def findCubes(serial=None, timeout=2):
    """Find MAX! Cubes on the local network: a UDP broadcast "eQ3Max*", a zero byte, a serial number
    ("**********" for any Cube) and "I". Every Cube answers with its serial number, from its own address.
    Returns a list of (address, serial)."""
    found = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            s.bind(("", CUBE_UDP_PORT))  # the Cube answers to this port
        except OSError:
            pass
        s.settimeout(0.25)
        wanted = (serial or "**********").encode("ascii")
        s.sendto(b"eQ3Max*\x00" + wanted + b"I", ("255.255.255.255", CUBE_UDP_PORT))
        traffic.add(">", "UDP broadcast: which MAX! Cube" + (" " + serial if serial else "s") + " are there?")
        for _ in range(int(timeout / 0.25)):  # short waits, so that other answers come in too
            try:
                data, sender = s.recvfrom(1024)
            except socket.timeout:
                continue
            if data[:8] == b"eQ3MaxAp" and data[18:20] == b">I":
                cube = (sender[0], data[8:18].decode("ascii", "replace"))
                if (serial is None or cube[1] == serial) and cube not in found:
                    found.append(cube)
                    traffic.add("<", "UDP from " + cube[0] + ": MAX! Cube " + cube[1])
    except OSError:
        pass
    finally:
        s.close()
    return found


class BasePlugin:
    enabled = False
    def __init__(self):
        self.devicesReady = False   # device setup needs one successful read of the Cube
        self.RoomHasThermostat = []
        self.connectionMode = "Periodic"
        self.connection = None      # only used for a permanent connection
        self.offWarned = None
        self.lastGoodRead = time.monotonic()
        self.cubeFailures = 0
        self.problems = {}          # rf address -> problem being followed
        self.savedConfig = None     # configuration in the newest backup
        self.backupError = None
        self.rememberedLoaded = False
        self.pending = {}           # unit -> command not yet confirmed by the Cube
        self.lastStatus = None      # the Cube's last status line (L:)
        self.statusChangedAt = None # when that line last changed
        self.frozenStage = None     # None, "reconnected", "restarted" or "gave up"
        self.stageAt = None
        self.lastRestart = None
        self.restartSeen = False    # the first answer after a restart has been read
        self.devicesBeforeRestart = None
        self.cubeSerial = None
        self.manager = Manager(clock=lambda: time.monotonic())
        self.web = None             # Domoticz listener for the web page
        self.webClients = {}        # open connections of browsers: Domoticz drops a connection nobody refers to
        self.rereadAt = []          # when to read the Cube's records again after a change
        self.lastError = None       # why the last read failed
        self.lastCube = None        # the last successful read, for the web page
        self.address = None         # the Cube's address: from the settings, or found on the network
        self.configured = None      # the address in the settings, None when empty
        self.lastScan = None


    def readCube(self):
        address, port = self.cubeAddress(), int(Parameters["Port"])
        if self.connectionMode == "Permanent" or self.manager.active:  # a change needs one open connection
            if self.connection is None:
                self.connection = MaxCubePermanentConnection(address, port)
            timesOpened = self.connection.times_opened
            cube = MaxCube(self.connection)
            if self.connection.times_opened != timesOpened:
                Domoticz.Log("Permanent connection to Cube opened")
        else:
            cube = MaxCube(MaxCubeConnection(address, port))
        if not cube.has_status():
            self.closeConnection()  # a new connection also reads the configuration again
            raise Exception("Cube answered without any thermostat data, it may have lost its settings (see Restore in the README of this plugin)")
        return cube


    def cubeAddress(self):
        if self.address is None:
            self.findCube()
        if self.address is None:
            raise Exception("no Cube found on the network. Set its address in the hardware settings, or allow UDP port "
                            + str(CUBE_UDP_PORT) + " from the local network in the firewall")
        return self.address


    def findCube(self):
        # Look for the Cube on the network: when no address is set, or when the set address stops answering
        now = time.monotonic()
        if self.lastScan is not None and now - self.lastScan < SCAN_REPEAT_SECONDS:
            return
        self.lastScan = now
        cubes = findCubes(self.cubeSerial)
        if not cubes:
            if self.address is None:
                Domoticz.Error("Searched the network for a MAX! Cube, but none answered. Trying again in " + str(SCAN_REPEAT_SECONDS // 60) + " min")
            return
        if len(cubes) > 1:
            Domoticz.Error("Found " + str(len(cubes)) + " MAX! Cubes: " + ", ".join(a + " (" + n + ")" for a, n in cubes)
                           + ". Using " + cubes[0][0] + "; set the address in the hardware settings to choose")
        address, serial = cubes[0]
        if address == self.address:
            return
        old, self.address = self.address, address
        self.writeLink()
        self.closeConnection()
        self.connection = None
        if old is None:
            Domoticz.Status("Found the MAX! Cube " + serial + " at " + address + ". A fixed address in your router avoids the search")
        else:
            Domoticz.Status("The MAX! Cube " + serial + " has a new address: " + address + " (was " + old + "). Found it again; "
                            + ("change the address in the hardware settings or leave it empty" if self.configured else "a fixed address in your router avoids the search"))


    def closeConnection(self):
        if self.connection is not None:
            self.connection.close()


    def connectionOff(self):
        # Connection is switched off in the settings, so that the MAX! software can be used
        now = time.monotonic()
        minutes = int((now - self.lastGoodRead) / 60)
        if minutes < CUBE_LOST_MINUTES: return
        if 255 in Devices and Devices[255].sValue == "On":
            Devices[255].Update(nValue=0, sValue="Off")
            Domoticz.Error("ALARM: heat demand switched off, because the connection to the Cube has been off for " + str(minutes) + " min")
        if self.offWarned is None or now - self.offWarned >= OFF_REPEAT_SECONDS:
            self.offWarned = now
            Domoticz.Error("ALARM: the connection to the Cube is switched off in the plugin settings, so there is no heating control")


    def cubeFailed(self, e):
        self.cubeFailures += 1
        self.lastError = str(e) or type(e).__name__
        if self.cubeFailures >= SCAN_AFTER_FAILURES and self.address is not None:
            self.findCube()  # it may have a new address
        minutes = int((time.monotonic() - self.lastGoodRead) / 60)
        limit = max(CUBE_LOST_MINUTES, 2 * int(Parameters["Mode5"]) // 60)
        Domoticz.Error("ALARM: no data from Cube " + str(self.address or "(not found)") + ":" + Parameters["Port"] + " for " + str(minutes) + " min: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
        if 255 in Devices and Devices[255].sValue == "On":
            if minutes >= limit:
                Devices[255].Update(nValue=0, sValue="Off")
                Domoticz.Error("ALARM: heat demand switched off, because the Cube gave no data for " + str(minutes) + " min")
            else:
                Domoticz.Error("Heat demand stays on for now, it is switched off after " + str(limit) + " min without data")


    def cubeWorks(self):
        if self.cubeFailures > 0:
            minutes = int((time.monotonic() - self.lastGoodRead) / 60)
            Domoticz.Status("Recovered: Cube gives data again after " + str(minutes) + " min")
        self.cubeFailures = 0
        self.lastGoodRead = time.monotonic()


    def checkFrozen(self, cube):
        """Notice a Cube that keeps passing on exactly the same data: its radio has stopped receiving
        (seen on 22 Dec 2026). Heat demand goes off; the plugin opens a new connection and, if that
        does not help, restarts the Cube. The data counts as unfrozen when the status line changes."""
        now = time.monotonic()
        lines = cube.raw.splitlines()
        status = next((line.strip() for line in lines if line.startswith("L:")), None)
        header = next((line for line in lines if line.startswith("H:")), None)
        if header:
            self.cubeSerial = header[2:].split(",")[0].strip()

        if status != self.lastStatus or self.statusChangedAt is None:
            self.lastStatus, self.statusChangedAt = status, now
            if self.frozenStage == "restarted" and not self.restartSeen:
                # First answer after the restart: every device starts without status, so this is not
                # proof the radio works yet. Check that the Cube still knows all its devices.
                self.restartSeen = True
                self.reportLostDevices(cube)
                return
            if self.frozenStage is not None:
                Domoticz.Status("Recovered: the Cube passes on new data again"
                                + (" after its restart" if self.frozenStage in ("restarted", "gave up") else " over a new connection"))
                self.frozenStage = None
            return

        if self.frozenStage is None:
            if now - self.statusChangedAt < FROZEN_SECONDS: return
            minutes = int((now - self.statusChangedAt) / 60)
            Domoticz.Error("ALARM: the Cube has passed on exactly the same data for " + str(minutes) + " min, so it no longer"
                           " hears the thermostats. Heat demand is switched off until it gives new data.")
            if self.connectionMode == "Permanent":
                Domoticz.Error("Opening a new connection to the Cube; if that does not help within "
                               + str(RECONNECT_WAIT_SECONDS // 60) + " min, the Cube is restarted")
                self.closeConnection()  # sends q:, so the Cube frees the connection; the next read opens a new one
                self.frozenStage, self.stageAt = "reconnected", now
            else:
                self.restartStep(cube, now)  # every read already uses a new connection
        elif self.frozenStage == "reconnected" and now - self.stageAt >= RECONNECT_WAIT_SECONDS:
            self.restartStep(cube, now)
        elif self.frozenStage == "restarted" and now - self.stageAt >= RESTART_WAIT_SECONDS:
            Domoticz.Error("ALARM: the Cube still gives the same data " + str(RESTART_WAIT_SECONDS // 60) + " min after its restart."
                           " Unplug its power for 10 seconds. Heat demand stays off.")
            self.frozenStage, self.stageAt = "gave up", now
        elif self.frozenStage == "gave up" and self.lastRestart is not None and now - self.lastRestart >= RESTART_REPEAT_SECONDS:
            self.restartStep(cube, now)


    def restartStep(self, cube, now):
        if self.lastRestart is not None and now - self.lastRestart < RESTART_REPEAT_SECONDS:
            Domoticz.Error("ALARM: the Cube was already restarted " + str(int((now - self.lastRestart) / 60)) + " min ago, so it is not"
                           " restarted again yet. Unplug its power for 10 seconds. Heat demand stays off.")
            self.frozenStage, self.stageAt = "gave up", now
            return
        if not self.cubeSerial:
            Domoticz.Error("ALARM: the Cube cannot be restarted: its serial number is unknown. Unplug its power for 10 seconds.")
            self.frozenStage, self.stageAt = "gave up", now
            return
        self.devicesBeforeRestart = self.linkedDevices(cube)
        self.closeConnection()
        confirmed = restartCube(self.address, self.cubeSerial)
        Domoticz.Error("Restarting the Cube, because it still gives the same data"
                       + (" (it confirmed)" if confirmed else " (no confirmation received on UDP port " + str(CUBE_UDP_PORT) + ")"))
        self.lastRestart, self.restartSeen = now, False
        self.frozenStage, self.stageAt = "restarted", now


    @staticmethod
    def linkedDevices(cube):
        # rf addresses with a configuration record (C:) in the Cube, i.e. devices paired with it
        return {line[2:8].upper() for line in cube.raw.splitlines() if line.startswith("C:")}


    def reportLostDevices(self, cube):
        before, self.devicesBeforeRestart = self.devicesBeforeRestart, None
        if not before: return
        after = self.linkedDevices(cube)
        lost = sorted(before - after)
        if not lost:
            Domoticz.Status("The Cube restarted and still has all " + str(len(after)) + " pairings")
            return
        for rf in lost:
            device = cube.device_by_rf(rf)
            room = cube.room_by_id(device.room_id) if device else None
            label = ("'" + str(device.name).strip() + "' in room '" + str(room.name if room else "Unknown") + "' (" + rf + ")") if device else rf
            Domoticz.Error("ALARM: after the restart the Cube has forgotten the pairing of " + label
                           + ". " + self.repairHint())


    def repairHint(self):
        if self.web is not None:
            return ("Restore it on the plugin's web page: click Restore, then put the device in pairing mode (radiator thermostat: hold Boost for 3 seconds);"
                    " its room, links and settings come back.")
        return "Pair it again with the MAX! software, or switch the plugin to its web page, which can restore it."


    def backupConfig(self, cube):
        # Save the Cube configuration when it differs from the newest backup. Never let this stop the heating.
        try:
            def configOf(text):
                return [line.strip() for line in text.splitlines() if line[:2] in ("M:", "C:")]
            folder = os.path.join(Parameters["HomeFolder"], "backups")
            config = configOf(cube.raw)
            if not self.rememberedLoaded:
                self.rememberedLoaded = True
                self.loadRemembered(folder)
            if self.savedConfig is None:
                files = sorted(glob.glob(os.path.join(folder, "cube_*.txt")))
                if files:
                    with open(files[-1], encoding="utf-8") as f: self.savedConfig = configOf(f.read())
            if config == self.savedConfig: return

            os.makedirs(folder, exist_ok=True)
            os.chmod(folder, 0o755)  # Domoticz's umask makes it root-only; cube_restore.py runs as a normal user
            name = os.path.join(folder, "cube_" + time.strftime("%Y-%m-%d_%H%M%S") + ".txt")
            with open(name + ".tmp", "w", encoding="utf-8") as f: f.write("\n".join(cube.raw.split("\r\n")))
            os.chmod(name + ".tmp", 0o644)  # Domoticz runs as root, but other users must be able to copy it
            os.replace(name + ".tmp", name)
            self.savedConfig = config
            self.backupError = None
            Domoticz.Status("Cube configuration with " + str(len(cube.devices)) + " devices saved in " + name)
            self.rememberDevices(config, time.strftime("%Y-%m-%d %H:%M"))
            self.saveRemembered(folder)
            for old in sorted(glob.glob(os.path.join(folder, "cube_*.txt")))[:-BACKUPS_TO_KEEP]: os.remove(old)
        except Exception as e:
            if self.backupError != str(type(e)):  # report it once, not at every update
                self.backupError = str(type(e))
                Domoticz.Error("Could not save the Cube configuration: " + str(e) + " (Type: " + str(type(e).__name__) + ")")


    def rememberDevices(self, lines, saved):
        paired = admin.paired_info(lines)
        for line in lines:
            if line.startswith("C:") and line[2:8].upper() in paired:
                self.manager.remembered[line[2:8].upper()] = {"record": line.strip(), "saved": saved}


    def loadRemembered(self, folder):
        path = os.path.join(folder, REMEMBERED_FILE)
        try:
            with open(path, encoding="utf-8") as f:
                self.manager.remembered = json.load(f)
            return
        except (FileNotFoundError, NotADirectoryError):
            pass
        except Exception as e:
            Domoticz.Error("Could not read " + path + " (" + str(e) + "); making it again from the backups")
        # First start with this version: learn the devices from the older backups, oldest first
        self.manager.remembered = {}
        for name in sorted(glob.glob(os.path.join(folder, "cube_*.txt"))):
            base = os.path.basename(name)
            saved = base[5:15] + " " + base[16:18] + ":" + base[18:20]
            with open(name, encoding="utf-8") as f:
                self.rememberDevices(f.read().splitlines(), saved)
        if self.manager.remembered:
            self.saveRemembered(folder)


    def saveRemembered(self, folder):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, REMEMBERED_FILE)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.manager.remembered, f, indent=1, sort_keys=True)
        os.chmod(path + ".tmp", 0o644)
        os.replace(path + ".tmp", path)


    def checkProblems(self, cube):
        # Report devices that are silent, out of radio contact or have a low battery
        now = time.monotonic()
        for EQ3device in cube.devices:
            rf = EQ3device.rf_address
            if rf is None: continue
            wait = 0  # seconds the problem must last before the alarm, besides PROBLEM_READS
            if EQ3device.awaiting:
                # Normal for a few minutes after the Cube started: each device must report once
                reason = "has not reported to the Cube since the Cube started, its values in Domoticz are old (check the batteries)"
                wait = AWAITING_SECONDS
            elif not EQ3device.reported and not EQ3device.linked:
                reason = "is not linked with the Cube any more, its values in Domoticz are old (" + self.repairHint().rstrip(".") + ")"
            elif not EQ3device.reported:
                reason = "sends no data to the Cube, its values in Domoticz are old (check the batteries)"
            else:
                reasons = []
                if EQ3device.link_error: reasons.append("has no radio contact with the Cube")
                if EQ3device.battery: reasons.append("has a low battery")
                reason = " and ".join(reasons)

            room = cube.room_by_id(EQ3device.room_id)
            label = "'" + str(EQ3device.name).strip() + "' in room '" + str(room.name if room else "Unknown") + "' (" + rf + ")"
            problem = self.problems.get(rf)
            if not reason:
                if problem:
                    if problem["alarmed"] is not None: Domoticz.Status("Recovered: " + label + " is OK again")
                    del self.problems[rf]
                continue
            if problem is None:
                problem = self.problems[rf] = {"reason": reason, "reads": 0, "alarmed": None, "since": now}
            if problem["reason"] != reason:
                problem.update(reason=reason, reads=0, alarmed=None, since=now)
            problem["reads"] += 1
            if problem["alarmed"] is None:
                due = problem["reads"] >= PROBLEM_READS and now - problem["since"] >= wait
            else:
                due = now - problem["alarmed"] >= PROBLEM_REPEAT_SECONDS
            if due:
                Domoticz.Error("ALARM: " + label + " " + reason)
                problem["alarmed"] = now


    def sendCommand(self, Unit):
        # Send a pending setpoint or mode; it stays pending until the Cube confirms it
        command = self.pending[Unit]
        if Unit not in Devices:
            del self.pending[Unit]
            return
        command["attempts"] += 1
        what = command["text"] + " for " + Devices[Unit].Name
        try:
            cube = self.readCube()
            EQ3device = cube.device_by_rf(Devices[Unit].DeviceID)
            if EQ3device is None:
                raise Exception("device is not known by the Cube")
            if command["mode"] is None:
                cube.set_target_temperature(EQ3device, command["level"])
            else:
                cube.set_mode(EQ3device, command["mode"])
        except Exception as e:
            attempts = command["attempts"]
            reason = str(e) + " (Type: " + str(type(e).__name__) + ")"
            if attempts >= COMMAND_MAX_ATTEMPTS:
                del self.pending[Unit]
                Domoticz.Error("ALARM: gave up on " + what + " after " + str(attempts) + " attempts: " + reason)
                return
            command["next"] = time.monotonic() + COMMAND_RETRY_SECONDS
            if attempts % 5 == 1:
                Domoticz.Error("ALARM: " + what + " was not confirmed, attempt " + str(attempts) + ": " + reason + ". Retrying every " + str(COMMAND_RETRY_SECONDS // 60) + " minutes.")
            return
        del self.pending[Unit]
        Devices[Unit].Update(nValue=0, sValue=str(command["level"]))
        Devices[Unit].Refresh()
        if command["attempts"] > 1:
            Domoticz.Status("Recovered: " + what + " confirmed by the Cube after " + str(command["attempts"]) + " attempts")


    def retryCommands(self):
        # One per heartbeat, to keep the plugin responsive
        for Unit in list(self.pending):
            if time.monotonic() >= self.pending[Unit]["next"]:
                self.sendCommand(Unit)
                return


    def CheckDevice(self, name, deviceid, typename):
        # Initialization of variables for device creation
        switchtype = 0
        image = 0
        options = {"LevelActions": "|||", 
                   "LevelNames": "Auto|Manual|Vacation|Boost",
                   "LevelOffHidden": "false",
                   "SelectorStyle": "0"}        
        if typename == "Valve":
            devicetype = 243
            subtype = 6
        elif typename == "Thermostat":
            devicetype = 242
            subtype = 1
        elif typename == "Temperature":
            devicetype = 80
            subtype = 5
        elif typename == "Mode":
            devicetype = 244
            subtype = 62
            switchtype = 18
            image = 15
        elif typename == "Contact":
            devicetype = 244
            subtype = 73
            switchtype = 2

        # Check if device is wanted
        DeviceWanted = True
        if Parameters["Mode1"] == "False" and typename == "Valve" or Parameters["Mode2"] == "False" and typename == "Mode":
            DeviceWanted = False

        # Check if device with given deviceid and devicetype is already present
        DeviceFound = False
        for Device in Devices:
            if Devices[Device].DeviceID == deviceid and Devices[Device].Type == devicetype:
                DeviceFound = True
                # Delete found device if not wanted anymore
                if not DeviceWanted:
                    Domoticz.Log("Deleted device " + Devices[Device].Name)
                    Devices[Device].Delete()
                    break

        # If device not found but wanted, create it
        if not DeviceFound and DeviceWanted:
            # First free unit number (Devices is not sorted: devices created while running come last)
            availableID = next((unit for unit in range(1, 255) if unit not in Devices), None)
            if availableID is None:
                Domoticz.Error("No free unit number left for " + name + " - " + typename)
                return
            # Create device
            Domoticz.Device(Name=name + " - " + typename, Unit=availableID, DeviceID=deviceid, Type=devicetype, Subtype=subtype, Switchtype=switchtype, Options=options, Image = image, Used=1).Create()
            if availableID in Devices:
                # Device created
                Domoticz.Log("Created device '" + Parameters["Name"] + " - " + name + " - " + typename + "'")
            else:
                # Device not created!
                Domoticz.Error("Device '" + Parameters["Name"] + " - " + name + " - " + typename + "' could not be created. Is 'Accept new Hardware Devices' enabled under Settings?")


    def UpdateDevice(self, EQ3device, typename):
        try:
            # Set default device values
            nvalue = 0
            battery = 255
            # Set device-specific values
            if typename == "Valve":
                if EQ3device.battery is not None: battery = 100-int(EQ3device.battery)*100
                devicetype = 243
                if EQ3device.valve_position is None: return
                svalue = str(EQ3device.valve_position)
            elif typename == "Thermostat":
                if EQ3device.battery is not None: battery = 100-int(EQ3device.battery)*100
                devicetype = 242
                if EQ3device.target_temperature is None: return
                svalue = str(EQ3device.target_temperature)
            elif typename == "Temperature":
                devicetype = 80
                if EQ3device.actual_temperature is not None:
                    svalue = str(EQ3device.actual_temperature)
                else:
                    return  # Skip update if temperature is not available
            elif typename == "Mode":
                devicetype = 244
                if EQ3device.mode is None: return
                svalue = str(EQ3device.mode * 10)
            elif typename == "Contact":
                if EQ3device.battery is not None: battery = 100-int(EQ3device.battery)*100
                devicetype = 244
                if EQ3device.is_open == False:
                    svalue = "Off"
                elif EQ3device.is_open == True:
                    svalue = "On"
                    nvalue = 1
                else:
                    return  # Skip update if the state is not known
            else:
                # Unknown device type - skip
                Domoticz.Debug("Unknown device type: " + typename)
                return

            # Find & update device if it matches and if it has changed
            if EQ3device.rf_address is None:
                return  # Skip if device has no RF address
            for DOMdevice in Devices:
                if Devices[DOMdevice].Type == devicetype and Devices[DOMdevice].DeviceID == EQ3device.rf_address: # Found!
                    batteryChanged = battery != 255 and Devices[DOMdevice].BatteryLevel != battery
                    if Devices[DOMdevice].sValue != svalue or batteryChanged:
                        Domoticz.Log(typename + " (" + Devices[DOMdevice].Name + ")")
                        Devices[DOMdevice].Update(nValue=nvalue, sValue=svalue, BatteryLevel=battery)
                    break
        except Exception as e:
            Domoticz.Error("Error updating device " + typename + " for " + str(EQ3device.rf_address) + ": " + str(e) + " (Type: " + str(type(e).__name__) + ")")


    # --- pairing, rooms and names through the plugin's web page -----------------------------

    def startWeb(self):
        wanted = Parameters.get("Management") == "Web" and self.connectionMode != "Off"
        self.menuPage(wanted)
        if not wanted:
            return
        try:
            self.web = Domoticz.Connection(Name="MAX web page", Transport="TCP/IP", Protocol="HTTP", Port=str(WEB_PORT))
            self.web.Listen()
            Domoticz.Status("Web page for pairing, rooms and names: http://<this machine>:" + str(WEB_PORT) + "/ (also in the menu Custom > MAX)")
        except Exception as e:
            self.web = None
            Domoticz.Error("The web page could not be started on port " + str(WEB_PORT) + ": " + str(e))


    def menuPage(self, wanted):
        # A page in Domoticz's www/templates appears in the menu "Custom"; remove it when not used
        try:
            folder = os.path.join(Parameters.get("StartupFolder", ""), "www", "templates")
            path = os.path.join(folder, MENU_PAGE_NAME)
            if not wanted:
                for name in (path, os.path.join(folder, LINK_FILE_NAME)):
                    if os.path.exists(name): os.remove(name)
                return
            if not os.path.isdir(folder): return
            content = MENU_PAGE.replace("PORT", str(WEB_PORT))
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    if f.read() == content: return
            with open(path, "w", encoding="utf-8") as f: f.write(content)
            os.chmod(path, 0o644)
        except Exception as e:
            Domoticz.Error("Could not update the menu page: " + str(e))


    def writeLink(self):
        # The address of this machine on the local network: the one it uses to reach the Cube
        if self.web is None: return
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                probe.connect((self.address or "10.255.255.255", CUBE_UDP_PORT))  # sends nothing
                url = "http://" + probe.getsockname()[0] + ":" + str(WEB_PORT) + "/"
            finally:
                probe.close()
            path = os.path.join(Parameters.get("StartupFolder", ""), "www", "templates", LINK_FILE_NAME)
            content = json.dumps({"url": url})
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    if f.read() == content: return
            if not os.path.isdir(os.path.dirname(path)): return
            with open(path, "w", encoding="utf-8") as f: f.write(content)
            os.chmod(path, 0o644)
            Domoticz.Status("Web page on the local network: " + url)
        except Exception as e:
            Domoticz.Error("Could not write the link to the web page: " + str(e))


    def adminConnection(self):
        # Changes go over one open connection, in both connection modes
        if self.connection is None:
            self.connection = MaxCubePermanentConnection(self.cubeAddress(), int(Parameters["Port"]))
        if self.connection.socket is None:
            self.connection.connect()
        return self.connection


    def runManager(self):
        if self.manager.active:
            try:
                self.manager.step(self.adminConnection())
            except Exception as e:
                self.manager.messages.append(("Error", "MAX! change: no connection to the Cube: " + str(e)))
                self.closeConnection()
        for level, text in self.manager.take_messages():
            getattr(Domoticz, level)(text)
        if self.manager.finished:
            self.manager.finished = False
            self.closeConnection()  # the next read opens a new connection and reads the new configuration
            if self.connectionMode != "Permanent": self.connection = None
            self.devicesReady = False  # create Domoticz devices for newly paired devices
            self.lastStatus = self.statusChangedAt = None  # a change is no frozen Cube
            self.beats = self.skipbeats  # the next heartbeat reads and updates everything
            # The Cube updates a record only when the device confirms, which can take a minute;
            # read its records again later, so that the page shows the result without a reload
            now = time.monotonic()
            self.rereadAt = [now + REREAD_AFTER_CHANGE[0], now + REREAD_AFTER_CHANGE[1]]
            try:
                self.lastCube = self.readCube()  # the page shows the new configuration right away
            except Exception as e:
                Domoticz.Debug("Reading the Cube after a change failed: " + str(e))


    def onMessage(self, Connection, Data):
        try:
            verb = str(Data.get("Verb", "GET")).upper()
            path = str(Data.get("URL", "/")).split("?")[0]
            body = Data.get("Data") or b""
            if isinstance(body, bytes): body = body.decode("utf-8", "replace")
            if path in ("/", "/index.html"):
                return self.reply(Connection, PAGE, "text/html; charset=utf-8")
            # Answer first, then work: talking to the Cube takes seconds, and Domoticz may drop a
            # browser's connection that waits that long ("No transport")
            if path == "/api/traffic":
                query = urllib.parse.parse_qs(str(Data.get("URL", "")).partition("?")[2])
                after = int((query.get("after") or ["0"])[0])
                reset = after > traffic.seq  # the plugin restarted: numbers begin again
                entries = traffic.since(0 if reset else after)
                return self.reply(Connection, {"seq": traffic.seq, "reset": reset,
                                               "entries": [[n, round(t, 3), d, text] for n, t, d, text in entries]})
            if path == "/api/state":
                self.reply(Connection, self.pageState())
                if self.manager.active: self.runManager()
                return
            if verb != "POST":
                return self.reply(Connection, {"error": "not found"}, status="404 Not Found")
            request = json.loads(body or "{}")
            if path == "/api/action":
                if self.manager.active:
                    return self.reply(Connection, {"error": "Another change is still running"})
                if self.connectionMode == "Off":
                    return self.reply(Connection, {"error": "The connection to the Cube is switched off in the settings"})
                self.closeConnection()  # a new connection sends the Cube's current configuration (M:, C:)
                try:
                    connection = self.adminConnection()
                except Exception as e:
                    return self.reply(Connection, {"error": "No connection to the Cube: " + str(e)})
                error = self.manager.start(connection.response, request)
                self.reply(Connection, {"error": error} if error else {"ok": True})
                self.runManager()
                return
            if path == "/api/cancel":
                self.manager.cancel()
                self.reply(Connection, {"ok": True})
                self.runManager()
                return
            if path == "/api/forget":
                self.manager.last = None
                return self.reply(Connection, {"ok": True})
            return self.reply(Connection, {"error": "not found"}, status="404 Not Found")
        except Exception as e:
            Domoticz.Error("Web page request failed: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
            return self.reply(Connection, {"error": str(e)}, status="500 Internal Server Error")


    def pageState(self):
        cube = self.lastCube
        devices = {d.rf_address: d for d in cube.devices} if cube else {}
        state = overview(cube.raw if cube else "", devices, self.manager)
        state["cube"] = {"address": self.address, "serial": self.cubeSerial, "found": self.configured is None}
        state["connection"] = {"mode": self.connectionMode, "address": self.address, "serial": self.cubeSerial,
                               "found": self.configured is None,
                               "open": self.connection is not None and self.connection.socket is not None,
                               "lastRead": int(time.monotonic() - self.lastGoodRead), "failures": self.cubeFailures,
                               "error": self.lastError if self.cubeFailures else None, "frozen": self.frozenStage,
                               "interval": int(Parameters.get("Mode5") or 300)}
        return state


    def reply(self, Connection, data, kind="application/json", status="200 OK"):
        if not isinstance(data, str): data = json.dumps(data)
        # As bytes: Domoticz takes the length of a text in characters, which cuts off a page with °, — or ×
        data = data.encode("utf-8")
        Connection.Send({"Status": status, "Headers": {"Content-Type": kind, "Cache-Control": "no-store", "Connection": "close"},
                         "Data": data})


    def onStart(self):
        try:
            # Set heartbeat
            self.skipbeats=int(Parameters["Mode5"])/30
            self.beats=self.skipbeats
            Domoticz.Heartbeat(30)

            # Set debugging
            if Parameters["Mode6"]=="True": 
                Domoticz.Debugging(2)
                Domoticz.Debug("Debugging mode activated")

            self.connectionMode = Parameters.get("Connection") or "Periodic"
            self.startWeb()
            if self.connectionMode == "Off":
                Domoticz.Status("Connection to the Cube is switched off in the settings. Heat demand goes off after " + str(CUBE_LOST_MINUTES) + " min")
                return
            self.configured = (Parameters.get("Address") or "").strip() or None
            self.address = self.configured
            self.writeLink()

            # Read Cube for intialization of devices
            Domoticz.Debug("Reading e-Q3 MAX! devices from Cube...")
            try:
                cube = self.readCube()
                Domoticz.Debug("Successfully connected to MAX! Cube during startup")
            except Exception as e:
                Domoticz.Error("Error connecting to Cube during startup: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
                Domoticz.Error("Cube address: " + str(self.address or "not found yet") + ", port: " + Parameters["Port"] + ". Devices are set up as soon as the Cube answers.")
                return
            self.lastCube = cube
            self.cubeWorks()
            self.setupDevices(cube)

        except Exception as e:
            Domoticz.Error("Critical error in onStart: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
            Domoticz.Error("Plugin initialization failed - check MAX! Cube connection")


    def setupDevices(self, cube):
        # Check which rooms have a wall mounterd thermostat
        max_room = 0
        for room in cube.rooms:
            if room.id is not None and room.id > max_room: max_room = room.id
        Domoticz.Debug("Number of rooms found: " + str((len(cube.rooms))) + " (highest number: " + str(max_room) + ")")
        self.RoomHasThermostat=[False] * (max_room+1)
        for EQ3device in cube.devices:
            if cube.is_wallthermostat(EQ3device) and EQ3device.room_id is not None:
                self.RoomHasThermostat[EQ3device.room_id] = True
                room = cube.room_by_id(EQ3device.room_id)
                room_name = room.name if room and room.name else "Unknown"
                Domoticz.Debug("Room " + str(EQ3device.room_id) + " (" + room_name + ") has a thermostat")

        # Create or delete devices if necessary
        for EQ3device in cube.devices:
            # Skip devices with missing essential attributes
            if EQ3device.rf_address is None or EQ3device.name is None or EQ3device.room_id is None:
                Domoticz.Debug("Skipping device with missing attributes: rf_address=" + str(EQ3device.rf_address) + ", name=" + str(EQ3device.name) + ", room_id=" + str(EQ3device.room_id))
                continue
            if cube.is_thermostat(EQ3device):
                self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Valve")
                if EQ3device.room_id is not None and not self.RoomHasThermostat[EQ3device.room_id]:
                    self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Thermostat")
                    self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Temperature")
                    self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Mode")
            elif cube.is_wallthermostat(EQ3device):
                self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Thermostat")
                self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Temperature")
                self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Mode")
            elif cube.is_windowshutter(EQ3device):
                self.CheckDevice(EQ3device.name, EQ3device.rf_address, "Contact")

        # Create or delete heat demand switch if necessary
        if Parameters["Mode3"] == "True" and 255 not in Devices:
            Domoticz.Device(Name="Heat demand", Unit=255, TypeName="Switch", Image=9, Used=1).Create()
            if 255 not in Devices:
                Domoticz.Error("Heat demand switch could not be created. Is 'Accept new Hardware Devices' enabled under Settings?")
            else:
                Domoticz.Log("Created device '" + Parameters["Name"] + " - Heat demand'") 
                Devices[255].Update(nValue=0, sValue="Off")
        elif Parameters["Mode3"] == "False" and 255 in Devices:
            Devices[255].Delete()
            Domoticz.Log("Deleted heat demand switch")
        self.devicesReady = True


    def onStop(self):
        self.closeConnection()
        if self.web is not None:
            try: self.web.Disconnect()
            except Exception: pass
            self.web = None
        self.webClients.clear()


    def onCommand(self, Unit, Command, Level, Hue):
        try:
            if self.connectionMode == "Off":
                Domoticz.Error("Command for " + Devices[Unit].Name + " not sent: the connection to the Cube is switched off in the plugin settings")
                return
            Type, SubType = Devices[Unit].Type, Devices[Unit].SubType
            # A value equal to the old one still counts when another command is waiting for a retry
            changed = Devices[Unit].sValue != str(Level) or Unit in self.pending

            # Update commands for thermostats
            if Type == 242 and changed:
                Domoticz.Log("Setpoint changed for " + Devices[Unit].Name + ". New setpoint: " + str(Level))
                self.pending[Unit] = {"level": Level, "mode": None, "text": "setpoint " + str(Level), "attempts": 0, "next": 0}
                self.sendCommand(Unit)

            # Update commands for mode switches
            elif Type == 244 and SubType == 62 and changed:
                mode, mode_text = MODES[int(Level)]
                Domoticz.Log("Mode changed for " + Devices[Unit].Name + ". New mode: " + mode_text)
                self.pending[Unit] = {"level": Level, "mode": mode, "text": "mode " + mode_text, "attempts": 0, "next": 0}
                self.sendCommand(Unit)

        except Exception as e:
            Domoticz.Error("Error in onCommand for Unit " + str(Unit) + ": " + str(e) + " (Type: " + str(type(e).__name__) + ")")


    def onHeartbeat(self):
        try:
            if self.connectionMode == "Off":
                self.connectionOff()
                return
            if self.manager.active:
                self.runManager()
                if self.manager.pairing:
                    return  # the Cube listens for new devices: no reads in between
            if self.rereadAt and not self.manager.active and time.monotonic() >= self.rereadAt[0]:
                self.rereadAt.pop(0)
                self.closeConnection()  # a new connection makes the Cube send its records again
                if self.connectionMode != "Permanent": self.connection = None
                self.beats = self.skipbeats  # read now
            #Cancel the rest of this function if this heartbeat needs to be skipped
            if self.beats < self.skipbeats:
                Domoticz.Debug("Skipping heartbeat: " + str(self.beats))
                self.beats += 1
                self.retryCommands()
                return
            self.beats=1

            self.HeatDemand = 0

            # Read data from Cube
            Domoticz.Debug("Reading e-Q3 MAX! devices from Cube...")
            try:
                cube = self.readCube()
                if self.connectionMode == "Permanent":
                    Domoticz.Debug("Read MAX! Cube over the open connection")
                else:
                    Domoticz.Debug("Successfully connected to MAX! Cube")
            except Exception as e:
                self.cubeFailed(e)
                return
            self.lastCube = cube
            self.cubeWorks()
            if not self.devicesReady:
                self.setupDevices(cube)
            self.backupConfig(cube)
            self.checkProblems(cube)
            self.checkFrozen(cube)

            # Update devices in Domoticz
            Domoticz.Debug("Processing " + str(len(cube.devices)) + " devices from MAX! Cube")
            for EQ3device in cube.devices:
                try:
                    # Skip devices with missing essential attributes
                    if EQ3device.rf_address is None or EQ3device.name is None or EQ3device.room_id is None:
                        Domoticz.Debug("Skipping device with missing attributes in heartbeat: rf_address=" + str(EQ3device.rf_address) + ", name=" + str(EQ3device.name) + ", room_id=" + str(EQ3device.room_id))
                        continue
                    device_name = EQ3device.name if EQ3device.name else "Unknown"
                    room_id = EQ3device.room_id if EQ3device.room_id is not None else "Unknown"
                    Domoticz.Debug("Checking device '" + device_name + "' in room " + str(room_id))
                    
                    if cube.is_thermostat(EQ3device):
                        # Check if valve requires heat
                        if EQ3device.valve_position is not None and EQ3device.valve_position > int(Parameters["Mode4"]): 
                            self.HeatDemand += 1
                        # Update Domoticz devices for radiator valves
                        self.UpdateDevice(EQ3device, "Valve")
                        if EQ3device.room_id is not None and not self.RoomHasThermostat[EQ3device.room_id]:
                            self.UpdateDevice(EQ3device, "Thermostat")
                            self.UpdateDevice(EQ3device, "Temperature")
                            self.UpdateDevice(EQ3device, "Mode")

                    elif cube.is_wallthermostat(EQ3device):
                        # Update Domoticz devices for wall thermostats
                        self.UpdateDevice(EQ3device, "Thermostat")
                        self.UpdateDevice(EQ3device, "Temperature")
                        self.UpdateDevice(EQ3device, "Mode")

                    elif cube.is_windowshutter(EQ3device):
                        # Look up & update Domoticz device for contact switches
                        self.UpdateDevice(EQ3device, "Contact")
                        
                except Exception as e:
                    Domoticz.Error("Error processing device " + str(EQ3device.rf_address) + ": " + str(e) + " (Type: " + str(type(e).__name__) + ")")
                    continue

            # Update heat demand switch if necessary
            if self.frozenStage is not None:
                self.HeatDemand = 0  # the valve positions are old: never heat on them
            try:
                Domoticz.Debug(str(self.HeatDemand) + " valves require heat")
                if self.HeatDemand > 0 and Parameters["Mode3"] == "True" and 255 in Devices and Devices[255].sValue == "Off":
                    Devices[255].Update(nValue=1, sValue="On")
                    Domoticz.Log("Heat demand switch turned on")
                elif self.HeatDemand == 0 and Parameters["Mode3"] == "True" and 255 in Devices and Devices[255].sValue == "On":
                    Devices[255].Update(nValue=0, sValue="Off")
                    Domoticz.Log("Heat demand switch turned off")
            except Exception as e:
                Domoticz.Error("Error updating heat demand switch: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
                
        except Exception as e:
            Domoticz.Error("Critical error in onHeartbeat: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
            Domoticz.Error("Heartbeat will be retried on next cycle")


global _plugin
_plugin = BasePlugin()

def onStart():
    global _plugin
    _plugin.onStart()

def onStop():
    global _plugin
    _plugin.onStop()

def onCommand(Unit, Command, Level, Hue):
    global _plugin
    _plugin.onCommand(Unit, Command, Level, Hue)

def onHeartbeat():
    global _plugin
    _plugin.onHeartbeat()

def onConnect(Connection, Status, Description):
    global _plugin
    _plugin.webClients[Connection.Name] = Connection

def onMessage(Connection, Data):
    global _plugin
    _plugin.onMessage(Connection, Data)

def onDisconnect(Connection):
    global _plugin
    _plugin.webClients.pop(Connection.Name, None)

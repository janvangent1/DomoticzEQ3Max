"""
<plugin key="eq3max" name="eQ-3 MAX!" author="janvangent1" version="0.9.0" wikilink="https://github.com/janvangent1/DomoticzEQ3Max" externallink="https://github.com/janvangent1/DomoticzEQ3Max">
    <params>
        <param field="Address" label="Cube address" width="110px" required="true" default="192.168.0.1"/>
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
    </params>
</plugin>
"""


import glob
import os
import time

import Domoticz
from maxcube.cube import MaxCube
from maxcube.connection import MaxCubeConnection, MaxCubePermanentConnection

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

MODES = {0: (0, "Auto"), 10: (1, "Manual"), 20: (2, "Vacation"), 30: (3, "Boost")}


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
        self.pending = {}           # unit -> command not yet confirmed by the Cube


    def readCube(self):
        address, port = Parameters["Address"], int(Parameters["Port"])
        if self.connectionMode == "Permanent":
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
        minutes = int((time.monotonic() - self.lastGoodRead) / 60)
        limit = max(CUBE_LOST_MINUTES, 2 * int(Parameters["Mode5"]) // 60)
        Domoticz.Error("ALARM: no data from Cube " + Parameters["Address"] + ":" + Parameters["Port"] + " for " + str(minutes) + " min: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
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


    def backupConfig(self, cube):
        # Save the Cube configuration when it differs from the newest backup. Never let this stop the heating.
        try:
            def configOf(text):
                return [line.strip() for line in text.splitlines() if line[:2] in ("M:", "C:")]
            folder = os.path.join(Parameters["HomeFolder"], "backups")
            config = configOf(cube.raw)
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
            for old in sorted(glob.glob(os.path.join(folder, "cube_*.txt")))[:-BACKUPS_TO_KEEP]: os.remove(old)
        except Exception as e:
            if self.backupError != str(type(e)):  # report it once, not at every update
                self.backupError = str(type(e))
                Domoticz.Error("Could not save the Cube configuration: " + str(e) + " (Type: " + str(type(e).__name__) + ")")


    def checkProblems(self, cube):
        # Report devices that are silent, out of radio contact or have a low battery
        now = time.monotonic()
        for EQ3device in cube.devices:
            rf = EQ3device.rf_address
            if rf is None: continue
            if not EQ3device.reported and not EQ3device.linked:
                reason = "is not linked with the Cube any more, its values in Domoticz are old (pair it again with the MAX! software)"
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
                problem = self.problems[rf] = {"reason": reason, "reads": 0, "alarmed": None}
            if problem["reason"] != reason:
                problem["reason"] = reason
                problem["reads"] = 0
            problem["reads"] += 1
            if problem["reads"] == PROBLEM_READS or (problem["reads"] > PROBLEM_READS and now - problem["alarmed"] >= PROBLEM_REPEAT_SECONDS):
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
            # Check first available unit ID
            availableID = 1
            if Devices:
                for device in Devices:
                    if device > availableID: break
                    else: availableID += 1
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
            if self.connectionMode == "Off":
                Domoticz.Status("Connection to the Cube is switched off in the settings. Heat demand goes off after " + str(CUBE_LOST_MINUTES) + " min")
                return

            # Read Cube for intialization of devices
            Domoticz.Debug("Reading e-Q3 MAX! devices from Cube...")
            try:
                cube = self.readCube()
                Domoticz.Debug("Successfully connected to MAX! Cube during startup")
            except Exception as e:
                Domoticz.Error("Error connecting to Cube during startup: " + str(e) + " (Type: " + str(type(e).__name__) + ")")
                Domoticz.Error("Cube Address: " + Parameters["Address"] + ", Port: " + Parameters["Port"] + ". Devices are set up as soon as the Cube answers.")
                return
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
            self.cubeWorks()
            if not self.devicesReady:
                self.setupDevices(cube)
            self.backupConfig(cube)
            self.checkProblems(cube)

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


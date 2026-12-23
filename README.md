# maxcube-Domoticz-plugin
## ELV/EQ-3 MAX! Python plugin for Domoticz

Integrates the ELV/e-Q3 MAX! system into Domoticz (provided a MAX! Cube LAN gateway module is part of the system). Leaning heavily on the work of hackercowboy: https://github.com/hackercowboy/python-maxcube-api

A full user manual with screenshots is in [docs/manual.pdf](docs/manual.pdf).

## Features
The following features are currently impemented:
* Automatically creates devices for all your wall mounted thermostats, radiator valves and door/window sensors.
* If a room has a wall thermostat, this will act as setpoint and temperature sensor in that room. Otherwise, thermostats and temperature sensors will be created for every radiator valve. Note that radiator valves only seem to report temperature when one of their other parameters (valve position, setpoint, mode) are changed!
* An optional "heat demand" switch is turned on when at least one of the valves is open (percentage can be configured). This switch can be used in your own scripts to control your boiler.
* Thermostats, temperature sensors and door/window switches are always created. Valve positions and thermostat mode switches are optional. Note that, even if you choose to not create the valve position devices, the heat demand switch will still function!

## Alarms and retries (0.7.0)
Problems are written to the Domoticz log as errors starting with `ALARM:`, followed by `Recovered:` when they are solved.
* Devices that send no data, have no radio contact with the Cube or have a low battery are reported after two reads, and then once a day. Their last real values stay in Domoticz; no default values are filled in.
* If the Cube gives no data for 30 minutes, the heat demand switch is turned off.
* A new setpoint or mode is only shown as set when the Cube confirms it. Otherwise it is retried every 2 minutes for one hour.
* If the Cube cannot be reached when Domoticz starts, the devices are set up as soon as it answers.

## Connection to the Cube (0.8.0)
The Cube accepts one connection at a time. Choose with "Connection to Cube":
* **Connect for every update**: connects, reads and disconnects every time (default, as in older versions).
* **Stay connected**: opens one connection and keeps it. A lost connection is opened again by itself. The MAX! software cannot connect in this mode.
* **Off**: never connects, so that the MAX! software can be used. There is no heating control: after 30 minutes the heat demand switch is turned off and an alarm is logged every hour.

## Backup and restore of the Cube (0.9.0)
The plugin saves the configuration of the Cube in the folder `backups` whenever it changes, and keeps the last 20 versions.

If the Cube loses its settings, set "Connection to Cube" to Off, go to the plugin folder and run:

`python3 cube_restore.py check <ip address of the Cube>`

This only reads, and tells which of these applies:
* **The room list is lost, but the links with the devices are still there.** Replace `check` by `write` to put the room list back. Nothing has to be paired again.
* **The links are lost (factory defaults).** No backup can restore them: pair the devices again with the MAX! software. The tool lists every device with its room, name and serial number.

`python3 cube_restore.py show` lists the contents of the newest backup. An older backup can be given as last argument.

Besides these versions, the plugin keeps the last record of every device that was ever paired in `backups/devices.json` (0.11.0). That file is not limited to 20 versions, so the settings of a device stay known also long after it was lost. On its first start, the plugin fills it from the backups that are already there.

## A Cube that stops hearing its devices (0.10.0)
Sometimes the Cube keeps answering, but its radio no longer receives: it passes on exactly the same data every time, so old valve positions can keep the heating on. The plugin notices when the Cube's status data has not changed at all for **2 hours** (normally it changes at least every 70 minutes, also at night). Then:
1. `ALARM: the Cube has passed on exactly the same data for 120 min` is logged and the heat demand switch is turned off until new data arrives.
2. With "Stay connected", the plugin closes the connection properly and opens a new one.
3. If the data is still the same 10 minutes later (or at once with "Connect for every update"), the plugin **restarts the Cube** over the network (UDP port 23272, the same command the MAX! software uses). This is a restart, not a factory reset.
4. Right after the restart the plugin compares the Cube's pairings with those from before. A Cube can come back with an older device list; every device it has forgotten is reported with `ALARM: after the restart the Cube has forgotten the pairing of ...`. Such a device must be paired again; with the plugin's web page that is one click and a button press on the device (see "Restoring a device the Cube has forgotten").
5. When devices report again: `Recovered: the Cube passes on new data again after its restart`. If nothing changes within 15 minutes, the log asks to unplug the Cube's power for 10 seconds. The plugin restarts the Cube at most once every 6 hours.

Just after a restart the Cube lists its devices without any values until each one has reported once, which takes a few minutes. The plugin keeps the last real values in Domoticz meanwhile, and reports a device only if it has not reported after 15 minutes.

## Finding the Cube on the network (0.11.0)
Leave "Cube address" empty and the plugin finds the Cube itself: it sends the same search message as the MAX! software (a UDP broadcast on port 23272) and uses the Cube that answers. It searches at start and then every 5 minutes until it has found one.

With an address filled in, the plugin uses that address. If the Cube stops answering there twice in a row, the plugin searches for it by its serial number and moves on to its new address, with a message in the log. A fixed address for the Cube in your router avoids all searching.

The answers of the Cube come in on UDP port 23272. If the machine running Domoticz has a firewall, allow that port from your local network, for example with ufw: `sudo ufw allow from 192.168.1.0/24 to any port 23272 proto udp`.

If more than one Cube answers, the plugin uses the first one and names all of them in the log; then fill in the address of the one you want.

## Managing the system without the MAX! software (0.11.0)
The setting "Pairing, rooms and names with" chooses who manages the MAX! system:
* **The MAX! software** (default): everything works as before. The plugin starts no web page. To use the MAX! software, set "Connection to Cube" to Off while you use it.
* **This plugin's web page**: the plugin serves its own page on port 8091 and adds it to the Domoticz menu **Custom > MAX**. Open it as `http://<address of Domoticz>:8091/`, or with the link on the plugin's hardware page; that link always uses the address of Domoticz on the local network, also when Domoticz is opened under a domain name. The MAX! software is then no longer needed. The page is not started while "Connection to Cube" is Off.

On the page you can:
* **Pair a new device** into an existing or a new room. Click "Start pairing", then put the device in pairing mode within 60 seconds: hold the Boost button of a radiator thermostat or a wall thermostat for 3 seconds until a countdown appears; for a window contact or an Eco button see its manual. The plugin then puts it in the room list, gives it its room and links it with the other devices of the room (both ways), as the MAX! software does.
* **Restore** a device the Cube has forgotten (for example after a restart of the Cube): see below.
* **Fix room**: a device whose own record has another room number than the room list (the page says "the Cube's record says room N") gets its room again with one radio message, so that messages for that other room no longer reach it.
* Set boost, **descaling** (day and hour), maximum valve and valve offset of **all radiator thermostats at once**, in the block "All radiator thermostats".
* See the **connection to the Cube** at the bottom of the page: whether it works, when it was last read, why it fails, and every message sent to and received from the Cube in the last 5 minutes, with what each one means.
* **Rename** devices and rooms, **move** a device to another room, **give a room** to a device that is paired but in no room, and **remove** a device (for example one that no longer exists).
* Change the **settings of a room** (button "Settings"):
  * comfort, eco, maximum and minimum temperature, and the open-window temperature and time;
  * the **week program**: up to 13 switch points per day, with "copy to Mon-Fri", "copy to Sat-Sun" and "copy to every day";
  * radiator thermostats: **boost** time and valve opening, the weekly **descaling** run (day and hour), the **maximum valve** opening and the **valve offset**, for one room or for all rooms;
  * per thermostat the **temperature offset** (-3.5 to +3.5 °C), and for a wall thermostat whether it shows the measured temperature or the setpoint;
  * **holiday**: a temperature until a date and time, in one room or in all rooms, and ending it early.

The values come from the Cube's own records, so the page shows what the MAX! software would show. The Cube updates a record only when the device confirms a message, which can take a minute: after a change the plugin reads the records again after 1 and 3 minutes, and checks up to three times, a minute apart, whether the Cube stored the new values before it logs a difference.

Every change is a list of radio messages that the page shows step by step. Only one change runs at a time, and it can be stopped after the current step.

**Radio time.** The Cube may transmit 1% of the time (36 seconds an hour), and the top of the page shows how much of that is used. When 75% or more is used, a change pauses 10 minutes before its next message, so that setpoints from Domoticz still get through. A message the Cube refuses is sent again 5 minutes later. To save radio time, the plugin sends a room setting once for the whole room, as the MAX! software does, and sends a week program only for the days that changed. If the devices of a room do not all have that room in their own records, it sends to each device instead, so that no device of another room is changed by mistake. Pairing keeps the Cube listening for 60 seconds only; the plugin reads nothing during that time.

### Restoring a device the Cube has forgotten
A Cube that restarts or loses power can come back with an older device list (seen on a real Cube). The devices themselves keep their settings and still consider themselves paired, but the Cube no longer accepts them. The page then shows "The Cube has forgotten N devices" at the top, with a **Restore** button for each.

The Cube accepts a device only through the radio pairing that the device itself starts, so one action on the device remains necessary: click Restore, then put the device in pairing mode within 60 seconds. The plugin then puts everything else back:
* the name and the room in the room list, the room in the device, and the links with the other devices of its room;
* its settings: temperatures, offset, open-window settings, valve settings and the week program, from its last record in `backups/devices.json`. A device of which no record was ever saved gets the settings of another thermostat of its room (without the offset, which belongs to each device);
* only what differs from what the Cube has after pairing is sent, and the plugin checks afterwards that the Cube stored it.

The Domoticz devices keep their history, because the device keeps its address. A new device paired into a room with other thermostats gets that room's settings in the same way, as the MAX! software does.

The page has no password: use it only on your own network, and never forward port 8091 in your router. If the machine running Domoticz has a firewall, allow the port from your local network, for example `sudo ufw allow from 192.168.1.0/24 to any port 8091 proto tcp`.

## Installation
One of the easiest ways to install the plugin is by entering the following commands in a terminal to your machine running Domoticz (at least if this machine is a Raspberry Pi or something similar):

`cd ~/domoticz/plugins`

`git clone https://github.com/mvzut/maxcube-Domoticz-plugin MaxCube`

(or choose your own folder name instead of "MaxCube")

For updating from an existing version, type the following:

`cd ~/domoticz/plugins/MaxCube` (assuming you installed the plugin in this folder)

`git reset --hard`

`git pull`

After installing or updating the plugin, always restart Domoticz. You can find the plugin under Settings > Hardware. Activate the plugin by selecting it from the "Type" drop-down menu, fill in the parameters (explanation see below) and click "Add" (only for first-time installation).

## Configuration

In the configuration screen of the plugin (under Settings > Hardware), the following settings need to be configured:

* Fill in the IP address of your eQ-3 MAX! Cube, or leave it empty to let the plugin find it (see above)
* Fill in the port number of your Cube. The default is 62910, there is no need to change this in most cases.
* Select which  device types you want the plugin to create. Note that existing devices *will be deleted* if you select you don't want them anymore!
* Specify the minimum valve percentage for which the heat demand switch should be turned on (1-100)
* Choose a polling time. The default is 5 minutes, shorter periods can sometimes cause problems, the eQ-3 MAX! system doesn't seem to like too much traffic per hour.
* Choose the debug mode, when debugging is on the plugin will be more verbose in the log.
* Choose how to connect to the Cube (see "Connection to the Cube").
* Choose who manages pairing, rooms, names and settings: the MAX! software or this plugin's web page (see above).


## More info
You can find more information and discussions in this Domoticz forum topic:
https://www.domoticz.com/forum/viewtopic.php?f=34&t=25081. I would prefer it if bugs or problems are reported there, since I don't look at the reported issues on Github as often.


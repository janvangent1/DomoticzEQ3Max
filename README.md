# maxcube-Domoticz-plugin
## ELV/EQ-3 MAX! Python plugin for Domoticz

Integrates the ELV/e-Q3 MAX! system into Domoticz (provided a MAX! Cube LAN gateway module is part of the system). Leaning heavily on the work of hackercowboy: https://github.com/hackercowboy/python-maxcube-api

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

## A Cube that stops hearing its devices (0.10.0)
Sometimes the Cube keeps answering, but its radio no longer receives: it passes on exactly the same data every time, so old valve positions can keep the heating on. The plugin notices when the Cube's status data has not changed at all for **2 hours** (normally it changes at least every 70 minutes, also at night). Then:
1. `ALARM: the Cube has passed on exactly the same data for 120 min` is logged and the heat demand switch is turned off until new data arrives.
2. With "Stay connected", the plugin closes the connection properly and opens a new one.
3. If the data is still the same 10 minutes later (or at once with "Connect for every update"), the plugin **restarts the Cube** over the network (UDP port 23272, the same command the MAX! software uses). This is a restart, not a factory reset.
4. Right after the restart the plugin compares the Cube's pairings with those from before. A Cube can come back with an older device list; every device it has forgotten is reported with `ALARM: after the restart the Cube has forgotten the pairing of ...`. Such a device must be paired again.
5. When devices report again: `Recovered: the Cube passes on new data again after its restart`. If nothing changes within 15 minutes, the log asks to unplug the Cube's power for 10 seconds. The plugin restarts the Cube at most once every 6 hours.

Just after a restart the Cube lists its devices without any values until each one has reported once, which takes a few minutes. The plugin keeps the last real values in Domoticz meanwhile, and reports a device only if it has not reported after 15 minutes.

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

* Fill in the IP address of your eQ-3 MAX! Cube
* Fill in the port number of your Cube. The default is 62910, there is no need to change this in most cases.
* Select which  device types you want the plugin to create. Note that existing devices *will be deleted* if you select you don't want them anymore!
* Specify the minimum valve percentage for which the heat demand switch should be turned on (1-100)
* Choose a polling time. The default is 5 minutes, shorter periods can sometimes cause problems, the eQ-3 MAX! system doesn't seem to like too much traffic per hour.
* Choose the debug mode, when debugging is on the plugin will be more verbose in the log.


## More info
You can find more information and discussions in this Domoticz forum topic:
https://www.domoticz.com/forum/viewtopic.php?f=34&t=25081. I would prefer it if bugs or problems are reported there, since I don't look at the reported issues on Github as often.


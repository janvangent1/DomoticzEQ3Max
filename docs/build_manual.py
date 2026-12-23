"""Builds manual.pdf, the user manual of the eQ-3 MAX! plugin, with reportlab.

    pip install reportlab pillow
    python build_manual.py

The screenshots in images/ come from the plugin's web page with a demo Cube (made-up names)."""
import os

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "0.11.0"

# --- fonts and colours -----------------------------------------------------------------------------

def fonts():
    folder = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    try:
        pdfmetrics.registerFont(TTFont("Body", os.path.join(folder, "segoeui.ttf")))
        pdfmetrics.registerFont(TTFont("Body-Bold", os.path.join(folder, "segoeuib.ttf")))
        pdfmetrics.registerFont(TTFont("Body-Light", os.path.join(folder, "segoeuil.ttf")))
        pdfmetrics.registerFont(TTFont("Mono", os.path.join(folder, "consola.ttf")))
        from reportlab.lib.fonts import addMapping
        addMapping("Body", 0, 0, "Body")
        addMapping("Body", 1, 0, "Body-Bold")
        return "Body", "Body-Bold", "Body-Light", "Mono"
    except Exception:
        return "Helvetica", "Helvetica-Bold", "Helvetica", "Courier"


BODY, BOLD, LIGHT, MONO = fonts()
INK = colors.HexColor("#1d2330")
MUTED = colors.HexColor("#5d6675")
ACCENT = colors.HexColor("#2f6fde")
LINE = colors.HexColor("#dfe3ea")
SOFT = colors.HexColor("#f2f5fa")
WARM = colors.HexColor("#ed7d31")
NOTE_BG = colors.HexColor("#fff3e0")
NOTE_INK = colors.HexColor("#8a4b00")

styles = {
    "body": ParagraphStyle("body", fontName=BODY, fontSize=10, leading=14.5, textColor=INK, spaceAfter=6),
    "small": ParagraphStyle("small", fontName=BODY, fontSize=8.5, leading=12, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName=BODY, fontSize=9, leading=12.5, textColor=INK),
    "cellhead": ParagraphStyle("cellhead", fontName=BOLD, fontSize=9, leading=12.5, textColor=INK),
    "h1": ParagraphStyle("h1", fontName=BOLD, fontSize=20, leading=25, textColor=INK, spaceBefore=4, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName=BOLD, fontSize=13, leading=17, textColor=INK, spaceBefore=12, spaceAfter=5),
    "bullet": ParagraphStyle("bullet", fontName=BODY, fontSize=10, leading=14.5, textColor=INK, leftIndent=14,
                             bulletIndent=3, spaceAfter=3),
    "step": ParagraphStyle("step", fontName=BODY, fontSize=10, leading=14.5, textColor=INK, leftIndent=18,
                           bulletIndent=0, spaceAfter=4),
    "caption": ParagraphStyle("caption", fontName=BODY, fontSize=8.5, leading=11, textColor=MUTED, spaceBefore=3, spaceAfter=10),
    "code": ParagraphStyle("code", fontName=MONO, fontSize=9, leading=13, textColor=INK, backColor=SOFT,
                           borderPadding=(5, 6, 5, 6), leftIndent=6, rightIndent=6, spaceBefore=4, spaceAfter=10),
    "toc1": ParagraphStyle("toc1", fontName=BODY, fontSize=11, leading=20, textColor=INK, leftIndent=0),
}

WIDTH = A4[0] - 40 * mm


# --- building blocks ----------------------------------------------------------------------------

def p(text, style="body"):
    return Paragraph(text, styles[style])


def h1(text):
    para = Paragraph(text, styles["h1"])
    para.toc = text
    return para


def h2(text):
    return Paragraph(text, styles["h2"])


def bullets(items):
    return [Paragraph(item, styles["bullet"], bulletText="•") for item in items]


def steps(items):
    return [Paragraph(item, styles["step"], bulletText="%d." % (i + 1)) for i, item in enumerate(items)]


def code(text):
    return Paragraph(text.replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>"), styles["code"])


def table(rows, widths, head=True):
    data = [[Paragraph(str(c), styles["cellhead" if head and r == 0 else "cell"]) for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=[w * WIDTH for w in widths], repeatRows=1 if head else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
    if head:
        style += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, MUTED)]
    t.setStyle(TableStyle(style))
    t.spaceAfter = 8
    return t


def note(text, title="Note"):
    t = Table([[Paragraph("<b>" + title + ".</b> " + text, ParagraphStyle("n", parent=styles["cell"], textColor=NOTE_INK))]],
              colWidths=[WIDTH])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NOTE_BG), ("LEFTPADDING", (0, 0), (-1, -1), 9),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 7),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LINEBEFORE", (0, 0), (0, -1), 2.5, WARM)]))
    return KeepTogether([Spacer(1, 4), t, Spacer(1, 8)])


def picture(name, caption, width=1.0):
    """A screenshot with a thin frame and a caption; width as a part of the text width."""
    path = os.path.join(HERE, "images", name)
    from PIL import Image as PILImage
    w, h = PILImage.open(path).size
    shown = WIDTH * width
    img = Image(path, width=shown, height=shown * h / w)
    frame = Table([[img]], colWidths=[shown])
    frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return KeepTogether([frame, Paragraph(caption, styles["caption"])])


# --- pages ------------------------------------------------------------------------------------------

class Manual(BaseDocTemplate):
    def __init__(self, path):
        super().__init__(path, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm,
                         bottomMargin=20 * mm, title="eQ-3 MAX! plugin for Domoticz - user manual",
                         author="DomoticzEQ3Max", subject="User manual, version " + VERSION)
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="normal")
        self.addPageTemplates([PageTemplate(id="cover", frames=[frame], onPage=self.cover),
                               PageTemplate(id="page", frames=[frame], onPage=self.decorate)])

    def afterFlowable(self, flowable):
        if hasattr(flowable, "toc"):
            self.notify("TOCEntry", (0, flowable.toc, self.page))

    @staticmethod
    def cover(canvas, doc):
        canvas.saveState()
        width, height = A4
        canvas.setFillColor(ACCENT)
        canvas.rect(0, height - 118 * mm, width, 118 * mm, stroke=0, fill=1)
        # a small week program as decoration: one warm hue, lighter for cooler
        x, y = 20 * mm, height - 104 * mm
        day = [(0, 6, 15), (6, 8, 21), (8, 17, 15), (17, 22.5, 21), (22.5, 24, 17)]
        for start, end, temp in day:
            shade = {15: "#f6c7a5", 17: "#f2a874", 21: "#ed7d31"}[temp]
            canvas.setFillColor(colors.HexColor(shade))
            canvas.roundRect(x + start / 24 * (width - 40 * mm) + 1, y, (end - start) / 24 * (width - 40 * mm) - 2,
                             7 * mm, 1.5 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont(BOLD, 30)
        canvas.drawString(20 * mm, height - 52 * mm, "eQ-3 MAX! plugin")
        canvas.setFont(LIGHT, 22)
        canvas.drawString(20 * mm, height - 64 * mm, "for Domoticz")
        canvas.setFont(BODY, 12)
        canvas.drawString(20 * mm, height - 80 * mm, "User manual  ·  version " + VERSION)
        canvas.setFillColor(MUTED)
        canvas.setFont(BODY, 8.5)
        canvas.drawString(20 * mm, 14 * mm, "github.com/janvangent1/DomoticzEQ3Max")
        canvas.restoreState()

    @staticmethod
    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(20 * mm, 13 * mm + 4, A4[0] - 20 * mm, 13 * mm + 4)
        canvas.setFont(BODY, 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 10 * mm, "eQ-3 MAX! plugin for Domoticz · version " + VERSION)
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, str(doc.page))
        canvas.restoreState()


def content():
    story = [Spacer(1, 112 * mm),
             p("This plugin connects Domoticz to an eQ-3 MAX! heating system through the MAX! Cube LAN gateway. It "
               "shows every radiator thermostat, wall thermostat and window contact in Domoticz, sends setpoints and "
               "modes, and keeps an eye on the system: it raises alarms, retries commands, switches a boiler off when "
               "data stops, and restarts a Cube whose radio has stopped working."),
             p("Since version 0.11.0 the plugin can also take over the work of the MAX! software: pairing devices, "
               "rooms and names, week programs and every other setting of the thermostats, from its own web page. "
               "It can also find the Cube on the network by itself."),
             Spacer(1, 10),
             p("<b>Contents</b>")]
    toc = TableOfContents()
    toc.levelStyles = [styles["toc1"]]
    story += [toc, NextPageTemplate("page"), PageBreak()]

    # 1 -------------------------------------------------------------------------------------------
    story += [h1("1. Installation"),
              p("You need Domoticz with Python plugin support, a MAX! Cube on the same network, and the thermostats "
                "paired with it (or pair them later from the plugin's web page)."),
              h2("Installing"),
              p("In a terminal on the machine that runs Domoticz:"),
              code("cd ~/domoticz/plugins\ngit clone https://github.com/janvangent1/DomoticzEQ3Max MaxCube"),
              p("To update an existing installation:"),
              code("cd ~/domoticz/plugins/MaxCube\ngit pull"),
              p("Restart Domoticz after installing or updating. Then go to <b>Setup > Hardware</b>, choose "
                "<b>eQ-3 MAX!</b> as type, fill in the settings (chapter 2) and click <b>Add</b>."),
              note("The plugin creates new devices only when <b>Accept new Hardware Devices</b> is on in "
                   "Setup > Settings. Switch it on before you add the plugin or pair a new device.", "Tip"),
              h2("Firewall"),
              p("If the machine running Domoticz has a firewall (for example ufw), allow these ports from your own "
                "network only:"),
              table([["Port", "What for", "Needed when"],
                     ["UDP 23272", "Answers of the Cube to the search message, and to a restart", "The Cube address is empty, or you want the automatic restart to be confirmed"],
                     ["TCP 8091", "The plugin's web page", "Management is set to the plugin's web page"]],
                    [0.18, 0.42, 0.40]),
              code("sudo ufw allow from 192.168.1.0/24 to any port 23272 proto udp\n"
                   "sudo ufw allow from 192.168.1.0/24 to any port 8091 proto tcp"),
              p("Replace 192.168.1.0/24 by your own network. Never forward these ports in your router: the web page "
                "has no password.", "small")]

    # 2 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("2. Settings in Domoticz"),
              p("These are the fields of the plugin under Setup > Hardware. Domoticz restarts the plugin when you "
                "save a change."),
              table([["Setting", "Choices", "What it does"],
                     ["Cube address", "IP address, or empty", "Empty: the plugin finds the Cube on the network (chapter 3). A fixed address in your router is still the most reliable."],
                     ["Cube port", "62910", "Leave as it is."],
                     ["Connection to Cube", "Connect for every update (default)<br/>Stay connected<br/>Off", "See chapter 3. With Stay connected, commands go out faster and the Cube is read over one connection."],
                     ["Valve positions", "Create devices / Do not create", "A percentage device for every radiator thermostat."],
                     ["Thermostat modes", "Create devices / Do not create", "A selector per room: Auto, Manual, Vacation, Boost."],
                     ["Heat demand switch", "Create / Do not create", "A switch that is On while at least one valve is open more than the minimum below. Use it to control your boiler."],
                     ["Min valve pos for heat demand", "1 to 100, default 25", "Valve opening in % above which a valve asks for heat."],
                     ["Update every", "1, 2, 5 (default), 10 or 30 minutes", "How often the Cube is read."],
                     ["Debug mode", "Off / On", "More detail in the Domoticz log."],
                     ["Pairing, rooms and names with", "The MAX! software (default)<br/>This plugin's web page", "Who manages the system: see chapter 4. The default keeps the plugin as it always was."]],
                    [0.25, 0.30, 0.45]),
              note("Existing devices are <b>deleted</b> when you switch Valve positions or Thermostat modes to "
                   "\"Do not create\".", "Careful"),
              h2("Devices the plugin creates"),
              table([["Device", "For", "Shows / does"],
                     ["Thermostat (setpoint)", "Every wall thermostat; every radiator thermostat in a room without wall thermostat", "The setpoint. Changing it sends it to the Cube; it shows the new value only when the Cube confirms."],
                     ["Temperature", "Same as above", "The measured temperature. Radiator thermostats report it only now and then."],
                     ["Mode", "Same as above (optional)", "Auto, Manual, Vacation or Boost."],
                     ["Valve", "Every radiator thermostat (optional)", "The valve opening in %."],
                     ["Contact", "Every window contact", "Open or closed."],
                     ["Heat demand", "One for the system (optional)", "On while any valve is open more than the minimum."]],
                    [0.22, 0.36, 0.42])]

    # 3 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("3. The connection to the Cube"),
              p("The Cube accepts one connection at a time, so the plugin and the MAX! software cannot both be "
                "connected. Choose with <b>Connection to Cube</b>:"),
              *bullets(["<b>Connect for every update</b>: the plugin connects, reads and disconnects at every update.",
                        "<b>Stay connected</b>: one connection stays open; a lost connection is opened again by "
                        "itself. The MAX! software cannot connect meanwhile.",
                        "<b>Off</b>: the plugin never connects, so that the MAX! software can be used. There is "
                        "no heating control then: after 30 minutes the heat demand switch goes off, and an alarm is "
                        "logged every hour."]),
              h2("Finding the Cube"),
              p("Leave <b>Cube address</b> empty and the plugin looks for the Cube itself, with the same search "
                "message the MAX! software uses: a broadcast on UDP port 23272. Every Cube answers with its serial "
                "number. The plugin uses the Cube that answers, and writes in the log where it found it:"),
              code("Found the MAX! Cube NKF0000000 at 192.168.1.26. A fixed address in your router avoids the search"),
              p("Until a Cube answers, the plugin searches again every 5 minutes. If more than one Cube answers, the "
                "plugin uses the first and names all of them in the log; then fill in the address of the one you want."),
              p("With an address filled in, the plugin uses that address. If the Cube stops answering there twice "
                "in a row, the plugin searches for it by its serial number and follows it to its new address:"),
              code("The MAX! Cube NKF0000000 has a new address: 192.168.1.40 (was 192.168.1.26). Found it again; ..."),
              note("The Cube's answers arrive on UDP port 23272. Without that port open in the firewall of the "
                   "Domoticz machine, the search finds nothing.")]

    # 4 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("4. The web page"),
              p("Set <b>Pairing, rooms and names with</b> to <b>This plugin's web page</b>. The plugin then serves "
                "its own page and adds it to the Domoticz menu <b>Custom > MAX</b>. You can also open it directly:"),
              code("http://<address of Domoticz>:8091/"),
              p("With the default, <b>The MAX! software</b>, the plugin starts no web page and behaves exactly as "
                "before. The page also stays off while Connection to Cube is Off."),
              picture("page.png", width=0.82, caption="The web page: radio time at the top, pairing, then every room with its devices, "
                                  "their current values and what is wrong with them."),
              p("The bar at the top shows how much radio time the Cube has used (chapter 7). Below each room name "
                "is a summary of its settings. Small labels next to a device point out problems:"),
              table([["Label", "Meaning"],
                     ["not paired", "The device is in the room list, but the Cube no longer knows it. Use <b>Restore</b> (chapter 5)."],
                     ["the Cube's record says room X", "The device itself belongs to another room number than the room list says, so messages for room X also reach it. <b>Fix room</b> gives it its room again (one radio message)."],
                     ["waiting for its first report", "The Cube has just started; the device has not reported yet."],
                     ["sends no data", "Paired, but silent: usually empty batteries or out of range."],
                     ["no radio contact", "The Cube reports a link error for this device."],
                     ["low battery", "Replace the batteries."]],
                    [0.34, 0.66])]

    # 5 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("5. Pairing, rooms and names"),
              h2("Pairing a new device"),
              *steps(["Under <b>Pair a new device</b>, choose a room (or <b>New room…</b> and type its name) and "
                      "give the device a name.",
                      "Click <b>Start pairing (60 s)</b>. The Cube now listens for 60 seconds; the page counts down.",
                      "Put the device in pairing mode within those 60 seconds (see the table).",
                      "The page shows the device found, then the radio steps: the room list is saved, the device "
                      "gets its room, and it is linked with every other device of the room, both ways.",
                      "When the change has finished, the Domoticz devices for it are created."]),
              table([["Device", "Pairing mode"],
                     ["Radiator thermostat", "Hold the <b>Boost</b> button for 3 seconds, until a countdown appears in the display."],
                     ["Wall thermostat", "Hold the <b>Boost</b> button for 3 seconds."],
                     ["Window contact", "Use its pairing button, as described in its own manual."],
                     ["Eco button", "Press the <b>Auto</b> or <b>Eco</b> button."]],
                    [0.3, 0.7]),
              note("While the Cube listens, the plugin reads nothing and sends nothing; reading resumes right after.", "Good to know"),
              h2("Restoring a device the Cube has forgotten"),
              p("A Cube that restarts or loses power can come back with an older device list. The devices keep "
                "their own settings, but the Cube no longer accepts them. The page then says at the top "
                "<b>The Cube has forgotten N devices</b>, with a <b>Restore</b> button for each."),
              picture("restore.png", "Two devices forgotten by the Cube, each with its Restore button.", 0.82),
              *steps(["Click <b>Restore</b>. The Cube listens for 60 seconds.",
                      "Walk to the device and put it in pairing mode (see the table above).",
                      "The plugin puts back its name and room, gives it its room again, links it with the other "
                      "devices of its room, and then sends its settings: temperatures, offset, open window, valve "
                      "settings and week program.",
                      "It sends only what differs from what the Cube has after pairing, and checks afterwards that "
                      "the Cube stored it."]),
              p("The settings come from the device's last record in <b>backups/devices.json</b>, which the plugin "
                "keeps for every device ever paired. A device of which no record was ever saved gets the settings "
                "of another thermostat of its room, without the offset. The Domoticz devices keep their history. "
                "If another device answers, the plugin says so, and that device ends up in the section "
                "<i>Paired with the Cube, but in no room</i>."),
              note("Only the device itself can start a pairing; the Cube has no command to accept a device "
                   "without it. That one button press is why a restore cannot happen fully automatically.",
                   "Why a button press"),
              p("A new device paired into a room with other thermostats gets that room's settings in the same way, "
                "as the MAX! software does."),
              h2("Rooms, names and removing"),
              *bullets(["<b>Rename</b> a device, or <b>Rename room</b>.",
                        "<b>Move</b> a device to another or a new room: it leaves its old room (links removed) and "
                        "joins the new one (room and links set).",
                        "<b>Give a room</b> to a device that is paired but in no room.",
                        "<b>Remove</b> a device: its links are removed and the Cube forgets it. A device that "
                        "no longer exists is removed from the Cube without trying to reach it."])]

    # 6 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("6. Settings of a room"),
              p("Click <b>Settings</b> next to a room. The window shows the values the Cube has stored for the "
                "thermostats of that room, the same values the MAX! software would show. If the thermostats of a "
                "room differ, it says in which setting; saving makes them the same."),
              picture("settings-top.png", "Temperatures and the start of the week program."),
              h2("Temperatures"),
              table([["Setting", "Range", "Usual value", "Meaning"],
                     ["Comfort", "4.5 to 30.5 °C", "21 °C", "The temperature of the comfort button and of the mode switch."],
                     ["Eco", "4.5 to 30.5 °C", "17 °C", "The lowered temperature."],
                     ["Maximum", "4.5 to 30.5 °C", "on (30.5)", "Nobody can set the room higher."],
                     ["Minimum", "4.5 to 30.5 °C", "off (4.5)", "Nobody can set the room lower."],
                     ["Open window", "4.5 to 30.5 °C", "12 °C", "The temperature while a window is open."],
                     ["for (min)", "0 to 60 in steps of 5", "15 min", "How long the open-window temperature lasts when a thermostat detects a sudden drop itself."]],
                    [0.16, 0.2, 0.16, 0.48]),
              p("4.5 °C means <i>off</i> (frost protection only) and 30.5 °C means <i>on</i> (valve fully open).", "small"),
              h2("Week program"),
              p("Every day has 1 to 13 periods. Each row is one period: from the end of the previous one until the "
                "time you choose, at the temperature you choose. The last period of a day always lasts until 24:00. "
                "The coloured bar above each day shows the day at a glance: darker is warmer."),
              *bullets(["<b>+ period</b> splits the longest period of that day in two.",
                        "<b>×</b> removes a period.",
                        "<b>copy to Mon–Fri</b>, <b>copy to Sat–Sun</b> and <b>copy to every day</b> copy that day.",
                        "<b>Save week program</b> sends only the days that changed; the line next to it says how many."]),
              note("A day with more than 7 periods needs two radio messages instead of one.", "Radio time")]
    story += [picture("settings-bottom.png", "Radiator thermostats, offsets per thermostat and holiday.", 0.8),
              h2("Radiator thermostats"),
              table([["Setting", "Range", "Usual value", "Meaning"],
                     ["Boost time", "0, 5, 10, 15, 20, 25, 30 or 60 min", "5 min", "How long Boost lasts."],
                     ["Boost valve", "0 to 100 % in steps of 5", "80 %", "How far the valve opens during Boost."],
                     ["Descaling on / at", "a weekday and an hour", "Saturday 12:00", "Once a week the valve opens and closes fully, so that it does not get stuck."],
                     ["Max valve", "0 to 100 %", "100 %", "The valve never opens further than this."],
                     ["Valve offset", "0 to 100 %", "0 %", "The valve never closes further than this."]],
                    [0.18, 0.26, 0.16, 0.40]),
              p("To give every radiator thermostat in the house the same values in one go, use the block <b>All radiator "
                "thermostats</b> on the main page (it also shows where they differ), or tick <b>for all rooms</b> here."),
              h2("Thermostats: offset and display"),
              p("The <b>offset</b> (−3.5 to +3.5 °C in steps of 0.5) is added to the temperature a thermostat "
                "measures. Use it for a thermostat that reads too warm (negative offset) or too cold (positive). "
                "For a wall thermostat you can also choose whether its display shows the <b>measured</b> temperature "
                "or the <b>setpoint</b>."),
              h2("Holiday"),
              p("Keeps a temperature until a date and time (on a whole or half hour) in this room, or in all rooms. "
                "After that the thermostats follow their week program again. <b>End holiday</b> returns to the week "
                "program at once.")]

    # 7 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("7. Changes and radio time"),
              p("Every change on the page is a list of radio messages. The page shows the list and ticks off each "
                "step. Only one change runs at a time; <b>Stop after this step</b> ends it cleanly."),
              picture("change.png", "A change for all rooms that pauses because most of the radio time is used.", 0.85),
              h2("The Cube's radio time"),
              p("By law the Cube may transmit 1 % of the time: 36 seconds an hour. Waking a radiator thermostat "
                "takes about a second, so each message counts. When the limit is reached, the Cube refuses to send, "
                "also setpoints from Domoticz. The plugin therefore:"),
              *bullets(["pauses a change for 10 minutes when 75 % of the radio time is used, so that "
                        "setpoints still get through;",
                        "sends a refused message again 5 minutes later;",
                        "sends a room setting <b>once for the whole room</b>, as the MAX! software does, and a week "
                        "program only for the days that changed;",
                        "keeps the pairing window at 60 seconds and reads nothing during it."]),
              note("If the devices of a room do not all belong to that room in their own records, a message for the "
                   "room could reach devices of another room. The plugin then sends to each device separately.",
                   "Safety"),
              h2("Checking the result"),
              p("The Cube updates its record of a device only when the device confirms a message, which can take "
                "a minute. After a change the plugin reads the records again after 1 and 3 minutes, so the page "
                "shows the result by itself, and checks up to three times, a minute apart, whether the Cube stored "
                "the new values:"),
              code("MAX! change: the Cube stored the new settings"),
              p("If a record still has the old value, the log names the device and the setting."),
              h2("The connection to the Cube"),
              p("At the bottom of the page, <b>Connection to the Cube</b> shows whether reading works, when the Cube "
                "was last read and why it fails, and below that every message sent to the Cube (&gt;) and received "
                "from it (&lt;) in the last 5 minutes, each with what it means: the status of all devices (L:), a "
                "device's record (C:), a radio message (s:) and the Cube's answer with its radio time (S:). Click a "
                "line to see it whole; <b>pause</b> stops the window from scrolling.")]

    # 8 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("8. Alarms and self-repair"),
              p("Problems appear in the Domoticz log as errors starting with <b>ALARM:</b>, and the solution with "
                "<b>Recovered:</b>. Most alarms repeat once a day while the problem lasts."),
              table([["Alarm", "What the plugin does", "What you do"],
                     ["no data from Cube … for N min", "After 30 minutes without data it switches the heat demand off. It searches for the Cube if its address stops answering.", "Check the Cube's power and network."],
                     ["'…' has not reported / sends no data", "Keeps the last real values in Domoticz.", "Replace the batteries, or bring the device closer."],
                     ["… has no radio contact with the Cube", "Reports it.", "Check the batteries and the distance."],
                     ["… has a low battery", "Reports it.", "Replace the batteries."],
                     ["… was not confirmed, attempt N", "Retries every 2 minutes for one hour.", "Usually nothing; check the radio time."],
                     ["the Cube has passed on exactly the same data for 120 min", "Switches heat demand off, opens a new connection, then restarts the Cube (see below).", "Usually nothing."],
                     ["after the restart the Cube has forgotten the pairing of …", "Names each forgotten device.", "<b>Restore</b> on the web page."],
                     ["the connection to the Cube is switched off", "No heating control.", "Set Connection to Cube back when you are done with the MAX! software."]],
                    [0.34, 0.38, 0.28]),
              h2("A Cube whose radio stops"),
              p("Sometimes the Cube keeps answering but no longer hears its devices: it passes on exactly the same "
                "data, and old valve positions can keep the boiler on. When the data has not changed at all for 2 "
                "hours, the plugin switches heat demand off, opens a new connection, and if that does not help "
                "restarts the Cube over the network (the same command the MAX! software uses; not a factory reset). "
                "If nothing changes within 15 minutes, the log asks you to unplug the Cube for 10 seconds. The "
                "plugin restarts the Cube at most once every 6 hours."),
              h2("Backup and restore"),
              p("The plugin saves the Cube's configuration in the folder <b>backups</b> whenever it changes, and "
                "keeps the last 20 versions. If the Cube loses its room list, set Connection to Cube to Off and run "
                "in the plugin folder:"),
              code("python3 cube_restore.py check <address of the Cube>"),
              p("It only reads, and tells whether the room list can be written back (replace <i>check</i> by "
                "<i>write</i>) or whether the devices must be paired again. A backup cannot restore pairings by itself; the "
                "<b>Restore</b> button on the web page does, with one button press on the device.")]

    # 9 -------------------------------------------------------------------------------------------
    story += [PageBreak(), h1("9. Questions"),
              table([["Question", "Answer"],
                     ["The page does not open.", "Is Management set to the plugin's web page, and Connection to Cube not Off? Is TCP port 8091 open in the firewall of the Domoticz machine? The log says \"Web page for pairing, rooms and names: …\" when the page runs."],
                     ["Custom > MAX is empty.", "The menu page shows the web page only when Domoticz itself is opened over http. Over https, use the link \"open in a new tab\"."],
                     ["Pairing finds nothing.", "Start pairing on the page first, then press the device's button within 60 seconds. Hold the button long enough for the countdown to appear. Bring the device near the Cube."],
                     ["A new device has no Domoticz devices.", "Switch on Accept new Hardware Devices in Setup > Settings; the devices are created at the next update."],
                     ["The plugin does not find the Cube.", "Open UDP port 23272 in the firewall of the Domoticz machine, or fill in the Cube's address."],
                     ["Can I still use the MAX! software?", "Yes. Keep Management on The MAX! software, set Connection to Cube to Off while you use it, and set it back afterwards."],
                     ["A change pauses for minutes.", "That is the radio time limit at work (chapter 7). The change continues by itself."],
                     ["What is stored where?", "Settings and the week program live in the thermostats; the Cube keeps a copy of them and the room list. The plugin keeps backups of the Cube's configuration."]],
                    [0.3, 0.7]),
              h2("Version history"),
              table([["Version", "What is new"],
                     ["0.11.0", "Web page for pairing, rooms, names, week programs and all thermostat settings; finding the Cube on the network; a choice between the MAX! software and the web page; restoring a forgotten device with its own settings."],
                     ["0.10.0", "Notices a Cube whose radio has stopped and restarts it; reports pairings lost by a restart."],
                     ["0.9.0", "Backups of the Cube's configuration and a restore tool."],
                     ["0.8.0", "Choice of connection: every update, stay connected, or off."],
                     ["0.7.0", "Alarms, retries of commands, heat demand off when data stops."]],
                    [0.15, 0.85])]
    return story


def build(path=os.path.join(HERE, "manual.pdf")):
    doc = Manual(path)
    doc.multiBuild(content())
    return path


if __name__ == "__main__":
    print(build())

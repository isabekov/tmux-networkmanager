#!/usr/bin/env python3
"""tmux menu for NetworkManager.

tmux refuses to draw a menu taller than the client, so the menu is split
into pages that fit the current client height, with "Prev"/"Next" entries
to move between them.

Options (set in tmux.conf):
  @nm-hide-types   comma-separated connection types to hide
                   (default: "loopback,bridge")
"""

import os
import re
import subprocess
import sys
from string import ascii_lowercase, ascii_uppercase

SHORTCUTS = ascii_lowercase + ascii_uppercase
SCRIPT = os.path.abspath(__file__)
SEPARATOR = [""]  # an empty name is a one-argument separator in display-menu


def tmux(*args):
    return subprocess.run(["tmux", *args], capture_output=True, text=True).stdout.strip()


def tmux_option(name, default):
    value = tmux("show-option", "-gqv", name)
    return value if value else default


def nmcli_rows(*args):
    """Run nmcli in terse mode and split rows on unescaped colons."""
    out = subprocess.check_output(["nmcli", "-t", *args]).decode("UTF-8")
    rows = []
    for line in out.splitlines():
        if line:
            rows.append([f.replace("\\:", ":").replace("\\\\", "\\")
                         for f in re.split(r"(?<!\\):", line)])
    return rows


def esc(text):
    """Escape tmux format characters in user-controlled text."""
    return text.replace("#", "##")


def connection_items():
    hidden = {t.strip() for t in tmux_option("@nm-hide-types", "loopback,bridge").split(",") if t.strip()}
    items = []
    for name, uuid, typ, device in nmcli_rows("-f", "NAME,UUID,TYPE,DEVICE", "connection", "show"):
        if typ in hidden:
            continue
        active = device != ""
        if "wireless" in typ:
            icon = "泌"
        elif "ethernet" in typ:
            icon = ""
        elif "vpn" in typ or "tun" in typ:
            icon = "嬨"
        elif "bluetooth" in typ:
            icon = ""
        else:
            icon = typ
        label = "#[align=left fg=%s]%s %s" % ("green" if active else "red", icon, esc(name))
        if active:
            command = 'run -b "nmcli connection down uuid %s"' % uuid
        else:
            command = ('command-prompt -p "Secret" '
                       '"run -b \\"echo -n %%%% | nmcli connection up uuid %s --ask\\""' % uuid)
        items.append([label, command])
    return items


def wifi_items():
    items = []
    seen = set()
    rows = nmcli_rows("-f", "IN-USE,SSID,CHAN,RATE,SIGNAL,BARS", "device", "wifi", "list")
    for in_use, ssid, chan, rate, signal, bars in rows:
        if not ssid or ssid in seen:  # skip hidden networks and duplicate APs
            continue
        seen.add(ssid)
        is_on = in_use == "*"
        label = "#[align=left fg=%s] %s %s(%s)#[align=right]%s (%s%%)" % (
            "green" if is_on else "cyan", bars, esc(ssid), chan, rate, signal)
        if is_on:
            command = ""
        else:
            command = ("command-prompt -p \"Passphrase\" "
                       "\"run -b \\\"nmcli dev wifi connect '%s' password '%%%%' \\\"\"" % ssid.replace("'", ""))
        items.append([label, command])
    return items


def show_menu(page):
    entries = connection_items()
    entries.append(SEPARATOR)
    entries.append(["-#[align=centre]Available networks", ""])
    entries.extend(wifi_items())

    try:
        height = int(tmux("display-message", "-p", "#{client_height}"))
    except ValueError:
        height = 24
    capacity = max(height - 3, 5)  # menu border takes 2 rows, keep 1 spare

    if len(entries) <= capacity:
        pages = [entries]
    else:
        per_page = max(capacity - 3, 1)  # room for separator + Prev + Next
        pages = [entries[i:i + per_page] for i in range(0, len(entries), per_page)]
    page = min(max(page, 0), len(pages) - 1)

    title = "#[align=centre]Network Manager"
    if len(pages) > 1:
        title += " (%d/%d)" % (page + 1, len(pages))
    cmd = ["tmux", "display-menu", "-T", title, "-x", "R", "-y", "P"]

    index = 0
    for entry in pages[page]:
        if entry is SEPARATOR:
            cmd.append("")
            continue
        label, command = entry
        key = ""
        if command and index < len(SHORTCUTS):
            key = SHORTCUTS[index]
            index += 1
        cmd += [label, key, command]

    if len(pages) > 1:
        reopen = 'run -b "%s %s --page %%d"' % (sys.executable, SCRIPT)
        cmd.append("")
        if page > 0:
            cmd += ["#[align=left fg=yellow]◀ Prev page", "<", reopen % (page - 1)]
        if page < len(pages) - 1:
            cmd += ["#[align=left fg=yellow]Next page ▶", ">", reopen % (page + 1)]

    subprocess.run(cmd)


if __name__ == "__main__":
    page = 0
    if len(sys.argv) == 3 and sys.argv[1] == "--page":
        page = int(sys.argv[2])
    show_menu(page)

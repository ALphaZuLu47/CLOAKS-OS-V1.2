#!/usr/bin/env python3
"""Generate CLOAK's line icons in two tones: icons/light (for dark themes) and
icons/dark (for light themes and silver buttons). Original artwork, 24x24, 1.6 stroke."""
from pathlib import Path

S = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{b}</svg>'
ICONS = {
 "moon": '<path d="M19.5 14.2A8 8 0 0 1 9.8 4.500a8 8 0 1 0 9.700 9.700z"/>',
 "radar": '<path d="M12 12l5.700-5.700"/><path d="M19 9.200A7.700 7.700 0 1 1 14.800 4.800M15.900 12.300A4 4 0 1 1 11.700 8.100"/><circle cx="12" cy="12" r="1.200" fill="{c}"/>',
 "camera": '<rect x="3" y="7" width="13" height="10.500" rx="2.200"/><path d="M16 11l5-3v8.500l-5-3"/>',
 "shuffle": '<path d="M4 7h3.500c4 0 5 10 9 10H20M4 17h3.500c1.700 0 2.800-1.800 3.700-3.800M13 9.500C13.800 8 14.800 7 16.500 7H20M17.500 4.500L20 7l-2.500 2.500M17.500 14.500L20 17l-2.500 2.500"/>',
 "search": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L20.500 20.500"/>',
 "people": '<circle cx="9" cy="8.500" r="3.500"/><path d="M2.800 20a6.200 6.200 0 0 1 12.400 0M15.800 5.200a3.500 3.500 0 0 1 0 6.600M17.600 14.300A6.200 6.200 0 0 1 21.200 20"/>',
 "star": '<path d="M12 4l2.400 5 5.600.700-4.100 3.800 1.100 5.500-5-2.700L7 19l1.100-5.500L4 9.700 9.600 9z"/>',
 "calendar": '<rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
 "tasks": '<path d="M4 6.5l1.8 1.8L9 5M4 13.5l1.8 1.8L9 12"/><path d="M12 7h8M12 14h8M12 19.5h8M4.5 19.5h4"/>',
 "notes": '<path d="M6 3.5h9l4 4v13H6z"/><path d="M15 3.5v4h4M9 12h7M9 15.5h7M9 19h4"/>',
 "timer": '<circle cx="12" cy="13.5" r="7"/><path d="M12 13.5V9.5M10 2.5h4M18 6.5l1.5-1.5"/>',
 "assistant": '<path d="M12 3.5l1.9 4.6 4.6 1.9-4.6 1.9L12 16.5l-1.9-4.6L5.5 10l4.6-1.9z"/><path d="M18.5 15.5l.8 1.9 1.9.8-1.9.8-.8 1.9-.8-1.9-1.9-.8 1.9-.8z"/>',
 "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7"/>',
 "desktop": '<rect x="2.5" y="4" width="19" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
 "apps": '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>',
 "keyboard": '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7.5 14h9"/>',
 "disk": '<rect x="3.5" y="6" width="17" height="12" rx="2.5"/><path d="M7 14.5h.01M10.5 14.5h6"/>',
 "download": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
 "bell": '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
 "wifi": '<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.6 16a5 5 0 0 1 6.8 0"/><circle cx="12" cy="19.3" r=".9" fill="{c}"/>',
 "wifi-off": '<path d="M8.6 16a5 5 0 0 1 6.8 0M5.5 12.5a9.5 9.5 0 0 1 4-2.3M2.5 9a14 14 0 0 1 5-2.9M3 3l18 18"/><circle cx="12" cy="19.3" r=".9" fill="{c}"/>',
 "back": '<path d="M15 5l-7 7 7 7"/>', "forward": '<path d="M9 5l7 7-7 7"/>',
 "plus": '<path d="M12 5v14M5 12h14"/>', "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>', "close": '<path d="M6 6l12 12M18 6L6 18"/>',
 "send": '<path d="M4 12l16-7-7 16-2.5-6.5z"/>', "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
 "pin": '<path d="M9 3.5h6l-1 6 3.5 3.5h-11L10 9.5zM12 13v7.5"/>', "user": '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
 "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>', "home": '<path d="M3.5 11L12 4l8.5 7M6 9.5V20h12V9.5"/>',
 "sound": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>',
 "display": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
 "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>', "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8v.2"/>',
 "location": '<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
 "resize": '<path d="M4 9V4h5M20 15v5h-5M4 4l6 6M20 20l-6-6"/>',
 "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
 "palette": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.4 0 2-1 1.4-2.2-.6-1.3.3-2.3 1.6-2.3h1.7a3.8 3.8 0 0 0 3.8-3.8C20.5 7.3 16.7 3.5 12 3.5z"/><circle cx="7.8" cy="11" r="1"/><circle cx="10.5" cy="7.5" r="1"/><circle cx="14.8" cy="7.8" r="1"/>',
 "music": '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
 "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
 "video": '<rect x="3" y="5.5" width="18" height="13" rx="3"/><path d="M10 9.5v5l4.5-2.5z"/>',
 "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.6 3.5 5.4 3.5 8.5s-1 5.9-3.5 8.5c-2.5-2.6-3.5-5.4-3.5-8.5s1-5.9 3.5-8.5z"/>',
 "play": '<path d="M8 5.5v13l10.5-6.5z" fill="{c}"/>', "pause": '<path d="M8 5.5v13M16 5.5v13" stroke-width="3"/>',
 "next": '<path d="M6 6v12l9-6zM18 6v12"/>', "prev": '<path d="M18 6v12l-9-6zM6 6v12"/>',
 "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="9.5" r="1.6"/><path d="M4 17l5-5 4 4 3-3 4 4"/>',
 "logo": '<g transform="translate(2.76 1.9) scale(0.03049)"><path fill="{c}" stroke="none" d="M303 5 C410 55 530 225 598 440 C626 500 566 600 375 653 C450 575 535 495 538 440 C524 300 416 170 303 140 C190 170 82 300 68 440 C71 495 156 575 231 653 C40 600 -20 500 8 440 C76 225 196 55 303 5 Z"/></g>',
 "w-clear": '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.8v2.2M12 19v2.2M2.8 12H5M19 12h2.2M5.5 5.5l1.5 1.5M17 17l1.5 1.5M5.5 18.5L7 17M17 7l1.5-1.5"/>',
 "w-partly": '<path d="M8.5 6.2a3.6 3.6 0 0 1 6 2.1"/><path d="M8 3v1.3M3.5 8.5h1.3M4.8 4.8l.9.9"/><path d="M7.5 19.5h9.5a3.5 3.5 0 0 0 .2-7 5 5 0 0 0-9.5 1.3 2.9 2.9 0 0 0-.2 5.7z"/>',
 "w-cloudy": '<path d="M7 18.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 18.5z"/>',
 "w-fog": '<path d="M4 9h16M6 13h12M4 17h16M8 21h8"/>',
 "w-drizzle": '<path d="M7 14.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 14.5z"/><path d="M9 18v.5M13 18v.5M11 20.5v.5M15 20.5v.5"/>',
 "w-rain": '<path d="M7 14.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 14.5z"/><path d="M9 17.5l-1 3M13 17.5l-1 3M17 17.5l-1 3"/>',
 "w-sleet": '<path d="M7 14.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 14.5z"/><path d="M9 17.5l-1 3M15 18.5v.3M13 20.5v.3"/>',
 "w-snow": '<path d="M7 14.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 14.5z"/><path d="M9 18.3v.2M12 20v.2M15 18.3v.2M10 21.3v.2M14 21.3v.2"/>',
 "w-storm": '<path d="M7 14.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 14.5z"/><path d="M12.5 15l-2 3.5h3l-2 3.5"/>',
}
ICONS["weather"] = ICONS["w-partly"]
ICONS.update({
 "bulb": '<path d="M9 17.5h6M9.8 20.5h4.4M12 3.5a6 6 0 0 0-3.6 10.8c.6.5 1 1.3 1 2.1v1.1h5.2v-1.1c0-.8.4-1.6 1-2.1A6 6 0 0 0 12 3.5z"/>',
 "plug": '<path d="M9 3.5v4M15 3.5v4M6.5 7.5h11v3a5.5 5.5 0 0 1-11 0zM12 16v4.5"/>',
 "thermostat": '<path d="M10 14.2V5a2 2 0 0 1 4 0v9.2a4 4 0 1 1-4 0z"/><path d="M12 9.5v6.5"/>',
 "sensor": '<circle cx="12" cy="12" r="2"/><path d="M8.2 8.2a5.4 5.4 0 0 0 0 7.6M15.8 8.2a5.4 5.4 0 0 1 0 7.6M5.4 5.4a9.3 9.3 0 0 0 0 13.2M18.6 5.4a9.3 9.3 0 0 1 0 13.2"/>',
 "blinds": '<path d="M4 4h16M5 4v12M19 4v12M5 8h14M5 12h14M5 16h14M12 16v4"/><circle cx="12" cy="20.5" r=".8"/>',
 "fan": '<circle cx="12" cy="12" r="1.6"/><path d="M12 10.4c-1-3.4 0-6.4 2.6-6.4 2.8 0 2.4 4.2-1.2 6.6M13.4 12.8c3.4.9 5.5 3.3 4.2 5.5-1.4 2.4-4.8 0-5.4-4.3M10.6 12.8c-2.4 2.6-5.5 3.2-6.8 1-1.4-2.4 2.4-4.2 6.4-2.6"/>',
 "bluetooth": '<path d="M7 7.5l10 9-5 4.5V3l5 4.5-10 9"/>',
 "unlock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 7.7-1.5"/>',
 "scene": '<path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3M6 6l2 2M16 16l2 2M6 18l2-2M16 8l2-2"/><circle cx="12" cy="12" r="3"/>',
 "motion": '<circle cx="13.5" cy="4.5" r="1.7"/><path d="M9 21l2.5-6 2.5 2.5V21M8 11.5l3-3.5 3 1.5 2 3.5h3M11.5 8l-1 5.5"/>',
 "door": '<path d="M6 20.5V4.5a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v16M3.5 20.5h17"/><circle cx="14.8" cy="12.5" r=".9"/>',
 "power": '<path d="M12 3.5v8M7.2 6.5a7 7 0 1 0 9.6 0"/>',
 "drop": '<path d="M12 3.5s6 6.6 6 10.7a6 6 0 0 1-12 0C6 10.1 12 3.5 12 3.5z"/>',
 "zap": '<path d="M13 3L5.5 13.5H12L11 21l7.5-10.5H12z"/>',
 "automation": '<path d="M4 7h10M4 17h6M17 4l3 3-3 3M13 14l3 3-3 3M20 7h-2M20 17h-4"/>',
 "radio": '<rect x="4" y="9" width="16" height="11" rx="2"/><path d="M8 9l8-5M8 14.5h3M15.5 14.5h.5"/>',
})
here = Path(__file__).resolve().parents[1] / "icons"
for tone, colour in (("light", "#EDEDEF"), ("dark", "#16181C")):
    d = here / tone
    d.mkdir(parents=True, exist_ok=True)
    for name, body in ICONS.items():
        (d / f"{name}.svg").write_text(S.format(c=colour, b=body.replace("{c}", colour)))
print(len(ICONS), "icons x 2 tones")

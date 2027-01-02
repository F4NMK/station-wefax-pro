<!-- Fichier produit par outils/construire_guide.py : modifier docs/guide_source.html -->
[Version française](GUIDE.md)

# Illustrated guide

Reception of WEFAX weather charts, DWD RTTY bulletins and NAVTEX messages with an Icom or Yaesu transceiver, a written bulletin for the operator's area and a 3-to-6-hour outlook with a reliability index. Version 2.55.0, December 2026.

- [1. What the software does](#en-presentation)
- [2. Warnings and limitations](#en-warnings)
- [3. Installation and first start](#en-installation)
- [4. Connecting an Icom (IC-705, IC-7300)](#en-icom)
- [5. Connecting a Yaesu](#en-yaesu)
- [6. Features, by order of importance](#en-usage)
- [7. Bulletin, 3-6 h outlook and reliability index](#en-bulletin)
- [8. ADRASEC: area, land, Winlink](#en-adrasec)
- [9. Options: VHF APRS, second SDR receiver](#en-options)
- [10. Troubleshooting](#en-troubleshooting)

<a id="en-presentation"></a>

## 1. What the software does

Station WEFAX PRO listens to short-wave weather transmitters and turns what it hears into dated, archived documents:

- **WEFAX charts** (radio facsimile) from DWD (Pinneberg, Germany), Northwood (UK) and Athens: surface analyses, forecasts, waves;
- **DWD RTTY bulletins**: gale warnings, Mediterranean and Atlantic bulletins, SYNOP / SHIP coded observations;
- **NAVTEX messages** (518 and 490 kHz) from La Maddalena, Cabo la Nao and La Garde;
- optionally, a **GRIB** file (GFS model) received through Winlink.

An automatic scheduler follows the transmitters' official schedules: it tunes to the right frequency before each chart, goes to a text bulletin between charts and comes back, and never cuts a chart in progress. Everything works without Internet; Internet is only used to update the schedules and to display the charts published on the DWD web site.

![Main window](img/main.jpg)

*Main window: radio header, chart, right panel, log and teleprinter — here viewing a DWD chart received at station F4NMK on 30 Dec 2026 (screenshot without a radio connected).*

![Schéma](img/schema_chain_en.svg)

*Reception chain, from the antenna to the bulletin.*

<a id="en-warnings"></a>

## 2. Warnings and limitations

> **⚠ The software never transmits**
>
> It only controls reception. CI-V transmit commands (`1C` and `17`) and Yaesu transmit commands are blocked by a safeguard that cannot be switched off. Only exception since 2.48.0: `1C 01` to read the antenna tuner state and `1C 01 00` to switch it off; neither transmits. For Winlink, transmission is done by Winlink Express and VARA, under the responsibility of the licensed operator; Station WEFAX PRO only releases the serial port and the sound card during the session.

> **⚠ This is not an official weather service**
>
> The bulletin and the 3-6 h outlook are built from what was received, including reception gaps. Official warnings (Météo-France, CROSS, NAVTEX) always prevail. The **reliability index** tells what is known (freshness, number and agreement of sources, reception readability); it does not guarantee the weather.

| Limitation | What to know |
| --- | --- |
| Transmitter schedules | Built in from the official documents (DWD, NOAA). They may change: compare them with *Bulletins › Schedules: official sources*. The software also keeps an *observed schedule* (charts expected but never seen). |
| Propagation | Day frequencies (13 882.5 kHz DWD, 11 086.5 kHz Northwood) do not work at night; at night: 3 855 and 7 880 kHz (DWD), 2 618.5, 4 610 and 8 040 kHz (Northwood). Without propagation nothing is received, even with a good S-meter reading. |
| NAVTEX | 518 and 490 kHz need a medium-wave capable antenna; a short HF antenna may receive nothing. Silent text stations are put to sleep automatically. |
| Radios | *(tested on air)* IC-705 (F4NMK station). *(simulator only)* other Icom (IC-7300, IC-7610, IC-9700…) and Yaesu: written from the manuals, to be checked on your radio. |
| System | Windows 10/11, Python 3.13 64-bit. Testing was done with Python 3.13; other versions may lack some libraries. |
| Archives | Images and audio 7 days, chart records and received bulletins 60 days, logs 30 days, your bulletins 1 year; 1 500 MB quota (export first if needed). |

<a id="en-installation"></a>

## 3. Installation and first start

1. **Python 3.13 or 3.12 (64-bit)**, with “Add Python to PATH” ticked, and **Git** (`winget install --id Git.Git -e --source winget`, or GitHub Desktop).
2. **Get the software**: `git clone https://github.com/F4NMK/station-wefax-pro.git`, then in the new folder: `py -3.13 -m pip install -r requirements.txt -r requirements-qt.txt`.
3. **Start**: double-click `Lancer_Station_WEFAX_PRO.bat`, which finds the right Python by itself, installed, portable (in a neighbouring folder) or Conda; if something is missing, it says what. Without Python on the PC: unzip the compiled version and run `StationWEFAXPro.exe`; it has no built-in update.
4. With the **radio on and connected**, choose **Réception › Démarrer en auto** (auto start, <kbd>Ctrl+K</kbd>): CAT link, audio input, reception settings, best-frequency search.
5. **Réglages › Opérateur & observations** (settings › operator): callsign, ADRASEC profile if relevant. **Réglages › Plan de réception**: your position.

> **Your data follows updates**
>
> Your data lives in a separate folder, `StationWEFAXPro`, next to the program: an update never touches it. **Updating**: *Aide › Mettre à jour le logiciel* menu, by hand or automatically; the station waits for the end of the chart or bulletin, then restarts by itself.
>
> Since 2.11.0 each day holds five folders: `cartes` (the chart and its record; `partielles` and `details` for incomplete charts and technical images), `bulletins` (original text and translation side by side), `mes_bulletins`, `journaux`, `audio`.
>
> **“Stations” button** (main screen): when the automatic scan gets it wrong, pick the station yourself; the choice holds until the end of the next chart (orange button), “Rendre la main à l'automatique” returns to automatic operation.
>
> **VFO moved by accident**: a message shows the right frequency. **↩ Remettre** puts the radio back on it without cutting the current chart; **Garder** keeps the new one if you meant it.

> **The screen: panels, zoom, quick controls**
>
> - **Radio header**: frequency, station, settings read from the radio, current (▶) and next programme, UTC clock, S-meter, reliability.
> - **Chart**: mouse wheel = zoom around the pointer, drag = pan, double-click = whole chart (also Ctrl + / Ctrl − / Ctrl 0, and 🔍− 🔍+ ⤢ at the right of the button bar).
> - **Contrast** (IMAGE panel): a well-received chart keeps a soft, faithful rendering; lines are reinforced only when the signal is noisy (2.20.0).
> - **Right panel** (F8): spectrum, telemetry, four automation chips (AUTO P.AMP/ATT, AUTO RF GAIN, ANTI-QRM, SHARPNESS) and RADIO / IMAGE / STATION quick controls. The copy bar of the inactive mode is dimmed.
> - **Log and teleprinter**: side by side at the bottom, in two columns (a 69-character RTTY line fits). Drag the separator to resize; status LED, transmitter, characters received, reliability; ZCZC / NNNN in amber, storm warnings in red, RYRY and CQ dimmed. Closed with their cross, they reopen from the *Affichage* (View) menu.
> - **Weather bulletin** (🌦 button in the bar, 2.21.0): first tab *L’essentiel* (2.51.0), ten lines at most: one level for the next 24 hours, on land, at sea, the strongest moment, the following days, warnings, one confidence rating. *Tout le détail* adds zone cards, charts and reception quality. *Texte à envoyer* tab (save, copy, send via Winlink), receptions to tick, statistics.
> - **Shortcuts and theme** (2.23.0): <kbd>Ctrl+K</kbd> connect and best frequency, <kbd>Ctrl+R</kbd> chart reception on / off, <kbd>Ctrl+B</kbd> weather bulletin, <kbd>Ctrl+L</kbd> last chart. The *Réception* button is the main action (blue, green while receiving). Until the position is entered, the amber “📍 Position non renseignée” pill in the status bar opens the right settings tab; afterwards, clicking the wind outlook line opens the weather bulletin.
> - **RTTY and NAVTEX find their tuning** (2.23.0): a tuning error up to ±250 Hz (approximate list frequency, radio calibration) is corrected automatically before the text starts; previously a 45 Hz error was enough to lose a whole RTTY bulletin.
> - **Second reading** (2.52.0): when you open an archived bulletin, a second reading follows the original. Lower case: letter recovered from context; ¤: unreadable sign. It is for reading only, the weather summary does not use it. A rebroadcast table fills the gaps of the earlier reception; its origin is written in the bulletin sources.
> - **RTTY under fast fading, shifted words** (2.23.1): under flutter the RTTY decoder switches by itself to a level-independent decision (about one third fewer lost characters); a word that fell into the figures row (`)92` instead of `LOW`) is read back in letters for the summary and the translation, the raw text is never changed. APRS weather (VHF): `outils/decoder_aprs.py` reads the weather stations heard in a WAV recording.
> - **Small screens**: no window is larger than the screen, the button bar shortens its labels (tooltip = full label), dialog buttons wrap, long messages scroll.

> **Condensed display (Affichage › Affichage condensé, F7)**
>
> Lighter main screen, in both presentations; everything stays in the menus. Toolbar reduced to Reception, “Cartes” (history, last chart, folder) and weather bulletin. Log without technical lines (kept in the CSV). Teleprinter shown only during a text bulletin (and 5 min after). A single quality line, for the current mode; P.AMP and ATT greyed out while the automatic control sets them. Radio amateur presentation on a large screen: spectrum, waterfall and measurements inside the top display; P.AMP, FIL and ATT annunciators are clickable.

> **“Radio amateur” presentation (Affichage › Présentation)**
>
> The window looks like a transceiver front panel: amber segment display with the QRG in MHz (`3.855.00`), radio annunciators (mode, filter, AGC, P.AMP, ATT, CAT), RX / TX LEDs — **TX always stays dark**, the software never transmits —, bar S-meter S1…S9 +20 +40 +60, band, QTH (locator), time in Z, callsign (“SWL” when none is set), the operator's or their ADRASEC's logo (file loaded in Réglages › Opérateur), and an audio waterfall, inside the display on a large screen. Wording follows on-air practice: QRG, QRV, copy, TRX, SHACK. The Standard presentation stays the default; behaviour is identical.

![Radio amateur presentation](img/qt_radioamateur.jpg)

*“Radio amateur” presentation: transceiver front panel, same chart (screenshot without a radio connected).*

<a id="en-icom"></a>

## 4. Connecting an Icom (IC-705, IC-7300, IC-7610, IC-9700…)

![Schéma](img/schema_icom_en.svg)

*A single USB cable carries CI-V control and receive audio.*

### IC-705  *(tested on air)*

1. Install the Icom USB driver; Windows creates "IC-705 Serial Port A (CI-V)" (COM port) and a "USB Audio CODEC" sound card.
2. On the radio: `SET › Connectors › USB AF/IF Output`: **Output Select = AF**, **AF Output Level ≈ 50 %** (factory value), **AF SQL = OFF (Open)**.
3. `SET › Connectors › CI-V`: **CI-V Address = A4** (factory value), **CI-V USB Echo Back = OFF**.
4. The software finds the port and speed by itself (19 200 baud for example) and applies the receive profile: **USB-D, FIL1, AGC MID for charts and FAST for bulletins, NR and notch off**, dial offset −1.9 kHz.
5. Audio input in the software: "Microphone (USB Audio CODEC)", 44 100 Hz.

### IC-7300  *(simulator only)*

- `SET › Connectors`: **ACC/USB Output Select = AF**, **ACC/USB AF Output Level ≈ 50 %**, **CI-V USB Port = Unlink from [REMOTE]**, **CI-V USB Baud Rate = 19200** (or Auto), **CI-V Address = 94** (factory value).
- Nothing to type: since 2.21.2, auto-detection also tries the factory addresses of recent Icoms (IC-7300 94, IC-7610 98, IC-9700 A2, IC-905 AC, IC-7100 88, IC-7851 8E, IC-7600 7A). An address changed on the radio goes in the CI-V field of *Réglages › Radio*.

### Other Icom radios  *(simulator only)*

IC-7610, IC-9700, IC-905, IC-7100, IC-7851, IC-7600 and other CI-V radios: same receive commands. Radio settings: USB (or ACC) audio output = AF, level ≈ 50 %, **CI-V USB Port = Unlink from [REMOTE]**. The model recognised (from the CI-V address) is shown in the log. The oldest radios have no CI-V DATA mode: they stay in USB, which is enough for reception if audio comes through USB or the rear socket. Spectrum watch through the radio's scope: only radios that send their spectrum over CI-V (IC-705, IC-7300, IC-7610, IC-9700, IC-905).

![Radio settings](img/radio.jpg)

*Settings › Radio: connection, preamp, filter, transmitter selection.*

<a id="en-yaesu"></a>

## 5. Connecting a Yaesu  *(simulator only)*

![Schéma](img/schema_yaesu_en.svg)

*Recent radios: one USB cable (CAT + audio). FT-817/818/857/897: CAT cable plus a separate audio interface.*

| Models | Link | One-time settings on the radio |
| --- | --- | --- |
| FT-991 / 991A, FT-891, FT-710, FTDX10, FTDX101D/MP | USB: CAT COM port (on these radios, the "Enhanced" port of the Silicon Labs driver ; the "Standard" port, used for PTT, is never opened) and USB sound card | DATA mode (DATA-USB) with audio to USB, USB output level to the PC ≈ 50 %. The software opens the filter to 3 000 Hz (500 Hz by default in DATA). CAT speed: preferably 38 400 baud (the software also tries 4 800, 9 600, 19 200). |
| FT-450D, FT-950, FT-2000, FTDX3000, FTDX5000 | Serial CAT cable + audio interface | Same; the exact name of the DATA menu depends on the model. **CAT RTS = DISABLE** if the radio does not answer. FT-450: set WIDTH by hand to the widest. |
| FT-817 / 818, FT-857, FT-897 | CAT cable (5-byte frame protocol) + external audio interface (no built-in sound card) | DIG MODE = USER-U. |

The software only sends: frequency, DATA-USB mode, AGC, noise reduction and notch off, preamp / attenuator, S-meter and radio ID reading. Since 2.21.2 this is an **allow-list**: any other command (transmit, VOX, break-in, tuner, menu write, FT-817 EEPROM write) is refused before reaching the radio.

**Antenna tuner (2.48.0, Icom)**: at each connection, a tuner that is on is switched off (BYPASS) for reception. **Switch it back on before transmitting**: short press on TUNER. Turn this option off in *Réglages › Radio*. A tuner that is unpowered or not controlled by the radio must be bypassed by hand.

**Chart already well received (2.48.0)**: its rebroadcast gives way to a text bulletin or a Northwood chart, if it was received complete with a readability of at least 85 out of 100. A damaged or incomplete chart is always taken again, then merged.

**Chart decoded again afterwards (2.52.0)**: one to a few minutes after the end of a black-and-white chart, a sharper version replaces the one on screen (file *_2e_passe*; the original stays in the history). The computation follows the phase of the wave and uses the neighbouring lines. The gain shows mostly on weak charts. A digit that still looks doubtful can be checked on the original. If the same chart is broadcast again, both receptions are added together, even at noise level.

**“Station muette” (silent, 2.49.1)**: some transmitters, such as Northwood, drop their carrier between charts. There is then nothing to rate: no noise, quality or stability figure. The S-meter shows the background noise of your antenna. “Rien entendu” (nothing heard) means that a chart should be on the air and nothing is coming in.

**Idle time (2.49.0)**: when DWD has nothing to send and no selected bulletin is near, the radio listens to the Northwood chart that is starting, then comes back before the next DWD chart.

**Antenna, cable, choke: measure and compare (2.39.0)**: *Réception › Essais › Bruit et antenne*, tab 1. This window gathers all noise tests (2.48.0). Name the current setup, measure (about 1 min 30 s, between two charts), change one thing only, measure again. The measurement always uses the same settings and reads the noise on 21 free frequencies, then the signal of five DWD transmitters. The software tells whether the gain is real (noise drops, stations hold), a plain loss, new interference, fading, or a broken connection. Charts already received and a continuous signal log are sorted by setup. The dB values are indicative: an S-meter scale is not calibrated.

**Live mains interference (2.46.0)**: same window, tab 2. It shows the interference level every 4.5 seconds. Unplug one appliance, wait, plug it back in: the software names a culprit only if the interference drops and then returns. Receive only, no Internet.

**First contact with your radio (2.35.0)**: *Réglages › Diagnostics et fichiers › Essai du poste*. In 40 seconds, receive only, it checks frequencies, mode, filter, preamp, attenuator, S-meter, noise on each frequency and audio, then writes a report to send to F4NMK if your radio is not an IC-705. Your starting frequency, preamp and attenuator are restored at the end.

**Without CAT** (other brand, SDR receiver): reception still works by tuning the radio by hand in USB, 1.9 kHz below the displayed frequency; automatic frequency changes are then impossible.

<a id="en-usage"></a>

## 6. Features, by order of importance

### 1. Auto start (Démarrer en auto)

*Réception › Démarrer en auto* menu (<kbd>Ctrl+K</kbd>). It connects the radio and audio, applies the receive profile, finds the best chart frequency and then lets the scheduler follow the programme. **It is the only essential action.** *Hybrid* mode is recommended (charts + scheduled bulletins); *Réception › Mode de réception* also offers charts only, bulletins only or manual.

### 2. Reading the main screen

![Radio display](img/vfo.jpg)

*Radio display: service and rate, published station frequency, callsign, radio settings, UTC clock (pale blue), S-meter, signal reliability. All transmitter schedules are in UTC.*

In the right panel, the **automation chips** (cyan outline = on, grey = off) **are clickable** to switch the option on or off: **AUTO P.AMP/ATT** (preamp and attenuator chosen by measurement, trials verified so that fading is not mistaken for a gain), **AUTO GAIN RF** (Icom, never above your setting), **ANTI-QRM** (automatic: the filter only engages when a strong neighbouring station spills onto the chart; it can do nothing against noise), **NETTETÉ** (sharpness: AUTO → DETAIL → ROBUST on each click). On a narrow screen the labels are shortened (P.AMP/ATT, GAIN RF, QRM, NET.). Other settings stay in the menus.

![Telemetry](img/telemetry.jpg)

*Right panel: audio spectrum, telemetry (RF level, band, peak, quality, stability), automation chips and quick controls. The current step of a chart (waiting, START, phasing, drawing, STOP) is shown in the status bar.*

### 3. Weather & bulletin (Météo & bulletin)

The status bar permanently shows the 3-6 h outlook for your area: attention level (green, yellow, orange, red) and reliability index, recomputed every 10 minutes and after each bulletin received. Click it, or the **Météo** button, to open the bulletin (section 7).

### 4. Received charts

*Cartes › Dernière carte reçue* (last chart) and *Historique…* (history). A chart being viewed is shown under an orange **"Consultation"** banner with a **Retour au direct** (back to live) button; if a chart starts meanwhile, the display returns to live after 90 s without action. An incomplete chart (picked up mid-way, or signal lost before half of it) is filed in `cartes/partielles`. Each chart is archived with its signed footer and a JSON record (station, time, programme chart, quality); the decoded image and the confidence map go to `cartes/details`, a compact copy for Winlink to `cartes/winlink`.

![DWD chart](img/carte_dwd.jpg)

*Forecast pressure chart received from DWD (DDK3, 7 880 kHz) on 30 Dec 2026, with the software's footer.*

### 5. RTTY / NAVTEX teleprinter

![Teleprinter](img/teleprinter.jpg)

*Raw received text on the left, French translation and summary on the right; list of bulletins archived over 24 h.*

### 6. Operator and local observations

![Observations](img/operateur.jpg)

*Settings › Operator & observations: callsign, area, ADRASEC profile and a dated observation (pressure, 3-hour tendency, wind, sea, sky). The observation feeds the 3-6 h outlook and its index.*

### 7. Reception plan

**Station position** (once): your locator (JN33AN) or latitude / longitude, or the centre of the area you must cover, and the radius. The local weather, the 12-hour outlook and the emergency message are computed for this point; without it nothing is computed and the screen shows « 📍 Position non renseignée » — there is no default position.

*Réglages › Plan de réception*: bulletin categories to receive, DWD programmes (English / German), NAVTEX stations; a text station silent several times in a row is put to sleep and retried later.

![Reception plan](img/plan.jpg)

*Reception plan and text stations.*

### 8. Frequencies and scan

![Frequencies](img/scan.jpg)

*Latest measurement of each frequency; "Accorder sur la sélection" tunes the radio to a station without a new scan.*

Scans visit frequencies **one band after another** (the radio's current band first), WEFAX and RTTY together, to spare the radio's band switching. Frequency choice relies on **the history of your own charts** (quality per frequency and hour: *Réception › Qualité des cartes par fréquence et par heure*), so it adapts to your location, antenna and season.

### 9. Schedules: official sources

*Bulletins › Programmes : sources officielles*: downloads the DWD and NOAA documents, compares them with the built-in schedule and lets you accept or reject a change. Without Internet, the built-in schedule stays in use.

### 10. Winlink (GRIB)

![Winlink](img/winlink.jpg)

*Three-step Winlink assistant: choose a gateway, connect (Winlink Express and VARA, which you configure yourself), return to weather reception. A GRIB received less than 36 h ago enters the bulletin.*

### 11. Audio recording and replay

*Réception › Enregistrement audio*: record each chart (START → end) and replay a WAV file through the decoder to try other image settings. Since 2.52.0 no sound is kept by default: tick *Garder le son des cartes archivées* in this menu if you need it (last 12 charts, about 13 MB for 10 min).

### 12. Diagnostics, log, help

<kbd>F1</kbd>: built-in help with search. *Réglages › Diagnostics et fichiers* and *Ouvrir le journal (CSV)*: everything the scheduler does is dated and explained. <kbd>F9</kbd> folds the dashboard, <kbd>F11</kbd> full screen.

![Help](img/aide.jpg)

*Built-in help (F1).*

<a id="en-bulletin"></a>

## 7. Bulletin, 3-6 h outlook and reliability index

![Bulletin](img/bulletin.jpg)

*Weather bulletin, “L'essentiel” tab, for an example position in the English Channel: bulletins actually received on 30 Dec 2026.*

The window has six tabs: **L'essentiel** (the essentials), **Les 12 prochaines heures** (next 12 hours), **Chez vous (IA)** (local AI forecast), **Texte à envoyer** (editable text to copy, save or send via Winlink), **Réceptions (24 h)** (to include or exclude) and **Statistiques**. The **"Current situation and 3-6 h outlook"** block always keeps apart:

- **facts**: SYNOP / SHIP observations received near the area (with their age), your own observation, the official forecast in force, the latest analysis chart;
- **the forecast received** for the period (text bulletin, GRIB model) and gale warnings;
- **the estimate** derived from them: wind trend, what the pressure tendency usually means.

| 3-hour tendency | What it usually means |
| --- | --- |
| steady (&lt; 0.1 hPa), slowly (0.1 to 1.5) | no marked change |
| falling 1.6 to 3.5 hPa | possible deterioration, wind increasing |
| falling quickly 3.6 to 6 hPa | wind likely to strengthen within 3 to 6 h |
| falling very rapidly &gt; 6 hPa | risk of gale or storm |
| rising quickly after a low | strong winds and squalls possible behind it |

### Weather at your place: questions and local AI forecast (2.38.0)

![Local AI forecast](img/chez_vous.jpg)

*“Chez vous (IA)” tab: questions on the left, forecast and odds of being right on the right.*

**"Chez vous (IA)"** tab of the weather bulletin. A small artificial intelligence built into the software forecasts the weather **on land** around your position from now to +12 h: rain, wind, temperature, sky, and the risk of gusts (60 km/h), thunderstorms, fog and heavy rain. It needs no Internet and runs in a few milliseconds.

- **Received data**: SYNOP / SHIP observations from RTTY bulletins (pressure and pressure gradient), Winlink GRIB, connected weather station. The nearest official DWD forecast is shown beside the calculation; at sea, it is the one that counts.
- **Questions to the operator**: rain, sky, wind (from what you see), visibility, thunder, thermometer, barometer or phone. The most useful ones at that moment come first; none is mandatory. Two questions are read by you on the received charts, which the software does not interpret itself.
- **Reliability**: the displayed percentages were checked on 2023-2024, years not used for training, in 39 towns. With every answer given: rain or dry correct 89, 86 and 80% of the time (0-3, 3-6, 6-12 h) against 84, 84 and 77% for climate alone; wind within one Beaufort force 93, 90 and 87%; temperature within 2 °C 82, 72 and 64% at +3, +6 and +12 h.
- **Your place**: the station compares its forecasts with your later answers, shows its score at your place and corrects wind, temperature and fog. What it learnt for one area is kept when you follow another.
- **Outside France** (2.47.0): a second model, anywhere between 60° N and 60° S. It does not know the local climate and learns it from your answers: the first days are clearly less reliable, and most of the accuracy is back after about forty comparisons. In dry countries it announces rain too often.

**Limits**: mainland France below 500 m; reduced reliability from 120 to 300 km of a reference station, no forecast beyond. This is not an official forecast: Météo-France warnings and bulletins take precedence. Training data: Météo-France SYNOP observations 2012-2022 (Licence Ouverte).

### How the reliability index is computed

Each item adds or removes points, listed line by line under the index: recent official forecast received, distance of the forecast point, GRIB model, observations, agreement between forecast and model, agreement between observation and forecast, readability of received texts, recent analysis chart. A fast-changing situation removes points; a single source caps the index. **A** ≥ 80 %, **B** ≥ 62 %, **C** ≥ 42 %, **D** below. With no data at all: 0 % [D] and nothing is made up.

<a id="en-adrasec"></a>

## 8. ADRASEC: area, land measurements, Winlink message

**Area to cover** (*Réglages › Plan de réception*): one or more French départements ("06, 83"), a drawn zone (vertices "lat, lon; …") or a GeoJSON file drawn on geojson.io or uMap. Distances are measured to the edge of the area and the **margin** (50 km by default) replaces the radius. Without an area, the circle around the position is used. Département outlines: IGN Admin Express, Licence ouverte.

The **one-click ADRASEC report** gives, in order: the **official warning** copied by the operator with its **end of validity** (included only while valid; never computed by the software, it alone is authoritative); a **summary by lead time** (0-6 h with its reliability index, 6-24 h, 1 to 3 days); **land** data (your weather station read on the local network, your observations, APRS weather stations heard, land fields of the last Winlink GRIB: gusts, rain, thunderstorm risk); one line per area when several are defined; then the sea and the reception quality.

**Ready Winlink message**: bulletin text without the technical part, last chart in black and white under 12 kB (HF, VARA, the slowest link) and under 30 kB (VHF packet, 1200 baud), in `mes_bulletins/winlink`. Menu *Bulletins › Message Winlink du bulletin*. Create the message in Winlink Express or Pat and connect: **Station WEFAX PRO never transmits**. The Saildocs request has a *land* box (GUST, RAIN, AIRTMP, CAPE).

<a id="en-options"></a>

## 9. Options: VHF APRS watch, second SDR receiver

**APRS watch** (144.800 MHz): only if the **radio receives both HF and VHF** (IC-705, IC-7100, IC-9100, FT-991A, FT-817/818…) **and** a **VHF antenna** is declared on it (duplexer, dual-band antenna). Run the 10-minute **reception test** first (menu *Réception*). The radio switches to FM when no chart or bulletin is due within 35 min and returns to its HF frequency; a chart in progress is never interrupted.

**APRS messages, receiving**: during an APRS watch or test, messages and bulletins are kept in *Bulletins › Messages APRS reçus*; those sent to your callsign are flagged. The station sends **no acknowledgement**: it never transmits.

**APRS messages, sending** needs a software modem (Dire Wolf) and a messaging program (APRSIS32, YAAC, PinPoint APRS), with **this station closed**: same CAT port, same sound card.

| Setting | IC-705 | FT-991A |
| --- | --- | --- |
| Frequency and mode | 144.800 MHz (Europe), FM-D | 144.800 MHz (Europe), DATA-FM |
| Modulation input | MOD Input › DATA MOD = USB | 077 FM PKT PORT SELECT = USB |
| Transmit control | USB SEND/Keying › USB SEND = USB (B) RTS | 076 FM PKT PTT SELECT = RTS, "Standard" COM port |
| Speed | set by Dire Wolf (1200 baud) | 079 FM PKT MODE = 1200 |
| Afterwards | USB SEND = OFF | leave no program on the "Standard" port |

Dire Wolf (`direwolf.conf`): `ADEVICE USB`, `CHANNEL 0`, `MYCALL F4XYZ`, `MODEM 1200`, `PTT COM6 RTS` (the radio's port B). The messaging program connects to it with KISS over TCP, 127.0.0.1 port 8001. Message: callsign with its SSID, 67 characters at most. Sending has not been tried with this station.

**Second SDR receiver**: an SDR and its software (SDR++, SDR#, GQRX) sending audio to a virtual cable (VB-CABLE). *Réglages › Radio › Second récepteur*: cable input, rigctl control (SDR++ "Rigctl Server", port 4532; GQRX "Remote control", port 7356) or a manually tuned frequency. **Sister** role: another frequency of the same station during each chart, merged with the radio's copy. **APRS** role: continuous VHF watch without moving the radio.

**Update, checks, readability**: *Aide › Mettre à jour le logiciel* (git clone installation, Git installed) offers two choices: between two charts, or now (the chart in progress is saved as it is). The station then restarts by itself; every release is tested on GitHub. Chart history shows **reliable pixels** and a **readability index** that your opinions (👍 / ≈ / 👎) calibrate. *Réception › Essai du réducteur de bruit*: 2-minute A/B test between two charts; since 2.47.0 it never advises turning noise reduction on, because a steady carrier says nothing about a chart.

<a id="en-troubleshooting"></a>

## 10. Troubleshooting

| Symptom | Check |
| --- | --- |
| "CAT non connecté" | Radio USB driver installed, data cable (not charge-only), no other program (Winlink Express, fldigi…) holding the COM port, CI-V address (A4 IC-705, 94 IC-7300). |
| No audio spectrum | "USB Audio CODEC" input selected, radio USB AF output set to AF and ≈ 50 %. |
| No chart while the S-meter moves | PC UTC time, propagation (day / night), transmitter schedule (observed schedule), chosen frequency (Fréquences › latest measurements). |
| Slanted or shifted chart | Normally corrected automatically when saved; otherwise *Cartes › Corriger à la main*. |
| Regular diagonal stripes | Local spurious tone (power supply, USB, screen): compare with the antenna disconnected. |
| NAVTEX always silent | Medium-wave antenna; otherwise let the sleep mode handle it. |
| Red "AUCUNE RÉCEPTION" banner | The radio port is held by another program (FT8, CAT, terminal software): close it; the station resumes by itself. |
| APRS watch refused | HF-only radio, or no VHF antenna declared (Réglages › Plan de réception): the reason is shown. |

### Licence

Station WEFAX PRO, © 2026 F4NMK, under the **European Union Public Licence, EUPL-1.2** (`LICENSE` file): free to use, copy, modify and distribute. Whoever distributes a version keeps the author and licence notices and gives access to the source code. Provided as is, without warranty. The F4NMK logo and call sign, and the charts shown here (© Deutscher Wetterdienst), are not covered.

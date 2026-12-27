# PSS Research Inspector

Lokale onderzoekstool voor *Project: Space Station* (C64, 1985) in RetroDebugger 1.0.2. De tool leest CPU, 64 KiB RAM, VIC-II en het echte schermbeeld, en brengt een werkkopie van het spel rechtstreeks naar een gekozen scherm of simulatiefase.

Vereist: macOS, Python 3.9 of nieuwer (alleen de standaardbibliotheek), RetroDebugger 1.0.2 en eigen D64-kopieën. Alle opdrachten draaien vanuit deze map (`research-inspector`).

Dit is historisch onderzoek en staat los van het ontwerp en de code van PSSS. De map bevat geen onderdelen van het oorspronkelijke spel; schijfimages moet je zelf bezitten.

Copyright © 2026 Morgan Bateson. All rights reserved.

## Meekijken met een lopende sessie

Deze opdrachten veranderen niets aan de emulator (standaard `127.0.0.1`, poort 3563).

```bash
python3 -m pss_inspector check
```
```bash
python3 -m pss_inspector capture --label hoofdmenu
```

Een capture bevat `ram.bin`, `screen.png`, `machine.vsf` en `state.json`. `verified` is alleen waar als de machine gepauzeerd was en CPU, RAM en VIC-II via twee onafhankelijke wegen gelijk waren. Bij een draaiend spel is `verified` dus onwaar.

## Werkkopie en scenario's

`work-start` kopieert de D64 en start een tweede, onzichtbare RetroDebugger met eigen instellingen op poort 3564. Een macOS-sandboxprofiel weigert schrijven naar de map van de originele D64 en naar de eigen RetroDebugger-instellingen.

```bash
python3 -m pss_inspector work-start --app "PAD/Retro Debugger.app" --disk "PAD/PROJSPAC.D64"
```
```bash
python3 -m pss_inspector --port 3564 --allow-control boot
```
```bash
python3 -m pss_inspector scenarios
```
```bash
python3 -m pss_inspector --port 3564 --allow-control scenario launch-orbit --missions "PAD/schijf-met-leesbare-missies.d64"
```
```bash
python3 -m pss_inspector work-stop
```

`scenario all` draait alles. `--missions` wijst naar een D64 waarop `APPROVED.MIS`, `EVA.MIS` en `RESEARCH.MIS` leesbaar zijn; in `PROJSPAC.D64` zijn twee daarvan beschadigd. Scenario's staan als gegevens in `pss_inspector/scenarios.json`.

### Schermbeelden

```bash
python3 tools/gallery.py --missions "PAD/schijf-met-leesbare-missies.d64" --work 3564="PAD/werkmap" --out "PAD/nieuwe-map-buiten-git"
```

Dit voert alle scenario's uit, volgt één lancering van aftellen tot baan en bewaart elk scherm als onbewerkte PNG met een overzicht en een contact sheet. Voor de contact sheet is Pillow nodig. Meer werkkopieën tegelijk: herhaal `--work`. De beelden zijn beschermd materiaal en horen niet in Git.

Overige opdrachten: `disasm`, `run-to`, `trace`, `pause`, `resume`, `vsf`, `disk`. Zie `--help`.

## Veiligheid

- Alleen loopback-adressen worden geaccepteerd.
- Elke opdracht die de emulator verandert, vereist `--allow-control`. Gebruik die optie alleen op poort 3564.
- Captures en werkkopieën staan in `~/Library/Application Support/PSS Research Inspector`, buiten Git en buiten Google Drive. Andere plek: `PSS_CAPTURE_DIR` en `PSS_WORK_DIR`.
- `.gitignore` sluit schijfimages, ROM's, dumps, snapshots en schermbeelden uit.

## Tests

```bash
python3 -m unittest
```

De tests gebruiken synthetische gegevens en een nagebootste server. De controle tegen het echte spel is `scenario all`.

Bevindingen: [TECHNICAL-ANALYSIS.md](TECHNICAL-ANALYSIS.md). Overdracht: [HANDOVER.md](HANDOVER.md).

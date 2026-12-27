# Technische analyse

Stand: 27 december 2026. BEVESTIGD betekent: waargenomen in de draaiende emulator, tenzij "bron" of "schijf" erbij staat. AFGELEID betekent: gelezen uit de code, niet uitgevoerd. Adressen zijn hexadecimaal.

## 1. RetroDebugger-API

| Bevinding | Label |
|---|---|
| Versie 1.0.2, WebSocket-pad `/stream`, JSON met `fn`, `token` en `params`; binaire gegevens volgen na een nulbyte | BEVESTIGD (bron en test) |
| `c64/ram/readBlock` geeft 65536 bytes fysiek RAM, `c64/screen/snapshot` een PNG van 384 bij 272 | BEVESTIGD |
| `c64/snapshot/save` levert een VICE-snapshot met MAINCPU 1.4, C64MEM 0.1 en VIC-II 1.3 | BEVESTIGD |
| `c64/cpu/status` is een schermkopie die achterloopt. De tool haalt registers daarom uit de snapshot | BEVESTIGD |
| `c64/snapshot/load` liet de werkkopie crashen; volgens de bron wordt dezelfde buffer tweemaal vrijgegeven. `loadFile` werkt wel. De tool blokkeert de eerste | BEVESTIGD |
| `c64/run/frames` stopt soms midden in een instructie. Een snapshot opslaan maakt die af | BEVESTIGD |
| De server luistert op alle netwerkinterfaces, niet alleen op localhost. Gebruik een firewall | BEVESTIGD |
| VICE Binary Monitor (handleiding, hoofdstuk 13): API-versie 2, met geheugen, checkpoints, registers, dump en schermbeeld. Bruikbaar als tweede backend | Alleen gelezen, niet getest |

## 2. Schijven

| Bestand | PROJSPAC.D64 | Project - Space Station.d64 |
|---|---|---|
| APPROVED.MIS, RESEARCH.MIS | onleesbaar, keten wijst buiten de schijf | leesbaar |
| EVA.MIS | leesbaar | leesbaar |
| EQPT, LCHC | leesbaar | onleesbaar |

Label: BEVESTIGD (schijf). Voor onderzoek zijn dus beide images nodig.

## 3. Modules

De lader op $9A96 krijgt een module-ID in A en bewaart het huidige ID in $46. De namen staan vanaf $9B08, de laadpagina's vanaf $9B68. BEVESTIGD voor LCHC, LCHD, LNDC en RD00, de overige ID's AFGELEID uit de tabel.

| ID (dec) | Module | ID (dec) | Module |
|---|---|---|---|
| 0-3 | NH00-NH03 | 12-16 | RD00-RD04 |
| 4 | EQPT | 17 | NAME |
| 5 | MODL | 18 | DMAN |
| 6 | SUMM | 19, 20 | LCHC $2800-$3EFF, LCHD $5C00-$6FFF |
| 7 | SCHD | 21, 22 | LNDC $2800-$3DBF, LNDD $5E00-$6BFF |
| 8-11 | VIT0-VIT3 | 23 | SDES |

ID 19 en 21 laden ook de volgende module. Na het laden kwamen LCHC en LCHD volledig overeen met de schijf (BEVESTIGD).

## 4. Hoofdmenu

| Onderdeel | Adres | Label |
|---|---|---|
| Hoofdlus | $C8EB | AFGELEID |
| Wachtlus | $CAB8-$CAC2 | BEVESTIGD |
| Joystick lezen, resultaat in $08 (vuur), $09, $0A | $CACF-$CAFF | BEVESTIGD |
| Vuur geblokkeerd zolang teller $0E loopt | $CAF1 | AFGELEID |
| Gekozen icoon | $07 | BEVESTIGD |
| Verdeler, tabel op $C969 | $C91F | BEVESTIGD |
| Lesnummer, 0 is geen les; beperkt de iconen | $63 | AFGELEID |

Ingangen: Plan $CE07, Launch $B242, Land $AC29, Station $C280, EVA $770D, R+D $B6BB, Disk $CA11, Help $A6FE. De eerste zes zijn rechtstreeks geopend en bekeken (BEVESTIGD).

## 5. Speltoestand

$033C-$0BFF is het bewaarformaat van een missie (DMAN: bewaren $3E99, herstellen $3EC4). Herstellen via dit blok werkt (BEVESTIGD).

| Adres | Betekenis | Label |
|---|---|---|
| $03FF | missie gestart | AFGELEID |
| $036E-$0370 | operationeel budget, BCD, eerste byte is het hoogst | BEVESTIGD |
| $0371-$0373 | uitgegeven bedrag, BCD | AFGELEID |
| $0380-$0387 | afteltijd per vlucht | BEVESTIGD |
| $0398 en verder | status per bemanningslid | BEVESTIGD |
| $0800 + 12n | manifest per vlucht: 6 lading, daarna 6 bemanning | AFGELEID |
| $0860 en verder | bemanning en lading aan boord | BEVESTIGD |
| $0870 | vluchtnummer, BCD | BEVESTIGD |
| $0876, $0878 | status Challenger en Atlantis: 0 beschikbaar, 1 in de ruimte, 2 in reparatie | BEVESTIGD voor Challenger 1 en 2, de rest AFGELEID |
| $0877 | dagen bij die status; 28 na de landing, gelijk aan de reparatietijd op het scherm | BEVESTIGD |
| $6F | actieve vlucht, $FF is geen | BEVESTIGD |
| $0348 | constructiepods in opslag | BEVESTIGD |
| $03F0 | project in onderzoeksplaats R+D1: 0 is het eerste project uit de lijst, 1 het tweede, $FF is leeg | BEVESTIGD voor deze twee projecten |

## 6. Oorspronkelijke spelregels

### Goedkeuring van de missie (SUMM)

AFGELEID uit code en schermtekst, niet uitgevoerd. De koppeling van elk adres aan zijn eenheid is ook AFGELEID.

| Controle | Eis volgens de schermtekst |
|---|---|
| $035A ten minste BCD 10 | planning |
| zes bemanningsleden en één van $03B1, $03B3, $03B6 | onder wie een shuttlepiloot |
| $033E en $0363 ten minste $15 | constructiepod en ten minste 1500 M |
| $0391, $0395 en $0396 niet nul | crew-, hangar- en power-module |
| $0374, of $0375 ten minste $12 | 1200 M operationeel |
| $037D, of $037E ten minste $08 | 800 M onderzoek |

Starten zet $03FF op 1 en $63 op 0.

### Lanceertoestemming

De aftelroutine op $B5A6 verlaagt de afteltijd. Bij nul en een gevuld manifest wordt $6F gezet en volgen de controles vanaf $B2AA. Elke regel is los uitgevoerd vanuit dezelfde toestand; het resultaat staat in X op $B65F.

| Volgorde | Regel | X | Label |
|---|---|---|---|
| 1 | beide shuttles in gebruik: geen lancering | 3 | BEVESTIGD |
| 2 | geen bemanning: geen lancering | 1 | BEVESTIGD |
| 3 | $3F is $F0 of hoger: gevaarlijke baan | 4 | BEVESTIGD |
| 4 | minder dan 75 M: geen lancering en geen afschrijving | 2 | BEVESTIGD |
| 5 | precies 75 M: lancering, saldo wordt 0 | 5 | BEVESTIGD |

De volgorde komt uit de code. Bij elke afwijzing toont het spel de reden en een vertraging van twee weken (BEVESTIGD). In de code krijgt elke afteltijd er 3 bij (AFGELEID).

### Aftellen op het platform (LCHC)

| Regel | Adres | Label |
|---|---|---|
| Aftellen of pauzeren is een keuze van de speler; omlaag pauzeert, omhoog hervat | $2CD9-$2D13 | AFGELEID |
| Een storing pauzeert het aftellen willekeurig, hooguit drie keer per lancering (teller $FB, toeval uit SID-register $D41B) | $2CAB-$2D53 | Pauze BEVESTIGD, kans en maximum AFGELEID |
| Vlak voor de ontsteking: is $0871 (wind) of $0872 (bewolking) 3 of hoger, dan gaat de lancering niet door | $2D67 | BEVESTIGD voor wind, bewolking AFGELEID |
| Weer in orde, ontsteking begint | $2D7A | BEVESTIGD |

Het weer verandert tijdens het aftellen. Dezelfde lancering kan daardoor de ene keer wel en de andere keer niet doorgaan.

### Landing, EVA en onderzoek

| Regel | Label |
|---|---|
| Een landing kost 50 M (745 naar 695), ingang $AD14 | BEVESTIGD |
| Zonder sturen landt de shuttle ruw en volgt 28 dagen reparatie | BEVESTIGD |
| Een bemanningslid aan boord van de shuttle kon de pod bedienen; de keuze van iemand op de grond had geen effect | BEVESTIGD voor één persoon per geval |
| Het eerste gestarte onderzoeksproject komt in plaats R+D1 | BEVESTIGD |

## 7. Lancering (LCHC en LCHD)

| Onderdeel | Adres | Label |
|---|---|---|
| Start van de module | $2800 | BEVESTIGD |
| Fase 0 tot en met 8 | $74 | BEVESTIGD |
| Resterende stappen in de fase | $75 | BEVESTIGD |
| Voorbereiding per fase | $28C9 | BEVESTIGD, negen treffers |
| Eén stap van de vlucht | $2995 | BEVESTIGD |
| Tabel met faseroutines | $29AF | AFGELEID |
| Deel in de baan | $3B87 | BEVESTIGD |
| Wachten op vuur | $3DCC | BEVESTIGD |

Gebeurtenissen per fase, met de waarde van $75 waarbij ze op het scherm verschijnen (BEVESTIGD, bemonsterd per 8 beelden en dus op één stap nauwkeurig):

| Fase | Gebeurtenis ($75) |
|---|---|
| 0 | stuwraketten ontstoken (22), los van het platform (21), toren vrij (9) |
| 1 | begin van de rol (42), rol voltooid (34), Mach 1 (21), stuwraketten uitgebrand (12) |
| 2 | stuwraketten afgestoten (30) |
| 3 | Mach 5 (8) |
| 6 | begin van de duik (15), Mach 15 (3) |
| 7 | hoofdmotoren uit (34), externe tank afgestoten (26) |
| 8 | eerste OMS-ontbranding (48), tweede OMS-ontbranding (16), baan bereikt (8) |

LCHC heeft ook een vertragingspad via een tijdslimiet ($D0/$D1) of F1 (AFGELEID).

## 8. Scenario's

De tool herstelt een missie zoals het spel dat zelf doet, zet het icoon en springt via een klein stukje eigen code op $0110 naar de verdeler. Daarna draait de originele code. Alleen de zes `rule-`scenario's wijzigen daarna nog speltoestand, om één regel te testen. Een joysticktik duurt precies één leesbeurt van het spel.

Resultaat op 27 december 2026, met de eerste 22 scenario's tegelijk op twee werkkopieën vanaf dezelfde beginsnapshot:

- 22 van 22 geslaagd op beide kopieën, en alle 44 captures `verified`.
- 18 scenario's gaven exact hetzelfde RAM. Bij `launch-orbit`, `landing-report`, `eva-pod` en `research-start` verschilden 1 tot 6 bytes. De oorzaak is nog niet onderzocht.
- Een nieuwe `boot` geeft een andere beginsnapshot en daardoor andere tellers en willekeurige waarden. Bewaar `base.vsf` voor exact herhaalbare runs.
- Daarna is `rule-weather` toegevoegd. Alle 23 scenario's slaagden vervolgens in een ronde met schermbeelden: 50 beelden, 44 uniek, alle `verified`, elk met het oog gecontroleerd.
- `launch-flight` en `launch-orbit` kunnen mislukken als het spel vanwege het weer afbreekt. Dat is bij deze runs niet gebeurd. `tools/gallery.py` probeert het in dat geval opnieuw met een ander beginmoment.

## 9. Ontbreekt nog

- Een module koppelen aan het station en met de pod vliegen. De pod is buiten de shuttle, sturen gaf nog geen duidelijk resultaat.
- Voortgang, resultaat en opbrengst van een onderzoeksproject over langere tijd.
- De goedkeuringsregels van SUMM uitvoeren in plaats van lezen.
- Een gestuurde, zachte landing en het verband tussen stuurfouten en schade.
- Rasterinterrupts, sprites en tekensets per scherm.
- Meldingen en gebeurtenissen (NH00-NH03, VIT0-VIT3).

# Overdracht aan Sjaak

Van Klaas, 27 december 2026. Branch `research-inspector-v0.1`.

## Wat er staat

PSS Research Inspector 0.1.0: een Python-CLI zonder externe pakketten. Hij leest een lopende RetroDebugger-sessie zonder iets te wijzigen, en brengt een werkkopie met 23 vaste scenario's naar planning, lancering, vlucht, baan, landing, station, EVA en onderzoek. Elk scenario eindigt met CPU, RAM, VIC-II, schermbeeld en snapshot.

Gebruik: [README.md](README.md). Adressen, regels en bewijs: [TECHNICAL-ANALYSIS.md](TECHNICAL-ANALYSIS.md).

## Belangrijkste bevindingen

1. $033C-$0BFF is de volledige missietoestand en tegelijk het bewaarformaat. Wie dit blok herstelt, kan de hoofdschermen direct openen.
2. Lanceertoestemming hangt af van vier regels: shuttle vrij, bemanning aan boord, veilige baan en 75 M. Alle vier zijn los getest, en ook de grens van precies 75 M.
3. Vlak voor de ontsteking volgt nog een weercontrole. Het weer is willekeurig, dus ook een goedgekeurde lancering kan afbreken.
4. De klim heeft negen fasen met zestien gebeurtenissen, plus een deel in de baan. Een landing kost 50 M; zonder sturen volgt 28 dagen reparatie.
5. Beide onderzochte schijfimages zijn beschadigd, op verschillende plekken. Samen bevatten ze alle modules en de drie missies.

## Graag jouw review

- De goedkeuringsregels van SUMM in paragraaf 6 zijn alleen uit code en schermtekst afgeleid. Komen ze overeen met de handleiding?
- Kloppen de labels BEVESTIGD en AFGELEID met het beschreven bewijs?
- Welke spelmechanismen zijn het meest waardevol voor het PSSS-ontwerp?

## Volgende stap (VOORSTEL)

Eerst beoordelen Morgan en Sjaak de schermbeelden. Die staan lokaal bij Morgan en niet in Git. Daarna: het koppelen van een module met de pod ontleden, omdat stationsbouw nu alleen tot het statusscherm en de pod buiten de shuttle bereikbaar is. Vervolgens de voortgang en opbrengst van een onderzoeksproject volgen.

## Let op

- Laad in RetroDebugger altijd een kopie van de D64. Het programma opent het bestand met schrijfrechten.
- Gebruik `c64/snapshot/load` niet in versie 1.0.2; dat liet de werkkopie crashen.

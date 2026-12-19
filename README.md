# Nabo Secure til Home Assistant

Tilføjelse (add-on), der forbinder dine dør-, vindues- og bevægelsessensorer i
Home Assistant med Nabo Secure-appen.

## Installation

1. **Tilføj repoet.** Åbn Nabo Secure-appen → **Enheder** → **Sensor-hub** → **Installer i Home Assistant**, og tryk **Tilføj**.
   Eller manuelt i Home Assistant: **Indstillinger → Tilføjelser** (i nyere versioner **Apps**) →
   **Tilføjelsesbutik** → **⋮** øverst til højre → **Repositories**, indsæt
   `https://github.com/jes-bay-stellini/nabo-secure-homeassistant` og tryk **Tilføj**.
2. **Find Nabo Secure.** Den står ikke i den officielle butik — den dukker først op, når repoet er tilføjet i trin 1. I tilføjelsesbutikken: **rul helt ned i bunden** til sektionen **Nabo Secure**,
   eller søg efter »nabo«. Kan du ikke se den: **⋮ → Søg efter opdateringer**, og genindlæs siden.
3. **Installer og start.** Tryk **Nabo Secure → Installer** (første gang tager det et par minutter) og derefter **Start**.
4. **Forbind.** Tryk **Forbind hub** i appen. Indsæt koden under fanen **Konfiguration**, tryk **Gem**,
   og genstart tilføjelsen. Under **Log** står der »Forbundet med huset …«.

Dine sensorer dukker op som nye i appen med det navn og rum, de har i Home Assistant.
Tryk på hver af dem, tjek navnet og tryk **Tilføj sensor**.

**Tip:** Giv sensorerne et rigtigt navn og område, når du tilføjer dem i Home Assistant
(fx »Hoveddør« i »Entré«). Så er de klar i appen med det samme.

Repositoryet indeholder ingen nøgler eller kundedata. Hub-nøglen hentes med
engangskoden og gemmes kun i tilføjelsens egen datamappe i Home Assistant.

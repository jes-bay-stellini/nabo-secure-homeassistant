# Nabo Secure til Home Assistant

Tilføjelse (add-on), der forbinder dine dør-, vindues- og bevægelsessensorer i
Home Assistant med Nabo Secure-appen.

## Installation

1. Åbn Nabo Secure-appen → **Enheder** → **Forbind hub**, og tryk **Installer i Home Assistant**.
   Eller tilføj dette repository manuelt i Home Assistant under
   **Indstillinger → Tilføjelser → Tilføjelsesbutik → ⋮ → Repositories**:
   `https://github.com/stellini-ventures/nabo-secure-homeassistant`
2. Installer **Nabo Secure** og start den.
3. Indsæt koden fra appen under **Konfiguration**, tryk **Gem** og genstart tilføjelsen.

Dine sensorer dukker op som nye sensorer i appen, hvor du giver dem navn og godkender dem.

Repositoryet indeholder ingen nøgler eller kundedata. Hub-nøglen hentes med
engangskoden og gemmes kun i tilføjelsens egen datamappe i Home Assistant.

# Snowboard monitor 🏂

Každých 15 minút skontroluje rezervačný kalendár Ski Klubu Velké Meziříčí
(skivm.jdesenato.cz). Pri každej zmene v slotoch **snowboardových** inštruktorov
na najbližších 14 dní ti pošle správu na Telegram:

```
🏂 Zmena v rozpise snowboardu

Jiří Cejpek – št 17.12.
  15:00–16:00: VOĽNO → 🔴 rezervované (věk: 13, zdatnost: začátečník)
  celý deň: 15:00–16:00 🔴 · 16:00–18:00 🟢
```

Pri prvom spustení pošle prehľad aktuálne voľných slotov.

## Nastavenie (asi 15 minút, jednorazovo)

### 1. Telegram bot
1. V Telegrame otvor **@BotFather** → pošli `/newbot` → zadaj meno (napr. *Snowboard monitor*)
   a používateľské meno končiace na `bot`.
2. BotFather ti dá **token** (napr. `123456789:AAH...`). Odlož si ho.
3. Nájdi svojho nového bota a pošli mu ľubovoľnú správu (napr. `ahoj`).
4. V prehliadači otvor `https://api.telegram.org/bot<TOKEN>/getUpdates`
   (namiesto `<TOKEN>` daj svoj token) a nájdi `"chat":{"id":123456789` – to číslo je **chat ID**.

### 2. GitHub repozitár
1. Ak nemáš účet, zaregistruj sa na github.com (zadarmo).
2. **New repository** → názov napr. `snowboard-monitor` → **Public** → Create.
   (Public = GitHub Actions úplne zadarmo. Vidno v ňom iba kód a rozpis, ktorý je
   aj tak verejný na stránke školy. Token zostáva tajný.)
3. **Add file → Upload files** → nahraj obsah tohto priečinka
   (`monitor.py`, `requirements.txt`, `README.md`, `.gitignore` a priečinok `.github`).
   Tip: priečinok `.github` je skrytý – ak ho nevidíš, v repozitári daj
   **Add file → Create new file**, ako názov napíš `.github/workflows/monitor.yml`
   a vlož doň obsah súboru.

### 3. Tajné údaje
V repozitári: **Settings → Secrets and variables → Actions → New repository secret**
- `TELEGRAM_BOT_TOKEN` = token od BotFathera
- `TELEGRAM_CHAT_ID` = tvoje chat ID

### 4. Spustenie
**Actions** → (ak treba, potvrď *I understand… enable*) → **Snowboard monitor** →
**Run workflow**. Do minúty ti príde úvodná správa. Ďalej to už beží samo.

## Ako to funguje
- Stiahne týždenný pohľad kategórie *Snowboardingová škola* (`category=2`)
  pre aktuálny a nasledujúci týždeň a vezme z nich 14 dní od dneška.
- Každý riadok inštruktor × deň rozloží na 15-minútové úseky
  (zavreté / voľno / rezervácia / skupinová rezervácia).
- Porovná so `state.json` z minulého behu a susedné zmenené úseky zlúči
  do intervalov (napr. `14:00–18:00: zavreté → VOĽNO`).
- Nový deň, ktorý práve pribudol na koniec 14-dňového okna, sa nehlási ako zmena.

## Úpravy
V `.github/workflows/monitor.yml`:
- interval: riadok `cron` (napr. `*/30 * * * *` = každých 30 min),
- počet dní: `DAYS_AHEAD`,
- len jeden inštruktor: pridaj `SUBTYPE: "9"` (9 = Jiří Cejpek).

Lokálny test bez posielania:
```
pip install -r requirements.txt
DRY_RUN=1 python monitor.py
```

## Dobré vedieť
- GitHub plánované behy niekedy oneskorí o 5–15 minút, najmä na začiatku hodiny.
- Ak sa v repozitári 60 dní nič nestane, GitHub plánovanie vypne (pošle e-mail).
  Keďže sa pri zmenách ukladá `state.json`, počas sezóny to nehrozí.
- Ak stránka nefunguje alebo zmení vzhľad, beh skončí chybou a GitHub ti pošle e-mail.

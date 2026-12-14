# aprs2tak

Porta sulla mappa TAK (ATAK, iTAK, WinTAK, WebTAK) le posizioni delle stazioni APRS di una o più organizzazioni,
ciascuna nel proprio canale del TAK Server.

- **Solo ricezione.** Le posizioni arrivano da APRS-IS, la rete internet di APRS, con un accesso in sola lettura:
  aprs2tak non trasmette niente, né via radio né su internet.
- **Un elenco di nominativi per ogni organizzazione** (per esempio una sezione ARI, la protezione civile), scritto
  dalla pagina o dal terminale. Con l'asterisco un nominativo vale per tutti i suoi SSID.
- **Un canale TAK per ogni organizzazione.** Ogni organizzazione ha il suo certificato, che scrive solo nel suo
  canale: chi usa la mappa mostra e nasconde ciascuna organizzazione come qualunque altro canale del TAK Server.
- **Una zona facoltativa per ogni organizzazione**: una stazione fuori zona resta visibile nella pagina ma non va
  sulla mappa.
- Sulla mappa: nome e nominativo, simbolo APRS tradotto nel tipo TAK, direzione, velocità, quota, commento e stato.
  Anche gli oggetti inseriti dalle stazioni (segnaposti APRS) e le emergenze dei Mic-E.

Un solo file Python, senza librerie da installare. Funziona in due modi:

| Modo | Pagina | Certificati | Avvisi |
|---|---|---|---|
| **Da solo**, su qualunque server Linux | sua, con password, porta 8560 | caricati dalla pagina | email, se impostate |
| **Nello stack takit**, come modulo APRS | dietro al login dello stack | creati dalla console | quelli dello stack |

Il resto è uguale: stesso programma, stesse organizzazioni, stessa pagina.

## Che cosa serve

- Un server Linux con systemd (Debian 12 o successivo, Ubuntu 22.04 o successivo, Raspberry Pi OS) con Python 3.10
  o successivo e `openssl`. Basta un Raspberry Pi: aprs2tak usa poca memoria.
- Collegamento a internet verso APRS-IS (porta 14580 in uscita).
- Un TAK Server raggiungibile (porta 8089) e, per ogni organizzazione, un certificato client del TAK Server
  registrato nel canale dell'organizzazione.

## Installazione da solo, passo per passo

1. **Scaricare il programma e controllarlo.** Sul server, nel terminale:

   ```bash
   curl -fLO https://github.com/andrealorenzofiorini/aprs2tak/releases/latest/download/aprs2tak.py
   curl -fLO https://github.com/andrealorenzofiorini/aprs2tak/releases/latest/download/SHA256SUMS
   sha256sum -c SHA256SUMS
   ```

   L'ultima riga deve dire `aprs2tak.py: OK`. Altrimenti il file è rovinato: non installarlo.

2. **Installare.**

   ```bash
   sudo python3 aprs2tak.py installa
   ```

   Viene chiesta la password della pagina, due volte: almeno 12 caratteri, non una parola ovvia. Alla fine il
   riepilogo mostra l'indirizzo della pagina, per esempio `https://nome-del-server:8560/`.

   Per una pagina raggiungibile solo dal server stesso: `sudo python3 aprs2tak.py installa --solo-locale`. Da un
   altro computer la si apre allora con un tunnel SSH: `ssh -L 8560:127.0.0.1:8560 utente@server`, poi
   `http://127.0.0.1:8560/` nel browser.

3. **Aprire la pagina.** Il certificato della pagina è creato dal server stesso: al primo accesso il browser avvisa
   che il certificato non è riconosciuto. Si tratta del certificato del proprio server: proseguire. Se il server
   ha un firewall, aprire la porta 8560 solo verso la rete da cui si amministra.

4. **Indicare il TAK Server.** In «Impostazioni», «TAK Server»: indirizzo e porta (di solito 8089). Caricando il
   primo certificato con dentro l'indirizzo del server (pacchetto `.zip`), questo passo si compila da solo.

5. **Per ogni organizzazione, sul TAK Server:** creare il certificato e registrarlo **solo in scrittura** nel canale
   dell'organizzazione. Con gli strumenti del TAK Server, per esempio per il canale «APRS ARI»:

   ```bash
   cd /opt/tak/certs
   sudo su tak -c "./makeCert.sh client aprs-ari"
   sudo java -jar /opt/tak/utils/UserManager.jar certmod -ig "APRS ARI" /opt/tak/certs/files/aprs-ari.pem
   cd files && zip ~/aprs-ari.zip aprs-ari.p12 truststore-root.p12
   ```

   `-ig` registra il certificato in scrittura soltanto: aprs2tak scrive nel canale ma non riceve niente dal TAK
   Server. Il file `aprs-ari.zip` è quello da caricare al passo 7.

6. **Aggiungere l'organizzazione dalla pagina:** «Aggiungi un'organizzazione», poi nome, canale (lo stesso del passo
   5) e nominativi. Zona, aspetto sulla mappa e minuti sulla mappa sono facoltativi.

7. **Caricare il certificato:** «Carica il certificato» sulla scheda dell'organizzazione. Vanno bene:
   - il `.zip` del passo 5, o un pacchetto dati di un client del TAK Server;
   - un `.p12` o `.pfx` che contenga anche l'autorità del TAK Server;
   - un `.pem` con certificato, chiave e autorità.

   La password del file (per i certificati del TAK Server di solito `atakatak`) serve solo a leggerlo: aprs2tak
   conserva la chiave senza password, leggibile solo dal suo servizio. Dopo qualche secondo la scheda dice
   «Funziona».

Per gli utenti del TAK Server che devono vedere un'organizzazione: aggiungerli al canale dell'organizzazione, in
lettura (`-og`) o in lettura e scrittura (`-g`), come per qualunque canale.

## Elenco dei nominativi

Una stazione per riga, come la trasmette la radio, seguita eventualmente dal nome da mostrare sulla mappa:

```text
# le righe che cominciano con # sono note
IZ2ABC-9 Squadra 1
IU2XYZ*  Mezzi della sezione
IZ2DEF
```

- `IZ2ABC-9`: solo quella stazione. Sulla mappa: «Squadra 1 (IZ2ABC-9)».
- `IU2XYZ*`: tutte le stazioni del nominativo (`IU2XYZ`, `IU2XYZ-7`, `IU2XYZ-15`...). Prima dell'asterisco servono
  almeno 4 caratteri.
- `IZ2DEF`: solo la stazione senza SSID; `IZ2DEF-7` no.
- Se una stazione è in due elenchi, va sulla mappa di tutte e due le organizzazioni.

**Quanti nominativi.** APRS-IS accetta richieste di lunghezza limitata: in tutto circa 140 nominativi scritti uno per
uno. Con l'asterisco un'intera serie di SSID conta come uno. Se non bastano, le organizzazioni che hanno una zona
vengono chieste per zona e i loro nominativi filtrati da aprs2tak: per elenchi lunghi, indicare una zona.

## Mostrare e nascondere un'organizzazione sulla mappa

Ogni organizzazione è un canale del TAK Server. Nelle app che gestiscono i canali (per esempio ATAK e WebTAK)
ciascun utente li attiva e li disattiva dal menu dei canali, senza modificare aprs2tak. Disattivando un'organizzazione
dalla pagina, invece, smette di arrivare a tutti.

## Comandi dal terminale

Tutti da amministratore, con `sudo python3 /opt/aprs2tak/aprs2tak.py COMANDO`:

| Comando | A che cosa serve |
|---|---|
| `stato` | collegamenti, organizzazioni e problemi, con un riepilogo finale |
| `elenco` | organizzazioni e nominativi (`--json` per altri programmi) |
| `organizzazione aggiungi --nome "ARI RE" --canale "APRS ARI" --nominativi "IZ2ABC-9,IU2XYZ*"` | aggiunge un'organizzazione |
| `organizzazione cambia ari-re --zona "45.82 8.83 60"` | cambia un'organizzazione (qui la zona: latitudine, longitudine, raggio in km) |
| `organizzazione rimuovi ari-re` | rimuove un'organizzazione e il suo certificato |
| `certificato ari-re --pacchetto aprs-ari.zip --password-da-ingresso` | carica un certificato |
| `password` | cambia la password della pagina |
| `esporta backup.tar` / `rimetti backup.tar` | backup e ripristino di organizzazioni, elenchi e certificati |
| `disinstalla --si` | rimuove il programma; i dati restano (`--cancella-i-dati` per cancellarli) |

Le modifiche dal terminale valgono subito, anche con la pagina aperta. L'archivio di `esporta` contiene le chiavi dei
certificati: va custodito come una password.

## Aggiornare

Dalla pagina, «Impostazioni», «Versione e aggiornamenti»: quando c'è una versione nuova compare il pulsante per
installarla. Il server scarica la release da GitHub, ne controlla l'impronta, la installa e controlla che il
servizio riparta; se non riparte rimette la versione di prima. Durante l'aggiornamento i collegamenti si fermano per
circa un minuto.

Dal terminale: scaricare e controllare il file come al passo 1, poi `sudo python3 aprs2tak.py installa`. Indirizzo
e porta della pagina restano quelli di prima (`--da-rete` per renderla di nuovo raggiungibile da altri computer).

## Dentro lo stack takit

Nello stack aprs2tak è il modulo «APRS» della console: si installa, si aggiorna e si disinstalla da lì, con le versioni
provate dallo stack. Differenze rispetto al modo da solo:

- la pagina è `https://aprs.<dominio>/`, dietro al login dello stack, solo per gli amministratori: niente password
  sua;
- il TAK Server è quello dello stack; il certificato di un'organizzazione nuova lo crea la console, che lo registra
  in scrittura nel canale scelto (la pagina propone i canali del TAK Server dello stack);
- gli avvisi li invia la sorveglianza dello stack, con gli altri moduli;
- organizzazioni e certificati sono nei backup dello stack.

Un'installazione da solo non si trasforma in un modulo dello stack e viceversa: prima si disinstalla (i dati
restano), poi si installa nell'altro modo.

## Sicurezza

- Il servizio gira come utente `aprs2tak` senza privilegi, con le protezioni di systemd (file di sistema in sola
  lettura, nessun privilegio aggiuntivo, al massimo 256 MB di memoria). Solo gli aggiornamenti e le richieste alla
  console li esegue un servizio separato da amministratore, su richiesta della pagina e con controlli sul contenuto.
- Password della pagina conservata come impronta (PBKDF2-SHA256, 600 000 iterazioni); dopo 5 tentativi sbagliati
  l'accesso da quell'indirizzo si ferma per 15 minuti. Sessione in un cookie `HttpOnly`, `Secure`, `SameSite=Strict`.
- Ogni collegamento al TAK Server controlla il certificato del server con l'autorità caricata.
- Accesso ad APRS-IS in sola lettura (`pass -1`): la rete non accetta pacchetti da questo collegamento. Il nome di
  accesso è scelto a caso all'installazione (`AT` e sei caratteri), così due installazioni non si disturbano: se si
  cambia, scegliere un nome che non sia il nominativo di una stazione in uso.
- La pagina non carica niente da internet.

## File

| Percorso | Contenuto |
|---|---|
| `/opt/aprs2tak/aprs2tak.py` | il programma (e `precedente.py`, la versione di prima) |
| `/etc/aprs2tak/piattaforma.json` | modo, porta e indirizzo della pagina |
| `/var/lib/aprs2tak/` | organizzazioni, elenchi, certificati, stato |
| `aprs2tak.service`, `aprs2tak-lavori.path` | il servizio e le richieste della pagina |

## Sviluppo

Il programma è diviso in pezzi in `sorgenti/` e nella pagina in `pagina/`; `strumenti/costruisci.py` li unisce in
`dist/aprs2tak.py`, sempre uguale byte per byte a partire dagli stessi sorgenti.

```bash
python3 strumenti/costruisci.py                               # dist/aprs2tak.py e dist/SHA256SUMS
python3 -m unittest discover -s prove -p "prova_*.py" -v      # tutte le prove
```

Le prove installano il programma in una cartella temporanea, con un APRS-IS e un TAK Server finti; quella della
pagina usa Chrome con Playwright, se ci sono. Per una versione nuova: cambiare `VERSIONE`, scrivere la sua sezione in
`NOVITA.md` e portare le modifiche su `main`: se le prove passano, GitHub pubblica la release con `aprs2tak.py` e
`SHA256SUMS`.

## Licenza

[GNU Affero General Public License v3.0](LICENSE). La pagina mostra il collegamento al sorgente, come chiede la
licenza per i programmi usati attraverso la rete.

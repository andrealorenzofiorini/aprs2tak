# Novità

Ogni versione ha qui la sua sezione: quando su `main` cambia `VERSIONE`, GitHub pubblica la release con queste righe,
che la pagina mostra prima di aggiornare.

## 1.0.0

- Prima versione. Riceve da APRS-IS, in sola lettura, le posizioni delle stazioni di una o più organizzazioni e le
  porta sul TAK Server, ciascuna organizzazione nel proprio canale con il proprio certificato.
- Un elenco di nominativi per organizzazione, con l'asterisco per tutti gli SSID di un nominativo, e una zona
  facoltativa. Elenchi lunghi: le organizzazioni con una zona vengono chieste per zona.
- Posizioni normali, compresse e Mic-E (con le emergenze), oggetti e segnaposti, frasi GPS, altitudine, direzione e
  velocità, precisione aggiuntiva (DAO), posizioni approssimate.
- Due modi: da solo, con la sua pagina protetta da password e i certificati caricati dalla pagina; nello stack
  takit, come modulo APRS della console.
- Avvisi email facoltativi (da solo), aggiornamento dalla pagina con controllo dell'impronta e ritorno alla versione
  di prima se il servizio non riparte, backup e ripristino dal terminale.

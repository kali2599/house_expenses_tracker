# House Expenses Tracker

## Description
Web application per tracciare spese domestiche. Interfaccia Flask + SQLite, UI in italiano.

## Features
- **Dashboard** — Riepilogo mensile di entrate, uscite e saldo, analisi sintetica e ultime spese del mese (5 per default, filtro 10/20/50/tutte) e bilancio annuale. Dettaglio dei movimenti per categoria al passaggio del mouse, al focus o al tocco. Inserimento multiplo con categoria, importo e nota.
- **Data Analysis / Tracciamento** — Seleziona uno o piu attributi, visualizza andamento su linea chart + tabella dati.
- **Data Analysis / Confronto** — Griglia mesi multi-selezione, statistiche riassuntive (entrate/uscite/delta), 4 tab: Tabella, Grafici, Analisi per mese, Variazione %.
- **History** — Storico completo con filtri data, modifica ed eliminazione spese.
- **Default spese fisse** — Più spese per categoria, ognuna con importo, descrizione, mese iniziale e scadenza facoltativa (mese finale incluso). Le nuove spese possono partire dal mese corrente o da un mese futuro. Il salvataggio applica le nuove spese del mese corrente una sola volta e aggiorna quelle future. I movimenti già applicati nel mese corrente, i mesi passati e le modifiche manuali nello storico vengono conservati. Il periodo di validità è visibile nel profilo.
- **Change Year** — Cambia anno di lavoro.

## Requisiti
- Python 3.6+
- SQLite3
- Flask (unica dipendenza esterna)
- Docker (opzionale, per containerizzazione)

## Setup (senza Docker)
```bash
git clone <repository-url>
cd house_expenses_tracker
pip install -r requirements.txt
python3 main.py
```

Apri il browser su `http://localhost:8080` e registrati tramite l'interfaccia web.

## Setup con Docker

### Build
```bash
docker build -t house-expenses .
```

### Run — bind su tutte le interfacce (default)
```bash
docker run -d -p 8080:8080 -v house_data:/app/data --name house-expenses house-expenses
```
L'app e' accessibile da:
- `http://127.0.0.1:8080` (localhost)
- `http://<IP_RETE>:8080` (qualsiasi interfaccia di rete dell'host)

### Run — bind su un singolo indirizzo IP
```bash
docker run -d -p 127.0.0.1:8080:8080 -v house_data:/app/data --name house-expenses house-expenses
```
L'app e' accessibile solo da `http://127.0.0.1:8080` (localhost). Nessun accesso dalla rete.

Esempio con IP di rete specifico:
```bash
docker run -d -p 192.168.1.4:8080:8080 -v house_data:/app/data --name house-expenses house-expenses
```
L'app e' accessibile solo da `http://192.168.1.4:8080`.

### Gestione container
```bash
docker logs house-expenses        # log
docker stop house-expenses        # ferma
docker start house-expenses       # riavvia
docker rm -f house-expenses       # rimuovi
```

Il volume Docker `house_data` preserva database e foto profilo tra i restart.

## Struttura
| File | Ruolo |
|---|---|
| `main.py` | Entry point Flask — app creation, secret key, CLI args |
| `routes.py` | Routes, decorators, permission helpers, context processor |
| `config/settings.py` | Costanti: PORT, HOST, MONTHS_INDEX, attributi, paths |
| `db/sql_manager.py` | SQLManager + generate_user_db_sql() — accesso dati SQLite |
| `db/init.sql` | Schema database legacy (default attributes) |
| `utils.py` | Helper: formattazione date, colori |
| `init_app.py` | Inizializzazione — crea dirs, users.db, flask_secret.key |
| `templates/` | Jinja2 HTML templates |
| `static/css/style.css` | CSS |
| `data/` | Database utente e upload (gitignored) |
| `Dockerfile` | Containerizzazione Docker |

## Test di regressione

```bash
python3 -m unittest discover -s tests -v
```

I test usano database temporanei e non modificano i dati dell'applicazione.

All'avvio viene creata la tabella dei token di recupero password. Al primo accesso,
i database utente esistenti vengono aggiornati automaticamente: i trigger conservano
i centesimi, i totali vengono ricalcolati dai saldi delle categorie e le transazioni
di categorie inattive vengono contrassegnate come escluse dal saldo. I centesimi già
persi per arrotondamenti precedenti non possono essere ricostruiti automaticamente.

#! /bin/bash
TOGIT_FOLDER="/home/davide/Documenti/toGit/"
DB_PATH_SRC="/home/davide/Projects/house_expenses_tracker/data/user_data/davide*"
DB_PATH_BACKUP="/home/davide/Documenti/casa/spese_mensili/"

# Backup del database nella cartella Documenti/casa/spese_mensili
echo "[+] Copio i dati dell'utente 'davide' dentro ${DB_PATH_BACKUP}..."
sleep 3
cp ${DB_PATH_SRC} ${DB_PATH_BACKUP}
if [ $? -ne 0 ]; then
    echo "[!] Errore durante la copia del database."
    exit 1
fi
echo -e "\n[OK] Database copiato con successo."
echo -e "---------------------------------------------------------\n\n"

# Copia del database backupato in formato SQl nella folder di push su git
echo "[+] Copio i dati dell'utente 'davide' dentro ${TOGIT_FOLDER}..."
sleep 3
cp -r ${DB_PATH_BACKUP}/* ${TOGIT_FOLDER}
if [ $? -ne 0 ]; then
    echo "[!] Errore durante la copia del database in formato SQL."
    exit 1
fi
echo -e "\n[OK] Database in formato SQL copiato con successo."
echo -e "---------------------------------------------------------\n\n"


# Push su git
DATE=$(date +"%F %H:%M")
echo "[+] Eseguo il push su git ..."
cd ${TOGIT_FOLDER} && git add . && git commit -m "${DATE}" && git push
sleep 3
if [ $? -ne 0 ]; then
    echo "[!] Errore durante il push su git."
    exit 1
fi
echo "[OK] Push su git completato con successo."

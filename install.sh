#!/bin/bash

if [ -z "$1" ]; then
    echo "Usage: bash install.sh envelopes_multi_kraken"
    exit 1
fi

ARGUMENT="$1"
PYTHON_SCRIPT=""

if [ "$ARGUMENT" == "envelopes_multi_kraken" ]; then
    PYTHON_SCRIPT="python3 strategies/envelopes/multi_kraken.py"
else
    echo "Stratégie inconnue."
    exit 1
fi

echo "--- Installation des dépendances ---"
sudo apt-get update
sudo apt install pip -y
sudo apt-get install python3-venv -y

if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi

source .venv/bin/activate
pip install -r requirements.txt

# Ajouter le script au cron launcher si pas déjà présent
if [ -n "$PYTHON_SCRIPT" ]; then
    if ! grep -Fxq "$PYTHON_SCRIPT" 1hcron.sh; then
        echo "$PYTHON_SCRIPT" >> 1hcron.sh
        echo "Script ajouté au lanceur."
    fi
fi

# Configuration du Cronjob (Toutes les heures à xx:00)
# Redirection des erreurs vers cronlog.log pour debug facile
CRON_CMD="0 * * * * /bin/bash $(pwd)/1hcron.sh >> $(pwd)/cronlog.log 2>&1"
(crontab -l 2>/dev/null | grep -v "1hcron.sh"; echo "$CRON_CMD") | crontab -

echo "--- Installation terminée ! ---"
echo "IMPORTANT : Editez le fichier secret.py avec vos clés API Kraken maintenant."

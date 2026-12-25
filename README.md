# ipad-radio

Ein iPad als einfaches Radio: vier Sendertasten und eine Aus-Taste.

- `index.html`: die Radioseite. Sender und Stream-Adressen stehen oben im Skript.
- `symbol.png`: das Symbol für den Home-Bildschirm, gezeichnet in `symbol.svg`.
- `programm_holen.py`: holt die Programmpläne der Sender und schreibt `programm.json`.
- `.github/workflows/programm.yml`: startet das täglich und veröffentlicht die Seite.

rbb 88.8 bietet keinen Tagesplan. Dessen Wochenschema steht fest in `programm_holen.py`
und muss von Hand angepasst werden, wenn der Sender es ändert.

Privates Projekt ohne Verbindung zu den Sendern.

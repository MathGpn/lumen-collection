# Effets sonores Lumen

Huit effets de cloche synthétisés pour Lumen : ouverture, six révélations selon
la rareté et erreur. Aucun enregistrement ou sample externe utilisé.

Régénérer avec `uv run python tools/generate_audio.py`. Le fichier WAV est mono,
16 bits, 22 050 Hz, 8,4 secondes. Howler.js utilise des sprites ; les offsets et
durées sont définis dans `static/game/audio.js` et `tools/generate_audio.py`.

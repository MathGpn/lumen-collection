# Effets sonores Lumen

Huit effets de cloche synthétisés pour Lumen : ouverture, six révélations selon
la rareté et erreur. Aucun enregistrement ou sample externe utilisé.

Régénérer avec `uv run python tools/generate_audio.py`. Le fichier WAV est mono,
16 bits, 22 050 Hz, 8,4 secondes. Howler.js utilise des sprites ; les offsets et
durées sont définis dans `static/game/audio.js` et `tools/generate_audio.py`.

## Musique d’ambiance

Boucle originale de 48 secondes, accords synthétisés sans sample externe.
Régénérer avec `uv run python tools/generate_ambience.py`.
La musique démarre après une interaction et ses réglages sont indépendants
des effets. La position est reprise après navigation avec une brève coupure.

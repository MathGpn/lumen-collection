# Effets sonores Lumen

Huit effets de cloche synthétisés pour Lumen : ouverture, six révélations selon
la rareté et erreur. Aucun enregistrement ou sample externe utilisé.

Régénérer avec `uv run python tools/generate_audio.py`. Le fichier WAV est mono,
16 bits, 22 050 Hz, 8,4 secondes. Howler.js utilise des sprites ; les offsets et
durées sont définis dans `static/game/audio.js` et `tools/generate_audio.py`.

## Musique d’ambiance

Boucle originale de 64 secondes, stéréo 24 kHz : piano doux, nappes chaudes,
mélodie discrète et réverbération. Aucun sample externe.
Régénérer avec `uv run python tools/generate_ambience.py`.
La musique démarre après une interaction et ses réglages sont indépendants
des effets. La navigation interne conserve le document et le lecteur Howler : la musique
continue sans coupure. Le volume et le choix de couper la musique persistent.
Un rechargement complet ou une navigation liée au compte reprend la position.

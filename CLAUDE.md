# Trame sonore — instructions pour Claude Code

Projet individuel du cours 8IAR201 (UQAC). Le pipeline prend un livre du domaine public en anglais et produit, pour chaque chapitre, une boucle musicale d'ambiance instrumentale de 2 à 3 minutes. Claude analyse le livre et agit comme directeur musical; Stable Audio 3 Medium (par l'API fal.ai) génère l'audio; un post-traitement rend chaque piste bouclable.

## Documents de référence

- `docs/plan-realisation.md` : services, jalons, découpage du jalon en cours (section 3.1), budget, contraintes des API. **Fait foi pour la réalisation.**
- `docs/design-projet-trame-sonore.md` : design initial (rôle de chaque étape, esquisses des schémas JSON). En cas de conflit, le plan l'emporte.

Lis la section pertinente avant de commencer une tâche.

## Langue

- Échanges avec moi : en français.
- Code, identifiants, champs JSON, prompts envoyés aux modèles et messages de commit : en anglais.

## Stack

- Python 3.12, géré avec `uv`.
- `anthropic`, `fal-client`, `pydantic` (v2), `python-dotenv`, `typer`, `librosa`, `soundfile`, `numpy`, `gradio`, `mido`, `pytest`.
- Configuration dans `config.toml`, lue avec `tomllib`.
- Demande-moi avant d'ajouter une autre dépendance.

## Commandes

À tenir à jour quand elles changent.

- Installer : `uv sync`
- Tests : `uv run pytest`
- Pipeline : `uv run trame run --book <book_id> [--chapters 1-5] [--steps ...] [--force] [--themes/--no-themes]` (thèmes mélodiques activés par défaut avec Stable Audio)
- Lecteur (bibliothèque, ajout de livres, génération avec confirmation du coût) : `uv run trame player [--book <book_id>] [--port 7860]`
- Prompts musicaux de référence (payant) : `uv run trame reference [--ids A,C] [--force] [--yes]`
- Vérification du client LLM (payant, < 0,01 $) : `uv run trame llm-check [--yes]`
- Thèmes mélodiques d'un livre et leurs variations par chapitre (payant, environ 0,10 $ + 0,04 $ par chapitre, jusqu'au double avec les relances, une seule fois; les aperçus MIDI et WAV sont gratuits) : `uv run trame themes --book <book_id> [--force] [--yes]`
- Archive à remettre, avec les trames finies et sans clé (gratuit; dernier commit seulement) : `uv run trame package [--out dist/TramAI.zip] [--extra <fichier>] [--light]`
- Mesure de la segmentation sur le corpus de référence (gratuit; avec `--arbiter`, les livres douteux sont soumis à l'arbitre, < 0,01 $ chacun) : `uv run trame seg-report [--arbiter] [--yes]`

## Structure

```
src/trame/
  cli.py            # commandes typer
  config.py         # lecture de config.toml et de .env
  pipeline.py       # orchestration et cache des étapes
  schemas.py        # modèles Pydantic des sorties
  costs.py          # journal des coûts
  audio_metrics.py  # mesures automatiques (durée, tempo détecté)
  themes.py         # thèmes mélodiques : degrés de la gamme → notes, transformations, vérifications
  midi.py           # export d'un thème en MIDI (mido)
  synth.py          # aperçu audio d'un thème (numpy)
  theme_previews.py # fichiers à écouter : mélodies, chapitres, évolutions
  theme_guide.py    # pistes d'instrument seul, guide stéréo d'un chapitre, mesure de la mélodie conservée
  tracks.py         # ce que les pistes déjà faites décident (modèle, thèmes)
  package.py        # archive à remettre : application, historique git et trames finies
  looping.py        # coupe en mesures entières et fondu enchaîné (étape 6)
  reference.py      # prompts musicaux de référence (prompts/reference_music.toml)
  library.py        # livres de l'utilisateur : trames finies, ajout
  catalog.py        # catalogue Project Gutenberg : recherche (OPDS), liens, téléchargement
  estimate.py       # estimation du coût d'une trame, affichée avant confirmation
  jobs.py           # génération en arrière-plan lancée depuis le lecteur
  epub.py           # lecture d'un EPUB, mis en forme comme un TXT de Gutenberg
  segment_arbiter.py      # arbitre LLM de la segmentation (Haiku sur le squelette, quand le code doute)
  segmentation_report.py  # mesure de la segmentation (data/segmentation_expected.toml)
  skeleton.py       # squelette des titres possibles et table des matières
  gutenberg.py      # retrait de l'en-tête et de la licence Gutenberg, nettoyage léger
  headings.py       # reconnaissance des titres de chapitres
  prompts.py        # chargement et rendu des prompts
  music_prompt.py   # assemblage du prompt musical (4b) et vérification du vocabulaire
  llm/              # LLMClient (interface) + implémentation Anthropic
  music/            # MusicGenerator (interface) + implémentations fal.ai (Stable Audio, ElevenLabs)
  steps/            # un module par étape : s1_segment, s2a_summaries, s2b_book_analysis,
                    # s3_chapter_analysis, s4a_music_bible, s4b_chapter_plans,
                    # s4c_themes, s4d_theme_variations, s4e_theme_solos (si les thèmes sont activés),
                    # s5_generate, s6_loop
  player/           # lecteur Gradio (app.py) et lecteur de boucle Web Audio (loop_player.*)
prompts/            # <nom>.system.md + <nom>.user.md, variables $nom (string.Template);
                    # gabarits d'un seul fichier : <nom>.txt (ex. music_prompt.txt)
data/books/         # livres d'entrée (.txt)
data/segmentation_expected.toml  # découpage attendu du corpus de référence
runs/<book_id>/     # toutes les sorties d'un livre (ignoré par git)
tests/
```

## Règles d'architecture

- **Une étape = une fonction** qui lit ses entrées sur disque et écrit sa sortie dans `runs/<book_id>/`. Si la sortie existe déjà, l'étape est sautée, sauf avec `--force`. Ne relance jamais une étape payante dont la sortie existe.
- **Sorties de LLM** : toujours par les sorties structurées de Claude, avec un schéma dérivé du modèle Pydantic, puis validées par Pydantic. Documentation : https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- **Prompts** : dans `prompts/`, jamais en dur dans le code. Deux fichiers par prompt (`<nom>.system.md`, `<nom>.user.md`), variables `$nom`.
- **Modèles et paramètres** : dans `config.toml`, jamais en dur. Par défaut : `claude-haiku-5-5` pour l'arbitre de segmentation (étape 1) et l'étape 2a, `claude-sonnet-5-5` pour les étapes 2b, 3, 4a, 4b, 4c et 4d. Effort par étape dans `[llm.effort]`; repli serveur en cas de refus pour Sonnet dans `[llm.fallbacks]`.
- **Interfaces** : le code des étapes appelle seulement `LLMClient` et `MusicGenerator`, jamais un SDK directement.
- **Coûts** : chaque appel payant ajoute une ligne à `runs/<book_id>/costs.jsonl` (étape, modèle, jetons d'entrée et de sortie ou nombre de générations, coût estimé).

## Stable Audio 3 Medium (fal.ai)

- Texte vers audio : `fal-ai/stable-audio-3/medium/text-to-audio` (0,0376 $ par génération, durée de 1 à 380 s).
- Audio vers audio, à partir d'un guide : `fal-ai/stable-audio-3/medium/audio-to-audio` (0,0417 $). `init_noise_level` : une mélodie survit jusqu'à environ 0,67 et disparaît à 0,80 (test T2). Un guide mono donne une piste mono. Thèmes mélodiques : 0,64 pour les pistes d'instrument seul (étape 4e), 0,50 pour la piste finale (étape 5).
- Un livre garde le choix (avec ou sans thèmes) de ses premières pistes : relancer un livre terminé ne paie rien.
- Inpainting : `fal-ai/stable-audio-3/medium/audio-inpainting` (jalon 3 seulement).
- Toujours : `output_format="wav"` (le MP3 ajoute un silence qui brise le bouclage), `enable_prompt_expansion=False`, un `negative_prompt` qui exclut les voix, `duration` d'environ 170 s.
- Aucun paramètre pour le tempo ni la tonalité : ils sont écrits dans le texte du prompt.
- Solution de repli : ACE-Step 1.5 (`fal-ai/ace-step-1.5`), par simple changement de configuration.

## ElevenLabs Music 2.5 (fal.ai)

- Second modèle, choisi dans le lecteur à côté de « Generate audio tracks » (`[music.models.elevenlabs-music-2-5]`).
- Endpoint `elevenlabs/music/v2.5` (sans préfixe `fal-ai/`) : 0,60 $ par minute de sortie **entamée**, d'où des pistes de 120 s (1,20 $).
- Prompt simple, sans `composition_plan` : `force_instrumental=True`, `music_length_ms`. Ni prompt négatif ni graine (la graine exige un plan de composition).
- `output_format="pcm_48000"` : PCM 16 bits brut, emballé en WAV par le code (jamais de MP3).
- Ses pistes s'éteignent sur les ~15 dernières secondes : `loop_trim_end_s = 18` (au lieu de 8 s) avant la coupe de boucle.
- Un livre garde un seul modèle : l'étape 5 refuse de terminer une trame avec un autre modèle que celui de ses premières pistes.

## Secrets et argent

- Les clés sont dans `.env`, qui n'est jamais commité : `TRAME_ANTHROPIC_API_KEY` et `FAL_KEY`. Le code passe la clé Anthropic explicitement au client. N'utilise pas le nom `ANTHROPIC_API_KEY` : si cette variable se retrouve dans l'environnement, Claude Code facture l'API au lieu d'utiliser l'abonnement.
- Les tests n'appellent jamais d'API payante : `LLMClient` et `MusicGenerator` y sont simulés.
- **Avant toute exécution qui appelle une API payante**, annonce le nombre d'appels et le coût estimé, puis attends mon accord.
- Budget total du projet : 60 $.

## Façon de travailler

- Une tâche du plan à la fois. Propose d'abord un plan court; implémente après mon accord.
- Petits commits, un par sous-tâche terminée, avec ses tests.
- Commence par la version la plus simple qui fonctionne de bout en bout; pas d'optimisation prématurée.
- Si une décision de design n'est couverte ni par le plan ni par le design, demande-moi.

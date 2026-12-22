# Guide du dépôt TrameSonore 1.0 (application TramAI)

Ce guide explique chaque dossier et chaque fichier du dépôt : ce qu'il fait, pourquoi il existe et comment il s'articule avec le reste. Il décrit l'état du code au 10 décembre 2026, à la fin du jalon 1.

**Sommaire**

1. [Vue d'ensemble](#1-vue-densemble)
2. [Arborescence annotée](#2-arborescence-annotée)
3. [Fichiers à la racine](#3-fichiers-à-la-racine)
4. [`docs/` : les documents du projet](#4-docs--les-documents-du-projet)
5. [`prompts/` : les textes envoyés aux modèles](#5-prompts--les-textes-envoyés-aux-modèles)
6. [`data/books/` : les livres d'entrée](#6-databooks--les-livres-dentrée)
7. [`runs/` : toutes les sorties](#7-runs--toutes-les-sorties)
8. [`src/trame/` : le code](#8-srctrame--le-code)
9. [`tests/` : les tests](#9-tests--les-tests)
10. [Le parcours d'un livre, de bout en bout](#10-le-parcours-dun-livre-de-bout-en-bout)
11. [Principes de conception](#11-principes-de-conception)
12. [Commandes](#12-commandes)
13. [Où modifier quoi ?](#13-où-modifier-quoi-)
14. [Limites connues et pistes](#14-limites-connues-et-pistes)

---

## 1. Vue d'ensemble

À partir d'un livre du domaine public en anglais, TramAI produit **une boucle musicale d'ambiance instrumentale de 2 à 3 minutes par chapitre**. On peut l'écouter pendant la lecture, et elle tourne sans couture.

Trois acteurs se partagent le travail :

| Acteur | Rôle | Coût |
|---|---|---|
| **Le code Python** | Découpe le livre, assemble les prompts, vérifie tout, rend l'audio bouclable, affiche le lecteur | Gratuit |
| **Claude** (Anthropic) | Lit et analyse le livre, puis agit comme **directeur musical** : il conçoit la partition du livre et le plan de chaque chapitre | Payant, par jeton |
| **Stable Audio 3 Medium** ou **ElevenLabs Music 2.5** (par fal.ai), au choix | Génère l'audio à partir du prompt musical de chaque chapitre | Payant : 0,0376 $ par piste avec Stable Audio (0,0417 $ à partir d'un guide audio), 1,20 $ par piste de 2 min avec ElevenLabs |

Le pipeline compte six étapes, plus trois étapes facultatives pour les thèmes mélodiques (4c à 4e). Chacune lit ses entrées sur disque et écrit ses sorties dans `runs/<book_id>/` :

```
data/books/<livre>.txt
        │
        ▼
 1  segment            découpe en chapitres      (gratuit; Haiku arbitre en cas de doute)
        │
        ▼
 2a summaries          un résumé par chapitre             Claude Haiku
 2b book_analysis      analyse du livre entier            Claude Sonnet
        │
        ▼
 3  chapter_analysis   analyse détaillée de chaque chapitre  Claude Sonnet
        │
        ▼
 4a music_bible        « bible » musicale du livre        Claude Sonnet
 4b chapter_plans      plan musical + prompt par chapitre Claude Sonnet
        │
        ▼
 4c themes             thèmes mélodiques du livre         Claude Sonnet      ┐ avec les thèmes
 4d theme_variations   mélodies réécrites par chapitre    Claude Sonnet      │ mélodiques (par défaut
 4e theme_solos        chaque instrument seul, puis guide Stable Audio 3     ┘ avec Stable Audio)
        │
        ▼
 5  generate           une piste audio par chapitre       Stable Audio 3 (fal.ai)
        │
        ▼
 6  loop               coupe en mesures entières + fondu enchaîné   (gratuit)
        │
        ▼
 runs/<livre>/loops/chapter_NN.wav  ──►  lecteur TramAI (Gradio)
```

On peut lancer ce pipeline de deux façons :
- **en ligne de commande** : `uv run trame run --book <id>`;
- **depuis l'application** (`uv run trame player`), après avoir vu le coût estimé.

---

## 2. Arborescence annotée

```
TrameSonore 1.0/
├── README.md                  guide de remise pour le cours (source)
├── Guide-TramAI.pdf           le même guide, mis en page
├── CLAUDE.md                  instructions de travail pour Claude Code (règles du projet)
├── config.toml                TOUS les réglages : modèles, prix, tempos, bouclage, estimation
├── pyproject.toml             projet Python : dépendances, commande `trame`
├── uv.lock                    versions exactes des dépendances (généré par uv)
├── .python-version            Python 3.12
├── .env                       clés d'API (jamais commité)
├── .env.example               modèle de .env, sans clé
├── .gitignore                 exclut .env, runs/, .venv/...
├── .claude/launch.json        configuration de lancement du lecteur pour l'aperçu de Claude Code
│
├── docs/                      plan, design, recherche, décisions, ce guide
├── prompts/                   textes envoyés à Claude, gabarit du prompt musical, prompts de référence
├── data/books/                livres d'entrée (.txt)
├── data/segmentation_expected.toml   découpage attendu du corpus de référence
├── runs/                      toutes les sorties, un dossier par livre (ignoré par git)
│
├── src/trame/                 le code
│   ├── cli.py                 commandes `trame run | player | themes | package | reference | llm-check | seg-report`
│   ├── config.py              lecture et validation de config.toml et .env
│   ├── pipeline.py            orchestration des étapes et cache sur disque
│   ├── schemas.py             modèles Pydantic de toutes les sorties
│   ├── costs.py               journal des coûts (costs.jsonl)
│   ├── prompts.py             chargement et rendu des prompts
│   ├── epub.py                lecture d'un EPUB, mis en forme comme un TXT de Gutenberg
│   ├── gutenberg.py           retrait de l'en-tête et de la licence Gutenberg
│   ├── headings.py            reconnaissance des titres de chapitres
│   ├── music_prompt.py        assemblage et vérification du prompt musical
│   ├── themes.py              thèmes mélodiques : degrés de la gamme → notes, transformations, vérifications
│   ├── midi.py                export d'un thème en fichier MIDI
│   ├── synth.py               aperçu audio d'un thème (synthèse additive, numpy)
│   ├── theme_previews.py      fichiers MIDI et audio pour écouter les thèmes et leurs variations
│   ├── theme_guide.py         pistes d'instrument seul, guide stéréo d'un chapitre, mesure de la mélodie
│   ├── tracks.py              ce que les pistes déjà faites d'un livre décident pour les suivantes
│   ├── package.py             archive à remettre : application, historique et trames finies, sans clé
│   ├── looping.py             découpe en boucle (mesures + fondu)
│   ├── audio_metrics.py       mesures automatiques (durée, tempo détecté)
│   ├── reference.py           prompts musicaux de référence
│   ├── segment_arbiter.py     arbitre LLM de la segmentation, quand le code doute
│   ├── segmentation_report.py mesure de la segmentation sur le corpus de référence
│   ├── skeleton.py            squelette des titres possibles et table des matières
│   ├── library.py             bibliothèque : livres finis, ajout d'un livre
│   ├── catalog.py             catalogue Project Gutenberg (recherche, liens, téléchargement)
│   ├── estimate.py            estimation du coût d'une trame
│   ├── jobs.py                génération en arrière-plan depuis le lecteur
│   ├── llm/                   interface LLMClient + implémentation Anthropic
│   ├── music/                 interface MusicGenerator + implémentations fal.ai (Stable Audio, ElevenLabs)
│   ├── steps/                 une étape du pipeline par module (s1 à s6)
│   └── player/                application TramAI (Gradio) et lecteur de boucle Web Audio
│
└── tests/                     330 tests pytest, sans aucun appel payant
```

---

## 3. Fichiers à la racine

### `README.md` et `Guide-TramAI.pdf`
C'est le guide de remise du cours : écouter les pistes, lancer l'application, ajouter ses clés, et ce qui a changé depuis la présentation 2. Le PDF est le même texte, mis en page; il est à refaire quand le README change.

### `CLAUDE.md`
Ce sont les instructions que Claude Code lit au début de chaque session. Elles fixent :
- la langue : les échanges en français, le code et les prompts en anglais;
- la pile technique et les commandes;
- les règles d'architecture : une étape = une fonction, des sorties structurées, des prompts hors du code, des réglages dans `config.toml`, des interfaces pour les API;
- les règles sur l'argent : annoncer le coût avant tout appel payant, budget de 60 $;
- la façon de travailler : un plan court d'abord, de petits commits.

C'est le « contrat » de collaboration du projet.

### `config.toml`
C'est **le seul endroit où vivent les réglages** : aucun modèle, prix ni seuil n'est écrit en dur dans le code. Le fichier est lu et validé par `src/trame/config.py`, qui refuse toute clé inconnue ou mal typée.

| Section | Contenu |
|---|---|
| `[paths]` | Dossiers des livres (`data/books`), des sorties (`runs`) et des prompts (`prompts`) |
| `[segment]` | `min_chapter_words = 200` : sous ce seuil, une section au début du livre est prise pour une entrée de table des matières. `arbiter = true` : quand le code doute du découpage, l'arbitre LLM est consulté (moins de 0,01 $ par livre) |
| `[llm]` | `max_tokens` par requête, et `[llm.max_tokens_by_step]` pour les étapes qui en demandent plus |
| `[llm.models]` | Le modèle de chaque étape : **Haiku** pour l'arbitre de segmentation (1), les résumés (2a) et `llm-check`, **Sonnet** pour 2b, 3, 4a et 4b |
| `[llm.effort]` | L'effort de raisonnement de chaque étape (`low` à `max`), qui règle la profondeur de réflexion et le coût |
| `[llm.fallbacks]` | Le repli côté serveur si Sonnet refuse de répondre |
| `[llm.pricing.*]` | Le prix en dollars par million de jetons, en entrée et en sortie, pour chaque modèle |
| `[music_plan]` | Les bornes du directeur musical : tempo de 56 à 84 BPM, plafond d'énergie de 0,7, au plus 90 mots par prompt, prompt négatif de base (voix, percussions, intro, fin, etc.) |
| `[music]` | Le modèle audio par défaut, la durée (170 s), le format **WAV** (jamais MP3, qui ajoute un silence et brise la boucle), pas d'expansion de prompt, une graine fixe (42) |
| `[music.models.*]` | Un bloc par modèle offert dans le lecteur : son nom affiché, son type d'API, son endpoint fal.ai, son prix (par piste, ou par minute entamée pour ElevenLabs) et, au besoin, sa propre durée (120 s pour ElevenLabs) et son propre format (`pcm_48000`) |
| `[loop]` | Le bouclage : 4 temps par mesure, 4 s ignorées au début et 8 s à la fin (18 s pour ElevenLabs, dont les pistes s'éteignent, réglé par `loop_trim_end_s` dans le bloc du modèle), fondu de 1,5 s, recalage sur un temps détecté à 0,5 s près |
| `[themes]` | Les thèmes mélodiques : 8 mesures pour le thème principal, 2 à 4 par motif, 6 motifs au plus, 2 à 16 mesures par variation, 1 mesure de respiration entre deux mélodies. `enabled = true` les met dans le pipeline. Bruit de la passe « instrument seul » (`solo_noise = 0.64`) et de la passe finale (`final_noise = 0.50`), seuils de reprise d'un solo, durée minimale d'une boucle (120 s, en cycles entiers) |
| `[estimate]` | Les jetons moyens par étape, calibrés sur *A Christmas Carol*, qui servent à estimer le coût affiché dans l'app |

### `pyproject.toml` et `uv.lock`
`pyproject.toml` décrit le paquet Python `trame` : ses dépendances (`anthropic`, `fal-client`, `gradio`, `librosa`, `mido`, `numpy`, `pydantic`, `python-dotenv`, `soundfile`, `typer`, et `pytest` pour le développement) et la commande `trame`, qui pointe vers `trame.cli:app`. `uv.lock` fige les versions exactes des dépendances, pour que `uv sync` installe toujours le même environnement.

### `.python-version`
Ce fichier fixe la version de Python : 3.12.

### `.env` (jamais commité)
Il contient les deux clés secrètes :
- `TRAME_ANTHROPIC_API_KEY`;
- `FAL_KEY`.

`.env.example` donne le modèle à copier. Les clés servent seulement à générer : écouter des trames finies n'en demande aucune.

La clé Anthropic ne s'appelle volontairement **pas** `ANTHROPIC_API_KEY`. Si cette variable se retrouvait dans l'environnement, Claude Code facturerait l'API au lieu d'utiliser l'abonnement. Le code passe donc la clé explicitement au client.

### `.gitignore`
Il exclut les secrets (`.env`), toutes les sorties (`runs/`) et les fichiers Python temporaires.

### `.claude/launch.json`
Il dit à Claude Code comment lancer le lecteur (`uv run trame player --port 7860`), pour que Claude puisse le vérifier dans son navigateur intégré. L'application elle-même n'en a pas besoin.

---

## 4. `docs/` : les documents du projet

| Fichier | Rôle |
|---|---|
| `plan-realisation.md` | **Fait foi pour la réalisation** : services, jalons, découpage du jalon en cours, budget, contraintes des API |
| `design-projet-trame-sonore.md` | Le design initial : rôle de chaque étape, esquisses des schémas JSON. En cas de conflit avec le plan, le plan l'emporte |
| `recherche-prompts-musicaux.md` | La recherche sur l'écriture de prompts musicaux : méthode du compositeur, tableaux de traduction des émotions, gabarit du prompt, exemples. Elle a guidé les étapes 4a et 4b |
| `guide-du-depot.md` | Ce guide |

---

## 5. `prompts/` : les textes envoyés aux modèles

Les prompts ne sont **jamais écrits dans le code**, ce qui permet de les modifier et de les relire sans toucher au Python. Il en existe trois formes :

- **Deux fichiers par prompt** : `<nom>.system.md`, qui définit le rôle et les règles, et `<nom>.user.md`, qui contient les données. Les variables s'écrivent `$nom` et sont remplies par `string.Template` (`src/trame/prompts.py`). Ce format a été choisi parce que les accolades du texte d'un livre ou d'un exemple JSON n'ont alors pas besoin d'être échappées.
- **Un seul fichier `.txt`**, pour les gabarits courts.
- **Un fichier `.toml`**, pour les prompts de référence.

| Prompt | Utilisé par | Variables principales | Ce qu'il demande |
|---|---|---|---|
| `segment_arbiter.*` | Étape 1 (Haiku), seulement en cas de doute | le squelette des titres possibles (pas le livre), le découpage proposé, les doutes, la table des matières | Garder le découpage ou donner les lignes du squelette qui commencent chaque unité |
| `summaries.*` | Étape 2a (Haiku) | titre, auteur, numéro et texte du chapitre | Un résumé, les événements clés, les personnages et les lieux |
| `book_analysis.*` | Étape 2b (Sonnet) | titre, auteur, les résumés | Genre, époque, lieux, ton, arc global, personnages avec des identifiants stables (`ebenezer_scrooge`) |
| `chapter_analysis.*` | Étape 3 (Sonnet) | l'analyse du livre, les résumés des chapitres précédents, le texte du chapitre | Le rôle du chapitre dans l'arc, l'humeur de surface et le sous-texte, la tension (0 à 1), le rythme, les personnages présents |
| `music_bible.*` | Étape 4a (Sonnet) | l'analyse du livre, toutes les analyses de chapitres, les bornes de tempo et d'énergie | Le concept sonore, le style, la palette d'instruments, l'harmonie, la tonalité principale, les **leitmotifs** (un instrument par personnage) et l'**arc de la partition** (tonalité, valence et énergie par chapitre) |
| `chapter_plans.*` | Étape 4b (Sonnet) | la bible, l'entrée de l'arc pour ce chapitre, l'analyse du chapitre, le plan du chapitre précédent | Le plan musical du chapitre : centre de gravité, couches de surface et de fond, tonalité, tempo, voix, mots d'humeur, continuité avec le chapitre précédent |
| `themes.*` | Étape 4c (Sonnet) | l'analyse du livre, la bible, et pour chaque chapitre : résumé, lieux, personnages présents, humeur, tonalité | Un thème principal, des motifs pour les éléments significatifs de l'histoire, et les chapitres où on les entend |
| `theme_variations.*` | Étape 4d (Sonnet) | le chapitre, son plan musical, la palette, les mélodies d'origine, leur direction et leurs variations précédentes | Chaque mélodie réécrite pour montrer l'état de ce qu'elle représente : style, techniques, notes, accords, accompagnement |
| `theme_solo_lead.txt`, `theme_solo_backing.txt` | Étape 4e (code) | l'instrument | Le prompt d'une piste d'instrument seul : mélodie ou accompagnement |
| `music_prompt.txt` | Étape 4b (code) | style, tonalité, tempo, voix, humeur, texture, production | Le **gabarit** du prompt envoyé à Stable Audio, rempli par le code et non par Claude |
| `fix_output.txt` | Étapes 1 (arbitre), 4a et 4b | la demande et la réponse précédentes, les problèmes relevés | La relance unique quand le code rejette une réponse, par exemple un nom de personnage ou une négation dans le prompt, ou un prompt trop long |
| `llm_check.*` | `trame llm-check` | un court passage | Un test bon marché de la clé et des sorties structurées |
| `reference_music.toml` | `trame reference` | — | Prompts musicaux fixes (A, B, C…), qui servent de point de comparaison pour la qualité du générateur |

---

## 6. `data/books/` : les livres d'entrée

Un livre est un fichier `<book_id>.txt`, en général un texte brut de Project Gutenberg avec son en-tête et sa licence. L'identifiant `book_id` vient du titre (`little-women`) ; s'il existe déjà avec un texte différent, on ajoute `-2`.

- Un livre arrive ici quand on le **dépose à la main** ou quand on l'**ajoute depuis l'app** : recherche Gutenberg, lien ou fichier joint (`.txt` ou `.epub`). Un EPUB est converti en texte à l'ajout : `epub.py` suit l'ordre de lecture du livre, met un bloc (paragraphe, titre) par paragraphe et place `Title:` et `Author:` en tête, comme dans un TXT de Gutenberg. La segmentation s'applique donc sans changement; elle reste pensée pour les livres de Gutenberg.
- Le design prévoyait un synopsis tiré de Wikipédia pour l'étape 2b. Il n'a pas été inclus : l'analyse du livre repose seulement sur les résumés.

---

## 7. `runs/` : toutes les sorties

Chaque livre a son dossier `runs/<book_id>/`. Il est ignoré par git, parce qu'il contient de l'audio volumineux et des résultats payés; seule la version remise pour le cours, faite avec `trame package`, inclut les trames finies, en audio compressé. **Ne le supprime pas à la légère** : régénérer coûte de l'argent.

```
runs/christmas-carol/
├── chapters.json                 index des chapitres (titre, auteur, avertissements)   ← étape 1
├── chapters/chapter_NN.txt       texte nettoyé de chaque chapitre                        ← étape 1
├── summaries/summary_NN.json     résumé de chaque chapitre                               ← étape 2a
├── book_analysis.json            analyse du livre entier                                 ← étape 2b
├── chapter_analysis/chapter_analysis_NN.json                                             ← étape 3
├── music_bible.json              bible musicale                                          ← étape 4a
├── chapter_plans/chapter_plan_NN.json   plan musical + prompt + prompt négatif           ← étape 4b
├── themes.json                   thème principal, motifs et chapitres où on les entend   ← étape 4c
├── theme_variations/variation_NN.json   mélodies réécrites pour chaque chapitre            ← étape 4d
├── themes/*.mid, *.wav           partitions MIDI et aperçus : mélodies, chapitres, évolutions   ← `trame themes`
├── theme_solos/<instrument>_N.wav (+ .json)   instrument seul, plusieurs prises notées    ← étape 4e
├── theme_guides/chapter_NN.wav (+ .json)      guide stéréo; chapter_NN_<mélodie>.wav : la prise retenue
├── audio/chapter_NN.wav (+ .json)       piste brute générée et sa fiche                  ← étape 5
├── loops/chapter_NN.wav (+ .json)       boucle finale et la façon dont elle a été coupée ← étape 6
└── costs.jsonl                   une ligne par appel payant (étape, modèle, jetons, coût)
```

Deux dossiers spéciaux commencent par `_` et ne sont pas des livres : l'app les ignore.
- `runs/_reference/` contient les pistes des prompts de référence (`trame reference`).
- `runs/_llm_check/` contient le journal de coût de `trame llm-check`.
- `runs/_seg-report/` contient les réponses de l'arbitre et leur coût pour `trame seg-report --arbiter`.

Les fichiers JSON sont lisibles par un humain : c'est la **traçabilité** du projet. On peut ouvrir un plan de chapitre pour comprendre pourquoi la musique sonne ainsi, ou `costs.jsonl` pour savoir ce qu'un livre a coûté.

---

## 8. `src/trame/` : le code

### 8.1 Infrastructure

#### `config.py`
Ce module lit `config.toml` avec `tomllib` et le valide avec des modèles Pydantic **stricts** (`_Strict`) : une faute de frappe dans une clé provoque une erreur claire au lieu d'être ignorée. Il expose l'objet `Config` et des raccourcis :
- `model_for(step)`, `effort_for(step)` et `pricing_for(model)`, qui donnent les réglages de chaque étape;
- `run_dir(book_id)` et `book_path(book_id)`, qui donnent les chemins d'un livre.

`get_secret()` lit les clés dans `.env` avec `python-dotenv`. Les noms des clés sont définis ici (`TRAME_ANTHROPIC_API_KEY`, `FAL_KEY`).

#### `pipeline.py`
C'est le **cœur de l'orchestration**.
- `Step` décrit une étape : son nom, la fonction `outputs(ctx)` qui liste les fichiers qu'elle doit produire, et la fonction `run(ctx)`.
- `RunContext` porte le contexte d'une exécution : le livre, la configuration, les chapitres demandés, l'option `--force` et le journal des coûts.
- `run_step` **saute une étape si toutes ses sorties existent déjà**, sauf avec `--force`. C'est le cache sur disque : on ne paie jamais deux fois. Dans une étape qui produit une sortie par chapitre, `ctx.needs(path)` décide chapitre par chapitre, pour qu'une exécution interrompue reprenne là où elle s'était arrêtée.
- `write_bytes_atomic` et `write_text_atomic` écrivent dans un fichier temporaire, puis le renomment. Ainsi, un fichier de sortie existe soit complet, soit pas du tout : une coupure ne laisse jamais un fichier à moitié écrit qui serait pris pour un résultat valide.
- `parse_chapters("1-3,7")` et `parse_steps(...)` lisent les options de la ligne de commande.

#### `schemas.py`
Ce sont les **modèles Pydantic de toutes les sorties**. Chaque fichier JSON de `runs/` correspond à l'un d'eux.
- `Chapter`, `ChapterIndex` : sortie de l'étape 1.
- `ChapterSummaryOutput` / `ChapterSummary` : sortie de 2a. La version `…Output` est ce que le modèle renvoie; l'autre est ce qu'on enregistre, avec des champs ajoutés par le code.
- `Character`, `BookAnalysis` : sortie de 2b.
- `ChapterAnalysisOutput` / `ChapterAnalysis` : sortie de 3.
- `Motif`, `ScoreArcEntry`, `MusicBibleOutput` / `MusicBible` : sortie de 4a. Des validateurs vérifient que les tempos sont dans l'ordre, que les instruments des leitmotifs sont dans la palette, qu'il y a un seul motif par personnage et que l'arc est en ordre.
- `Voice`, `Continuity`, `ChapterPlanOutput` / `ChapterPlan` : sortie de 4b. Un validateur exige exactement une voix principale.
- `GeneratedTrack` (étape 5) et `LoopInfo` (étape 6).
- `KEYS` : les 24 tonalités permises.

Les fonctions `…_output_for(...)` créent des **modèles dynamiques** propres au livre. Par exemple, les identifiants de personnages et les instruments de la palette deviennent des listes fermées (`Literal`) dans le schéma JSON. Claude ne peut alors physiquement pas inventer un personnage ou un instrument hors de la bible.

#### `costs.py`
C'est le **journal des coûts**, `runs/<book_id>/costs.jsonl`, avec une ligne JSON par appel payant.
- `record_llm` calcule le coût à partir des jetons et des prix de `config.toml`. Il tient compte du cache de prompt : écrire dans le cache coûte ×1,25, le relire ×0,1.
- `record_music` enregistre une génération audio.
- `total()` et `total_by_step()` font les sommes.

#### `prompts.py`
`load_prompt(dir, nom)` charge la paire `.system.md` / `.user.md`. `Prompt.render(**variables)` exige **toutes** les variables : une variable oubliée provoque une erreur au lieu d'un `$nom` envoyé tel quel au modèle. `load_text` charge un gabarit d'un seul fichier `.txt`.

### 8.2 Accès aux services payants (interfaces)

Le code des étapes ne parle **jamais directement** à un SDK. Il passe par deux interfaces, ce qui permet de changer de fournisseur par configuration et de **simuler les API dans les tests**.

#### `llm/` : modèles de langage
- `base.py`
  - `LLMClient.complete(step, system, user, output_type)` fait un appel et renvoie un objet Pydantic validé.
  - `LLMError` est levée en cas de refus, de réponse tronquée ou de sortie invalide.
  - `complete_checked(...)` appelle le modèle, puis lance des **vérifications que le schéma ne peut pas exprimer**, comme l'absence de noms de personnages dans un prompt musical. En cas de problème, il relance **une seule fois** avec `fix_output.txt` et la liste des problèmes. Si la réponse est encore rejetée, l'étape échoue.
- `anthropic.py` : l'implémentation `AnthropicLLMClient`.
  - Elle utilise les **sorties structurées** de Claude : le schéma JSON est dérivé du modèle Pydantic avec `transform_schema`.
  - Elle transmet l'effort de l'étape et, pour Sonnet, le repli côté serveur en cas de refus.
  - Elle reçoit la réponse **en continu** (`stream()`). Sans cela, rien ne circule tant que la réponse n'est pas complète, et certains réseaux coupent une connexion muette après une minute : l'appel peut alors être facturé sans que le journal le sache.
  - Elle valide la réponse **après** avoir inscrit le coût. Ainsi, un appel payé mais invalide apparaît quand même dans le journal. Une réponse coupée en route y figure aussi, sans la partie déjà écrite.
- `__init__.py` : `make_llm_client(config, costs)` construit le client, en lui passant explicitement la clé tirée de `.env`.

#### `music/` : génération audio
- `base.py`
  - `MusicRequest` décrit une demande : prompt, prompt négatif, durée, graine.
  - `GeneratedAudio` décrit le résultat : octets WAV, coût, durée.
  - `MusicGenerator.generate(...)` est l'interface. `inpaint(...)` est prévu pour le jalon 3, afin de réparer les coutures.
- `fal.py`
  - `FalMusicGenerator`, pour Stable Audio 3, traduit la demande en paramètres fal.ai (`output_format="wav"`, `enable_prompt_expansion=False`, etc.). Il appelle l'endpoint configuré, télécharge le WAV et inscrit le coût.
  - `ElevenLabsMusicGenerator`, pour ElevenLabs Music 2.5, envoie un prompt simple avec `force_instrumental` et la durée en millisecondes. Ce modèle n'a pas de prompt négatif (`supports_negative_prompt = False`) et n'accepte pas de graine avec un prompt simple. Il reçoit du **PCM brut** (`pcm_48000`), que `pcm_to_wav` emballe dans un en-tête WAV. Le PCM brut ne dit pas son nombre de canaux : on prend celui dont la durée correspond à la durée demandée. Le coût est calculé à la minute entamée.
- `__init__.py` : `make_music_generator(config, costs)` construit le générateur qui correspond au champ `api` du modèle actif.

### 8.3 Texte : préparer le livre

#### `gutenberg.py`
- `normalize` uniformise le texte : Unicode NFC, pas de BOM, fins de ligne `\n`.
- `extract_metadata` lit le titre et l'auteur dans l'en-tête Gutenberg.
- `strip_boilerplate` ne garde que le corps du livre. Il retire l'en-tête et la licence grâce à une large liste de marqueurs (y compris les anciens formats), ainsi que les crédits de numérisation en tête.
- `clean_chapter_text` fait un nettoyage léger : il retire les mentions `[Illustration]` et les lignes vides en trop.

Ce module s'inspire d'outils existants (c-w/gutenberg et le Standardized Project Gutenberg Corpus), en évitant leurs pièges connus.

#### `headings.py`
Ce module **reconnaît les titres de chapitres**. Il s'inspire de *chapterize* et de *Chapter Captor* (EMNLP 2020).
- `find_candidates` repère toute ligne isolée qui ressemble à un titre :
  - « CHAPTER IV », « Stave I », « Letter 3 », « Chapter the First », ainsi que les formes abrégées ou espacées « CHAP. IV » et « C H A P. IV » (*Tristram Shandy*); après le mot-clé, un chiffre romain mal formé (« XVLIII ») est accepté;
  - « II. THE TITLE »;
  - un chiffre romain ou arabe seul;
  - « BOOK I » ou « PART II », qui sont des niveaux supérieurs.

  Il gère les nombres romains, les nombres écrits en lettres et les ordinaux. Le titre peut se trouver sur la ligne suivante : en capitales sous n'importe quel numéro, ou en minuscules (« Down the Rabbit-Hole ») sous un titre à mot-clé, s'il ne se termine pas comme une phrase.
- `select_headings` ne garde que les titres qui suivent le **format dominant** du livre.
- `sequence_warnings` signale les trous dans la numérotation. Après une partie, la numérotation peut recommencer à 1 ou continuer (*Little Women* : la deuxième partie commence au chapitre 24).
- `parse_heading` lit une ligne seule comme un titre; `skeleton.py` s'en sert pour classer les entrées de la table des matières.

#### `skeleton.py`
Ce module décrit la **structure possible** du livre, sans en lire le texte :
- `find_skeleton` relève le **squelette** : les titres numérotés, plus toute ligne courte et isolée en capitales ou en casse de titre (« Down the Rabbit-Hole »). Une ligne entre guillemets est un dialogue et n'en fait pas partie. Chaque ligne garde sa position, le nombre de mots jusqu'à la suivante et les premiers mots qui la suivent. Le squelette est prévu comme entrée du LLM arbitre (tâche S4), à la place du livre entier.
- `find_contents` lit la **table des matières** sous une ligne « CONTENTS ». Elle s'arrête à un écart plus grand que celui des premières entrées, à une ligne qui n'est ni un titre ni un numéro, ou au début d'une autre liste (« LIST OF ILLUSTRATIONS »). Elle retire les numéros de page et l'italique, réunit « CHAPTER I » et le titre écrit sous lui, et écarte les parties, la préface, les notes, etc.
- `align_contents` retrouve chaque entrée dans le squelette, dans l'ordre, après la table. La comparaison ignore la casse, la ponctuation et une numérotation présente d'un seul côté; le texte peut ajouter un sous-titre ou deux mots (« THE AVU OBSERVATORY » / « IN THE AVU OBSERVATORY »). Il faut retrouver toutes les entrées, sinon l'alignement échoue.

#### `steps/s1_segment.py`, étape 1, gratuite sauf en cas de doute
Elle relie les deux modules précédents : en-tête retiré, titres trouvés, découpe en chapitres. Elle retire la matière finale (THE END, NOTES, INDEX…) et écarte les entrées de table des matières (les sections de moins de `min_chapter_words` avant le premier vrai chapitre). Les titres numérotés sont utilisés, sauf s'ils sont douteux (moins de deux chapitres, trous dans la numérotation) et que la table des matières s'aligne en entier : ses entrées deviennent alors les débuts des chapitres. C'est ce qui découpe les recueils dont les titres n'ont pas de numéro (*A Miscellany of Men*) et ceux dont les nouvelles contiennent des sections numérotées (*The Country of the Blind*). `segment` renvoie aussi la source du découpage (`headings` ou `contents`) et les **doutes** : moins de deux chapitres, trous dans la numérotation, table des matières en désaccord avec les titres, un chapitre qui contient plus de la moitié du livre. S'il y a un doute et que `[segment] arbiter` est activé, `arbitrate` consulte l'arbitre (voir `segment_arbiter.py`) : il garde le découpage du code ou le remplace (source `arbiter`). Si l'arbitre échoue (pas de clé, réseau, réponse rejetée deux fois), le découpage du code est gardé avec un avertissement. L'index enregistre la source (`segmentation`), les doutes et le verdict de l'arbitre (`kept`, `replaced` ou `failed`). Elle écrit `chapters.json` et `chapters/chapter_NN.txt`. Les **avertissements** (chapitre court, numérotation inattendue) sont enregistrés dans l'index et affichés dans l'app.

#### `segment_arbiter.py` : l'arbitre LLM de la segmentation
C'est la partie LLM de la **segmentation hybride**. Haiku reçoit le **squelette**, jamais le livre : une ligne par titre possible, avec le nombre de mots qui suivent, une étoile là où le code commence une unité, et les premiers mots. Il reçoit aussi les doutes et la table des matières. Il répond en sortie structurée : la structure du livre en une à trois phrases, `keep` ou `replace`, et les numéros des lignes qui commencent chaque unité. Le code vérifie la réponse (numéros connus, ordre croissant, au moins deux unités, première unité assez tôt pour couvrir au moins 60 % du livre) et relance une fois avec `fix_output.txt`. Le verdict est mis en cache dans `segment_arbiter.json` avec une empreinte de la demande : la même demande n'est jamais payée deux fois, même avec `--force`. Un appel coûte de 0,0015 $ à 0,0025 $ (7 000 à 18 000 jetons d'entrée).

#### `segmentation_report.py` : mesurer la segmentation
Le fichier `data/segmentation_expected.toml` donne, pour une quinzaine de livres de `data/books/`, le nombre d'unités attendu et deux repères : un texte qui doit se trouver au début de la première et de la dernière unité. Une unité est un chapitre, même quand la numérotation recommence à chaque partie; dans un recueil, c'est une nouvelle ou un essai. Les livres « control » sont bien découpés aujourd'hui et doivent le rester; les livres « hard » sont les cas à corriger. `uv run trame seg-report` segmente chaque livre comme l'étape 1 et affiche un tableau (attendu, obtenu, écart, repères, source du découpage, nombre de doutes) avec un bilan par groupe et la liste des doutes. Avec `--arbiter`, les livres douteux sont soumis à l'arbitre comme à l'étape 1, après confirmation du nombre d'appels (moins de 0,01 $ chacun); ses réponses sont gardées dans `runs/_seg-report/`. C'est une mesure, pas un test : les livres ne sont pas versionnés et les cas difficiles échouent tant que la segmentation n'est pas améliorée.

### 8.4 Analyse littéraire par Claude

L'analyse suit le schéma **« map-reduce »** :
- **(map)** chaque chapitre est résumé séparément, ce qui est bon marché;
- **(reduce)** le livre entier est analysé à partir des résumés;
- chaque chapitre est ensuite réanalysé **en contexte**.

#### `steps/s2a_summaries.py`, étape 2a (Haiku, effort bas)
Elle produit un résumé par chapitre, avec ses événements clés, ses personnages et ses lieux. Haiku suffit pour cette tâche simple et coûte environ 20 fois moins que Sonnet.

#### `steps/s2b_book_analysis.py`, étape 2b (Sonnet)
Elle analyse le livre entier à partir des résumés seulement. Elle établit surtout la **liste des personnages avec des identifiants stables**, que toutes les étapes suivantes réutilisent.

#### `steps/s3_chapter_analysis.py`, étape 3 (Sonnet)
Pour chaque chapitre, elle reçoit son texte complet, l'analyse du livre et les résumés des chapitres précédents. Elle produit :
- le rôle du chapitre dans l'arc;
- l'**humeur de surface** et le **sous-texte**;
- la tension;
- l'évolution de l'humeur à l'intérieur du chapitre;
- le décor;
- les personnages présents, avec leur importance.

Grâce aux modèles dynamiques, les personnages sont restreints à ceux de 2b.

### 8.5 Direction musicale par Claude

#### `steps/s4a_music_bible.py`, étape 4a (Sonnet)
Elle produit la **bible musicale**, c'est-à-dire la conception de la partition entière, comme le ferait un compositeur de film :
- un concept et un point de vue;
- un style et une prise de son communs à tout le livre;
- une palette de 4 à 8 instruments;
- un langage harmonique et une tonalité principale;
- une plage de tempos;
- des **leitmotifs de timbre** : un instrument par personnage, avec la façon dont il évolue au fil du livre;
- les sons exclus, pour éviter les clichés;
- l'**arc de la partition** : pour chaque chapitre, la fonction dramatique, la tonalité, la valence (de sombre à lumineux) et l'énergie, plafonnée à 0,7 parce que c'est une musique de lecture.

`bible_problems` vérifie que l'arc couvre chaque chapitre et qu'aucun nom de personnage ni son exclu n'apparaît dans le style ou la prise de son. Si ce n'est pas le cas, la bible est renvoyée une fois à Claude.

#### `steps/s4b_chapter_plans.py`, étape 4b (Sonnet)
Elle produit un plan musical **par chapitre, dans l'ordre** : le chapitre n reçoit le plan du chapitre n−1, pour garantir la continuité. Chaque plan contient :
- un **centre de gravité** unique pour la boucle;
- une couche de surface et une couche de fond;
- une tonalité et un tempo;
- 2 à 4 voix, dont exactement une principale (*lead*);
- 2 ou 3 mots d'humeur, l'énergie et la texture;
- ce qui est gardé et ce qui change par rapport au chapitre précédent.

**Le prompt final n'est pas écrit par Claude.** Claude remplit des champs musicaux courts, puis le **code assemble** le prompt avec `prompts/music_prompt.txt`, dans l'ordre recommandé par la recherche : genre, instruments, humeur, arrangement, prise de son. `check_plan` rejette le plan s'il contient des mots de l'histoire, une négation ou plus de 90 mots.

#### `steps/s4c_themes.py`, étape 4c (Sonnet) : composer les thèmes
Elle compose, une fois pour tout le livre, un **thème principal** de 8 mesures et au plus 6 **motifs** de 2 à 4 mesures. Un motif ne représente pas forcément un personnage : il peut représenter un groupe, un lieu, un objet ou une idée, pourvu que ce soit significatif dans l'histoire. Claude indique aussi, pour chaque chapitre, les 1 à 3 mélodies qu'on y entend, en ne retenant que les éléments **présents dans ce chapitre**, avec une direction pour l'arrangement.

`themes_problems` vérifie que les durées remplissent exactement les mesures, que l'étendue reste chantable, que les instruments viennent de la palette, qu'un personnage garde l'instrument que la bible lui donne et n'est entendu que dans les chapitres où il est présent, et que chaque motif sert au moins une fois. Trois contrôles évitent un résultat pauvre : à partir de trois motifs, ils ne sont pas tous des personnages; au plus deux motifs ne sont entendus que dans un seul chapitre (un motif est fait pour revenir); et deux mélodies ne se ressemblent pas à 75 % ou plus. En cas de problème, la réponse est renvoyée une fois à Claude. Une réponse utilisable mais faible sur ces trois points n'est jamais perdue : la meilleure des deux est gardée, et la commande affiche ses points faibles.

#### `steps/s4d_theme_variations.py`, étape 4d (Sonnet) : transformer les thèmes
Un thème qui revient n'est pas rejoué dans une autre tonalité : il est **réécrit**, un appel par chapitre. Claude part de l'état de ce que la mélodie représente à ce moment de l'histoire, choisit un style (hymne, berceuse, danse légère, procession…) et combine 2 à 5 techniques : autres accords sous la même mélodie, notes altérées, ornements, fragments, nouveau rythme, autre registre, autre accompagnement. Le catalogue et ses sources sont dans `docs/recherche-transformation-thematique.md`. Chaque chapitre reçoit les variations précédentes de ses mélodies, pour que chaque retour soit nouveau.

`themes.fill_bars` corrige d'abord les petites erreurs de compte (moins d'une mesure), fréquentes chez les modèles, sans repayer un appel. Le code vérifie ensuite les durées et, surtout, que la mélodie reste **reconnaissable** : `themes.identity` aligne la variation sur l'original (contour d'abord, rythme ensuite) et signale un score sous 50 % (une relance, puis un avertissement), sauf si la variation cite exactement l'ouverture du thème.

`trame themes` lance ces deux étapes seules, avec confirmation du coût, et écrit des aperçus.

#### `steps/s4e_theme_solos.py`, étape 4e (payante, fal.ai) : l'instrument seul, puis le guide
Le modèle audio garde une mélodie s'il part d'un guide audio peu bruité, mais il en garde alors aussi le timbre. L'étape fait donc rejouer chaque ligne par un **instrument seul**, avant d'assembler le guide.
1. Le prix d'une piste ne dépend pas de sa durée : une piste par instrument contient ses passages de **tous les chapitres**, joués plusieurs fois. Un long livre en demande davantage.
2. Chaque prise est notée : part des notes entendues pour une mélodie, ressemblance harmonique pour un accompagnement. La meilleure est gardée.
3. Un passage dont la mélodie s'est perdue est repris **une seule fois**, avec une autre graine.
4. Les prises retenues sont placées dans un guide stéréo (niveaux, position, réverbération), répété sur des cycles entiers. Une nappe de synthétiseur reste jouée par notre synthétiseur, sans rien payer.

Chaque piste est enregistrée dès son arrivée, et un passage déjà joué n'est jamais repayé, même si le guide est refait.

#### `themes.py`, `midi.py`, `synth.py` et `theme_previews.py` : des degrés aux fichiers à écouter
- `themes.py` : Claude écrit « 1, 3, 5 » et non « ré, fa, la »; le code place ces **degrés de la gamme** dans la tonalité du chapitre. Il ramène chaque ligne dans l'**étendue réelle de son instrument** (`_RANGES`), par octaves entières pour une mélodie. Il construit aussi les accords (14 qualités, basse au choix) et les 9 accompagnements, et mesure l'identité d'une variation.
- `midi.py` écrit un fichier MIDI, lisible par n'importe quel logiciel de musique; `synth.py` fait un rendu audio simple avec numpy.
- `theme_previews.py` écrit dans `runs/<livre>/themes/`, gratuitement : `melody_<id>` (la mélodie d'origine), `chapter_NN` (l'esquisse d'un chapitre) et `evolution_<id>` (l'original puis toutes ses variations, dans l'ordre du livre).

#### `theme_guide.py` et `tracks.py` : faire suivre une mélodie au modèle audio
- `chapter_passages` donne les lignes d'un chapitre (mélodie et accompagnement, avec leurs instants), `plan_solos` les répartit en pistes d'instrument seul, `score_takes` note les prises et `assemble` construit le guide stéréo. Le modèle donne à sa piste la largeur du guide : `_spread` déphase les deux côtés sans changer leur niveau, et `_to_width` donne la même largeur (0,75) à tous les chapitres.
- `melody_kept` mesure ce qu'il reste de la mélodie dans une piste : part des notes écrites qui sont la hauteur la plus forte à leur moment, comparée au même compte à des moments décalés (le hasard).
- `tracks.uses_themes(ctx)` décide si un livre utilise les thèmes. **Un livre garde le choix de ses premières pistes** : relancer un livre terminé sans thèmes ne paie rien. Sinon, c'est la configuration, et il faut un modèle qui accepte un guide audio (pas ElevenLabs).

#### `music_prompt.py`
Ce module contient les outils de l'étape 4b :
- `banned_terms(book)` liste les noms et alias des personnages, aussi sans article : un modèle audio ne sait que faire de « Scrooge ».
- `find_problems` repère les mots interdits et les **négations** (« no », « without »…). Les modèles audio ont tendance à produire justement ce qu'on nie.
- `assemble(template, bible, plan)` assemble le prompt, avec la voix principale en premier.
- `negative_prompt(base, *extras)` fusionne le prompt négatif de base avec les exclusions de la bible, sans doublons.

### 8.6 Audio

#### `steps/s5_generate.py`, étape 5 (payante, fal.ai)
Elle produit une génération par chapitre, à partir du plan, avec le modèle actif (Stable Audio 3 par défaut, ou ElevenLabs choisi dans l'app) et sa durée. Avant le premier appel payant, elle charge **tous** les plans, pour qu'aucune génération ne soit payée si un plan manque. Elle refuse aussi de terminer un livre avec un autre modèle que celui de ses premières pistes (`existing_model`) : une trame n'utilise jamais deux modèles. Elle utilise la graine fixe de la configuration, ce qui rend chaque piste Stable Audio reproductible. Elle enregistre le WAV en premier, puis la fiche `GeneratedTrack` (prompt, modèle, durée, coût). Avec les thèmes, la génération part du guide du chapitre (audio-to-audio, bruit de 0,50), dont la description est gardée dans la fiche.

#### `looping.py` et `steps/s6_loop.py`, étape 6 (gratuite)
Ils rendent chaque piste **bouclable sans couture** :
1. On ignore 4 s au début et 8 s à la fin, où peuvent se cacher une intro ou un fondu. La marge de fin dépend du modèle qui a produit la piste (lu dans sa fiche) : 18 s pour ElevenLabs, dont les pistes s'éteignent sur les 15 dernières secondes.
2. On cherche les temps avec librosa (`detect_beats`). `fold_tempo` corrige les erreurs d'octave, fréquentes sur la musique d'ambiance : le tempo détecté est souvent le double ou la moitié du vrai.
3. `plan_cut` choisit un nombre **entier de mesures** au tempo demandé, avec un départ recalé sur un temps détecté à 0,5 s près.
4. `apply_cut` referme la boucle avec un **fondu enchaîné à puissance constante** de 1,5 s : le début de la boucle est mélangé à la musique qui suivait la fin, avec une courbe en sinus et cosinus pour éviter un creux de volume.

Une piste avec thèmes suit une autre règle : la boucle est un nombre entier de **cycles de mélodies**, connus par le guide, pour que la jointure ne tombe jamais au milieu d'un thème. L'étape mesure alors la part des notes des thèmes entendues dans la boucle (`melody_heard`).

Le résultat est `loops/chapter_NN.wav`, accompagné de `LoopInfo` (mesures, départ, tempo détecté). L'étape lève `LoopError` si la piste est trop courte pour les réglages.

#### `audio_metrics.py`
`measure(path)` mesure automatiquement la durée et le tempo détecté d'un fichier audio. Il sert aux prompts de référence.

#### `reference.py`
Il gère les **prompts musicaux de référence** (`prompts/reference_music.toml`) : des prompts fixes, générés une fois et mesurés. Ils servent de point de comparaison quand on modifie le générateur ou les réglages. La commande `trame reference` les génère après confirmation du coût et les écrit dans `runs/_reference/`.

### 8.7 L'application TramAI

#### `library.py`
- `BookInfo` décrit un livre : identifiant, titre, auteur, nombre de chapitres, nombre de boucles. La propriété `complete` est vraie s'il y a une boucle par chapitre.
- `generated_books(config, query)` donne les livres dont la trame est **complète**, triés par titre (sans « The », « A » ou « An ») et filtrés par la recherche. C'est la liste de « My books ».
- `add_book(config, text, fallback_title)` enregistre le texte dans `data/books/`, avec un identifiant tiré du titre, puis lance **tout de suite la segmentation**, qui est gratuite. Si la segmentation échoue, le fichier est retiré. Un texte identique déjà présent n'est pas dupliqué.
- `read_upload` lit un fichier joint : un `.epub` passe par `epub.py`; un `.txt` est lu en UTF-8, ou en Latin-1 en dernier recours.

#### `catalog.py`
Il gère le catalogue **Project Gutenberg**, en ne contactant que `gutenberg.org`.
- `search(query, page)` utilise le **flux OPDS** de Gutenberg (XML Atom, lu avec la bibliothèque standard), limité aux livres en anglais (`l.en`), avec 25 résultats par page. Les entrées de navigation (« Authors », « Subjects ») sont ignorées, de même que les nombres de téléchargements affichés à la place d'un auteur.
- `ebook_id_from_url` extrait le numéro du livre d'un lien Gutenberg et refuse tout autre site.
- `download_text(id)` télécharge `cache/epub/<id>/pg<id>.txt`.

#### `estimate.py`
`estimate_cost(config, index)` estime le coût de **toutes** les étapes à partir du nombre de mots de chaque chapitre et des moyennes de `[estimate]`, avec les prix de `config.toml`. La partie audio suit le modèle actif : l'app passe le modèle choisi par `Config.with_music_model`. Elle renvoie le nombre d'appels à Claude, le nombre de générations audio, le coût de Claude, le coût de l'audio et le total. Calibrée sur *A Christmas Carol*, elle donne 0,75 $ pour un coût réel de 0,76 $ sans thèmes, et environ 1,47 $ avec thèmes.

#### `jobs.py`
- `Jobs` lance le pipeline complet **en arrière-plan** (un thread), avec le modèle choisi, quand on clique sur « Generate audio tracks ». Une seule génération peut tourner à la fois par livre. Les erreurs sont conservées pour être affichées, et une génération interrompue peut reprendre sans repayer, grâce au cache.
- `step_progress` lit l'avancement **sur disque**, en unités par chapitre : le `.wav` et le `.json` d'un chapitre comptent pour une seule unité.
- `percent_done` calcule le pourcentage affiché dans la barre de progression.

#### `package.py` : l'archive à remettre
`build_package` écrit une seule archive ZIP qui contient l'application, son historique git et toutes les trames finies.
- Elle part d'un **clone neuf** du dernier commit : rien de ce que git ignore, à commencer par `.env`, ne peut s'y glisser. Tous les fichiers et tout l'historique sont ensuite fouillés; si une clé est trouvée, l'archive n'est pas écrite.
- Les pistes y sont en **FLAC**, sans perte (en Ogg Vorbis avec `--light`). Les pistes brutes et les guides mélangés, qui ne servent qu'au pipeline, sont laissés de côté.
- Le texte d'un livre que Project Gutenberg signale comme protégé (*Metamorphosis*) est exclu. Sa musique et ses analyses sont incluses.
- Le lecteur lit ces pistes compressées (`tracks.audio_file`, `s6_loop.find_loop`). `trame run` refuse de relancer une trame livrée ainsi sans `--force` : sans ses fichiers de travail, tout serait repayé.

#### `player/` : l'interface
- **`app.py`** construit l'application Gradio.
  - **En-tête** : le logo, « Tram**AI** » et le sous-titre « Your books, scored chapter by chapter ».
  - **Onglet « My books »** : une barre de recherche et la liste des trames complètes. Un clic ouvre la page du lecteur, avec un bouton « ← Back », la liste des chapitres, le lecteur de boucle et un bouton **« i »**. Pour un livre avec thèmes, ce bouton révèle d'abord **Chapter themes** et **Book themes** : ce que chaque mélodie représente, comment elle change d'un chapitre à l'autre, et un extrait de chacune, jouée seule. Il révèle aussi le **Chapter musical plan** (`format_plan`) et le **Book musical plan**, c'est-à-dire la bible (`format_bible`).
  - **Onglet « Add a book »** : trois sous-onglets, « Search Gutenberg » (10 résultats à la fois avec « Show more »), « Gutenberg link » et « Upload a file ». Le bouton ✓ prend la couleur d'accent dès qu'un livre est choisi; un clic segmente le livre et ouvre sa page, avec le nombre de chapitres, les avertissements, le menu **Music model**, la case **Melodic themes** (inactive pour ElevenLabs), le bouton « Generate audio tracks » et le coût estimé, qui se met à jour selon ces choix. Le menu et la case se verrouillent dès qu'un livre a des pistes ou une génération en cours. Pendant la génération, une minuterie met à jour la barre de progression et la liste des étapes toutes les 2 s.
  - **Apparence** : thème Gradio cyan (bleu turquoise), colonne centrée d'au plus 960 px, champs sans boîtes grises (`CSS`).
  - **Sécurité** : `launch()` écoute seulement sur `127.0.0.1` (`share=False`), et seul le dossier `runs/` est servi au navigateur (`allowed_paths`).
- **`loop_player.html`, `.css` et `.js`** forment un **lecteur de boucle sur mesure**, inséré dans un `gr.HTML`. Le lecteur audio de Gradio ne bouclait pas proprement : il ajoutait un petit trou à chaque tour.
  - Il utilise l'API **Web Audio** : le fichier est décodé une fois, puis joué par un `AudioBufferSourceNode` avec `loop = true`. La boucle est ainsi **exacte à l'échantillon près**.
  - Il affiche la forme d'onde entière sur un canevas, avec la partie déjà jouée en couleur d'accent; un clic sur la forme d'onde déplace la lecture.
  - Il affiche le temps écoulé et offre un volume dans une bulle, derrière un bouton haut-parleur.
  - Les icônes sont dessinées en SVG, pour être parfaitement centrées.
  - Les clics passent par délégation d'événements et l'état est synchronisé par un `MutationObserver`. Ainsi, quand Gradio remplace le contenu du lecteur, les boutons ne déclenchent pas deux fois la même action.
- **`logo.svg`** est le logo « note-circuit » : une note de musique dont le crochet est un circuit électronique. Il sert aussi d'icône d'onglet.

### 8.8 Ligne de commande : `cli.py`

| Commande | Effet |
|---|---|
| `trame run --book <id> [--chapters 1-5] [--steps a,b] [--force] [--themes/--no-themes]` | Lance le pipeline (étapes payantes comprises) et affiche le coût total du livre. Les thèmes mélodiques sont activés par défaut avec Stable Audio |
| `trame player [--book <id>] [--port 7860]` | Lance l'application TramAI |
| `trame package [--out <zip>] [--extra <fichier>] [--light]` | Fabrique l'archive à remettre (gratuit); `--extra` ajoute un fichier dans `annexes/` |
| `trame reference [--ids A,C] [--force] [--yes]` | Génère les prompts de référence, après confirmation du coût |
| `trame llm-check [--yes]` | Fait un appel minuscule (moins de 0,01 $) pour tester la clé, les sorties structurées et le journal |
| `trame themes --book <id> [--force] [--yes]` | Compose les thèmes d'un livre et leurs variations par chapitre, après confirmation du coût (environ 0,30 $ pour 5 chapitres, jusqu'au double avec les relances), puis écrit les fichiers MIDI et les aperçus. Ce qui existe déjà n'est pas repayé |
| `trame seg-report [--expected <fichier>] [--arbiter] [--yes]` | Mesure la segmentation sur le corpus de référence (gratuit; avec `--arbiter`, les livres douteux sont soumis à l'arbitre, moins de 0,01 $ chacun) |

---

## 9. `tests/` : les tests

Il y a 330 tests, lancés avec `uv run pytest`. **Aucun n'appelle une API payante** : `LLMClient` et `MusicGenerator` y sont remplacés par des simulations (`FakeLLM` dans `fakes.py`, `FakeGenerator` dans `test_audio_steps.py`), et l'audio de test est un son synthétique (`tone()`).

| Fichier | Ce qu'il vérifie |
|---|---|
| `conftest.py` | La fixture `config` : la vraie configuration, avec tous les chemins redirigés vers un dossier temporaire |
| `fakes.py` | `FakeLLM`, qui renvoie des réponses préparées et note chaque appel |
| `test_config.py` | La lecture et la validation de `config.toml`, et la lecture des secrets |
| `test_pipeline.py` | Le cache des étapes, `--force`, la sélection des chapitres et des étapes, les écritures atomiques |
| `test_costs.py` | Le calcul des coûts et le journal |
| `test_prompts.py` | Le chargement des prompts et le refus d'une variable manquante |
| `test_epub.py` | La conversion d'un EPUB (ordre de lecture, titres, métadonnées) et son ajout à la bibliothèque |
| `test_gutenberg.py` | Le retrait de l'en-tête et de la licence, et les métadonnées |
| `test_headings.py` | La reconnaissance des titres (nombres romains, mots, ordinaux, parties) |
| `test_segment.py` | La découpe en chapitres, le recours à la table des matières, les avertissements et les doutes |
| `test_skeleton.py` | Le squelette, la lecture de la table des matières et son alignement sur le texte |
| `test_segment_arbiter.py` | L'arbitre : présentation du squelette, vérification des réponses, appel à l'étape 1 seulement en cas de doute, cache, relance, échec, rapport `--arbiter` |
| `test_segmentation_report.py` | Le fichier du corpus de référence, la comparaison avec le découpage attendu et la commande `seg-report` |
| `test_llm_anthropic.py` | La requête construite pour Claude, les refus, les troncatures, la journalisation avant validation |
| `test_music_fal.py` | Les paramètres envoyés à fal.ai et la journalisation du coût |
| `test_analysis_steps.py` | Les étapes 2a, 2b et 3 avec `FakeLLM` |
| `test_music_steps.py` | Les étapes 4a et 4b : assemblage du prompt, relance après rejet, mots interdits |
| `test_theme_guide.py` | Les pistes d'instrument seul, le guide stéréo d'un chapitre et la mesure de la mélodie conservée |
| `test_theme_solos.py` | L'étape 4e (une piste par instrument, reprise unique, rien de repayé), puis la génération guidée, la boucle et l'affichage des thèmes |
| `test_themes.py` | Les thèmes en symbolique : degrés, accords, accompagnements, mesure d'identité, vérifications, fichier MIDI, aperçu audio |
| `test_theme_steps.py` | Les étapes 4c et 4d : contenu des prompts, relance après rejet, cache, aperçus et commande `trame themes` |
| `test_audio_steps.py` | Les étapes 5 et 6 : génération simulée, bouclage, longueur exacte en mesures |
| `test_reference.py` | Les prompts de référence |
| `test_library.py` | La bibliothèque, le catalogue Gutenberg (avec des réponses simulées, sans réseau), l'estimation du coût et les générations en arrière-plan |
| `test_player.py` | Le lecteur : liste des chapitres, vue d'un chapitre, forme d'onde, plan du livre, construction de l'app |
| `test_package.py` | L'archive : le lecteur la lit une fois décompressée, aucune clé n'y entre (fichiers, historique, sorties), les textes protégés restent dehors |
| `test_cli.py` | Les commandes de la ligne de commande |

---

## 10. Le parcours d'un livre, de bout en bout

Prenons *Alice's Adventures in Wonderland*, ajouté depuis l'app.

1. **Recherche** : « alice » dans « Search Gutenberg ». `catalog.search` interroge le flux OPDS et affiche les 10 premiers résultats en anglais.
2. **Ajout** : on choisit le livre, puis on clique sur ✓. `catalog.download_text(11)` télécharge le texte, et `library.add_book` l'enregistre sous `data/books/alice-s-adventures-in-wonderland.txt`, puis lance l'**étape 1**. La page du livre affiche « 12 chapters found » et le coût estimé (`estimate.py`, environ 1,60 $).
3. **Génération** : un clic sur « Generate audio tracks » démarre `jobs.Jobs.start`, qui lance tout le pipeline dans un thread :
   - **2a** : 12 résumés (Haiku);
   - **2b** : l'analyse du livre (Sonnet), avec ses personnages comme `alice`, `white_rabbit`, etc.;
   - **3** : 12 analyses de chapitres en contexte (Sonnet);
   - **4a** : la bible, par exemple un ensemble de chambre « bright, bell-like and woody », avec un instrument par personnage et l'arc des tonalités;
   - **4b** : 12 plans, dans l'ordre. Le code assemble chaque prompt et le vérifie; s'il est rejeté, il est renvoyé une fois à Claude;
   - **5** : 12 générations Stable Audio de 170 s (12 × 0,0376 $);
   - **6** : 12 boucles en mesures entières, refermées par un fondu.

   Chaque appel payant ajoute une ligne à `runs/…/costs.jsonl`. La barre de progression lit l'avancement sur disque.
4. **Écoute** : le livre apparaît dans « My books ». On choisit un chapitre, et le lecteur Web Audio joue `loops/chapter_NN.wav` en boucle exacte. Le bouton « i » montre le plan du chapitre et la bible du livre.

---

## 11. Principes de conception

| Principe | Comment il est appliqué | Pourquoi |
|---|---|---|
| **Une étape = une fonction, avec ses entrées et ses sorties sur disque** | `steps/`, `pipeline.py` | Chaque étape se teste, se relance et s'inspecte séparément |
| **Cache : on ne paie jamais deux fois** | `run_step`, `ctx.needs`, écritures atomiques | Une exécution interrompue reprend sans repayer |
| **Sorties structurées et validées** | Sorties structurées de Claude, schémas Pydantic dérivés, modèles dynamiques (`Literal`) | Aucune réponse en texte libre à décortiquer; impossible d'inventer un personnage ou un instrument |
| **Vérifications par le code + une relance** | `complete_checked`, `find_problems`, `fix_output.txt` | Certaines règles (mots interdits, négations, longueur) ne s'expriment pas dans un schéma |
| **Prompts hors du code** | `prompts/` | On les relit et on les modifie sans toucher au Python |
| **Réglages hors du code** | `config.toml`, validé strictement | Changer de modèle, de prix ou de seuil sans modifier le code |
| **Interfaces pour les services payants** | `LLMClient`, `MusicGenerator` | Changer de fournisseur et simuler les API dans les tests |
| **Traçabilité des coûts** | `costs.jsonl`, `estimate.py`, confirmation avant tout appel payant | Le budget est de 60 $ |
| **Le code assemble, Claude décide** | Le prompt musical est assemblé par `music_prompt.assemble` | Garder un ordre et un vocabulaire fiables pour le modèle audio |
| **Local et sobre** | App sur `127.0.0.1`, aucune dépendance superflue (ni LangChain ni MCP) | Sécurité, simplicité, contrôle |

---

## 12. Commandes

| Action | Commande |
|---|---|
| Installer | `uv sync` |
| Tester | `uv run pytest` |
| Lancer l'application | `uv run trame player --port 7860`, puis ouvrir `http://127.0.0.1:7860` |
| Pipeline en ligne de commande | `uv run trame run --book christmas-carol` |
| Refaire une étape | `uv run trame run --book christmas-carol --steps loop --force` |
| Vérifier la clé Claude | `uv run trame llm-check` |
| Prompts de référence | `uv run trame reference --ids A,C` |
| Mesurer la segmentation | `uv run trame seg-report` |
| Composer et écouter les thèmes | `uv run trame themes --book christmas-carol` |
| Générer un livre sans thèmes | `uv run trame run --book <id> --no-themes` |

---

## 13. Où modifier quoi ?

| Je veux… | Où |
|---|---|
| Changer de modèle Claude ou l'effort d'une étape | `config.toml`, sections `[llm.models]` et `[llm.effort]` |
| Mettre à jour un prix | `config.toml`, sections `[llm.pricing.*]` et `[music.models.*]` |
| Changer la plage de tempos, le plafond d'énergie, la longueur des prompts | `config.toml`, section `[music_plan]` |
| Changer la durée des pistes ou la graine | `config.toml`, section `[music]` |
| Régler le bouclage (fondu, marges) | `config.toml`, section `[loop]` |
| Modifier ce qu'on demande à Claude | `prompts/<étape>.system.md` et `.user.md` |
| Changer la forme du prompt musical | `prompts/music_prompt.txt` (et `music_prompt.assemble`) |
| Ajouter un champ à une analyse ou à un plan | `schemas.py`, puis le prompt correspondant et, au besoin, l'affichage dans `player/app.py` |
| Améliorer la reconnaissance des chapitres | `headings.py`, `skeleton.py`, `steps/s1_segment.py`, `segment_arbiter.py` et `prompts/segment_arbiter.*`; mesurer avec `uv run trame seg-report [--arbiter]` |
| Ajouter un modèle audio | Une section `[music.models.<nom>]` dans `config.toml` (il apparaît alors dans le menu du lecteur); si son API diffère, une nouvelle valeur de `api` et une sous-classe de `FalMusicGenerator` dans `music/fal.py` |
| Régler les thèmes mélodiques (activation, bruit, reprises) | `config.toml`, section `[themes]`, et `prompts/theme_solo_*.txt` |
| Modifier l'interface | `player/app.py` (mise en page, CSS, thème) et `player/loop_player.*` (lecteur) |
| Recalibrer l'estimation du coût | `config.toml`, section `[estimate]` |

---

## 14. Limites connues et pistes

- **Segmentation** : elle est hybride. Le code utilise les titres numérotés et, quand ils sont douteux, la table des matières; s'il doute encore, Haiku arbitre sur le squelette. Sur le corpus de référence, les 14 livres sont bien découpés (7 témoins, 7 cas difficiles), dont *The Book of Enoch* grâce à l'arbitre. L'arbitre reste un LLM : sa réponse peut varier d'un appel à l'autre (trois appels identiques sur *Enoch*), et dans une anthologie de romans abrégés il choisit les chapitres plutôt que les romans. Les **sauts de ligne doublés** des livres téléchargés avant la tâche S2 (les fins de ligne `\r\n` de Gutenberg, réécrites sous Windows) sont corrigés : `add_book` enregistre maintenant une seule fin de ligne, et `read_book_file` répare les anciens fichiers à la lecture. Les livres déjà segmentés gardent leur découpage, puisque l'étape 1 est en cache et que les étapes payées en dépendent. `uv run trame seg-report` mesure les progrès sur le corpus de référence. Les pistes sont discutées dans la conversation de conception : structure HTML ou EPUB de Gutenberg, table des matières, LLM arbitre sur un « squelette », regroupement en unités musicales.
- **Qualité audio** (jalon 3) :
  - le niveau baisse vers la fin des pistes brutes, et le volume varie dans certaines pistes;
  - certains prompts dépassent la limite de mots et sont relancés;
  - la réparation des coutures par *inpainting* (`MusicGenerator.inpaint`) est prévue mais pas encore faite.
- **Tempo** : Stable Audio n'a pas de paramètre de tempo; il est seulement écrit dans le prompt. La détection par librosa est imparfaite sur la musique d'ambiance, ce qui explique `fold_tempo`.
- **Prompt négatif** : il est probablement sans effet sur le modèle distillé. Les exigences importantes sont donc aussi formulées positivement dans le prompt.
- **Solution de repli audio** : ACE-Step 1.5, mentionné dans CLAUDE.md, n'est pas encore intégré. Il faudrait traduire ses paramètres dans `music/fal.py`.

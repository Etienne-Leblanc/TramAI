# Design du projet — Trame sonore générée pour les chapitres d'un livre

- **Cours** : 8IAR201 — IA générative et ses applications (UQAC)
- **Auteur** : Étienne Leblanc (projet individuel)
- **Date du design** : 2026-10-28
- **Statut** : design validé. La présentation 1 porte sur ce design; un prototype fonctionnel sera présenté plus tard dans la session.

---

## 1. Résumé

L'application prend en entrée un livre du domaine public en anglais et produit une piste musicale par chapitre : une boucle instrumentale d'ambiance de 2 à 3 minutes, que le lecteur fait jouer pendant qu'il lit ce chapitre.

Un LLM (Claude) analyse le livre et chaque chapitre, puis agit comme directeur musical : il rédige une bible musicale pour tout le livre et un plan musical par chapitre. Un modèle de génération musicale open source (ACE-Step 1.5) produit ensuite l'audio, qu'un post-traitement rend bouclable.

Trois fils conducteurs assurent la continuité d'un chapitre à l'autre : un instrument par personnage principal (principe de *Pierre et le loup* de Prokofiev), un arc d'intensité calculé sur tout le livre et, en bonus, un thème musical récurrent.

---

## 2. Problématique

Beaucoup de lecteurs écoutent de la musique d'ambiance en lisant, mais cette musique n'a aucun lien avec l'histoire.

| Solution existante | Fonctionnement | Limite |
| --- | --- | --- |
| Booktrack | Musique et effets synchronisés à un livre numérique, selon la vitesse de lecture | Trames créées par des humains, donc coûteuses : une composition sur mesure coûte environ 100 $ US la minute, soit plus de 60 000 $ pour un livre audio de 10 h (estimation rapportée par l'équipe PAGES) |
| Muzify | Un LLM recommande une playlist Spotify pour un livre | Chansons existantes, une seule playlist pour tout le livre |
| PAGES (ICCC 2024) | Prototype universitaire : un LLM analyse des segments de texte, MusicGen génère la musique | Segment par segment : aucune cohérence entre les chapitres (remise à zéro à chaque chapitre) et aucun rôle de directeur ou de planificateur musical |

**Le manque** : une solution abordable avec une musique originale, adaptée à chaque chapitre et cohérente sur tout le livre.

**Note sur les coûts** : PAGES ne chiffre que le coût humain, et cette estimation vient d'une recherche Google informelle (à présenter comme un ordre de grandeur). PAGES ne donne aucun coût pour sa solution automatisée, seulement une vitesse (« 3x real-time »). Estimation propre au projet : environ 2 à 4 cents par minute de musique originale (Claude + GPU), pour un livre de 30 chapitres avec des boucles de 2,5 min.

---

## 3. Objectif, public cible et portée

- **Objectif** : générer automatiquement une trame sonore d'ambiance, chapitre par chapitre, cohérente à l'échelle du livre.
- **Public cible, version 1** : les lecteurs de livres numériques ou papier.
- **Public cible, versions futures** : plateformes de livres audio et éditeurs.
- **Langue de travail** : anglais (livres, prompts, champs JSON). La présentation orale est en français.
- **Corpus de test** : plusieurs livres du domaine public en anglais (Project Gutenberg), dont au moins un livre peu connu.

---

## 4. Décisions de design

| Sujet | Décision | Raison |
| --- | --- | --- |
| Format d'entrée | EPUB ou TXT d'abord; PDF en extension | Les EPUB séparent déjà les chapitres; le PDF est bruité (en-têtes, numéros de page, césures) |
| Synopsis | Résumé d'intrigue de Wikipédia, entrée optionnelle | Écrit par un humain, plus riche. Les résumés de Gutenberg sont automatiques et ne couvrent que les ~12 000 premiers caractères |
| Stratégie d'analyse | Map-reduce : résumer chaque chapitre, puis analyser le livre à partir des résumés | Évite d'envoyer tout le livre en un seul appel; plus fiable pour les chapitres du milieu |
| LLM | Claude via l'API : Haiku 5.5 pour les résumés, Sonnet 5.5 pour l'analyse et la planification | Qualité sur les textes longs, coût faible. Modèle local possible plus tard |
| Format des sorties | JSON structuré imposé par schéma (`output_config.format`), validé avec Pydantic | Aucune erreur d'analyse de JSON, champs typés |
| Granularité | Une piste bouclée par chapitre (v1) | Simple; granularité par scène prévue plus tard |
| Durée des boucles | 2 à 3 minutes | Compatible avec ACE-Step et Stable Audio; limite la répétition perçue |
| Style musical | Ambiance instrumentale, sans voix, texture constante | Ne distrait pas de la lecture; tolère mieux la répétition |
| Planification | Bible musicale globale + arc d'intensité, puis plan par chapitre | Cohérence globale avec liberté par chapitre |
| Bible vs chapitre | Les deux sont fournis au plan de chapitre, qui compose librement | Choix de l'auteur : la bible n'est pas un gabarit dont on mesure des écarts |
| Personnages | MVP : un instrument par personnage. Bonus : un motif MIDI | Continuité entre chapitres |
| Contexte global | Deux champs distincts : ambiance de surface et sous-texte narratif | La musique reflète le chapitre, mais le contexte du livre peut nuancer la perception |
| Modèle musical | ACE-Step 1.5 (après un test comparatif) | Open source (MIT), 10 s à 10 min, modes repaint et cover |
| Bouclage | Coupe sur les mesures + fondu enchaîné; réparation de la jointure par repaint si nécessaire | Indépendant du modèle, simple |
| Thème principal | Bonus, si le temps le permet; alimenté par la bible musicale | Réalisme pour un projet individuel; cohérence avec les instruments et la palette |
| Catégories de composants | Entrée, code, LLM, modèle musical, traitement audio | Distinguer le modèle génératif des applications de traitement audio (bouclage, lecture) |
| Continuité | Instrument par personnage, arc d'intensité, position du chapitre dans l'arc narratif, lien avec le chapitre précédent | Cohérence musicale à l'échelle du livre |
| Validation humaine | Aucune en v1; la bible est sauvegardée en JSON | Traçabilité; modifiable à la main pendant les tests |
| Interface | Petit lecteur web (Gradio ou Streamlit) | Sert aussi de démo |

---

## 5. Architecture du pipeline

Vue d'ensemble : trois phases, sept étapes, et une branche bonus. Le diagramme de la présentation suit ce flux en serpentin : la phase 1 de gauche à droite, la phase 2 de droite à gauche, puis la phase 3.

### Catégories de composants

| Catégorie | Composants |
| --- | --- |
| Entrée | Livre (EPUB ou TXT), synopsis Wikipédia |
| Code | Segmentation |
| LLM (Claude) | Résumés, analyse du livre, analyse des chapitres, bible musicale, plan du chapitre, thèmes et motifs (bonus) |
| Modèle musical | Génération musicale (ACE-Step 1.5) |
| Traitement audio | Bouclage (librosa, coupe + fondu), lecteur |

### Flux de données (source ──donnée──► destination)

```
Livre (EPUB/TXT)          ──fichier──────────────────► [1 Segmentation · code]
[1 Segmentation]          ──chapitres────────────────► [2a Résumés · LLM]
[2a Résumés]              ──résumés──────────────────► [2b Analyse du livre · LLM]
Synopsis Wikipédia        ──synopsis─────────────────► [2b Analyse du livre]
[2b Analyse du livre]     ──JSON du livre────────────► [3 Analyse des chapitres · LLM]
[3 Analyse des chapitres] ──analyses─────────────────► [4a Bible musicale + arc · LLM]
[3 Analyse des chapitres] ──analyse du chapitre──────► [4b Plan du chapitre · LLM]
[4a Bible musicale]       ──bible────────────────────► [4b Plan du chapitre]
[4a Bible musicale]       ──bible────────────────────► [Bonus Thèmes et motifs MIDI · LLM]
[4b Plan du chapitre]     ──prompt───────────────────► [5 Génération musicale · modèle musical]
[Bonus Thèmes et motifs]  ──motifs rendus en audio───► [5 Génération musicale]
[5 Génération musicale]   ──audio────────────────────► [6 Bouclage · traitement audio]
[6 Bouclage]              ──boucles──────────────────► [7 Lecteur · traitement audio]
```

### Phase 1 — Analyse textuelle (Claude)

**Étape 1 — Ingestion et segmentation** (code, sans LLM)
- Entrée : un fichier EPUB ou TXT.
- Traitement : retrait de l'en-tête et de la licence Gutenberg; détection des chapitres (structure EPUB, ou expressions régulières sur « CHAPTER », chiffres romains, etc.); nettoyage du texte.
- Sortie : une liste ordonnée de chapitres, un fichier texte nettoyé par chapitre.

**Étape 2a — Résumés des chapitres** (Claude Haiku, appels parallèles)
- Entrée : le texte d'un chapitre.
- Sortie : un résumé court par chapitre (événements, personnages présents, lieu).
- Peut passer par l'API Batch (prix réduit de moitié).

**Étape 2b — Analyse du livre** (Claude Sonnet)
- Entrée : tous les résumés + le synopsis Wikipédia (s'il existe).
- Sortie : `book_analysis.json` — ton, genre, époque, lieux, arc narratif global, et la liste des personnages avec identifiants stables et alias.

**Étape 3 — Analyse des chapitres** (Claude Sonnet, un appel par chapitre)
- Entrée : texte du chapitre + `book_analysis.json` + résumés des chapitres précédents.
- Sortie : `chapter_analysis_NN.json` — position du chapitre dans l'arc narratif du livre, lien avec le chapitre précédent, ambiance de surface, sous-texte narratif, tension (0-1), arc à l'intérieur du chapitre, lieu, rythme narratif, personnages présents avec score d'importance.

### Phase 2 — Planification musicale (Claude)

**Étape 4a — Bible musicale et arc d'intensité** (un seul appel, vue sur tout le livre)
- Entrée : `book_analysis.json` + toutes les analyses de chapitres.
- Sortie : `music_bible.json` :
  - **invariants** (non négociables) : instrumental sans voix, correspondance personnage → instrument, pas d'intro ni de finale (pour le bouclage);
  - **repères modifiables** : palette d'instruments, tonalité de base, plage de tempo, genre ou production;
  - **arc d'intensité** : une intensité cible par chapitre, normalisée sur tout le livre (le vrai climax reçoit le maximum).
- Pourquoi une passe globale : planifié isolément, chaque chapitre se jugerait « intense ».

**Étape 4b — Plan de chaque chapitre** (un appel par chapitre, parallélisable)
- Entrée : `music_bible.json` + l'intensité cible du chapitre + `chapter_analysis_NN.json` + le plan du chapitre précédent (pour éviter les ruptures).
- Sortie : `chapter_plan_NN.json` — tonalité, tempo, intensité, instruments, rôle des personnages, éléments de continuité avec le chapitre précédent, couleur du sous-texte, `justification` de tout écart par rapport aux repères, et le prompt final en anglais. La position du chapitre dans l'arc narratif se traduit dans l'intensité et dans le prompt.

### Phase 3 — Génération audio (GPU) et traitement audio

L'étape 5 relève de la catégorie « modèle musical »; les étapes 6 et 7 relèvent de la catégorie « traitement audio » (applications classiques, sans IA générative).

**Étape 5 — Génération musicale** (modèle musical)
- Modèle : ACE-Step 1.5, mode text-to-music, instrumental.
- Durée : 2 à 3 minutes, un peu plus longue que la boucle visée pour permettre la coupe.

**Étape 6 — Bouclage** (traitement audio)
1. Le prompt impose un tempo fixe, une texture constante, sans intro ni fondu.
2. Détection du tempo et des temps (librosa).
3. Coupe à un nombre entier de mesures.
4. Fondu enchaîné à puissance constante de la fin vers le début (1-2 s).
5. Si la jointure reste audible : décalage de l'audio de moitié pour placer la jointure au milieu, puis régénération de cette zone avec le mode repaint d'ACE-Step.

**Étape 7 — Lecteur** (traitement audio)
- Interface web simple (Gradio ou Streamlit) : choix du chapitre, lecture en boucle, volume.

### Bonus — Thèmes et motifs MIDI

- Entrée : `music_bible.json` (instruments des personnages, palette, tonalité de base, tempo). Le thème est donc cohérent avec la bible.
- Le LLM compose un thème principal et un motif par personnage sous forme symbolique (MIDI ou notation ABC, environ 8 mesures).
- Les motifs sont transformés symboliquement par chapitre (passage en mineur, ralenti, transposition), rendus en audio par un synthé simple, puis donnés comme condition mélodique au modèle (MusicGen-Melody, ou ACE-Step en mode cover).
- Une condition mélodique par génération : pour combiner plusieurs motifs, composer une esquisse MIDI du chapitre.

---

## 6. Schémas JSON (esquisses)

Les champs sont en anglais. Ces esquisses seront finalisées pendant le prototype.

### book_analysis.json

```json
{
  "title": "Pride and Prejudice",
  "genre": "romance, social comedy",
  "era": "England, early 19th century",
  "settings": ["Longbourn", "Netherfield", "Pemberley"],
  "tone": "witty, ironic, warm",
  "global_arc": "misjudgment and pride give way to mutual understanding",
  "characters": [
    {"id": "elizabeth", "name": "Elizabeth Bennet", "aliases": ["Lizzy", "Eliza", "Miss Bennet"], "role": "protagonist"},
    {"id": "darcy", "name": "Fitzwilliam Darcy", "aliases": ["Mr. Darcy"], "role": "male lead"}
  ]
}
```

### chapter_analysis_NN.json

```json
{
  "chapter": 34,
  "arc_position": {"chapter_of": "34 of 61", "role": "turning point, first peak of tension"},
  "link_to_previous": "chapter 33: Elizabeth learns Darcy separated Jane and Bingley; her anger builds",
  "surface_mood": ["tension", "indignation"],
  "narrative_undertone": "unresolved attraction beneath the conflict",
  "tension": 0.8,
  "intra_chapter_arc": "restrained tension rising to open confrontation",
  "setting": "Hunsford parsonage, evening",
  "narrative_pace": "slow, dialogue-driven",
  "characters_present": [
    {"id": "elizabeth", "importance": 1.0},
    {"id": "darcy", "importance": 0.9}
  ]
}
```

### music_bible.json

```json
{
  "invariants": {
    "instrumental_only": true,
    "no_intro_no_outro": true,
    "character_instruments": {"elizabeth": "solo piano", "darcy": "cello"}
  },
  "defaults": {
    "palette": ["piano", "string quartet", "harp", "light woodwinds"],
    "base_key": "G major",
    "tempo_range_bpm": [60, 100],
    "style": "intimate chamber ambient, Regency-era color"
  },
  "intensity_arc": [{"chapter": 1, "target": 0.2}, {"chapter": 34, "target": 0.85}]
}
```

### chapter_plan_NN.json

```json
{
  "chapter": 34,
  "key": "D minor",
  "tempo_bpm": 68,
  "intensity": 0.85,
  "lead_characters": ["elizabeth", "darcy"],
  "instrumentation": ["solo piano (Elizabeth)", "cello (Darcy)", "sustained string pads"],
  "continuity": "keeps the string pads of chapter 33",
  "undertone_color": "a brief warm major-chord color",
  "justification": "Departs from the default major key: open conflict between the two leads at the book's first turning point.",
  "prompt": "Instrumental chamber ambient, D minor, 68 BPM, a dramatic turning point at high but restrained intensity, restless solo piano in dialogue with a low expressive cello, sustained string pads carried over from the previous chapter, a brief warm major-chord color, constant texture, seamless loop, no vocals"
}
```

---

## 7. Personnages et instruments

- L'analyse du livre crée la liste des personnages avec un identifiant stable et leurs alias (« Elizabeth », « Lizzy », « Miss Bennet »). Les analyses de chapitres y font référence par identifiant, sinon on obtient des doublons.
- La bible assigne un instrument par personnage principal, une seule fois pour tout le livre (invariant).
- Le plan de chapitre retient 1 ou 2 personnages dominants : un modèle texte-vers-musique respecte bien 2 ou 3 instruments, pas 6.
- Les instruments choisis restent compatibles avec une ambiance discrète (éviter, par exemple, un cuivre soliste envahissant).

---

## 8. Ambiance du chapitre et contexte global

- **`surface_mood`** : l'ambiance vécue dans le chapitre lui-même. Elle détermine l'humeur dominante de la musique.
- **`narrative_undertone`** : la façon dont le contexte du livre (y compris les chapitres futurs) colore la perception du chapitre. Elle ne fait que nuancer : un instrument secondaire, une couleur harmonique, une texture plus dépouillée.
- Règle : la musique ne révèle jamais un événement précis à venir.
- Exemple : un chapitre de mariage heureux qui précède une tragédie reste joyeux, avec une fragilité sous-jacente.

---

## 9. Choix techniques

### LLM

| Usage | Modèle | Prix indicatif (USD par million de jetons, entrée / sortie) |
| --- | --- | --- |
| Résumés de chapitres (2a) | `claude-haiku-5-5` | 0,10 / 0,50 pour les prompts de moins de 100 000 jetons |
| Analyse et planification (2b, 3, 4a, 4b) | `claude-sonnet-5-5` | 2 / 10; l'API Batch divise ces prix par deux |

Prix relevés le 2026-10-28 dans des sources secondaires; à vérifier sur la page de prix officielle d'Anthropic. Coût estimé : 1 à 3 $ par livre pour tout le pipeline.

### Modèles de génération musicale envisagés

| Modèle | Entrée audio | Durée | Accès | Rôle dans le projet |
| --- | --- | --- | --- | --- |
| ACE-Step 1.5 | Cover, référence de style, repaint | 10 s à 10 min | Open source (MIT), local | Modèle principal |
| Stable Audio 2.5 | Audio-to-audio, inpainting | Jusqu'à ~3 min | API (~0,20 $ par génération sur fal.ai) | Comparaison, solution de repli |
| MusicGen-Melody | Condition mélodique (chromagramme) | ~30 s par génération | Open source | Bonus des thèmes |
| Lyria 3 (Google) | Aucune (texte + images) | 30 s ou quelques min | API Gemini | Écarté : pas d'entrée audio |
| ElevenLabs Music | Plan de composition JSON; inpainting réservé aux comptes entreprise | Quelques minutes | API payante | Écarté |

**Test de faisabilité prévu** : avant de s'engager, comparer ACE-Step, Stable Audio 2.5 et MusicGen sur les mêmes trois prompts d'ambiance (demi-journée). La qualité en mode instrumental et ambiant est la principale inconnue.

### Calcul

- GPU de l'UQAC en priorité.
- En appoint : location cloud, par exemple une RTX 4090 (24 Go) à environ 0,34 $/h sur RunPod (Community Cloud).
- ACE-Step 1.5 génère une piste de 4 min en moins de 10 s sur une RTX 3090 : 24 Go suffisent largement.

---

## 10. Budget

| Poste | Estimation |
| --- | --- |
| API Claude (plusieurs livres, plusieurs itérations) | 20-30 $ |
| GPU cloud d'appoint (~50 h) | ~17 $ |
| API musicale de comparaison (Stable Audio) | quelques dollars |
| **Total prévu** | **~50 $ sur un budget de 100 $** |

---

## 11. Évaluation (prévue pour le prototype)

- **Alignement émotionnel** : similarité CLAP entre des segments de 10 s de la musique et des étiquettes d'émotion, comme dans PAGES.
- **Qualité du bouclage** : écoute de la jointure; éventuellement une mesure de continuité spectrale.
- **Cohérence entre chapitres** : similarité CLAP entre pistes de chapitres consécutifs.
- **Bonus des thèmes** : similarité de chromagramme entre le thème et chaque piste.
- **Contamination** : Claude connaît probablement les grands classiques. Un livre peu connu vérifie que l'analyse vient du texte et non de la mémoire du modèle.
- **Test utilisateur** : quelques lecteurs, entrevue courte.

---

## 12. Risques et mitigations

| Risque | Mitigation |
| --- | --- |
| Qualité insuffisante du modèle en mode ambiant | Test de faisabilité; Stable Audio 2.5 en repli |
| Jointure audible dans la boucle | Coupe sur les mesures + fondu; repaint de la jointure |
| Personnages en double (alias) | Identifiants stables et alias dans l'analyse du livre |
| Trop d'instruments dans un prompt | 1 ou 2 personnages dominants par chapitre |
| Intensité mal répartie | Arc d'intensité calculé en une passe globale |
| Analyse issue de la mémoire du LLM | Livre peu connu dans le corpus de test |
| Dépassement du budget | Haiku pour les résumés, API Batch, GPU de l'UQAC d'abord |
| Livres à très nombreux chapitres courts | Le plan peut regrouper des chapitres sous une même piste (évolution possible) |

---

## 13. Portée

- **MVP** : étapes 1 à 7, génération texte seulement, un instrument par personnage, boucles par chapitre, lecteur web.
- **Bonus** : thème principal et motifs MIDI avec condition mélodique.
- **Évolutions futures** : adaptation aux plateformes de livres audio et aux éditeurs (marché plus lucratif, présenté comme prochaine étape dans la présentation 1); granularité par scène; modèle LLM local; synchronisation avec la vitesse de lecture; validation humaine de la bible.

---

## 14. Travaux connexes

- **PAGES** (ICCC 2024, Brigham Young University) — le plus proche : LLaMA analyse des segments de texte en JSON, MusicGen génère la musique, continuité par les 2 dernières secondes du segment précédent. Les auteurs citent les thèmes et motifs récurrents comme travail futur. https://computationalcreativity.net/iccc24/papers/ICCC24_paper_150.pdf
- **Sonus Texere** (2022) — trame sonore construite en alignant le livre avec son adaptation au cinéma. https://arxiv.org/pdf/2212.01033
- **TransProse** (CNRC, 2014) — musique générée à partir de la densité de mots chargés d'émotion (lexique). https://www.researchgate.net/publication/260679383_Generating_Music_from_Literature
- **LoopGen** — génération de boucles sans entraînement par remplissage circulaire (MAGNeT). https://arxiv.org/html/2504.04466v2
- **Booktrack** et **Muzify** — solutions commerciales (voir section 2).
- **ACE-Step 1.5** — https://huggingface.co/docs/diffusers/v0.39.0/api/pipelines/ace_step
- **Structured outputs de Claude** — https://platform.claude.com/docs/en/build-with-claude/structured-outputs

---

## 15. Questions ouvertes

- Résultat du test de faisabilité (choix final du modèle musical).
- Schémas JSON définitifs.
- Liste précise des livres de test, dont le livre peu connu.

---

## 16. Glossaire

- **Bible musicale** : document JSON qui fixe, pour tout le livre, les invariants (instrumental, instruments des personnages), les repères modifiables (palette, tonalité, tempo) et l'arc d'intensité.
- **Arc d'intensité** : intensité cible de chaque chapitre, normalisée sur tout le livre.
- **Ambiance de surface** (`surface_mood`) : ce que le chapitre fait ressentir en lui-même.
- **Sous-texte narratif** (`narrative_undertone`) : la nuance apportée par le contexte global du livre.
- **Bouclage** : rendre une piste répétable sans coupure audible.
- **Traitement audio** : catégorie des applications classiques qui manipulent l'audio généré (bouclage, lecteur), par opposition au modèle musical génératif.
- **Position dans l'arc** (`arc_position`) : place du chapitre dans la progression dramatique du livre (par exemple, un point de bascule).
- **Repaint** : mode d'ACE-Step qui régénère une section d'un audio en conservant le reste.
- **Condition mélodique** : audio de référence dont un modèle (MusicGen-Melody) reprend la mélodie en changeant l'instrumentation.
- **Map-reduce** : résumer chaque partie séparément (map), puis analyser l'ensemble à partir des résumés (reduce).

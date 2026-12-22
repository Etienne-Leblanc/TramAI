# Plan de réalisation — Trame sonore générée pour les chapitres d'un livre

- **Cours** : 8IAR201 — IA générative et ses applications (UQAC)
- **Auteur** : Étienne Leblanc (projet individuel)
- **Date** : 2026-12-09 (mis à jour le même jour : Stable Audio 3 Medium retenu, jalon 0 retiré, découpage du jalon 1 ajouté; le 2026-12-20 : découpage de la suite jusqu'à la remise finale, section 3.2)
- **Statut** : réalisé pour l'essentiel au 2026-12-22 (voir les statuts à la section 3). Document vivant, mis à jour au fil des itérations.
- **Lien avec le design** : complète `design-projet-trame-sonore.md`. En cas de conflit, ce plan prévaut pour la réalisation (voir la section 8).

---

## 1. Principes

- Construire d'abord un squelette de bout en bout (les 7 étapes, version la plus simple de chacune), puis améliorer l'étape qui limite le plus la qualité.
- Composantes essentielles d'abord; bonus ensuite.
- Prompts et design de la bible musicale améliorés de façon itérative.
- Pipeline entièrement par API pour le MVP (aucune infrastructure GPU à gérer).
- Le code est écrit avec Claude Code. Ses règles de travail sont dans `CLAUDE.md`, à la racine du dépôt.

---

## 2. Services retenus

| Rôle | Service | Remarque |
| --- | --- | --- |
| Résumés des chapitres (2a) | API Claude, `claude-haiku-5-5` | 0,10 $ / 0,50 $ par million de jetons (entrée / sortie), prompts ≤ 100 000 jetons |
| Analyse et planification (2b, 3, 4a, 4b) | API Claude, `claude-sonnet-5-5` | 2 $ / 10 $ par million de jetons; l'API Batch divise par deux |
| Génération musicale (5) | Stable Audio 3 Medium par l'API fal.ai (`fal-ai/stable-audio-3/medium/text-to-audio`) | 0,0376 $ par génération (prix fixe, peu importe la durée); jusqu'à 380 s |
| Réparation de la jointure (6) | Stable Audio 3 Medium, inpainting par fal.ai (`fal-ai/stable-audio-3/medium/audio-inpainting`) | Régénère seulement la zone masquée; prix et limites du masque à vérifier |
| Bonus des thèmes | Stable Audio 3 Medium, audio-to-audio par fal.ai (`fal-ai/stable-audio-3/medium/audio-to-audio`) | Paramètre `init_noise_level`; usage comme condition mélodique à valider |
| Solution de repli (musique) | ACE-Step 1.5 par fal.ai (`fal-ai/ace-step-1.5`) | Même client fal; paramètres dédiés au tempo et à la tonalité |
| LLM local (comparaison) | RunPod, jalon 4 (facultatif) | RTX 4090 en Community Cloud, environ 0,34 $/h |
| Lecteur | Gradio | Lecture de pistes pré-générées |

- Aucun accès GPU (ni UQAC, ni local) : RunPod ou un service semblable est la seule option pour du calcul GPU.
- L'abonnement Claude sert à Claude Code (développement). Le pipeline utilise l'API Claude, facturée séparément sur la Console.
- Démo : lecture de pistes déjà générées. Génération en direct seulement si le temps le permet.
- Stable Audio 3 : poids ouverts (Small et Medium), entraînement sur des données sous licence. La version Small est limitée à 2 minutes, d'où le choix de Medium.
- Prix relevés le 2026-12-09.

---

## 3. Jalons

| Jalon | Contenu | Services | Statut |
| --- | --- | --- | --- |
| 1. Squelette | Les 7 étapes sur un livre court : segmentation TXT, résumés, analyse du livre, analyses de chapitres, bible minimale, plans, génération, coupe + fondu, lecteur (découpage à la section 3.1) | API Claude + fal.ai | Fait |
| 2. Livres complets | Un livre entier plus long, puis le livre peu connu; premiers coûts réels | API Claude + fal.ai | En partie : 5 livres complets de 3 à 12 chapitres; ni long roman, ni livre peu connu |
| 3. Qualité | Prompts, design de la bible, bouclage (coupe + fondu, puis inpainting de la jointure), évaluation (grille d'écoute, CLAP) | API Claude + fal.ai | En partie : prompts, bible et bouclage; ni inpainting, ni évaluation formelle |
| 4. LLM local | Comparaison avec un LLM local (ex. Qwen3.8 27B en 4 bits par vLLM) | RunPod | Non fait (facultatif) |
| 5. Bonus | Thèmes et motifs par audio-to-audio; génération en direct | fal.ai | Fait : thèmes (T1 à T3) et génération depuis l'application |

Le jalon 0 (test comparatif des modèles musicaux) a été retiré : Stable Audio 3 Medium est retenu directement.

### 3.1 Découpage du jalon 1

Une tâche correspond à une ou quelques sessions de Claude Code, terminées par des tests et un commit. Le générateur musical vient tôt (tâche 1.2) : sans test comparatif préalable, c'est la plus grande inconnue, et il ne dépend d'aucune étape textuelle.

**Livre proposé pour le jalon 1** : *A Christmas Carol* (Dickens). Ses 5 « staves » couvrent le livre entier, les ambiances sont très contrastées, peu de personnages, et l'en-tête « STAVE » oblige la segmentation à gérer autre chose que « CHAPTER ». Le coût LLM du livre complet est de quelques dizaines de cents.

| # | Tâche | Contenu | Coût API estimé |
| --- | --- | --- | --- |
| 1.1 | Socle | Projet `uv`, structure des dossiers, `config.toml`, `.env`, CLI `typer`, mécanisme d'étape avec cache sur disque et `--force`, journal des coûts, `pytest` | 0 $ |
| 1.2 | Générateur musical | Interface `MusicGenerator`, implémentation fal.ai (Stable Audio 3 Medium, WAV), commande qui génère les 3 prompts de référence (section 7); première écoute | ~0,11 $ |
| 1.3 | Segmentation (1) | TXT de Project Gutenberg : retrait de l'en-tête et de la licence, détection des chapitres (CHAPTER, STAVE, chiffres romains), un fichier par chapitre + index JSON | 0 $ |
| 1.4 | Client LLM | Interface `LLMClient`, implémentation Anthropic, sorties structurées validées par Pydantic, chargement des prompts depuis `prompts/`, journal des coûts; un seul appel réel de vérification | < 0,01 $ |
| 1.5 | Résumés et analyse du livre (2a, 2b) | Schémas, prompts v1, sorties `summaries/` et `book_analysis.json` | < 0,10 $ |
| 1.6 | Analyses de chapitres (3) | Schéma, prompt v1, `chapter_analysis_NN.json` | < 0,20 $ |
| 1.7 | Bible et plans (4a, 4b) | Bible minimale (invariants, repères, arc d'intensité); plans dont le prompt contient tempo et tonalité, avec un `negative_prompt` | < 0,10 $ |
| 1.8 | Génération et bouclage (5, 6) | Une génération par chapitre; tempo et temps avec librosa, coupe à un nombre entier de mesures, fondu enchaîné à puissance constante | ~0,20 $ |
| 1.9 | Lecteur (7) | Gradio : choix du chapitre, lecture en boucle, affichage du plan du chapitre | 0 $ |
| 1.10 | Bout en bout | Exécution complète sur le livre du jalon, bilan des coûts réels et première écoute critique | inclus ci-dessus |

### 3.2 Découpage de la suite (jusqu'à la remise finale)

Trois chantiers, décidés le 2026-12-20 après la présentation 2 : segmentation, performance (qualité musicale) et thèmes musicaux. Ordre : la segmentation d'abord (presque gratuite, indépendante), puis un test de faisabilité des thèmes, le plus incertain, puis la performance, et enfin l'intégration des thèmes si le test est concluant.

Mise à jour du 2026-12-22 : la segmentation est terminée (S1 à S4). La performance est mise de côté pour l'instant (P1 à P4 non faites); les thèmes musicaux passent en premier.

**Segmentation** (moins de 0,50 $)

| # | Tâche | Contenu |
| --- | --- | --- |
| S1 | Corpus de référence | Une douzaine de livres de `data/books/` avec le découpage attendu, vérifié à la main, dont les cas qui échouent aujourd'hui (titres sans numéro, recueils, découpage trop fin, coquille « CHAPTERXXVII »). Le corpus devient un test qui mesure les progrès. |
| S2 | Fins de ligne | Corriger les sauts de ligne doublés des livres téléchargés et adapter les règles des titres dans le même changement. |
| S3 | Squelette | Le code extrait les titres candidats (lignes courtes et isolées, majuscules, numéros) avec leur position et leur contexte, et la table des matières si elle existe. |
| S4 | LLM arbitre | Solution hybride : seulement quand le code doute (aucun chapitre, trous dans la numérotation, chapitres minuscules), Haiku reçoit le squelette, pas le livre, et renvoie les vrais débuts de chapitres en sortie structurée; le code valide (ordre croissant, couverture, longueur minimale). |
| S5 | Unités musicales (option) | Regrouper les chapitres trop courts sous une même piste (recueils, traités). Décision de design à prendre. |

**Performance** (enveloppe : 15 $), mise de côté le 2026-12-22

| # | Tâche | Contenu |
| --- | --- | --- |
| P1 | Banc d'essai | 4 ou 5 chapitres aux ambiances contrastées; grille d'écoute de la section 7, gardée comme outil interne; mesures automatiques (tempo, niveau en fin de piste, rupture à la jointure). |
| P2 | Prompts Stable Audio | Itérations sur le prompt `chapter_plans` et le gabarit `music_prompt.txt`, évaluées sur le banc d'essai. |
| P3 | Plans de composition d'ElevenLabs | Sections au style constant, styles négatifs, graine, fin pensée pour rejoindre le début. Plafond d'environ 10 essais (1,20 $ chacun). |
| P4 | Jointure | Réparation de la jointure par l'inpainting de Stable Audio 3; mesure de son effet. |

**Thèmes musicaux** (enveloppe : 5 $), approche symbolique avec MIDI

| # | Tâche | Contenu |
| --- | --- | --- |
| T1 | Composition | Claude compose à partir de la bible un thème principal (8 mesures) et des motifs (2 à 4 mesures). Un motif représente un élément significatif de l'histoire : personnage, groupe, lieu, objet ou idée. Il n'est entendu que dans les chapitres où cet élément est présent. Pour chaque chapitre, Claude réécrit ensuite ses mélodies (harmonie, notes, rythme, style, accompagnement) d'après l'état de ce qu'elles représentent; le code vérifie qu'elles restent reconnaissables. Recherche : `docs/recherche-transformation-thematique.md`. Sortie : fichiers MIDI (dépendance `mido`) et aperçu audio (numpy). Commande `trame themes`, hors de `trame run`. |
| T2 | Test de faisabilité | Environ 0,35 $ : une mélodie survit-elle à l'audio-to-audio de Stable Audio 3 ? Environ 8 pistes sur *A Christmas Carol*, chapitres 1 et 5, à plusieurs valeurs de `init_noise_level`. Réussi si le thème est reconnu à l'écoute dans les deux chapitres, si la similarité de chromagramme (librosa) dépasse nettement celle des pistes actuelles, et si le son reste une musique d'ambiance. |
| T3 | Intégration | **Fait (2026-12-22).** Étapes 4c à 4e dans `trame run`, piste finale guidée par les thèmes, boucle coupée sur des cycles entiers de mélodies, case « Melodic themes » et thèmes affichés dans le lecteur. |

**Résultat de T2 (2026-12-22, 8 pistes, 0,33 $).** Le guide est l'esquisse du chapitre (`trame themes`), répétée sur 170 s; le prompt et la graine sont ceux des pistes actuelles. « Notes entendues » : part des notes de la mélodie qui ressortent à leur place, corrigée du hasard (0 = hasard, 1 = toutes).

| `init_noise_level` | Notes entendues, ch. 1 / ch. 5 | Thème principal seul | Chromagramme |
| --- | --- | --- | --- |
| piste actuelle, sans guide | 0,01 / 0,05 | 0,13 / 0,00 | 0,27 / 0,09 |
| 0,60 | 1,00 / 0,85 | 1,00 / 0,93 | 0,93 / 0,78 |
| 0,67 | 0,57 / 0,66 | 0,55 / 0,89 | 0,71 / 0,57 |
| 0,73 | 0,29 / 0,16 | 0,27 / 0,23 | 0,54 / 0,26 |
| 0,80 | 0,04 / 0,01 | -0,02 / -0,01 | 0,41 / 0,13 |

- Le critère mesuré est atteint : une mélodie survit jusqu'à environ 0,67, et disparaît à 0,80.
- Plus le bruit est bas, plus le timbre reste proche de celui du guide (synthétiseur simple). Le compromis se joue entre 0,60 et 0,67.
- Les pistes guidées sont en mono, comme le guide, alors que les pistes actuelles sont en stéréo. À corriger en T3 avec un guide stéréo, réverbéré et au timbre plus riche.
- Une seule graine a été essayée.
- **Écoute (2026-12-22)** : le meilleur résultat se situe entre 0,60 et 0,67, d'où la valeur retenue de 0,64 (`guide_noise`). Le timbre de synthétiseur reste désagréable : il faut un guide aux instruments réels avant T3.

**T2 bis : passe « instrument seul » (2026-12-22, 12 pistes, 0,50 $).** Idée : faire rejouer chaque ligne mélodique par un instrument seul (« timbre transfer » du guide de Stable Audio), assembler ces pistes en un guide stéréo, puis fondre le tout à bas bruit avec le prompt du chapitre.

| Passe | Bruit | Notes entendues |
| --- | --- | --- |
| Instrument seul (violoncelle, clarinette, harpe) | 0,64 | 100 % sur la meilleure prise de chaque passage (harpe : 50 à 100 % selon la prise) |
| Instrument seul | 0,80 | 0 à 52 %, sauf la clarinette (75 à 100 %) |
| Finale, ch. 1 / ch. 5 | 0,40 | 100 % / 99 % |
| Finale, ch. 1 / ch. 5 | 0,50 | 100 % / 93 % |

- Une piste d'instrument seul contient plusieurs prises du même passage pour le même prix : le code garde la meilleure.
- Prompt d'instrument seul : `TrackType: Instrument, a solo cello playing…, unaccompanied, close-mic'd in a warm wooden room`.
- La sortie est stéréo quand le guide l'est (largeur de 0,38 à 0,48, contre 0,68 et 0,86 pour les pistes actuelles).
- L'écart de timbre mesuré avec le synthétiseur est net pour le violoncelle et la clarinette seuls (environ 10 dB), mais faible pour les pistes finales (5 à 7 dB, contre 4 à 7 dB en passe directe). La mesure ne tranche pas : c'est à juger à l'écoute.
- Coût pour un livre : une piste par instrument (environ 0,30 $), plus 0,0417 $ par chapitre.

**Résultat de T3 (2026-12-22, 13 pistes, 0,54 $).** *A Christmas Carol* a été généré avec ses thèmes dans un livre séparé (`christmas-carol-themes`), à partir des analyses déjà payées. Choix retenus : thèmes activés par défaut avec Stable Audio, absents avec ElevenLabs; un livre terminé garde ses pistes; bruit final de 0,50.

| Chapitre | Notes des thèmes entendues dans la boucle | Au hasard | Durée |
| --- | --- | --- | --- |
| 1 | 100 % | 17 % | 168 s |
| 2 | 92 % | 22 % | 153 s |
| 3 | 90 % (59 % avant correction du guide) | 19 % | 146 s |
| 4 | 91 % | 14 % | 124 s |
| 5 | 86 % | 14 % | 152 s |

- Une seule reprise d'instrument a été nécessaire (la harpe), soit 7 pistes solo au lieu de 6.
- Chapitre 3 : le motif `shadow_to_come` était déjà couvert dans le guide. La réverbération amplifiait les graves tenus, et le bourdon passait devant la mélodie. Corrigé par une coupe des graves (300 Hz) : 25 % → 100 % des notes de ce motif dans le guide. La piste a été régénérée avec le guide corrigé : la boucle passe de 59 % à 90 % des notes.
- La harpe aux notes courtes (0,4 s) reste la plus fragile : environ 60 % de ses notes au chapitre 5 (84 à 89 % au chapitre 3 après la correction).
- Les pistes avec thèmes sont moins larges en stéréo (0,33 à 0,46, contre 0,60 à 0,85 sans thèmes); la coupe des graves de la réverbération resserre encore un peu le chapitre 3 (0,46 → 0,33).
- Coût estimé d'un livre de 5 chapitres : 1,47 $ avec thèmes, 0,75 $ sans.

**Validation sur un deuxième livre (2026-12-22, 6 appels à Claude et 9 pistes, 0,65 $).** *Metamorphosis* (`metamorphosis-themes`), avec les réglages de T3 inchangés. Motifs composés : Grete, le père, la mère et un lieu, la chambre fermée. Aucun point faible signalé, aucune reprise d'instrument.

| Chapitre | Notes des thèmes entendues dans la boucle | Au hasard | Durée |
| --- | --- | --- | --- |
| 1 | 100 % | 13 % | 120 s |
| 2 | 100 % | 16 % | 174 s |
| 3 | 97 % | 20 % | 136 s |

Deux défauts relevés, puis corrigés le même jour :
- **Stéréo trop étroite** : 0,24 à 0,27, contre 0,81 à 1,10 sans thèmes. La largeur de la piste suit celle du guide.
- **Tessiture non vérifiée** : au chapitre 2, le violon jouait sous sa note la plus grave (sol 3).

**Corrections de la stéréo et de la tessiture (2026-12-22, 1 solo et 8 pistes, 0,38 $).**
- Le guide est élargi par un déphasage entre les côtés, sans changer leur niveau; les graves restent au centre. Sa largeur est ensuite ramenée à 0,75 pour tous les chapitres.
- Une mélodie est déplacée par octaves entières pour tenir dans l'étendue de son instrument; les notes d'un accompagnement, une à une.
- La mesure des notes entendues additionne maintenant l'énergie des deux côtés. En mono, une piste large perdait des notes que l'oreille entend. Les pourcentages ci-dessous ne se comparent donc pas exactement à ceux des tableaux précédents.

| Livre, chapitre | Largeur : sans thèmes / avant / après | Notes entendues : avant / après |
| --- | --- | --- |
| *Carol*, 1 | 0,85 / 0,45 / 0,80 | 100 % / 100 % |
| *Carol*, 2 | 0,75 / 0,45 / 0,79 | 83 % / 86 % |
| *Carol*, 3 | 0,79 / 0,33 / 0,67 | 94 % / **73 %** |
| *Carol*, 4 | 0,60 / 0,37 / 0,60 | 88 % / 100 % |
| *Carol*, 5 | 0,67 / 0,41 / 0,72 | 88 % / 84 % |
| *Metamorphosis*, 1 | 1,10 / 0,24 / 0,81 | 100 % / 100 % |
| *Metamorphosis*, 2 | 0,81 / 0,27 / **1,15** | (autres notes) / 100 % |
| *Metamorphosis*, 3 | 0,99 / 0,27 / 0,89 | 97 % / 97 % |

Deux pistes ont ensuite été reprises (0,08 $) :
- *Carol*, chapitre 3 : la harpe aux notes courtes perdait du terrain avec le nouveau guide. Refaite avec un bruit de 0,45 au lieu de 0,50, pour ce chapitre seulement : 73 % → 84 % des notes, largeur 0,58. La harpe atteint alors le niveau du guide (79 % de ses notes) : pour aller plus loin, il faudrait de meilleures prises solo.
- *Metamorphosis*, chapitre 2 : piste témoin, faite avant la cible de 0,75, donc trop large. Refaite avec la largeur commune : 1,15 → 0,81, toujours 100 % des notes.

**Remise du cours (2026-12-22).** Un dépôt GitHub contient la version finale de l'application, en un seul commit, et les 41 pistes finies. Il est construit à partir de `trame package`, qui exclut les clés et le texte protégé de *Metamorphosis*. Le guide du professeur est `README.md`, mis en page dans `Guide-TramAI.pdf`.

---

## 4. Budget (60 $)

| Poste | Enveloppe |
| --- | --- |
| API Claude (développement + 3 ou 4 livres complets) | 15 $ |
| fal.ai (environ 250 générations, inpainting compris) | 10 $ |
| RunPod (environ 40 h de RTX 4090, jalon 4) | 15 $ |
| Réserve | 20 $ |

Au 2026-12-22, environ 12,90 $ sont dépensés (API Claude et fal.ai, ElevenLabs compris), dont environ 3,70 $ pour les thèmes. Enveloppes de la suite (section 3.2) : performance 15 $, thèmes 5 $, segmentation moins de 0,50 $; il reste une réserve d'environ 30 $.

Ordres de grandeur estimés :
- LLM : environ 3 $ pour un livre de 61 chapitres (Pride and Prejudice) au tarif normal, la moitié avec Batch; environ 1 $ pour un livre de 20 à 30 chapitres. L'étape 3 domine le coût.
- Musique : 0,0376 $ par boucle, soit environ 1,15 $ pour 30 chapitres et 2,30 $ pour 61 chapitres, avant les réparations de jointure.
- Pour les essais complets, privilégier des livres de 15 à 30 chapitres; développer sur des sous-ensembles de chapitres.

---

## 5. Choix d'architecture (consignes pour Claude Code)

Ces consignes sont reprises dans `CLAUDE.md`.

- **Reprise** : chaque étape écrit sa sortie (JSON ou audio) sur disque et est sautée si le fichier existe déjà; une option force la régénération. On peut ainsi modifier les prompts de l'étape 4 sans repayer les étapes 1 à 3.
- **Prompts séparés** : les prompts vivent dans des fichiers versionnés, pas dans le code.
- **Sous-ensembles** : une option du type `--chapters 1-5`.
- **`LLMClient`** : une interface, deux implémentations — Anthropic, et compatible OpenAI (vLLM, Ollama, llama.cpp). Les mêmes schémas Pydantic servent aux deux.
- **`MusicGenerator`** : une interface, avec une implémentation fal.ai paramétrée par le point d'accès (Stable Audio 3 Medium par défaut, ACE-Step 1.5 en repli). Méthodes prévues : `generate` (texte vers audio) et `inpaint` (réparation de la jointure).
- **Configuration** : un fichier choisit le modèle de chaque étape (ex. `chapter_analysis: sonnet`, `music: stable-audio-3-medium`) et les paramètres musicaux.
- **Journal des coûts** : enregistrer, pour chaque appel, les jetons (LLM) et le nombre de générations ou de secondes d'audio (musique), pour connaître les coûts réels et les présenter.
- **Clés** : dans `.env`, sous les noms `TRAME_ANTHROPIC_API_KEY` et `FAL_KEY`. Ne pas utiliser `ANTHROPIC_API_KEY` : si cette variable est dans l'environnement, Claude Code facture l'API au lieu d'utiliser l'abonnement.

---

## 6. Contraintes connues de l'API fal.ai (Stable Audio 3 Medium)

- Paramètres de `text-to-audio` : `prompt` (obligatoire, aucune longueur maximale indiquée), `negative_prompt`, `duration` (1 à 380 s, 30 par défaut), `num_inference_steps` (8 par défaut, adapté au modèle distillé), `guidance_scale` (sans effet sur le modèle distillé), `seed`, `enable_prompt_expansion` (faux par défaut), `output_format`.
- **Aucun paramètre pour le tempo, la tonalité ou le mode instrumental.** Le tempo et la tonalité vont dans le texte du prompt; les voix sont exclues par le `negative_prompt` (ex. « vocals, singing, voice, lyrics »). L'adhérence au tempo est mesurée avec librosa (jalon 3).
- **Laisser `enable_prompt_expansion` à faux** : le prompt est déjà rédigé par Claude à l'étape 4b; une seconde réécriture par un autre LLM brouillerait le lien entre le plan et l'audio.
- **Format de sortie** : demander `wav` (ou `flac`). Le MP3 ajoute un court silence d'encodeur au début et à la fin du fichier, ce qui brise le bouclage.
- **Prix fixe par génération** : générer un peu plus long que la boucle visée (environ 170 s) ne coûte rien de plus.
- Le champ `prompt` du plan de chapitre reste validé par Pydantic (longueur raisonnable, présence du tempo et de la tonalité).

---

## 7. Prompts de référence et grille d'écoute

**Prompts de référence** : servent à vérifier le générateur (tâche 1.2, 3 générations, environ 0,11 $), puis de point de comparaison pendant les itérations sur la qualité.

| Id | Ambiance | Prompt | Negative prompt |
| --- | --- | --- | --- |
| A | Calme | Instrumental chamber ambient in G major at 72 BPM, warm and peaceful, soft solo piano over sustained string pads and light harp, quiet countryside morning, constant texture, seamless loop, no intro, no outro | vocals, singing, voice, lyrics, drums |
| B | Tension | Instrumental chamber ambient in D minor at 68 BPM, a dramatic turning point at high but restrained intensity, restless solo piano in dialogue with a low expressive cello, sustained string pads, constant texture, seamless loop, no intro, no outro | vocals, singing, voice, lyrics, drums |
| C | Mystère | Instrumental dark ambient in A minor at 80 BPM, eerie and suspenseful, low pulsing strings, distant sparse piano notes, subtle low drones, creeping danger at night, constant texture, seamless loop, no intro, no outro | vocals, singing, voice, lyrics, drums |

**Mesures automatiques** : tempo détecté (librosa) comparé au tempo demandé, durée, temps de génération, coût.

**Grille d'écoute** (note de 1 à 5), utilisée au jalon 3 :
1. Absence de voix
2. Instruments respectés
3. Ambiance respectée
4. Texture constante (pas d'intro, de finale ni de rupture)
5. Qualité audio (artefacts)
6. Discrétion (écoutable en lisant)
7. Jointure de la boucle

**Si la qualité déçoit** : ajuster d'abord le style des prompts (ex. mots-clés plutôt que phrases); passer ensuite à ACE-Step 1.5 par fal.ai, qui ne demande qu'un changement de configuration.

---

## 8. Écarts par rapport au design initial

| Sujet | Design (2026-10-28) | Plan (2026-12-09) |
| --- | --- | --- |
| Calcul | GPU de l'UQAC en priorité, RunPod en appoint | Aucun GPU disponible; RunPod seulement au jalon 4 (facultatif) |
| Modèle musical | ACE-Step 1.5 en local | Stable Audio 3 Medium par l'API fal.ai; ACE-Step 1.5 par fal.ai en repli |
| Test de faisabilité | ACE-Step, Stable Audio 2.5 et MusicGen comparés | Aucun test comparatif; vérification sur 3 prompts de référence (tâche 1.2) |
| Réparation de la jointure | Repaint d'ACE-Step en local | Inpainting de Stable Audio 3 par fal.ai |
| Bonus des thèmes | MusicGen-Melody ou cover d'ACE-Step | Audio-to-audio de Stable Audio 3 par fal.ai (à valider) |
| Contrôle du tempo et de la tonalité | Prompt | Prompt (pas de paramètre dédié); adhérence mesurée |
| Budget | 100 $ | 60 $ |
| LLM local | Possible plus tard | Comparaison facultative au jalon 4 |
| Démo | Non précisé | Pistes pré-générées; génération en direct facultative |

---

## 9. Questions ouvertes

- Inpainting de la jointure : prix et limites du masque pour Stable Audio 3 Medium.
- Adhérence au tempo et à la tonalité écrits dans le prompt.
- ~~Audio-to-audio comme condition mélodique pour le bonus des thèmes.~~ Répondu : oui, jusqu'à un bruit d'environ 0,67 (T2, section 3.2).
- ~~Livre du jalon 1.~~ *A Christmas Carol*.
- Livres des jalons suivants, dont le livre peu connu (15 à 30 chapitres de préférence).

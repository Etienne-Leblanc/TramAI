# Prompts musicaux : recherche et méthode de traduction chapitre → musique

Document de travail préparé avant la tâche 1.7 (bible musicale 4a et plans de chapitre 4b). Il réunit ce que disent les guides officiels, les projets comparables, la psychologie de la musique et la pratique des compositeurs, puis propose une méthode en étapes, un gabarit de prompt, des schémas révisés et deux petites expériences.

---

## 1. En bref

1. **Ordre du prompt** (guide officiel de Stable Audio 3) : genre → instruments principaux et éléments rythmiques → humeur → arrangement → caractère de production. Les détails de jeu, de texture et de production s'ajoutent ensuite.
2. **Décrire la musique, pas l'histoire.** Les mots du récit fuient dans l'audio : un « thriller » dans une scène paisible donne de la musique de thriller. Pour *A Christmas Carol*, écrire « Christmas » appelle les grelots. Le prompt ne contient que du vocabulaire musical, plus 2 ou 3 mots d'humeur.
3. **Assez de détails, mais pas trop.** Une description musicale détaillée améliore la qualité audio, et ce qui n'est pas précisé tombe sur la valeur moyenne. Cela dit, le modèle respecte bien 2 à 4 instruments, et la longueur utile du texte est sans doute limitée. Cible : 60 à 85 mots.
4. **Le `negative_prompt` est probablement sans effet sur notre modèle.** L'API indique que `guidance_scale` (valeur par défaut 1) n'agit que sur les modèles non distillés. Or le prompt négatif passe par ce même mécanisme de guidage. À vérifier (expérience E1, 2 générations). En attendant, toute exigence importante doit être formulée **positivement dans le prompt**, et pas sous forme de négation : la négation est un échec bien documenté des modèles texte-vers-musique. Le « no intro, no outro » des prompts de référence risque donc d'appeler une intro et une conclusion.
5. **Une boucle est un état, pas un trajet.** On ne peut pas jouer l'arc interne du chapitre dans une boucle sans briser le bouclage. Le compositeur choisit le **centre de gravité** émotionnel du chapitre, et place le reste (sous-texte, présage) dans une **couche de fond**.
6. **Le leitmotiv devient un leitmotiv de timbre.** Stable Audio ne peut pas reproduire une mélodie d'une génération à l'autre. Chaque personnage principal reçoit donc un instrument, un registre et une manière de jouer, et sa **transformation** suit l'arc du livre (ex. le violoncelle de Scrooge : sec et isolé, puis chantant et entouré).
7. **Cohérence entre chapitres par des blocs constants.** Le style et la production sont répétés mot pour mot dans tous les prompts. Des descriptions stables d'un segment à l'autre donnent des transitions plus douces (Babel Bardo).
8. **Musique de lecture = budget d'intensité.** Les paroles nuisent à la compréhension, et l'effet passe par l'émotion induite. L'ambient doit être « aussi ignorable qu'intéressante » (Eno). Le climax s'exprime par l'harmonie, le registre et le timbre, jamais par le volume ou un tempo rapide.

---

## 2. Ce que dit la recherche

### 2.1 Guides officiels des modèles

**Stable Audio 3** ([guide officiel](https://stability.ai/guides/stable-audio-3-prompt-guide)) :
- Éléments : genre, instruments (« ce qui joue et comment ça sonne »), humeur et énergie, BPM.
- Ordre recommandé : genre, instruments principaux et éléments rythmiques, humeur, arrangement, caractère de production. On ajoute ensuite les détails de jeu, de texture ou de production qui comptent.
- Les références de **contexte** sont encouragées (époque, lieu, style d'enregistrement, contexte d'écoute). Exemple du guide : *"An ambient electronic instrumental for the final scene of a slow-burning sci-fi film"*.
- Les rôles des instruments s'écrivent en prose (« la guitare rythmique gratte doucement en arrière-plan… »), pas par étiquettes.
- Vocabulaire de production cité : *cavernous reverb*, *close-mic'd*, *live-recorded*, *warm analogue tape*, *dead room*, *vintage studio*.
- Le modèle est « conçu d'abord pour l'instrumental ». Les étiquettes (`TrackType: Music`) sont facultatives.
- **Absent du guide** : la tonalité, le prompt négatif, le bouclage, la suppression d'une intro ou d'un fondu, une longueur recommandée. Le guide 2.5 et la page « prompt structure » de stableaudio.com n'ont pas pu être lus. Un extrait indexé de cette dernière dit que les prompts simples donnent un son propre et que les prompts complexes ajoutent texture et profondeur.

**Page de l'API fal.ai** ([API](https://fal.ai/models/fal-ai/stable-audio-3/medium/text-to-audio/api)) :
- `guidance_scale` : *"Only effective on base (non-distilled) checkpoints"*, valeur par défaut 1.
- `num_inference_steps` : les modèles distillés « sonnent bien avec 8 ».
- Aucune limite de longueur du prompt n'est indiquée, et aucun encodeur de texte n'est nommé.
- Exemple du terrain de jeu : *"A cinematic piano and string sketch with gentle pulses, hopeful harmony, and spacious reverb."*

**ElevenLabs Music** ([bonnes pratiques](https://elevenlabs.io/docs/overview/capabilities/music/best-practices)) :
- Un prompt répond à cinq questions : genre, humeur, instrumentation, tempo, époque de production. Ce qui n'est pas précisé tombe sur « le choix le plus probable », c'est-à-dire le plus moyen.
- Le vocabulaire de production (*plate reverb*, *tape saturation*, *close-mic'd*, *dead room*) change le mixage de façon audible.
- Pour une boucle : donner BPM, tonalité, nombre de mesures, et marquer explicitement ce qui est absent (« *just* … »). Sinon, le modèle remplit le silence.
- La longueur du prompt ne garantit pas la qualité.

**Lyria (Google)** ([guide DeepMind](https://deepmind.google/models/lyria/prompt-guide/), [guide Gemini API](https://ai.google.dev/gemini-api/docs/lyria-prompt-guide)) :
- Commencer par le genre, puis tempo (`72 BPM`), tonalité (`in D minor`), instruments.
- Décrire comment les instruments sonnent et interagissent : *"Warm, analog synth pads swelling beneath a dry, intimate acoustic guitar"*.
- Écrire « *Instrumental only* ».
- Le guide propose un vocabulaire d'humeurs de bibliothèque musicale (*Dark, Dreamy, Ethereal, Melancholic, Nostalgic, Ominous, Relaxed…*).

### 2.2 Projets qui traduisent un récit en prompt musical

- **Babel Bardo** ([arXiv 2411.03948](https://arxiv.org/html/2411.03948v3)) : un LLM convertit la transcription d'une partie de jeu de rôle en description musicale pour MusicGen, toutes les 30 s. Quatre variantes ont été comparées :
  - les **descriptions détaillées** donnent une meilleure qualité audio (FAD);
  - une **simple étiquette d'émotion** (Happy / Calm / Agitated / Suspenseful) s'aligne mieux sur l'histoire et donne des transitions plus douces;
  - garder la description précédente tant que la scène ne change pas améliore aussi les transitions.

  Les auteurs nomment le compromis à résoudre : la stabilité de l'émotion avec la richesse de la description. **Notre gabarit combine les deux** : une ancre émotionnelle courte et contrôlée, plus une description musicale détaillée.
- **MetaBGM** ([arXiv 2409.03844](https://arxiv.org/html/2409.03844v1)) : deux étapes. Le LLM transforme d'abord l'état du jeu en scène narrative, puis, « dans le rôle d'un compositeur », en description musicale de 20 mots au plus. Le passage par deux étapes bat la génération directe sur la plupart des mesures textuelles. **Notre pipeline a déjà cette structure** (analyse 3, puis plan 4b).
- **Musique de film guidée par la vidéo** ([arXiv 2506.12573](https://arxiv.org/html/2506.12573)) : le mot « thriller » dans *"a peaceful scene in a thriller movie"* domine et produit de la musique de thriller. Ajouter le genre du film nuit souvent. Le gabarit retenu est `A film soundtrack for a [MOOD] scene. [CAPTION]`, avec 4 humeurs (les quadrants valence × éveil de Russell).
- **MusicGen et ChatGPT** ([arXiv 2410.00344](https://arxiv.org/pdf/2410.00344)) : les modèles sont entraînés sur des descriptions courtes et non techniques. Des prompts trop « littéraires » écrits par un LLM sont mal interprétés.
- **Noms d'artistes** ([arXiv 2509.00654](https://arxiv.org/html/2509.00654v1)) : les noms d'artistes sont le signal de style le plus fort, mais des descripteurs sans nom récupèrent une bonne part de l'effet. Nous n'utilisons aucun nom (politique des modèles et clarté).
- Autres projets de même structure (LLM, puis description, puis modèle musical) : [MM-StoryAgent](https://arxiv.org/pdf/2503.05242) (livres d'images narrés), [génération de bandes-annonces](https://arxiv.org/pdf/2601.23121) (consigne : *"focusing strictly on musical elements and instrument selection"*), [M2M-Gen](https://arxiv.org/pdf/2410.09928) (mangas).
- Pratique, source moins fiable ([Mubert](https://mubert.com/blog/text-to-music-prompt-what-it-controls)) : genre, humeur, tempo et instruments sont les mots que le prompt contrôle le mieux, et la négation est l'échec le mieux documenté.

### 2.3 Psychologie : quels traits musicaux portent quelle émotion

Les grandes synthèses (Gabrielsson et Lindström 2001; Juslin et Laukka 2003) montrent qu'**un même trait peut signaler plusieurs émotions** : c'est la combinaison qui compte ([Gabrielsson, Oxford Handbook](https://academic.oup.com/edited-volume/34489/chapter/292614599)).

Deux régularités solides, confirmées par la page [Music and emotion](https://en.wikipedia.org/wiki/Music_and_emotion) :
- **Éveil** (*arousal*) : porté par le tempo, le volume, la variation de hauteur et l'articulation. Le staccato est tendu et énergique; le legato est calme, triste ou inquiétant.
- **Valence** : portée par le mode (majeur ou mineur), la consonance et la brillance. Le registre aigu et rapide évoque la joie; le grave et lent, la tristesse.

Les sources primaires (tableaux d'indices) n'étaient pas accessibles depuis ici. Le tableau de la section 4.3 est une synthèse de la littérature, adaptée à l'ambient de lecture.

### 2.4 Musique pendant la lecture

- Les **paroles nuisent** à la compréhension ([étude ERP, PMC7596708](https://pmc.ncbi.nlm.nih.gov/articles/PMC7596708)). C'est déjà notre invariant.
- Le tempo et le mode n'agissent pas directement sur la compréhension : leur effet passe par les **émotions induites** ([Ba et Hu 2025](https://repository.eduhk.hk/en/publications/effects-of-background-music-tempo-and-mode-on-reading-comprehensi/)). Les effets dépendent aussi du lecteur et de la difficulté du texte ([Springer 2024](https://link.springer.com/article/10.1007/s41809-024-00144-8)).
- Brian Eno définit l'ambient comme une musique qui accepte plusieurs niveaux d'attention sans en imposer aucun, « aussi ignorable qu'intéressante » ([OUP blog](https://blog.oup.com/2018/12/brian-eno-music-for-airports/)).

Conséquences pour nous :
- un **plafond d'éveil**;
- une dynamique douce et constante;
- aucun événement soudain;
- l'émotion portée par la couleur (harmonie, timbre, registre) plutôt que par l'énergie.

### 2.5 La démarche du compositeur de film

- **Séance de repérage** (*spotting*) : le réalisateur et le compositeur parcourent l'œuvre scène par scène. Ils décident où va la musique et ce qu'elle doit faire, puis en tirent des notes de repérage, le document de travail du compositeur ([Packt](https://packtpub.com/en-ph/product/scoring-to-picture-in-logic-pro-9781837636891/chapter/chapter-1-understanding-film-music-industry-standards-2/section/what-is-a-spotting-session-ch02lvl1sec05), [B&H](https://www.bhphotovideo.com/explora/node/96206)).
- **Questions clés** ([DocumentaryTube](https://www.documentarytube.com/blog/how-film-composers-create-a-score-that-serves-the-story/)) :
  - de quel **point de vue** la musique parle-t-elle ?
  - doit-elle ajouter du **sous-texte** ou de la tension ?
  - la musique n'a pas à expliquer chaque ambiguïté : un signal émotionnel ajouté peut approfondir une scène ou la refermer trop tôt.
- **Leitmotiv** : un thème ou un motif par personnage ou par idée. Dans une partition électronique, des **éléments de timbre** peuvent jouer ce rôle ([Film Independent](https://www.filmindependent.org/?p=131002)).
- **Écrire pour l'ensemble dont on dispose** : l'effectif est choisi une fois pour l'œuvre et les cues s'y conforment. Pour nous, cet effectif est la palette de la bible.

### 2.6 Limites propres à Stable Audio 3 Medium

| Limite | Conséquence |
| --- | --- |
| Aucun conditionnement mélodique en texte-vers-audio | Leitmotiv de timbre, pas de mélodie; les thèmes MIDI restent le bonus prévu |
| Guidage désactivé (distillé, `guidance_scale` = 1) | Le `negative_prompt` est probablement inerte (expérience E1); exigences formulées positivement |
| Tempo et tonalité seulement dans le texte; tempo mal mesuré par librosa sur de l'ambient sans batterie | Garder BPM et tonalité (gratuit), sans compter sur eux pour la cohérence |
| Longueur utile du prompt inconnue (l'encodeur T5 de Stable Audio Open tronque autour de 128 jetons; inconnu pour SA3) | 60 à 85 mots; l'essentiel en tête |
| Modèle entraîné sur des descriptions de bibliothèques musicales | Vocabulaire de bibliothèque : genre, instruments, humeurs courantes, termes de production |

---

## 3. La démarche du compositeur, adaptée au pipeline

Chaque étape est une décision qu'un compositeur prend réellement. La colonne de droite dit où elle vit dans le pipeline.

| # | Étape du compositeur | Question | Où |
| --- | --- | --- | --- |
| 1 | Lire et repérer | Que se passe-t-il, que ressent-on, qu'est-ce qui se cache dessous ? | Étapes 2 et 3 (faites) |
| 2 | Concept sonore de l'œuvre | Quel monde sonore ? Quel point de vue ? Quel ensemble, quel espace d'enregistrement, quel langage harmonique ? | 4a |
| 3 | Leitmotivs de timbre | Quel instrument pour chaque personnage principal ou idée, dans quel registre, joué comment ? Comment se transforme-t-il au fil du livre ? | 4a |
| 4 | Arc de la partition | Quelle fonction dramatique et quel couple valence/éveil pour chaque chapitre ? Quel plan tonal ? Où est le vrai climax ? | 4a |
| 5 | Fonction du cue | Que doit faire la musique pour le lecteur dans ce chapitre ? De quel point de vue ? | 4b |
| 6 | Centre de gravité | Quel état émotionnel la boucle tient-elle, puisqu'elle ne peut pas suivre l'arc interne ? | 4b |
| 7 | Deux couches | Avant-plan = ambiance de surface; fond = sous-texte (une couleur, un instrument, une note tenue) | 4b |
| 8 | Paramètres par indices | Mode, tempo, registre, articulation, harmonie, timbre, densité, dans le budget d'intensité de la lecture | 4b |
| 9 | Continuité | Qu'est-ce qui reste du chapitre précédent ? Qu'est-ce qui change (une ou deux choses) ? | 4b |
| 10 | Commande au modèle | Traduire ces décisions dans le vocabulaire du modèle, dans le bon ordre, sans mot du récit ni négation | Code + 4b |
| 11 | Écouter et réviser | La boucle sert-elle la lecture ? Correspond-elle au plan ? | Jalon 3 (grille d'écoute) |

**Pourquoi l'ordre des champs compte.** Avec les sorties structurées, Claude écrit le JSON dans l'ordre des champs du schéma. Placer les champs de raisonnement (fonction, point de vue, centre de gravité, couches) **avant** les paramètres et les phrases du prompt oblige le modèle à décider dans l'ordre du compositeur.

---

## 4. Table de traduction : de l'analyse aux traits musicaux

### 4.1 Champ par champ

| Sortie de l'étape 3 | Décision musicale | Traduction |
| --- | --- | --- |
| `surface_mood` | Avant-plan; humeur dominante | Valence → mode, harmonie, brillance; mots d'humeur du prompt (2 ou 3, vocabulaire de bibliothèque) |
| `narrative_undertone` | Couche de fond, toujours discrète | Une couleur : note tenue, accord emprunté, instrument secondaire, harmonique aiguë. Ne révèle jamais un événement à venir |
| `tension` (relative au livre) | Éveil, sous plafond | Tempo dans la plage de la bible, densité, articulation (legato → trémolo, ostinato), dissonance. Jamais le volume |
| `arc_role` (exposition, climax…) | Place dans l'arc de la partition | Contraste avec les voisins; le climax reçoit l'éveil maximal permis; la résolution retourne au ton de départ, transformé |
| `intra_chapter_arc` | Centre de gravité | La boucle tient l'état dominant; le reste nourrit au plus la couche de fond |
| `characters_present` + importance | Leitmotivs actifs | 1 ou 2 personnages (le plus souvent le protagoniste et la figure dominante du chapitre), dans l'état de transformation du chapitre |
| `setting` | Couleur et espace | Traduit en choix de timbres (bois, cordes, verre, grave), jamais en mots de lieu. Ex. « victorien » → ensemble de chambre acoustique |
| `narrative_pace` | Mouvement de surface | Mouvement interne (arpèges, notes tenues, figures répétées), pas le tempo seul |
| `link_to_previous` | Continuité | Ce qui reste (souvent le motif du protagoniste et l'espace), ce qui change |

### 4.2 Valence et éveil

Pour chaque chapitre, la bible fixe deux nombres :
- **valence** de −1 à 1;
- **éveil** de 0 à 1, avec un plafond de lecture (proposé : 0,7).

Ces nombres suivent le raisonnement de Babel Bardo et du papier sur la musique de film, où l'ancre émotionnelle simple aligne mieux la musique sur l'histoire. Normalisés sur tout le livre en 4a, ils remplacent la seule « intensité » du design.

### 4.3 Indices émotionnels, adaptés à l'ambient de lecture

Le tempo reste dans la plage de la bible (proposé : 56 à 84 BPM). Le volume reste doux partout.

| Émotion | Mode, harmonie | Tempo dans la plage | Registre | Articulation, mouvement | Timbres typiques | Densité |
| --- | --- | --- | --- | --- | --- | --- |
| Joie | Majeur, consonant | Haut | Médium-aigu | Arpèges légers, détaché | Harpe, célesta, cordes claires, flûte | Modérée |
| Tendresse | Majeur, consonant | Lent | Médium | Legato | Clarinette, violoncelle médium, piano feutré | Clairsemée |
| Sérénité | Majeur ou lydien, consonant | Lent | Médium, étroit | Tenu, respirant | Cordes douces, piano lointain | Très clairsemée |
| Nostalgie | Majeur teinté d'emprunts mineurs | Lent | Médium-aigu | Legato, figure simple répétée | Célesta, boîte à musique, piano lointain | Clairsemée |
| Tristesse | Mineur | Lent | Grave-médium, étroit | Legato | Violoncelle, alto, cordes en sourdine | Clairsemée |
| Mystère, étrangeté | Modal, sans résolution | Lent | Extrêmes, médium vide | Tenu, harmoniques | Timbres vitreux, harmoniques, bourdon | Clairsemée |
| Inquiétude, peur | Mineur, chromatique, dissonant | Moyen, pulsé | Grave + aigu ténu | Trémolo, ostinato lent | Cordes graves en sourdine, contrebasse | Modérée |
| Gravité, solennité | Mineur ou modal, accords larges | Lent | Grave | Tenu | Cordes graves, cor en sourdine | Modérée |
| Colère | Dissonant | Haut | Grave | Accents | Rugueux; **adoucir** pour la lecture (tension sourde plutôt qu'agression) | Modérée |

---

## 5. Gabarit de prompt et règles d'écriture

### 5.1 Gabarit (ordre de Stable Audio 3)

```
$style in $key, $tempo BPM. $voices $mood_words, $energy. $texture. Steady energy and constant texture from the first second to the last. $production.
```

| Bloc | Source | Exemple |
| --- | --- | --- |
| `$style` | Bible, **identique dans tous les chapitres** | *Instrumental chamber ambient underscore* |
| `$key`, `$tempo` | Plan du chapitre (validés) | *D minor*, *66* |
| `$voices` | Plan : 2 à 4 voix, une seule en tête; instrument de la palette + manière de jouer + registre + rôle | *A solo cello plays short, dry, hesitant phrases in its low register.* |
| `$mood_words` | Plan : 2 ou 3 mots d'humeur | *Bleak, eerie and austere* |
| `$energy` | Plan : éveil traduit en mots retenus | *quietly uneasy* |
| `$texture` | Plan : densité et mouvement | *Sparse texture* |
| `$production` | Bible, **identique dans tous les chapitres** | *Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone* |

### 5.2 Règles

1. Que du vocabulaire musical. **Interdits** : noms de personnages et alias, mots du récit (*ghost, Christmas, grave, death…*), genre littéraire (*horror, thriller*), lieu ou époque (traduits en timbres).
2. Aucune négation dans le prompt (*no, not, without*). On décrit ce qui est là. Les exclusions vont dans le `negative_prompt`, en sachant qu'il est peut-être inerte (E1).
3. De 60 à 85 mots, l'essentiel en tête.
4. Entre 2 et 4 voix, une seule en tête.
5. Les blocs de style et de production sont recopiés mot pour mot (cohérence).
6. Volume et énergie retenus partout : *restrained, soft, unhurried*, jamais *loud, epic, powerful*.

### 5.3 Le prompt : assemblé par le code ou écrit par Claude ?

| Option | Avantages | Inconvénients |
| --- | --- | --- |
| A. Claude écrit le prompt entier (plan v1) | Prose naturelle | Fuites de mots du récit, négations, ordre et constantes non garantis, difficile à tester par variantes |
| **B. Hybride (recommandé)** : Claude remplit des champs courts (voix, humeur, énergie, texture), le code assemble avec le gabarit de `prompts/` et les blocs constants de la bible | Ordre et constantes garantis; règles vérifiables champ par champ; variantes faciles à tester (changer l'ordre, retirer un bloc) | Un peu moins fluide (atténué : chaque phrase de voix reste écrite en prose par Claude) |

---

## 6. Exemple : *A Christmas Carol*

Il est écrit à la main à partir des analyses réelles de l'étape 3, et montre ce que 4a et 4b devraient produire. Il sert d'illustration, jamais d'exemple dans les prompts du LLM (risque de biais vers ce livre).

### 6.1 Bible (esquisse)

**Concept.** Un petit ensemble de chambre entendu dans une pièce froide, un soir d'hiver, et qui se réchauffe au fil du livre. **Point de vue** : l'intérieur de Scrooge.

**Leitmotivs de timbre**

| Sujet | Timbre | Transformation |
| --- | --- | --- |
| `ebenezer_scrooge` | Violoncelle solo | I sec, grave, phrases hésitantes et isolées → II legato qui cherche → III médium chaleureux, il rejoint les autres → IV fragile, haché → V chante dans l'aigu, entouré des cordes |
| `jacob_marley` | Bourdon de contrebasse en trémolo lent | — |
| `ghost_of_christmas_past` | Célesta, aigu, figure simple et vacillante | — |
| `ghost_of_christmas_present` | Harpe et cordes pleines, chaleureuses | — |
| `ghost_of_christmas_yet_to_come` | Bourdon très grave, grappes dissonantes de cordes en sourdine | — |
| famille Cratchit / `tiny_tim` | Clarinette solo, médium, tendre | — |

**Plan tonal** : ré mineur (I) → si bémol majeur (II) → sol majeur (III) → ré mineur (IV, retour de la menace du début, plus sombre) → **ré majeur** (V : même tonique, transformée, comme Scrooge).

**Exclusions du livre** : grelots (*sleigh bells, jingle bells*) et chœur. Le mot *festive* n'apparaît jamais dans un prompt.

### 6.2 Arc et prompts

| Stave | Valence | Éveil | Centre de gravité | Couche de fond (sous-texte) |
| --- | --- | --- | --- | --- |
| I | −0,4 | 0,45 | Isolement froid qui devient étrange | Une harmonique chaude, ténue : le froid « peut fondre » |
| II | 0,1 | 0,25 | Nostalgie tendre | Note pédale grave non résolue : le compte reste à régler |
| III | 0,7 | 0,55 | Chaleur généreuse | Tournure mélancolique de la clarinette : la chaise vide |
| IV | −0,8 | 0,70 | Effroi glacé | Harmonique aiguë ténue au violon : une porte reste ouverte |
| V | 0,9 | 0,65 | Joie lumineuse et tendre | Retenue, sans exubérance : la gratitude |

**Stave I** (ré mineur, 66 BPM) :
> Instrumental chamber ambient underscore in D minor, 66 BPM. A solo cello plays short, dry, hesitant phrases in its low register. Muted strings hold cold, thin chords with a faint warm harmonic, over a low double bass drone with slow tremolo. Bleak, eerie and austere, quietly uneasy. Sparse texture. Steady energy and constant texture from the first second to the last. Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone.

**Stave II** (si bémol majeur, 60 BPM) :
> Instrumental chamber ambient underscore in B-flat major, 60 BPM. A celesta plays a slow, simple, music-box-like figure in the high register; a solo cello answers with searching legato phrases. Soft sustained strings drift between major and minor chords over a low pedal note. Nostalgic, wistful and tender, with a quiet ache. Sparse, floating texture. Steady energy and constant texture from the first second to the last. Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone.

**Stave III** (sol majeur, 76 BPM) :
> Instrumental chamber ambient underscore in G major, 76 BPM. A harp plays warm, rocking arpeggios; a solo clarinet sings a gentle, lilting melody with a slightly wistful turn. Full, glowing sustained strings, with the solo cello in its warm middle register. Joyous, warm and generous, lively but unhurried. Moderately full texture. Steady energy and constant texture from the first second to the last. Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone.

**Stave IV** (ré mineur, 60 BPM) :
> Instrumental chamber ambient underscore in D minor, 60 BPM. A solo cello plays fragile, halting phrases in its low register. Muted strings hold dark, dissonant clusters with a slow, trembling tremolo over a deep double bass drone; a thin, fragile high violin harmonic hangs above. Grim, cold and foreboding, unrelenting but restrained. Dense low register. Steady energy and constant texture from the first second to the last. Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone.

**Stave V** (ré majeur, 80 BPM) :
> Instrumental chamber ambient underscore in D major, 80 BPM. A solo cello sings long, warm phrases in its high register, embraced by bright sustained strings. A harp ripples in gentle arpeggios and a solo clarinet adds playful, light answers. Joyful, tender and radiant, buoyant but calm. Flowing, moderately full texture. Steady energy and constant texture from the first second to the last. Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone.

**Prompt négatif commun** (s'il agit) : *vocals, singing, voice, choir, lyrics, drums, percussion, beat, sleigh bells, jingle bells, intro, outro, fade in, fade out, build-up, crescendo, sudden hits, sound effects*.

---

## 7. Conséquences pour la tâche 1.7

### 7.1 `music_bible.json` (4a, un appel)

Les invariants restent fixés par le code et la configuration, pas par le LLM : instrumental, pas de voix, texture constante.

```json
{
  "concept": "A small chamber ensemble heard in a cold room on a winter night, warming as the book goes on.",
  "point_of_view": "Scrooge's inner state",
  "style": "Instrumental chamber ambient underscore",
  "production": "Intimate, close-mic'd chamber recording in a small wooden room, soft natural reverb, warm analog tape tone",
  "palette": ["solo cello", "muted strings", "double bass", "celesta", "harp", "solo clarinet", "solo violin"],
  "harmonic_language": "Mostly consonant modal harmony; dissonance reserved for dread",
  "tempo_range_bpm": [56, 84],
  "home_key": "D minor",
  "motifs": [
    {"subject": "ebenezer_scrooge", "instrument": "solo cello", "sound": "...", "transformation": "..."}
  ],
  "exclusions": ["sleigh bells", "jingle bells", "choir"],
  "score_arc": [
    {"chapter": 1, "dramatic_function": "...", "valence": -0.4, "arousal": 0.45, "key": "D minor"}
  ]
}
```

Validations :
- `subject` limité aux identifiants des personnages (énumération dynamique, comme à l'étape 3);
- les instruments des motifs appartiennent à la palette;
- `score_arc` couvre chaque chapitre une fois;
- éveil ≤ plafond;
- tempo dans les bornes de la configuration;
- tonalités prises dans la liste des 24 tonalités.

### 7.2 `chapter_plan_NN.json` (4b, un appel par chapitre, avec le plan précédent)

Champs, dans l'ordre :
1. **Raisonnement** : `dramatic_function`, `point_of_view`, `center_of_gravity`, `surface_layer`, `undertone_layer`.
2. **Paramètres** : `key`, `tempo_bpm`, `valence`, `arousal`.
3. **Voix** : `voices` (2 à 4 : `instrument` énuméré depuis la palette, `role` parmi lead / counterline / pad / drone / pulse / color, `motif_of` facultatif, `phrase`), `mood_words`, `energy`, `texture`.
4. **Continuité** : `continuity` (`kept`, `changed`), `chapter_exclusions`, `justification` des écarts par rapport à la bible.
5. **Assemblés par le code et enregistrés dans le même fichier** : `prompt`, `negative_prompt`.

Validations :
- une seule voix en tête;
- aucun nom ni alias de personnage, aucune exclusion de la bible, aucune négation dans les phrases;
- prompt assemblé de 60 à 85 mots environ;
- tempo et tonalité présents dans le prompt (par construction).

**Coût** : environ 6 appels Sonnet, de l'ordre de 0,10 à 0,15 $ pour *A Christmas Carol*.

---

## 8. Expériences proposées avant de coder 1.7 (≈ 0,23 $)

Elles valident le gabarit avec des prompts écrits à la main, sans dépendre de 4a et 4b.

- **E1 : le `negative_prompt` agit-il ?** Régénérer la piste de référence A avec la même graine (42) :
  1. paramètres identiques, pour vérifier le déterminisme;
  2. `negative_prompt` vide.

  On compare les fichiers WAV (numpy). Si les deux sorties sont identiques, le prompt négatif est inerte. **2 générations, 0,075 $.**
- **E2 : ancien style contre nouveau gabarit**, sur les staves I et IV (contrastés), même graine :
  - **v1, style du design** : mots du récit, « no intro, no outro ». Ex. *"Instrumental chamber ambient in D minor at 66 BPM, bleak, eerie and darkly comic, a miser's cold counting-house on a foggy Christmas Eve, solo cello for Scrooge, low double bass drone for Marley's ghost, sustained string pads, constant texture, seamless loop, no intro, no outro"*;
  - **v2** : les prompts de la section 6.2.

  Écoute avec la grille (voix, intro ou fondu, adéquation à l'ambiance, discrétion). **4 générations, 0,15 $.**

**Moyen** : une petite option de `trame reference` pour pointer vers un autre fichier TOML (`prompts/experiments/*.toml`) et accepter un `negative_prompt` par prompt. Sorties dans `runs/_experiments/`.

---

## 9. Décisions à valider

1. Prompt **hybride** (section 5.3, option B) : Claude remplit des champs, le code assemble avec un gabarit dans `prompts/`.
2. Couple **valence/éveil** par chapitre, avec un plafond d'éveil de 0,7, à la place de la seule « intensité » du design.
3. **Leitmotiv de timbre avec transformation** du protagoniste au fil du livre.
4. Lancer **E1 et E2** (6 générations, ≈ 0,23 $) avant d'implémenter 1.7.

---

## Sources

- **Stable Audio et Stability AI**
  - [Stable Audio 3.0 Prompt Guide](https://stability.ai/guides/stable-audio-3-prompt-guide)
  - [Stable Audio 2.5 Prompt Guide](https://stability.ai/guides/stable-audio-25-prompt-guide) (non lu : page déplacée)
  - [stableaudio.com, prompt structure](https://stableaudio.com/user-guide/prompt-structure) (extrait seulement)
  - [Stable Audio Open (arXiv 2407.14358)](https://arxiv.org/html/2407.14358v2)
- **fal.ai** : [API Stable Audio 3 Medium](https://fal.ai/models/fal-ai/stable-audio-3/medium/text-to-audio/api)
- **Autres guides de prompts**
  - [ElevenLabs Music best practices](https://elevenlabs.io/docs/overview/capabilities/music/best-practices)
  - [Lyria prompt guide (DeepMind)](https://deepmind.google/models/lyria/prompt-guide/)
  - [Lyria prompt guide (Gemini API)](https://ai.google.dev/gemini-api/docs/lyria-prompt-guide)
- **Projets texte-vers-musique**
  - [Babel Bardo](https://arxiv.org/html/2411.03948v3)
  - [MetaBGM](https://arxiv.org/html/2409.03844v1)
  - [Video-Guided Text-to-Music](https://arxiv.org/html/2506.12573)
  - [MM-StoryAgent](https://arxiv.org/pdf/2503.05242)
  - [Trailer generation](https://arxiv.org/pdf/2601.23121)
  - [M2M-Gen](https://arxiv.org/pdf/2410.09928)
  - [Long structured pieces](https://arxiv.org/pdf/2410.00344)
  - [Name-Free Gap](https://arxiv.org/html/2509.00654v1)
  - [Mubert](https://mubert.com/blog/text-to-music-prompt-what-it-controls)
- **Psychologie de la musique**
  - [Gabrielsson, Oxford Handbook of Music Psychology](https://academic.oup.com/edited-volume/34489/chapter/292614599)
  - [Music and emotion (Wikipedia)](https://en.wikipedia.org/wiki/Music_and_emotion)
- **Lecture**
  - [PMC7596708](https://pmc.ncbi.nlm.nih.gov/articles/PMC7596708)
  - [Ba et Hu 2025](https://repository.eduhk.hk/en/publications/effects-of-background-music-tempo-and-mode-on-reading-comprehensi/)
  - [Springer 2024](https://link.springer.com/article/10.1007/s41809-024-00144-8)
  - [Eno, Music for Airports (OUP)](https://blog.oup.com/2018/12/brian-eno-music-for-airports/)
- **Composition à l'image**
  - [Spotting session (Packt)](https://packtpub.com/en-ph/product/scoring-to-picture-in-logic-pro-9781837636891/chapter/chapter-1-understanding-film-music-industry-standards-2/section/what-is-a-spotting-session-ch02lvl1sec05)
  - [Composing for Film (B&H)](https://www.bhphotovideo.com/explora/node/96206)
  - [DocumentaryTube](https://www.documentarytube.com/blog/how-film-composers-create-a-score-that-serves-the-story/)
  - [Film Independent](https://www.filmindependent.org/?p=131002)

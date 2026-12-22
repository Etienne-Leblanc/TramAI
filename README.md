# TramAI : guide de remise

**8IAR201, IA générative et ses applications (UQAC), automne 2026. Étienne Leblanc.**

TramAI prend un livre en anglais de Project Gutenberg et produit, pour chaque chapitre, une boucle musicale d'ambiance de 1 min 30 à 3 min, à écouter en lisant. Claude lit le livre et agit comme directeur musical, un modèle audio génère la musique, et le code rend chaque piste bouclable.

Ce guide explique comment écouter les pistes, comment lancer l'application, et ce qui a changé depuis la présentation 2.

## 1. Écouter sans installer l'application

Les 41 pistes finies (1 h 42 de musique) sont des fichiers Ogg, lisibles par la plupart des lecteurs audio (VLC, par exemple). Elles se trouvent dans `runs/<dossier>/loops/`, une par chapitre. Pour tout récupérer d'un coup sur GitHub : bouton **Code**, puis **Download ZIP**.

| Livre | Dossier dans `runs/` | Pistes | Modèle audio | Thèmes mélodiques |
| --- | --- | --- | --- | --- |
| *A Christmas Carol* | `christmas-carol` | 5 | Stable Audio 3 | non |
| *A Christmas Carol* | `christmas-carol-themes` | 5 | Stable Audio 3 | **oui** |
| *Metamorphosis* | `metamorphosis` | 3 | Stable Audio 3 | non |
| *Metamorphosis* | `metamorphosis-themes` | 3 | Stable Audio 3 | **oui** |
| *Metamorphosis* | `metamorphosis-elevenlabs` | 3 | ElevenLabs Music 2.5 | non |
| *Alice's Adventures in Wonderland* | `alice-s-adventures-in-wonderland-2` | 12 | Stable Audio 3 | non |
| *The Call of the Wild* | `the-call-of-the-wild` | 7 | Stable Audio 3 | non |
| *Heart of Darkness* | `heart-of-darkness` | 3 | Stable Audio 3 | non |

**Pour entendre la nouveauté en quelques minutes**, le dossier `annexes/` contient deux montages. Pour chaque chapitre, on entend 22 secondes sans thèmes, puis 22 secondes avec thèmes. Les dossiers `theme_solos/` des deux livres avec thèmes contiennent aussi les mélodies jouées par un instrument seul.

## 2. Lancer l'application (gratuit, sans clé)

1. Installer [uv](https://docs.astral.sh/uv/getting-started/installation/), qui gère Python et les dépendances :
   - Windows : `winget install --id=astral-sh.uv -e`
   - macOS ou Linux : `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. Télécharger le dépôt (`git clone https://github.com/Etienne-Leblanc/TramAI.git`, ou **Code**, puis **Download ZIP**), ouvrir un nouveau terminal dans son dossier, puis lancer :

```
uv sync
uv run trame player --port 7860
```

3. Ouvrir <http://127.0.0.1:7860> dans un navigateur.

La première installation demande une connexion Internet et environ 600 Mo d'espace disque. Dans l'application :

- **My books** : choisir un livre, puis un chapitre. La piste joue en boucle.
- Le bouton **i** montre le plan musical écrit par Claude et le prompt envoyé au modèle audio.
- **Chapter themes** et **Book themes** (livres « melodic themes ») présentent les mélodies, ce qu'elles représentent, et permettent d'écouter chacune seule.
- **Add a book** : ajouter un livre de Project Gutenberg. L'ajout est généralement gratuit, mais générer sa musique demande des clés.

## 3. Générer de nouvelles pistes (avec vos propres clés)

**Aucune clé d'API n'est fournie.** Pour générer de nouvelles pistes, vous devez ajouter les vôtres :

1. Copier le fichier `.env.example` et nommer la copie `.env`.
2. Y inscrire une clé [Claude](https://platform.claude.com/settings/keys) et une clé [fal.ai](https://fal.ai/dashboard/keys). Les deux services sont payants.
3. Relancer l'application et ajouter un livre qui n'est pas déjà dans la liste.

L'application affiche le coût estimé et attend une confirmation avant de générer. Ordre de grandeur pour un livre de 5 chapitres :

| Choix | Coût estimé |
| --- | --- |
| Stable Audio 3, sans thèmes | environ 0,75 $ |
| Stable Audio 3, avec thèmes | environ 1,50 $ |
| ElevenLabs Music 2.5 | environ 6,60 $ (1,20 $ par piste) |

## 4. Comment ça fonctionne

| Étape | Qui | Résultat |
| --- | --- | --- |
| 1. Segmentation | Code, et Claude Haiku en cas de doute | Le livre découpé en chapitres |
| 2. Résumés et analyse du livre | Claude Haiku, puis Sonnet | Ton, personnages, lieux |
| 3. Analyse des chapitres | Claude Sonnet | Ambiance et tension de chaque chapitre |
| 4. Direction musicale | Claude Sonnet | Une « bible musicale » pour le livre, un plan par chapitre et, au choix, des thèmes mélodiques |
| 5. Génération | Stable Audio 3 ou ElevenLabs | Une piste par chapitre |
| 6. Bouclage | Code | Une coupe en mesures entières et un fondu enchaîné |
| 7. Écoute | Application TramAI | Bibliothèque et lecteur |

Chaque étape écrit son résultat dans `runs/<dossier>/`. On peut donc y lire tout le raisonnement de Claude, du résumé jusqu'au plan musical.

## 5. Ce qui a changé depuis la présentation

La dernière diapo annonçait trois chantiers avant la remise finale.

| Chantier annoncé | État |
| --- | --- |
| Segmentation hybride (code et LLM) | **Terminé** |
| Thèmes musicaux | **Terminé** et intégré à l'application |
| Performance (chunks d'ElevenLabs, meilleurs prompts) | **Non réalisé** : mis de côté au profit des thèmes |

### Segmentation

À la présentation, le code ne reconnaissait que les titres de chapitres numérotés. Il procède maintenant par paliers :

1. il cherche les titres numérotés, avec des règles plus souples;
2. s'ils sont douteux, il s'appuie sur la table des matières;
3. s'il doute encore, Claude Haiku tranche. Il ne reçoit que la liste des titres possibles, jamais le livre, pour moins de 0,01 $. Le code vérifie ensuite sa réponse.

Sur 14 livres de référence, dont 7 choisis pour leur difficulté, le nombre de livres bien découpés est passé de **7 à 14**. Ces livres ont aussi servi à mettre les règles au point : ce résultat ne garantit pas la même réussite sur n'importe quel livre.

### Thèmes mélodiques

Les modèles audio ignorent souvent les consignes musicales précises, une limite mentionnée à la présentation. Un texte ne suffit pas à leur faire jouer une mélodie donnée. La solution retenue leur fait **entendre** cette mélodie :

1. **Composer.** Claude écrit un thème principal et des motifs. Un motif représente un élément important de l'histoire : un personnage, un lieu, une idée.
2. **Transformer.** Pour chaque chapitre, Claude réécrit ces mélodies selon l'état de ce qu'elles représentent (harmonie, rythme, style). Le code vérifie qu'elles restent reconnaissables et jouables par l'instrument.
3. **Interpréter.** Stable Audio rejoue chaque mélodie avec un instrument seul.
4. **Guider.** Le code assemble ces interprétations en un guide stéréo, et Stable Audio génère la piste finale à partir de ce guide et du plan du chapitre.

Dans les 8 pistes produites ainsi, on retrouve de **84 à 100 %** des notes des mélodies à leur place, alors que le hasard seul en donnerait de 10 à 20 %. Cette mesure est automatique. Elle ne dit rien de la beauté du résultat, qui se juge à l'écoute.

## 6. Limites actuelles

- Seuls les textes de Project Gutenberg, en anglais, sont pris en charge.
- Les thèmes mélodiques fonctionnent avec Stable Audio 3, pas avec ElevenLabs.
- Les notes très courtes, surtout à la harpe, se perdent plus facilement.
- La jonction de la boucle est un fondu enchaîné; elle n'est pas réparée par un modèle audio.
- La qualité sonore reste inégale d'une piste à l'autre. Je suis le seul à avoir testé les pistes à l'écoute. Celles de la présentation ont reçu des commentaires positifs, mais il n'y a pas eu d'évaluation formelle.

## 7. Ce que contient le dépôt

Ce dépôt contient la version finale du projet.

- **Les pistes.** Toutes les trames finies sont incluses, en Ogg Vorbis de haute qualité pour alléger le téléchargement.
- **Les textes.** Les livres viennent de Project Gutenberg. La traduction de *Metamorphosis* (David Wyllie) est protégée par le droit d'auteur : son texte n'est pas inclus, seulement les analyses et la musique.
- **Les clés d'API.** Aucune n'est incluse (voir la section 3).

## 8. Pour aller plus loin

- `docs/guide-du-depot.md` : le rôle de chaque fichier du projet.
- `docs/plan-realisation.md` : le plan, les mesures détaillées et les coûts.
- `docs/design-projet-trame-sonore.md` : le design initial.
- `prompts/` : tous les prompts envoyés à Claude et aux modèles audio.
- `uv run pytest` lance les tests, qui n'appellent aucun service payant.

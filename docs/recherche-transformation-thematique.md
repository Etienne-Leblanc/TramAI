# Transformer un thème musical : recherche et choix pour le projet

Recherche faite le 2026-12-22 pour la tâche T1 (section 3.2 du plan). Question : comment un compositeur fait-il revenir un thème sous une autre forme, tout en le gardant reconnaissable ? Les réponses alimentent `prompts/theme_variations.system.md` et la mesure d'identité de `themes.py`.

## 1. Ce que disent les sources

### La transformation thématique
Liszt et Berlioz en ont fait une méthode : un même thème revient dans des rôles contrastés, au point que le thème transformé « a sa propre vie » [1]. Les moyens cités sont la transposition, l'inversion, l'augmentation et la diminution des durées, et la fragmentation. La variation classique y ajoute l'ornementation, un nouveau rythme (syncopes), d'autres accords sous la même mélodie, le changement de mode, la réduction du thème à ses notes essentielles et le changement d'instruments [2].

### Le leitmotiv au cinéma
Une thèse de l'Université de l'Oregon [3] applique à la musique de film les procédés décrits par Matthew Bribitzer-Stull (*Understanding the Leitmotif*, 2015) :

| Procédé | Effet | Exemple donné |
|---|---|---|
| Corruption harmonique | La mélodie reste presque intacte, mais les accords dessous deviennent sombres ou chromatiques | *Edward Scissorhands* : le thème innocent d'Edward sur des accords étrangers, à la mort de l'inventeur |
| Changement de mode | Un accord ou un passage bascule en mineur au moment d'une perte | Les adieux de Kim et d'Edward |
| Troncature | Le thème s'arrête avant sa fin | 7 notes sur 12, pour un souvenir |
| Fragmentation | On n'entend que des bribes : quelque chose apparaît ou disparaît | L'amour naissant de Kim |
| Changement de texture | Autre tempo, autre orchestration : le personnage a changé | *Elf* : le thème joyeux devient lent, clarinette seule et cordes douces |

Je n'ai pas pu lire le livre de Bribitzer-Stull lui-même : ces définitions viennent de la thèse, qui le cite.

### Un thème, plusieurs « settings »
Dans *Le Seigneur des anneaux*, Howard Shore reprend le thème de la Comté dans plusieurs versions complètes, dont une pensive et une en forme d'hymne [4][5]. La mélodie est la même; l'accompagnement, les instruments et l'allure changent. (Je n'ai lu de ces deux sources que des extraits.)

### Ce qui garde une mélodie reconnaissable
- Une mélodie garde son identité malgré un changement de hauteur, de tempo ou de timbre, parfois malgré un changement de rythme, mais rarement malgré un changement de **contour** (la suite des montées et des descentes) [6].
- Le **mode** est une dimension discrète : dans une expérience avec des musiciens et des non-musiciens, les mélodies qui ne diffèrent que par le mode sont jugées les plus semblables, et tout le monde distingue mal la version majeure de la version mineure [7].

Conséquence pour le projet : passer de mineur à majeur ne suffit pas à montrer qu'un personnage ou un lieu a changé. Il faut aussi toucher aux accords, à des notes choisies, au rythme et au style, en gardant le contour.

### Ce qui donne son caractère à la musique
Une expérience sur six paramètres [8] classe leur poids ainsi : mode, tempo, registre, intensité, articulation, timbre. Leurs effets s'additionnent.
- Joyeux : majeur, rapide, aigu, piqué.
- Triste : mineur, lent, lié, timbre sombre.
- Effrayant : mineur, grave, fort.
- Paisible : majeur, lent, doux.

## 2. Choix pour Trame sonore

1. **Claude réécrit les notes.** Des réglages appliqués par le code (octave, durées doublées) ne suffisent pas. La nouvelle étape 4d fait réécrire chaque mélodie, pour chaque chapitre : notes, accords, articulation et accompagnement. Claude part de l'état de ce que le motif représente dans le chapitre, choisit un style, puis combine 2 à 5 techniques.
2. **Un catalogue de 22 techniques** en quatre familles (harmonie, mélodie, rythme, texture et style). Chaque variation déclare celles qu'elle utilise.
3. **Des accords et des notes altérées.** Une note peut être haussée ou baissée d'un demi-ton, et un accord peut être emprunté, diminué, suspendu, enrichi ou posé sur une autre basse.
4. **Neuf accompagnements** : aucun, accords tenus, hymne, arpège, pulsation, piqué, ostinato, trémolo, bourdon. C'est ce qui rend un thème bondissant ou pesant, avec le choix des instruments dans la palette du livre.
5. **Le thème doit rester reconnaissable.** Le code aligne la variation sur l'original, note à note, en comptant le contour plus que le rythme et sans pénaliser les altérations. Sur des mélodies aléatoires de même longueur, le seuil retenu accepte 99 % des variations fidèles, et écarte toutes les mélodies étrangères de 8 mesures et 91 % de celles de 3 mesures. Une variation trop éloignée est renvoyée une fois à Claude; si elle l'est encore, elle est gardée et signalée. C'est un garde-fou : l'oreille reste juge.
6. **Chaque retour est nouveau.** Claude reçoit les variations des chapitres précédents et ne doit pas en reprendre la combinaison.
7. **Le thème est composé pour être transformé** : une tête de 3 à 5 notes reconnaissable seule, une cellule rythmique claire, une harmonie simple, pour qu'un accord changé s'entende.
8. **Des motifs variés, distincts et qui reviennent.** Un premier essai sur *A Christmas Carol* a donné six motifs de personnages, dont cinq entendus dans un seul chapitre et deux presque identiques à un autre : rien ne pouvait se transformer. Le code demande maintenant au moins un motif qui ne soit pas un personnage (à partir de trois), au plus deux motifs limités à un chapitre, et des mélodies qui ne se ressemblent pas. Contre le thème principal, il compare seulement les ouvertures, car un motif de quelques notes trouve presque toujours une place quelque part dans huit mesures.

**Contraintes propres au projet.** Une boucle tient un seul état et accompagne la lecture : les variations restent douces et régulières. L'intensité vient de l'harmonie, du registre et de la densité, jamais du volume.

**Laissé de côté pour l'instant.** Superposer deux motifs (contrepoint) et les rythmes ternaires à l'intérieur du temps.

## Sources

1. [Thematic transformation (Wikipédia)](https://en.wikipedia.org/wiki/Thematic_transformation)
2. [Variation (Wikipédia)](https://en.wikipedia.org/wiki/Variation_(music))
3. [Scott Dinsfriend, thèse sur le *Leittonwechsel* dans la musique de film, Université de l'Oregon, 2025](https://scholarsbank.uoregon.edu/bitstreams/9f1fff42-205e-4ccd-95df-48dab2abfdc5/download)
4. [Concerning Hobbits (Wikipédia)](https://en.wikipedia.org/wiki/Concerning_Hobbits)
5. [The Annotated Score, *The Fellowship of the Ring*](https://www.elvish.org/gwaith/pdf/fotr_annotated_score_2.pdf)
6. [Kim, Chai, Garcia et Vercoe, *Analysis of a contour-based representation for melody*, MIT Media Lab](https://sound.media.mit.edu/Papers/moo_MelodyRepr.pdf) (qui cite Levitin)
7. [Halpern, Bartlett et Dowling, *Perception of mode, rhythm, and contour in unfamiliar melodies*, 1998](https://labs.utdallas.edu/mpac/files/2021/03/1998-2.pdf)
8. [Eerola, Friberg et Bresin, 2013](https://pmc.ncbi.nlm.nih.gov/articles/PMC3726864)

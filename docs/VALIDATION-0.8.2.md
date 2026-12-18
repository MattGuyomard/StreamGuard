# Fiabilité du direct expérimental 0.8.2

18 décembre 2026 · [[VALIDATION-0.8.1]] · [[DECISIONS]] · [[HANDOFF]]

## Méthode indépendante

Référence `bc343a1`, vérifiée avant commit avec 123 tests en 132,25 s. Rejeu CUDA à 30 Hz dans un consommateur mémoire. Retard 650 ms, intervalle maximal 500 ms, même machine et mêmes originaux que la campagne précédente. A désigne Roblox (220 images), B Rob Run (377 images). Les mesures incluent la vidange du tampon. Aucun test OBS, réseau ou installation.

Dans `tools/visual_truth.py`, les coordonnées ont été relevées visuellement sur les originaux ramenés en 1920 × 1080. Vérification des plages par correspondance de gabarits sans OCR et inspection de recadrages. A couvre les huit lignes du classement de 75 à 110 et deux lignes par carte de profil sur 135–163 et 196–219. B couvre l’identifiant du HUD sur 0–192 et 229–376 et une étiquette mobile sur 118–121. Les intervalles sont inclusifs. Témoins publics dans les barres d’actions, indicateurs, menu, objectif et avertissement. Les annotations ne sont jamais fournies au détecteur. Les deux vidéos ont servi au développement. Aucun corpus externe réservé à la validation.

Les recadrages de sortie sont comparés en mémoire aux pixels originaux du même numéro d’image avant compression. Les traits clairs sont estimés avec un seuil relatif de 70 % du maximum local et un plancher de 65. Tous les traits identiques indiquent une exposition intacte. Toute fraction restante déclenche une alerte partielle à revoir. Le compteur par image privilégie une exposition intacte sur un fragment. Un seul pixel différent suffit à écarter un témoin public de la catégorie entièrement préservée. Ce test sévère mesure une altération, pas nécessairement une perte complète de lisibilité. Une plaque peut être au mauvais endroit ou laisser subsister des fragments ailleurs. Le contrôle ne couvre ni les pseudos non annotés, ni les coordonnées et identifiants de serveur, ni les indices sonores. Il ne remplace pas une revue humaine exhaustive.

Deux débits distincts sont rapportés. Le débit historique déduplique les sorties avec au moins une plaque vérifiée. Le débit sur annotations exige en plus une plaque couvrant au moins 80 % du rectangle privé. Le dénominateur est la durée entière du rejeu, même quand aucun pseudo n’est annoté. Une substitution sur un témoin public est comptée à partir de 50 % de recouvrement. Les masques seuls et les écrans neutres ne valent jamais une image avec alias.

## Résolutions comparées

Douze images par extrait, quatre groupes de trois images consécutives, dont la transition du nom flottant. Médiane/p95 en ms, puis nombre de correspondances géométriques et nombre de rectangles intégralement couverts par une seule boîte après marge. Correspondance si au moins 70 % du témoin est couvert avant marge et aire détectée au plus six fois supérieure. A contient 144 observations sensibles de hauteur ≤ 14 px, B en contient 13 plus grandes. Les seuils de protection effectifs ne sont pas modifiés dans ces expériences hors ligne.

| Proposition | A ms | A accord / complet | B ms | B accord / complet |
|---|---:|---:|---:|---:|
| Plein cadre 1920 | 58/64 | 130/134 | 49/53 | 13/13 |
| 960 | 23/55 | 24/46 | 17/18 | 13/13 |
| 960 + 1920 | 81/96 | 131/136 | 70/77 | 13/13 |
| Quatre tuiles chevauchantes 1024 × 608 | 77/106 | 130/130 | 59/62 | 13/13 |
| Adaptatif selon le mouvement et le nombre de régions | 23/25 | 24/46 | 20/69 | 13/13 |
| 960 + deux recadrages dynamiques au plus | 34/150 | 32/54 | 47/137 | 13/13 |
| 960 + traits fins | 30/43 | 72/98 | 24/26 | 13/13 |
| Plein cadre toutes les trois images et anciennes boîtes + 960 | 25/65 | 133/137 | 16/70 | 13/13 |

La dernière ligne bénéficie artificiellement du caractère fixe des listes. Ces boîtes périmées ne donnent aucune garantie à l’apparition d’un nouveau nom. La stratégie à 960 perd 88 couvertures intégrales sur A. Aucune variante réduite retenue. Le moteur conserve la pleine résolution, les traits fins et ajoute une protection des cellules manquantes.

## Reproduction

```powershell
$a = (Get-ChildItem *011940.mp4).FullName
$b = (Get-ChildItem *181229.mp4).FullName
$cu = '.venv-cuda\Scripts\python.exe'
& $cu tools/compare_scales.py $a $b
& $cu tools/validate_progressive.py --video $a --count 220 --truth A --provider CUDAExecutionProvider
& $cu tools/validate_progressive.py --video $b --count 377 --truth B --provider CUDAExecutionProvider
.venv\Scripts\python.exe -m pytest tests -q --tb=short
```

La comparaison historique a utilisé le code source extrait temporairement par `git archive` de `bc343a1` avec le nouveau banc. L’ancien moteur ne remontait pas les coordonnées de ses plaques à l’auditeur. Les commandes ci-dessus testent le moteur courant. Seuls des agrégats sont conservés dans le coffre.


## Rejeux comparables

Même banc d’annotations pour les deux versions. Les passages 1 et 2 utilisent le même code de production. Les retards sont les p50/p95/p99 en ms. La colonne UI concerne les témoins intacts parmi les images non neutres. Les expositions sont des images, les observations des rectangles privés sur ces images non neutres.

| Version | Extrait | Neutres | Masques seuls | Avec alias/s | Sur pseudo annoté/s | UI intacte | Expositions intactes / partielles seules | Observations | Retard |
|---|---|---|---:|---:|---:|---|---|---:|---|
| 0.8.1 | A | 130/220 (59,1 %) | 34 | 6,96 | n.d. | 0/615 | 6 / 0 | 472 | 681/899/943 |
| 0.8.1 | B | 188/377 (49,9 %) | 56 | 10,03 | n.d. | 0/469 | 0 / 0 | 173 | 672/712/763 |
| 0.8.2 passage 1 | A | 116/220 (52,7 %) | 45 | 7,37 | 2,87 | 77/684 (11,3 %) | 0 / 0 | 576 | 705/894/942 |
| 0.8.2 passage 1 | B | 165/377 (43,8 %) | 81 | 9,89 | 7,70 | 17/522 (3,3 %) | 0 / 0 | 192 | 685/765/828 |
| 0.8.2 passage 2 | A | 112/220 (50,9 %) | 42 | 8,17 | 2,23 | 83/709 (11,7 %) | 0 / 0 | 616 | 682/781/829 |
| 0.8.2 passage 2 | B | 181/377 (48,0 %) | 71 | 9,43 | 7,69 | 19/482 (3,9 %) | 0 / 0 | 176 | 680/756/806 |

Sur le deuxième passage, 48 des 89 images annotées privées de A et 174 des 341 de B sont sorties non neutres. Les autres sont protégées par écran neutre et exclues de la mesure de lisibilité. En comptant tous les témoins publics, même neutralisés, la préservation tombe à 83/1461 (5,7 %) et 19/933 (2,0 %). Sur les images non neutres, les altérations de témoins publics sont de 607 et 505 au premier passage, 626 et 463 au second. Deux substitutions par alias recouvrent des témoins publics sur A au premier passage, aucune au second ni sur B. Les autres altérations incluent aussi les marges et les cellules de mouvement.

Sur A en 0.8.1, le contrôle visuel des recadrages confirme qu’un nom très court en dernière ligne reste lisible. Plusieurs images ont des pixels de sortie identiques. Les six alertes concernent ce même emplacement. En 0.8.2, la complétion géométrique de la colonne permet de masquer cette ligne même sans OCR. Sur les exemples inspectés, les plaques du classement sont compactes et contrastées mais leur fond plat se distingue du panneau. Sur B, le même numéro court revient dans la zone de statut, avec des variations de couleur et d’alignement. Le recadrage des annotations peut couper une partie de la plaque. La lecture de ces échantillons ne valide ni le style ni la stabilité de toutes les identités.

## Origine des écrans neutres

Le banc accepte `--trace` pour la liste bornée des couples numéro d’image et motif. Une sortie neutre reçoit un seul motif principal. Une expiration de sortie est prioritaire. Les événements locaux et les abandons de file sont comptés à part. La neutralisation terminale d’un consommateur interruptible n’ajoute pas d’image au rejeu.

| Passage | Décor dense après halo | Dépassement après regroupement | Changements protégés localement | Suivi individuel / panneau perdu |
|---|---:|---:|---:|---:|
| A 1 | 86 | 30 | 34 | 10 / 2 |
| B 1 | 145 | 20 | 51 | 15 / 0 |
| A 2 | 81 | 31 | 28 | 8 / 1 |
| B 2 | 160 | 21 | 41 | 15 / 0 |

Sur ces quatre rejeux, aucune expiration, perte de file, erreur ou neutralisation pour couverture temporelle manquante. Les deux tests de mouvement expliquent tous les écrans neutres. Le changement de pixels mesure aussi la compression et l’animation. Il ne prouve pas une rotation de caméra. Les apparitions ou déplacements de boîtes, les lectures incertaines, la perte du suivi et l’erreur OCR locale conservent leurs masques. Un décalage d’un pixel peut être compté comme une nouvelle boîte. Les compteurs ne mesurent donc pas un nombre de nouveaux joueurs.

Un essai intermédiaire sur A a donné 25 pertes par saturation et 54 expirations. La recherche de points et les pyramides optiques étaient calculées sur la totalité de l’image pour chaque groupe. La limitation de ces calculs au panneau avec marge et la comparaison des rectangles par ensemble ont précédé la disparition de ces pertes. Les seuils de durée et de mémoire n’ont pas changé.

## Décision

**Diffusion refusée.** Le palier historique de 5 images distinctes avec alias est maintenu sur les deux extraits. Seul B dépasse 5 images/s avec une plaque sur un pseudo annoté. Le seuil de 20 % de neutres reste hors d’atteinte avec cette couverture. Le garde-fou compare toujours tous les canaux, dilate les différences de quatre pixels et bloque au-delà de 65 % avant et après regroupement. Même en supprimant le seul coût du regroupement, les 81/220 et 160/377 du dernier passage dépasseraient déjà 20 %. Aucun écran répété artificiellement. La priorité suivante est une preuve de couverture locale en mouvement, de meilleures annotations des textes transitoires et une validation indépendante sur des scènes inédites.

## Non-régression

`.venv\Scripts\python.exe -m pytest tests -q --tb=short` donne 134 tests réussis en 129,61 s, dont 11 nouveaux tests de fiabilité. `-m compileall -q src tools tests` et `git diff --check` sans erreur. Aucune installation.

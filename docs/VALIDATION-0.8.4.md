# Compréhension des interfaces et ordonnancement 0.8.4

18 décembre 2026 · [[VALIDATION-0.8.3]] · [[DECISIONS]] (D073–D079) · [[HANDOFF]]

## Méthode

Comparaison avec `0a46eb6` (0.8.3) **dans la même session et sur la même machine** (Ryzen 5 5600X, RTX 3060, CUDA via `.venv-cuda`). La version de référence tourne dans un arbre de travail détaché, avec les outils de mesure de la 0.8.4 : ceux-ci ajoutent des compteurs sans modifier les anciens. Les critères de `visual_truth.py` sont inchangés. Deux compteurs sont ajoutés :
- `ui_legible` : au moins 90 % de l'encre à moins de 24 niveaux sur chaque canal ;
- `private_legible` : même critère, appliqué aux pseudos annotés pour détecter une fuite lisible.

Rejeu à 30 Hz, retard de 650 ms, intervalle maximal de 500 ms. A désigne Roblox (220 images), B Rob Run (377 images). P est une **séquence synthétique indépendante**, nouvelle dans `--scene panel`, sans lien avec les deux extraits de développement. Elle contient :
- une texture dense et contrastée qui défile de 6 px par image ;
- une barre de cinq libellés et une consigne, publiques ;
- deux pseudos mobiles, dont un mot simple ;
- un pseudo fugitif, visible deux images sur 23.

Seuls des agrégats sont conservés. Les variations d'un passage à l'autre sont importantes (charge CPU) : les plages indiquées vont du passage le plus faible au plus fort.

## Résultats

UI intacte : nombre de témoins publics identiques au pixel près sur l'ensemble des témoins, images neutres comprises (critère de la 0.8.2). UI lisible : nouveau critère, sur le même total. Retard en ms (p50/p99).

| Extrait | Version | Neutres | UI intacte | UI lisible | Alias sur pseudo annoté/s | Fuites (intactes / lisibles / fragments) | Retard | Cœurs |
|---|---|---|---|---|---:|---|---|---:|
| A | 0a46eb6 | 13,6 % | 54/1461 (3,7 %) | 57 (3,9 %) | 3,75 | 0 / 0 / 0 | 732/1076 | 7,87 |
| A | 0.8.4 ×2 | 11,8–12,7 % | 164–201 (11,2–13,8 %) | 260–320 (17,8–21,9 %) | 7,2–9,0 | 0 / 0 / 0 | 785–805/1090–1175 | 5,2–5,5 |
| B | 0a46eb6 | 2,9 % | 138/933 (14,8 %) | 138 (14,8 %) | 13,9 | 0 / 0 / 0 | 720/871 | 8,11 |
| B | 0.8.4 ×2 | 2,7–4,0 % | 242 (25,9 %) | 373–379 (40,0–40,6 %) | 12,4–15,4 | 0 / 0 / 1–3 alertes | 713–718/928–1052 | 5,4–5,5 |
| P | 0a46eb6 | 0 % | 97/1800 (5,4 %) | 97 | — | 0 / 0 / — | 857/1104 | 7,75 |
| P | 0.8.4 ×2 | 12,7–17 % | 1057–1217 (74–78 %) | identique | — | 0 / 0 / — | 963–1123/1224–1250 | 4,5–4,6 |

- FPS de capture et de sortie : 25–27 i/s sur A et B dans les deux versions.
- GPU : 30–40 % d'occupation. RAM maximale : 2,5–2,8 Go. La VRAM n'est pas mesurée séparément.
- Aucune plaque d'alias n'a été posée sur un témoin public (`ui_alias` 0), contre 2 sur A en 0.8.3.
- **Alertes B.** Ce sont les mêmes que celles analysées en 0.8.3 : un pixel sur environ 300, sous une plaque d'alias. `private_legible` reste à 0.
- **Régression sur P.** 13 à 17 % d'images neutres pour cause de sorties expirées, contre 0 % en 0.8.3, et un retard p50 plus élevé. Sur ce cas extrême, où toute l'image bouge, les trois processus de préparation tournent avec moins de threads OpenCV (D074) et ne suivent plus. La sortie calcule alors en ligne et prend du retard. Les images concernées sont neutres, sans fuite. A et B ne sont pas touchés.

## Causes de disparition des témoins (`tools/diagnose_public.py`)

Une cause est attribuée à chaque témoin public endommagé, pour chaque image publiée. Le tableau donne la part de chaque cause au départ, en 0.8.3.

| Cause | A | B | Traitement |
|---|---|---|---|
| Région jamais relue (« provisoire ») : 641 régions sur 806 jamais lues sur A, environ 72 boîtes par travail pour 10 lues | 45 % | 50 % | Ordonnanceur avec vieillissement, lots de 12, threads OpenCV (D073, D074) |
| Région confirmée des deux côtés mais boîtes décalées de 1 à 2 px (association par égalité exacte) | 12 % | 22 % | Association par recouvrement (D076) |
| Texte confirmé sur un décor mouvant : boîte entière masquée | inclus ci-dessus | inclus ci-dessus | Restitution des pixels identiques et du reste depuis l'analyse voisine (D076) |
| Message confirmé effacé de la mémoire à sa relecture (la branche « mémorisé » excluait la catégorie MESSAGE) | — | majoritaire après la correction précédente | D075 |
| Lecture incertaine (mots isolés sans règle) | 12–16 % | 7–10 % | Groupes graphiques (D077), effet faible |
| Écran neutre | 14 % | 2 % | Inchangé |

**Principal responsable : l'ordonnancement**, avant la classification. L'OCR en direct lisait environ 17 ms par ligne, contre 4,4 ms isolé. En cause, la sursouscription des threads OpenCV et la contention CPU. Le budget de 18 lignes par travail ne couvrait pas les boîtes détectées.

**Barre d'actions de Roblox.** Dans la règle de Codex, la condition bloquante est l'appartenance de chaque mot à une liste lexicale. Les libellés de la barre n'y figurent pas, et l'utilisateur exclut ce type de critère. La nouvelle règle de groupe, sans liste, refuse la plupart des membres : ce sont des compteurs et des raccourcis (formes `9.9a`, `+9.9a/a`) que la règle des mots écarte délibérément. Il reste rarement trois membres prêts en même temps (compteurs `row_1`/`row_2`).

## Sécurité : vérifications ciblées

Les tests `tests/unit/test_ui_memory_safety.py` (28 cas) couvrent ces situations :
- deux textes différents de même taille ;
- un caractère changé ;
- des pseudos courts ressemblant à des commandes ;
- un texte pâle ou fin ;
- un pseudo ajouté dans une phrase ;
- une géométrie identique avec un texte différent ;
- un groupe de libellés contenant des membres en forme de pseudo ;
- une région sensible transportée sur un texte public.

**Risque confirmé et corrigé.** En 0.8.3, `ink_stable` acceptait « Player12 » → « Player13 », « Score 120 » → « 128 » et une phrase suivie d'un pseudo court. Le critère était un écart moyen, alors que la documentation annonçait une comparaison stricte. Désormais, au moins 98 % de l'encre doit rester inchangée, avec un seuil réduit pour les textes pâles (D078).

**Restitution publique.** Elle ne prend jamais le pas sur un masque transporté, sauf si seules des régions publiques confirmées se trouvent à portée du déplacement maximal du flot.

## Non traité dans cette itération

- **Rendu natif en direct (section 5).** Il n'a pas été entrepris. Les plaques actuelles reprennent déjà la couleur de fond estimée et le style local, et restent la solution de secours. Les FPS avec une vraie reconstruction ne sont pas mesurés.
- **Modèles multimodaux et embeddings.** Étude reportée : la cause principale était l'ordonnancement, pas la compréhension. Aucun modèle n'a été téléchargé.
- **Cible de 80 % de textes ordinaires.** Elle n'est atteinte que sur la séquence indépendante (74 à 78 %). On est à 11–14 % sur Roblox et 26 % sur Rob Run en critère exact, à 18–22 % et 40 % en lisibilité.

## Reproduction

```powershell
$cu = '.venv-cuda\Scripts\python.exe'
& $cu tools/validate_progressive.py --video (Get-ChildItem *011940.mp4).FullName --count 220 --truth A --provider CUDAExecutionProvider
& $cu tools/validate_progressive.py --video (Get-ChildItem *181229.mp4).FullName --count 377 --truth B --provider CUDAExecutionProvider
& $cu tools/validate_progressive.py --scene panel --count 300 --provider CUDAExecutionProvider
& $cu tools/diagnose_public.py --video (Get-ChildItem *011940.mp4).FullName --count 220 --truth A --provider CUDAExecutionProvider
```

Pour mesurer la référence 0.8.3 : `git worktree add <dossier> 0a46eb6 --detach`, copier `tools/visual_truth.py`, `tools/validate_progressive.py` et `tools/measure_presence.py`, puis lancer les mêmes commandes depuis ce dossier avec `PYTHONPATH=src`.

## Décision

**La diffusion reste refusée.** La préservation des textes ordinaires progresse nettement, et l'alias sur pseudo annoté de Roblox atteint au moins 5 i/s, pour environ 2,5 cœurs de moins. Restent hors cible : 80 % de textes préservés sur les vidéos réelles, et les sorties expirées sur un mouvement d'image entière.

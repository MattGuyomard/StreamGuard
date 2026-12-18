# Qualité du flux protégé 0.8.3

18 décembre 2026 · [[VALIDATION-0.8.2]] · [[DECISIONS]] (D068–D072) · [[HANDOFF]]

## Méthode

Même banc et mêmes annotations indépendantes que la 0.8.2 (`tools/validate_progressive.py --truth A|B`, `tools/visual_truth.py`), sans aucune modification des critères d’évaluation. A désigne Roblox (220 images), B Rob Run (377 images). Rejeu à 30 Hz, retard de 650 ms, intervalle maximal de 500 ms, fournisseur CUDA (`.venv-cuda`), même machine (Ryzen 5 5600X, RTX 3060). La référence 0.8.2 (`b470437`) a été **remesurée** le même jour dans les mêmes conditions avant toute modification. Seuls des agrégats sont conservés. Aucun test OBS, réseau ou installation. Les deux vidéos ont servi au développement : les résultats ne valent pas pour des scènes inédites.

## Résultats comparables

Retard en ms (p50/p95/p99). « UI intacte » : témoins publics identiques au pixel près parmi les images non neutres, puis sur l’ensemble des témoins (images neutres comprises).

| Version | Extrait | Neutres | Avec alias/s | Sur pseudo annoté/s | UI intacte (non neutres) | UI intacte (tous) | Expositions intactes / fragments | Retard | Cœurs | Analyses/s |
|---|---|---|---:|---:|---|---|---|---|---:|---:|
| 0.8.2 remesurée | A | 112/220 (50,9 %) | 7,48 | 1,87 | 72/720 (10,0 %) | 72/1461 (4,9 %) | 0 / 0 | 710/867/916 | 5,17 | 9,22 |
| 0.8.2 remesurée | B | 171/377 (45,4 %) | 12,46 | 8,53 | 25/507 (4,9 %) | 25/933 (2,7 %) | 0 / 0 | 678/734/768 | 5,35 | 12,46 |
| 0.8.3 passage 1 | A | 31/220 (14,1 %) | 12,66 | 3,03 | 45/1229 (3,7 %) | 45/1461 (3,1 %) | 0 / 0 | 692/931/976 | 7,22 | 4,98 |
| 0.8.3 passage 1 | B | 15/377 (4,0 %) | 17,93 | 12,94 | 127/893 (14,2 %) | 127/933 (13,6 %) | 0 / 0 | 709/828/873 | 7,63 | 7,94 |
| 0.8.3 passage 2 | A | 27/220 (12,3 %) | 13,47 | 2,57 | 72/1261 (5,7 %) | 72/1461 (4,9 %) | 0 / 0 | 696/976/1008 | 7,13 | 5,67 |
| 0.8.3 passage 2 | B | 13/377 (3,4 %) | 19,13 | 13,28 | 135/898 (15,0 %) | 135/933 (14,5 %) | 0 / 2 alertes | 707/863/967 | 7,51 | 7,64 |

FPS de capture : 23,5–26,5 en 0.8.3 contre 27,4–28,5 (charge CPU). FPS de sortie égal au FPS de capture, aucune sortie expirée ni perte de file sur les passages finaux. Toutes les images neutres restantes viennent du test des cellules (`motion_cells`, seuil 65 % inchangé). Aucune plaque d’alias sur un témoin public (`ui_alias` 0).

**Alertes partielles B, passage 2.** Revues avec un passage instrumenté supplémentaire : un seul pixel d’encre sur ~300, dans une image où le nom est recouvert par une plaque d’alias, coïncide avec l’original (couleur de la plaque). Pas d’exposition lisible ; le critère sévère de la 0.8.2 est conservé tel quel.

**Scènes synthétiques** (`--scene arena|race`, 120 images) : 0 rectangle sensible inchangé sur 599 et 519, aucune image neutre.

## Objectifs de l’itération

| Objectif | A (Roblox) | B (Rob Run) |
|---|---|---|
| < 20 % d’images neutres | **Atteint** (12–14 %) | **Atteint** (3–4 %) |
| Amélioration majeure des textes ordinaires | **Non** : stable (3–6 %) | Partiel : ×3 à ×5 (14–15 %) |
| ≥ 5 i/s avec alias sur pseudo annoté | **Non** (2,6–3,0, contre 1,9) | **Atteint** (12,9–13,3) |
| Aucune fuite identifiée | Atteint | Atteint (2 alertes d’un pixel revues) |
| Latence maîtrisée | p50 identique, p99 ~1 s (+60 à +90 ms) | p50 identique, p99 0,87–0,97 s |

## Causes et limites

- **Neutralisations.** La compensation de mouvement (D068) remplace la comparaison au pixel près : une rotation de caméra n’est plus une « nouvelle information ». Les seuils des garde-fous (dilatation 9 px, cellules 24/48 px, 65 %) ne changent pas. Une homographie globale a été mesurée puis écartée : 38 à 48 % de points cohérents, zone inexpliquée 69 % au lieu de 76 %.
- **Textes ordinaires sur A.** Les témoins de A sont surtout des mots isolés d’une barre d’actions (catégories « inconnu », « non sensible », et un classé « pseudo »). Un mot isolé stable ressemble à un pseudo : aucune règle de libération n’a été ajoutée pour eux, par prudence. Sur B, les témoins sont des phrases d’instruction : le consensus temporel (D070) et la mémoire d’interface (D069) les libèrent.
- **Alias sur A.** Le débit d’analyse tombe de 9,2 à 5–5,7/s parce que la compensation consomme du CPU (2 à 3 cœurs de plus). La reconnaissance des noms du classement en dépend.
- **Coût.** ~7,5 cœurs logiques au lieu de ~5,2 et ~250 Mo de RAM en plus. Sur une machine de joueur avec un jeu lancé, l’impact n’est pas mesuré.
- **Limite de confidentialité connue.** Sur un décor très texturé et contrasté, un trait nouveau peut rester dans la plage de valeurs locale du décor aligné (voisinage ~6 px) ; un texte de contraste inférieur à 6 niveaux (fixe) ou 12 (en mouvement) est traité comme du bruit. Une phrase statique contenant un pseudo en mot simple (sans chiffre, séparateur ni verbe d’événement) peut être libérée après consensus.

## Reproduction

```powershell
$a = (Get-ChildItem *011940.mp4).FullName
$b = (Get-ChildItem *181229.mp4).FullName
$cu = '.venv-cuda\Scripts\python.exe'
& $cu tools/validate_progressive.py --video $a --count 220 --truth A --provider CUDAExecutionProvider --trace
& $cu tools/validate_progressive.py --video $b --count 377 --truth B --provider CUDAExecutionProvider --trace
& $cu tools/validate_progressive.py --scene arena --count 120 --provider CUDAExecutionProvider
.venv\Scripts\python.exe -m pytest tests -q --tb=short
```

## Décision

**Diffusion toujours refusée.** Progrès nets sur les neutralisations et sur B ; A reste sous le palier de 5 i/s sur pseudo annoté et sa barre d’actions reste masquée. Priorités suivantes : réduire le coût CPU de la compensation (pour rendre du débit à l’analyse), une règle de mise en page prudente pour les barres d’actions, et des extraits inédits annotés (pseudos flottants, apparitions fugitives, rotations rapides, changements de scène).

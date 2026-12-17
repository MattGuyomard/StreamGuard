# Validation expérimentale 0.8.0

17 décembre 2026, Windows, Ryzen 5 5600X, RTX 3060, Python 3.12.10, RapidOCR 3.10.1, DirectML. Branche `codex/streamguard-v0.8`. Aucune diffusion, aucune capture privée enregistrée par le banc de validation. Les mesures sont des passages courts sur cette machine. Voir [[AUDIT-0.7.0]] et [[ARCHITECTURE]].

## Reproduction PowerShell

```powershell
$python = '.venv\Scripts\python.exe'
$clip = (Get-ChildItem *.mp4 | Where-Object Name -NotMatch protected).FullName
& $python -m pytest tests -q --tb=short
& $python -m pytest tests/unit/test_v08.py tests/unit/test_live_engine.py -q --tb=short
& $python tools/measure_ocr.py
& $python tools/profile_video.py $clip --frames 12 --no-prescan
& $python tools/validate_live.py
& $python tools/validate_live.py --change
& $python tools/validate_live.py --video $clip --count 220 --fps 30 --delay 2 --gap 1.5
& $python tools/validate_live.py --video $clip --count 220 --fps 30 --delay 5 --gap 3
```

Utiliser le seul original de référence pour `$clip`. Les aperçus des essais synthétiques ont été obtenus avec `--preview benchmarks/results/change.png` dans le dossier local ignoré. Le profilage hors ligne écrit une sortie temporaire supprimée à la fin. Les autres bancs travaillent en mémoire. Les mesures excluent le préchauffage et la relecture d’audit finale. Les taux moyens divisent les comptes par toute la durée du moteur, y compris le délai final. Le coût des contrôles synchrones du consommateur est inclus.

## Contrôles de sécurité

110 tests réussis en 129,40 s, puis 16 réussis en 3,62 s après masquage par cellules. Tests P0 dans `tests/unit/test_v08.py` et `test_live_engine.py`. Panne de relecture, intervalles bilatéraux, résultats vides, changement d’un seul canal, boîtes invalides, réutilisation d’identifiant, arrêt avec analyse bloquée, consommateur interruptible, pression VRAM, saturation de file et fournisseur incohérent. Sur 5 000 images identiques, 5 000 sorties, historique de 4 096 et au plus 9 en attente pour K=4 et anticipation de 5. Essai de fenêtre sur 250 000 mesures. La charge continue d’une heure reste à effectuer.

Les trois sessions de détection, orientation et reconnaissance ont été préchauffées. Le fournisseur prioritaire relevé est CPU seul ou DirectML puis CPU dans l’environnement principal, CUDA puis CPU dans l’environnement CUDA isolé avec préchargement. CUDA a émis des avertissements de périphérique EP. Le contrôle des priorités ne démontre pas le placement GPU de chaque opérateur.

## Tenseurs et OCR

Instrumentation des entrées réelles de `InferenceSession.run`. Médianes en ms de six images par case après un passage initial. Exactitude stricte sur six chaînes synthétiques. Ordre largeur × hauteur.

| Minimum | 320 × 160 | 640 × 360 | 1920 × 1080 |
|---|---|---|---|
| 736 | 1472 × 736, 80,7 ms, 6/6 | 1312 × 736, 77,6 ms, 4/6 | 1920 × 1088, 120,6 ms, 0/6 |
| 384 | 768 × 384, 47,9 ms, 6/6 | 672 × 384, 46,2 ms, 6/6 | 1920 × 1088, 116,5 ms, 0/6 |
| 192 | 384 × 192, 44,2 ms, 6/6 | 640 × 352, 48,5 ms, 6/6 | 1920 × 1088, 120,8 ms, 0/6 |

L’orientation utilise 3 × 48 × 192 et la reconnaissance 3 × 48 × 320 dans les exemples lus. Sur le grand fond uniforme le petit texte isolé n’est jamais lu exactement. Le minimum n’agit pas sur cette taille. Premier passage séparé sur 320 × 160 à 736 puis 384, 66,6 et 49,2 ms. La variation interdit une extrapolation au jeu.

| Six lignes connues de 260 × 54 | Médiane sur trois lots | Exacts | Appels ORT/lot |
|---|---:|---:|---:|
| Détection complète par ligne | 870,9 ms | 18/18 | 18 |
| Minimum ajusté selon la hauteur d’encre synthétique | 224,0 ms | 18/18 | 18 |
| Orientation et reconnaissance individuelles | 42,1 ms | 18/18 | 12 |
| Orientation et reconnaissance groupées | 79,1 ms | 18/18 | 2 |

Le lot réduit les appels, mais l’individuel gagne sur cet essai. Conserver les deux possibilités, comparer les tailles par matériel avant sélection automatique. Le mode adaptatif reste expérimental, le contraste de la fixture ne représente pas les fonds de jeu. L’incrémental reste désactivé.

## Rendu hors ligne

Douze premières images natives du même extrait, K=4, neuf images clés, sans prélecture. Médianes par région en ms.

| Variante | Masque | Fond | Texte | Style | OCR total | Durée / débit |
|---|---:|---:|---:|---:|---:|---:|
| Avant | 7,01 | 8,50 | 8,68 | 2,39 | 21,72 s, 62 appels | 32,8 s / 0,37 |
| Fenêtres locales | 0,15 | 0,33 | 0,32 | 1,97 | 30,23 s, 62 appels | 35,1 s / 0,34 |
| Version finale | 0,13 | 0,37 | 0,35 | 1,71 | 27,64 s, 70 appels | 32,9 s / 0,37 |

Le nombre de régions analysées monte de 232 à 312 avec la conservation des premières lectures. L’OCR représente 84,1 % du temps final. L’amélioration graphique est nette. Pas de gain global démontré. Les zones de recherche de texture locales peuvent changer le fond. Le nombre de rendus de texte passe de 194 à 190 puis 247. Les mesures ne prouvent pas une qualité visuelle équivalente.

## Direct 1080p

| Mesure | HUD stable | HUD changeant | Rejeu général |
|---|---:|---:|---:|
| Source | 60 à 10 Hz | 60 à 10 Hz | 220 à 30 Hz |
| Capture / sortie moyennes | 9,56 / 9,56 | 9,55 / 9,55 | 23,25 / 23,25 |
| Analyses/s | 9,24 | 8,91 | 0,32 |
| Détection / reconnaissance ORT par seconde | 0 / 9,56 | 0 / 17,82 | 1,48 / 6,76 |
| Uniques non neutres | 60 | 60 | 1 |
| Images uniques avec alias principal | 60 | 55 | 0 |
| Débit utile | 9,56 | 8,75 | 0 |
| Neutres | 0 | 0 | 219/220 |
| Latence p50 / p95 / p99 ms | 372 / 379 / 388 | 375 / 390 / 392 | 2024 / 2036 / 2045 |
| CPU en cœurs moyens | 1,02 | 1,39 | 2,41 |
| RAM pic / VRAM locale échantillonnée en Mo | 649 / 841 | 611 / 841 | 1224 / 1039 |
| Pic file en Mo | 24,9 | 24,9 | 385,7 |
| Cache tuiles, succès / essais | 57/59 | 0/57 | 0/14 |
| Cache calques, succès / essais | 0/2 | 0/57 | 0/14 |

**Portée du résultat.** Les deux séquences synthétiques sont dessinées par OpenCV indépendamment du moteur Pillow. Deux rectangles de lignes sont fournis, dont un réservé au texte fugitif à l’image 17. Un disque mobile rend les images distinctes. Un témoin de score contrôle l’interface. L’empreinte de sortie exclut les répétitions. La zone principale doit être modifiée, non uniforme et contrastée. Les cinq images avec simple masque dans la variante changeante sont exclues. Une exécution antérieure a donné 9,24 et 8,43 i/s utiles, dont 2/60 neutres sur la première.

Sur les zones contrôlées, aucun glyphe source intact selon les composantes connexes, aucune chaîne source retrouvée par la relecture, aucun score modifié. La comparaison visuelle des deux recadrages confirme les alias. Un contrôle initial fondé sur le seul chevauchement de pixels blancs déclenchait une fausse alerte sur l’alias fugitif. Erreur moyenne de hauteur de 9 px, texte trop petit. Ce test ne mesure pas tous les faux positifs, notamment l’occultation permanente de la seconde zone et les masques de mouvement.

**Échec sur l’extrait réel.** Source 2554 × 1432 ramenée à 1920 × 1080. À 2 s de délai, médiane d’analyse 2 264 ms, p95 2 807 ms. La seule image non neutre ne comporte aucune région retenue. Aucun candidat de référence sur cette image, donc aucun taux de fuite exploitable. Les autres passages à ce réglage donnent 218 à 220 images neutres. À 5 s de délai, essai exploratoire avant la dernière extension en cellules, 91 pertes sur 220, 127 neutres sur 129 sorties et deux images avec alias. Une correspondance parmi 51 candidats OCR lus sur les originaux de ces deux images. Suspicion de fuite, sans annotation sémantique indépendante. Le cache des calques atteint 11/53, celui des tuiles 0/56. Rejeter ce réglage. Les dénominateurs et résolutions diffèrent du protocole 0.7.

Les mesures ne valident ni une capture en jeu, ni OBS, ni un mode universel. Le contrôle local strict est particulièrement coûteux en présence de compression et de rotations. Les réponses aux risques restants sont dans [[HANDOFF]].

# Changelog

## 0.2.0 — 2026-12-17 — vidéo hors ligne (phase 2)
- `streamguard.video` : sources/sorties vidéo (OpenCV/FFmpeg, MP4 sans audio), images immuables avec identifiant et horodatage, tampon borné.
- OCR sur keyframes (toutes les K images et aux coupes) + suivi bidirectionnel ; détection de coupe et de changement de résolution ; zones perdues gardées en bloc opaque ; OCR en échec → écran neutre ; mode d'urgence.
- Audit OCR image par image de la sortie (recherche de fuites).
- Video Lab (PySide6) : import, règles, protection vers un nouveau fichier, annulation, lecture image par image côte à côte, état par image, audit, rapport.
- `tools/benchmark_video.py` ; 58 tests ([[TESTING]]) ; mesures dans [[BENCHMARKS]].

## 0.1.0 — 2026-12-17 — moteur statique (phase 1)
- Moteur image indépendant de l'UI : OCR local RapidOCR (mots + lignes), suggestions de catégories, analyse de style (couleurs, contour, ombre, hauteur, graisse, angle, police proche), suppression et reconstruction du fond (uniforme, dégradé, clonage de patch, Telea + grain), rendu du remplacement, alias de session, relecture OCR anti-fuite, secours opaque et écran neutre.
- Test Lab PySide6 : import, détections cliquables, zones tracées à la main, modes de remplacement, avant/après, export, diagnostic par zone avec mesures réelles.
- setup.bat, launch.bat, run_tests.bat, benchmark.bat, python -m streamguard.selfcheck.
- 49 tests automatisés ; benchmark synthétique (voir [[BENCHMARKS]]).
- Docs : registre des Skills corrigé (15 uniques x 2 copies), [[DEPENDENCIES]] créé.

## 0.0.1 — préparation
- Starter Kit : instructions Claude/Codex, coffre Obsidian et registre des Skills.
- Aucun moteur, modèle ou intégration OBS implémenté.
- Aucun résultat de performance ou compatibilité revendiqué.

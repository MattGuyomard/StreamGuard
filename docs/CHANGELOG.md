# Changelog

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

---
tags: [distribution, installer, licences]
updated: 2026-12-17
---
# Installation grand public : étude (itération 0.7)

Objectif (exigence de l'utilisateur, [[REQUIREMENTS]]) : un `StreamGuardSetup.exe` qui installe tout, sans terminal, sans Python, sans CUDA manuel, sans téléchargement de modèle par l'utilisateur, sans compilation sur son PC. **Rien n'est construit à ce stade** : cette page compare les options et fixe le plan.

## Chaîne proposée
1. **Gel de l'application** (sur la machine de build, jamais chez l'utilisateur) : PyInstaller en mode *onedir* (dossier `StreamGuard\` avec `StreamGuard.exe`, Python embarqué, DLL Qt, modèles OCR).
   - Alternative mesurable plus tard : Nuitka (Apache-2.0), compile en C, démarrage plus rapide, build plus long.
   - Pas de mode *onefile* : il extrait tout dans un dossier temporaire à chaque lancement (lent, et souvent signalé par les antivirus).
2. **Installateur** : Inno Setup (licence libre, usage commercial permis) → `StreamGuardSetup.exe`.
   - Installation **par utilisateur** dans `%LOCALAPPDATA%\Programs\StreamGuard` : **aucun droit administrateur**, aucun service, aucune clé de registre système. Raccourcis Bureau et menu Démarrer. Désinstallation propre (entrée « Applications installées » de l'utilisateur, suppression du dossier et des réglages sur demande).
   - Vérification des prérequis au premier lancement, pas dans l'installateur : Windows 10/11 64 bits, RAM, GPU (module `system/hardware.py`), message clair si insuffisant.
3. **Signature de code** (Authenticode) avant toute diffusion publique : réduit les alertes SmartScreen. Certificat payant : décision de l'utilisateur, plus tard.

## Accélération GPU : installation conditionnelle
| Paquet | Taille | Pour qui | Dans l'installateur ? |
|---|---|---|---|
| `onnxruntime-directml` (MIT) + `DirectML.dll` | ~20-30 Mo | tout GPU DirectX 12 | **Oui, par défaut** : fonctionne partout, y compris AMD et Intel |
| `onnxruntime` CPU (MIT) | ~15 Mo | secours | Inclus dans le précédent (fournisseur CPU) |
| `onnxruntime-gpu` + DLL CUDA/cuDNN (NVIDIA, licences NVIDIA permettant la redistribution des bibliothèques d'exécution) | ~2 Go | NVIDIA | **Non** : « pack d'accélération NVIDIA » optionnel, proposé seulement si une carte NVIDIA est détectée et si le gain mesuré le justifie (aujourd'hui −8 % à −29 % : pas encore) |
| OpenVINO (Apache-2.0) | ~100 Mo+ | Intel | Non, à évaluer |

Les deux paquets ONNX Runtime ne peuvent pas cohabiter dans un même environnement Python (même module `onnxruntime`) : un pack NVIDIA serait un second dossier de moteur chargé à la place du premier, jamais un mélange.

## Licences des composants embarqués (à revérifier au moment du build)
| Composant | Licence | Contrainte |
|---|---|---|
| Python | PSF | Inclure la licence |
| PySide6 / Qt | LGPL-3.0 | Liaison dynamique (DLL séparées en *onedir*), permettre le remplacement de Qt, fournir licence et lien vers les sources de Qt |
| numpy, OpenCV (headless), Pillow, RapidOCR, ONNX Runtime, dxcam, comtypes | BSD / Apache-2.0 / MIT-CMU / MIT | Avis de licence dans `licenses\` |
| Modèles PP-OCR (ONNX) | Apache-2.0 | Avis de licence |
| PyInstaller (bootloader) | GPL-2.0 avec exception | L'exception permet de distribuer l'application gelée sous toute licence |
| Inno Setup | licence Inno Setup | Usage commercial permis |
| Polices | Aucune embarquée ; polices Windows utilisées localement | Jamais redistribuées |

## Sécurité
- L'installateur ne touche ni au BIOS, ni aux pilotes, ni à Windows Defender, ni au registre système, ni aux processus de jeu ; aucun service.
- Aucun téléchargement au premier lancement : modèles OCR déjà dans le paquet. Un éventuel pack NVIDIA serait téléchargé depuis une source vérifiée et contrôlé par empreinte (SHA-256) avant installation.
- Prochaine étape : un build *onedir* de test, mesurer la taille, le temps de démarrage et l'analyse antivirus (Windows Defender) du paquet.

# Guide de mise en ligne — Profil GitHub `Baay-Faal`

Style : **Éditorial & Patchwork géométrique** (charbon `#111111`, terre cuite `#c96a4b`, ocre doré `#d4a03e`, vert forêt `#2d6a4f`, crème `#f5f0e8`).

## Structure du projet

```text
Baay-Faal/
├── .github/workflows/update-profile.yml   # Mise à jour automatique quotidienne
├── assets/
│   ├── hero.svg                           # Bannière + patchwork géométrique
│   ├── stats.svg                          # Grille éditoriale des métriques
│   ├── projects.svg                       # 3 projets phares (Selected Work)
│   └── languages.svg                      # Barre des langages principaux
├── scripts/generate_profile.py            # Générateur SVG (Python stdlib uniquement)
├── config.json                            # Personnalisation (bio, titre, repos épinglés)
└── README.md                              # Profil GitHub final
```

## 1. Personnaliser (optionnel)

Modifie `config.json` pour ajuster :
- `subtitle` : ta ligne de présentation sous `BAAY-FAAL`.
- `pinned_repos` : laisse vide `[]` pour prendre automatiquement tes 3 meilleurs repos publics, ou renseigne une liste de noms exacts (ex. `["mon-repo-1", "mon-repo-2", "mon-repo-3"]`).

## 2. Publier sur GitHub

1. Crée un dépôt **public** nommé exactement **`Baay-Faal`** sur `https://github.com/Baay-Faal` (donc `Baay-Faal/Baay-Faal`).
2. Pousse ce dossier sur la branche `main` :

```bash
git init
git add .
git commit -m "feat: editorial patchwork profile README"
git branch -M main
git remote add origin https://github.com/Baay-Faal/Baay-Faal.git
git push -u origin main
```

3. Va dans l'onglet **Actions** du dépôt et vérifie que **Update GitHub Profile SVGs** est activé (tu peux aussi le lancer manuellement avec **Run workflow**).
4. Les vraies statistiques, projets et langages de `Baay-Faal` remplaceront automatiquement les aperçus dans `assets/*.svg` et se mettront à jour chaque jour à 06:00 UTC.

## 3. Tester localement

```bash
# Aperçu hors ligne (données d'exemple)
python scripts/generate_profile.py --preview

# Avec les vraies données publiques GitHub
python scripts/generate_profile.py
```

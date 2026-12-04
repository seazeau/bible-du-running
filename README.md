# La Bible du Running — Compendium Scientifique Auto-Alimenté

Magazine scientifique interactif dédié à la course à pied, conçu pour **s’auto-alimenter chaque semaine** à partir d’**OpenAlex**, **PubMed** et **Theses.fr**, avec synthèse éditoriale automatique en français par IA (**Gemini API**) et redéploiement automatique sur **GitHub Pages**.

## Architecture

```text
bible-du-running/
├── index.html                           # Magazine éditorial (import express par DOI/PubMed inclus)
├── data/
│   └── references.json                  # Base de données vivante (30+ études vérifiées)
├── assets/                              # Photographies éditoriales optimisées
├── scripts/
│   └── fetch_papers.py                  # Collecte OpenAlex/PubMed/Theses.fr + synthèse IA Gemini
└── .github/workflows/
    ├── weekly-watch.yml                 # Auto-alimentation chaque lundi à 07h00 UTC
    └── deploy-pages.yml                 # Déploiement automatique sur GitHub Pages
```

## Activer le mode 100 % autonome (2 minutes sur GitHub)

1. **Activer GitHub Pages** : *Settings → Pages → Source : GitHub Actions*.
2. **Ajouter votre clé Gemini gratuite** : *Settings → Secrets and variables → Actions → New repository secret* :
   - Nom : `GEMINI_API_KEY`
   - Valeur : votre clé Google AI Studio (`aistudio.google.com`)
3. **Tester tout de suite** : *Actions → Auto-Alimentation Hebdomadaire → Run workflow*.

Chaque lundi, le robot récupère jusqu’à 6 nouvelles études/thèses vérifiées, rédige leur fiche complète en français (synthèse, chiffre clé, 3 applications terrain, limites, tags), met à jour `data/references.json` et redéploie le site automatiquement.

## Lancer en local

```bash
python3 -m http.server 8080
```
Ouvrir `http://localhost:8080`.

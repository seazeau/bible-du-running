# La Bible du Running — Bibliothèque d’Études Scientifiques Complètes

Magazine éditorial dédié aux **vraies études scientifiques complètes** sur la course à pied : articles en texte intégral Open Access (**Europe PMC / PubMed Central**), thèses de doctorat en PDF intégral (**HAL / TEL / Theses.fr**) et publications de référence.

**100 % autonome, zéro synthèse IA, zéro clé API requise.**

## Comment fonctionne l’auto-alimentation

Chaque lundi à 07h00 UTC (ou à la demande dans *Actions → Auto-Alimentation Études Complètes → Run workflow*), GitHub Actions exécute `scripts/fetch_papers.py` :
1. **Europe PMC Open Access** : récupère le texte intégral officiel (XML JATS : *Abstract, Introduction, Méthodes, Résultats, Discussion, Conclusion*) et le **lien PDF direct** des études les plus citées.
2. **HAL / TEL** : récupère les **thèses de doctorat françaises complètes** avec leur lien PDF intégral.
3. Met à jour `data/references.json`, pousse sur `main` et redéploie automatiquement le site sur **GitHub Pages**.
